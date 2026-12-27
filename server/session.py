"""One browser connection: input queue (mic first), streaming answers, stop/interrupt."""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
from collections import deque
from dataclasses import dataclass
from typing import Awaitable, Callable

from . import config
from .llm import LLMError, LLMProvider
from .prompt import UNKNOWN_REPLY, fact_sentences, guard_sentence
from .sentences import SentenceSplitter

Send = Callable[[dict], Awaitable[None]]

ACKS = ["네, 고객님!", "좋은 질문이에요, 고객님!", "네, 바로 알려드릴게요!"]
_ACK_ONLY = re.compile(r"^\s*(네|예|아|좋은 질문이에요)[,!.\s]*(고객님)?[!.~\s]*$")


@dataclass
class Item:
    id: str
    source: str  # "chat" | "mic"
    mode: str  # "answer" | "echo"
    text: str


class Session:
    def __init__(self, send: Send, provider: LLMProvider, system_prompt: str, allowed: set[str],
                 products: dict | None = None):
        self.send = send
        self.provider = provider
        self.system_prompt = system_prompt
        self.allowed = allowed
        self.products = products or {}
        self._products_text = json.dumps(self.products, ensure_ascii=False)
        self.mic_q: deque[Item] = deque()
        self.chat_q: deque[Item] = deque()
        self.wake = asyncio.Event()
        self.current: Item | None = None
        self.current_task: asyncio.Task | None = None
        self.spoken: dict[str, asyncio.Event] = {}
        self.hold_until = 0.0  # queue paused while the user is talking into the mic
        self.history: list[dict] = []
        self._seq = 0
        self._spoken_deadline = 0.0
        self._ack_i = -1

    # ---- messages from the browser -------------------------------------------------
    async def handle(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "input":
            await self._on_input(msg)
        elif kind == "stop":
            target = msg.get("id")
            if target is None or (self.current and str(target) == self.current.id):
                await self._cancel_current("stop")
        elif kind == "mic_start":
            self.hold_until = time.monotonic() + config.MIC_HOLD_TIMEOUT_SEC
            await self._cancel_current("interrupt")
        elif kind == "mic_end":
            self.hold_until = 0.0
            self.wake.set()
        elif kind == "speaking":
            # browser is still reading this answer: push the spoken deadline back
            if self.current and str(msg.get("id")) == self.current.id:
                self._spoken_deadline = time.monotonic() + config.SPOKEN_TIMEOUT_SEC
        elif kind == "spoken":
            ev = self.spoken.get(str(msg.get("id")))
            if ev:
                ev.set()
        elif kind == "ping":
            await self.send({"type": "pong"})

    async def _on_input(self, msg: dict) -> None:
        text = str(msg.get("text", "")).strip()
        self._seq += 1
        item_id = str(msg.get("id") or f"s{self._seq}")
        if not text:
            await self.send({"type": "error", "id": item_id, "message": "내용을 입력해 주세요."})
            return
        text = text[: config.MAX_INPUT_CHARS]
        source = "mic" if msg.get("source") == "mic" else "chat"
        mode = "echo" if msg.get("mode") == "echo" else "answer"
        item = Item(item_id, source, mode, text)

        if source == "mic":
            self.mic_q.append(item)
            self.hold_until = 0.0
            await self._cancel_current("interrupt")
            position = len(self.mic_q)
        else:
            if len(self.chat_q) >= config.MAX_QUEUE:
                await self.send({"type": "error", "id": item_id,
                                 "message": "질문이 많아 잠시 후 다시 보내 주세요."})
                return
            self.chat_q.append(item)
            position = len(self.mic_q) + len(self.chat_q)
        await self.send({"type": "queued", "id": item_id, "source": source, "position": position,
                         "busy": self.current is not None})
        self.wake.set()

    async def _cancel_current(self, reason: str) -> None:
        task, item = self.current_task, self.current
        if task and not task.done() and item:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
            await self.send({"type": "stopped", "id": item.id, "reason": reason})

    # ---- worker --------------------------------------------------------------------
    async def run(self) -> None:
        while True:
            item = self._next()
            if item is None:
                self.wake.clear()
                timeout = max(0.0, self.hold_until - time.monotonic()) or None
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self.wake.wait(), timeout)
                if self.hold_until and time.monotonic() >= self.hold_until:
                    self.hold_until = 0.0
                continue
            self.current = item
            self.current_task = asyncio.create_task(self._process(item))
            await asyncio.wait({self.current_task})
            self.spoken.pop(item.id, None)
            self.current, self.current_task = None, None

    def _next(self) -> Item | None:
        if self.mic_q:
            return self.mic_q.popleft()
        if self.hold_until > time.monotonic():
            return None
        if self.chat_q:
            return self.chat_q.popleft()
        return None

    async def _process(self, item: Item) -> None:
        self.spoken[item.id] = asyncio.Event()
        await self.send({"type": "start", "id": item.id, "source": item.source,
                         "mode": item.mode, "text": item.text})
        if item.mode == "echo":
            await self.send({"type": "sentence", "id": item.id, "index": 0, "text": item.text})
        else:
            await self._answer(item)
        await self.send({"type": "done", "id": item.id})
        self._spoken_deadline = time.monotonic() + config.SPOKEN_TIMEOUT_SEC
        ev = self.spoken[item.id]
        while not ev.is_set():
            left = self._spoken_deadline - time.monotonic()
            if left <= 0:
                break
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(ev.wait(), left)

    async def _answer(self, item: Item) -> None:
        facts = fact_sentences(item.text, self.products)
        user = item.text
        # Quick acknowledgement: read right away while the model thinks (not counted as an answer sentence).
        ack = None
        if config.QUICK_ACK and not facts:
            self._ack_i = (self._ack_i + 1) % len(ACKS)
            ack = ACKS[self._ack_i]
            await self.send({"type": "sentence", "id": item.id, "index": -1, "text": ack, "ack": True})
        if facts:
            user += ("\n\n(진행 메모: 다음 문장은 방금 이미 말했다. 반복하지 말고 이어서 1~2문장만 덧붙여라: "
                     + " ".join(facts) + ")")
        elif ack:
            user += f"\n\n(진행 메모: 방금 '{ack}'라고 받았다. 인사나 받음말을 반복하지 말고 바로 답하라.)"
        messages = [*self.history[-6:], {"role": "user", "content": user}]
        splitter = SentenceSplitter()
        said: list[str] = []

        fact_nums = set(re.findall(r"\d[\d,]*", " ".join(facts)))

        async def emit(sentence: str, trusted: bool = False) -> bool:
            if not trusted:
                # the model tends to repeat the price/component line we already said: drop a
                # sentence that restates it (shares 2+ of its numbers), keep one that mentions it
                shared = fact_nums & set(re.findall(r"\d[\d,]*", sentence))
                if fact_nums and len(shared) >= min(2, len(fact_nums)):
                    return True
                if (ack or said) and _ACK_ONLY.match(sentence):
                    return True  # bare "네, 고객님." after we already started talking
                sentence = guard_sentence(sentence, self.allowed, self._products_text)
            if said and sentence == said[-1]:
                return len(said) < config.MAX_SENTENCES
            await self.send({"type": "sentence", "id": item.id, "index": len(said), "text": sentence})
            said.append(sentence)
            return len(said) < config.MAX_SENTENCES

        try:
            more = True
            for f in facts:
                more = await emit(f, trusted=True)
            async with contextlib.aclosing(self.provider.stream(self.system_prompt, messages)) as stream:
                async for chunk in stream:
                    # No raw token events: only filtered sentences ever reach the browser.
                    for s in splitter.feed(chunk):
                        if not (more := await emit(s)):
                            break
                    if not more:
                        break
            if more:
                for s in splitter.flush():
                    await emit(s)
            if not said:
                await emit(UNKNOWN_REPLY)
        except LLMError as e:
            await self.send({"type": "error", "id": item.id, "message": str(e)})
            return
        except asyncio.CancelledError:
            raise
        except Exception:
            await self.send({"type": "error", "id": item.id, "message": "답변을 만드는 중 오류가 발생했습니다."})
            return
        self.history += [{"role": "user", "content": item.text},
                         {"role": "assistant", "content": " ".join(said)}]
