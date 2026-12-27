"""LLM providers. Each one streams text chunks for a chat.

To add Claude/OpenAI later: write a class with the same `stream()` method and
register it in `make_provider()`, then set LLM_PROVIDER in .env.
"""
from __future__ import annotations

import json
from typing import AsyncIterator, Protocol

import httpx

from . import config


class LLMError(Exception):
    """Error with a Korean message that is safe to show in the browser."""


class LLMProvider(Protocol):
    name: str

    def stream(self, system: str, messages: list[dict]) -> AsyncIterator[str]: ...


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, model: str):
        self.base_url = base_url
        self.model = model
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=3.0))

    async def stream(self, system: str, messages: list[dict]) -> AsyncIterator[str]:
        body = {
            "model": self.model,
            "stream": True,
            "keep_alive": "30m",
            "messages": [{"role": "system", "content": system}, *messages],
            "options": {"temperature": 0.5, "num_predict": 220},
        }
        try:
            async with self._client.stream("POST", f"{self.base_url}/api/chat", json=body) as r:
                if r.status_code == 404:
                    raise LLMError(
                        f"모델 '{self.model}'이 설치되어 있지 않습니다. "
                        f"터미널에서 'ollama pull {self.model}'을 실행해 주세요."
                    )
                if r.status_code >= 400:
                    raise LLMError(f"로컬 AI 서버 오류입니다 (HTTP {r.status_code}).")
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        raise LLMError("로컬 AI 모델 처리 중 오류가 발생했습니다.")
                    chunk = data.get("message", {}).get("content", "")
                    if chunk:
                        yield chunk
                    if data.get("done"):
                        return
        except httpx.ConnectError as e:
            raise LLMError(
                "로컬 AI 서버(Ollama)에 연결할 수 없습니다. Ollama가 실행 중인지 확인해 주세요."
            ) from e
        except httpx.TimeoutException as e:
            raise LLMError("로컬 AI 응답이 너무 오래 걸립니다. 잠시 후 다시 시도해 주세요.") from e

    async def warmup(self) -> None:
        """Load the model into memory so the first answer is faster."""
        try:
            await self._client.post(
                f"{self.base_url}/api/generate",
                json={"model": self.model, "prompt": "", "keep_alive": "30m"},
            )
        except httpx.HTTPError:
            pass


class FakeProvider:
    """Deterministic provider for tests (LLM_PROVIDER=fake)."""

    name = "fake"

    def __init__(self, chunks: list[str] | None = None, delay: float = 0.0):
        self.chunks = chunks or ["안녕하세요, 고객님! ", "루미 무선 핸디 청소기 L1은 ", "방송가 99,000원입니다. ",
                                 "본체 무게는 1.2kg으로 가볍습니다. ", "지금 바로 만나보세요!"]
        self.delay = delay
        self.calls = 0

    async def stream(self, system: str, messages: list[dict]) -> AsyncIterator[str]:
        import asyncio

        self.calls += 1
        for c in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield c


def make_provider() -> LLMProvider:
    if config.LLM_PROVIDER == "ollama":
        return OllamaProvider(config.OLLAMA_BASE_URL, config.OLLAMA_MODEL)
    if config.LLM_PROVIDER == "fake":
        return FakeProvider(delay=0.05)
    raise RuntimeError(f"Unknown LLM_PROVIDER: {config.LLM_PROVIDER}")
