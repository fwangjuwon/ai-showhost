"""WebSocket tests with a fake LLM (no Ollama needed): pytest -q"""
import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from server import config
from server.llm import FakeProvider
from server.main import create_app
from server.prompt import allowed_numbers, fact_sentences, guard_sentence, load_products
from server.sentences import SentenceSplitter

PRODUCTS = load_products(config.PRODUCTS_PATH)


class SlowFake(FakeProvider):
    def __init__(self, chunks=None, delay=0.05):
        super().__init__(chunks, delay)


def client(provider=None):
    return TestClient(create_app(provider or SlowFake()))


def recv_until(ws, pred, limit=200):
    got = []
    for _ in range(limit):
        m = ws.receive_json()
        got.append(m)
        if pred(m):
            return got
    raise AssertionError(f"not received; got {got}")


# ---------- unit ----------
def test_splitter_keeps_decimals_and_flushes():
    s = SentenceSplitter()
    out = s.feed("무게는 1.2kg입니다. 가격은 99,000원")
    out += s.feed("입니다! 지금")
    out += s.feed(" 구매하세요")
    out += s.flush()
    assert out == ["무게는 1.2kg입니다.", "가격은 99,000원입니다!", "지금 구매하세요"]


def test_guard_replaces_unknown_numbers():
    allowed = allowed_numbers(PRODUCTS)
    assert guard_sentence("방송가는 99,000원입니다.", allowed) == "방송가는 99,000원입니다."
    assert "확인 후 안내드리겠습니다" in guard_sentence("오늘만 20% 할인됩니다.", allowed)
    assert "확인 후 안내드리겠습니다" in guard_sentence("100개 한정입니다.", allowed)
    import json
    src = json.dumps(PRODUCTS, ensure_ascii=False)
    assert "확인 후 안내드리겠습니다" in guard_sentence("오늘은 무료 배송이에요!", allowed, src)
    assert "확인 후 안내드리겠습니다" in guard_sentence("지금 사시면 한 개 더 드려요.", allowed, src)
    assert guard_sentence("물세척 가능한 먼지통이라 편해요.", allowed, src) == "물세척 가능한 먼지통이라 편해요."


@pytest.mark.parametrize("sentence,ok", [
    ("본체 무게는 1.2kg으로 가볍습니다.", True),
    ("배터리 1개로 최대 30분 사용할 수 있어요.", True),
    ("흡입력 2단계로 조절할 수 있습니다.", True),
    ("본체 1개, 배터리 2개가 포함되어 있습니다.", True),
    ("오늘 방송가는 99,000원입니다.", True),
    ("배송은 보통 3일 정도 걸립니다.", False),
    ("1주일이면 도착합니다.", False),
    ("물통 용량은 0.5L입니다.", False),
    ("소음은 60dB입니다.", False),
    ("충전은 2시간이면 완성됩니다.", False),
    ("배터리 30개가 들어 있어요.", False),     # 30 belongs to 30분
    ("한 번 충전으로 2분 사용할 수 있어요.", False),  # 2 belongs to 2개 / 2단계
    ("흡입력은 30단계로 조절됩니다.", False),
    ("충전 거치대 2개가 포함되어 있어요.", False),  # file says 거치대 1개
    ("정가는 129,000원이고 오늘만 29,000원입니다.", False),
    # word order (gpt m79): attribute not right before the number
    ("거치대는 총 2개입니다.", False),
    ("2개의 거치대가 포함됩니다.", False),
    ("배터리는 총 2개입니다.", True),
    ("2개의 배터리가 포함됩니다.", True),
    ("거치대는 총 1개입니다.", True),
    # vague perks seen from gemma3:4b
    ("지금 바로 구매하시면 특별한 혜택이 드립니다.", False),
    ("지금 구매하시면 특별한 혜택이 더 있습니다!", False),
])
def test_guard_checks_number_unit_and_attribute(sentence, ok):
    import json
    allowed = allowed_numbers(PRODUCTS)
    got = guard_sentence(sentence, allowed, json.dumps(PRODUCTS, ensure_ascii=False))
    assert (got == sentence) is ok, got


def test_speaking_heartbeat_extends_wait_and_late_spoken_is_ignored(monkeypatch):
    monkeypatch.setattr(config, "SPOKEN_TIMEOUT_SEC", 1)
    with client() as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "a", "source": "chat", "text": "채팅1"})
        ws.send_json({"type": "input", "id": "b", "source": "chat", "text": "채팅2"})
        recv_until(ws, lambda m: m["type"] == "done" and m["id"] == "a")
        t = time.monotonic()
        for _ in range(4):  # keep A alive ~2s with heartbeats (> 1s timeout)
            ws.send_json({"type": "speaking", "id": "a"})
            time.sleep(0.5)
        ws.send_json({"type": "spoken", "id": "a"})
        got = recv_until(ws, lambda m: m["type"] == "start" and m["id"] == "b")
        assert time.monotonic() - t >= 1.8
        ws.send_json({"type": "spoken", "id": "a"})  # late duplicate must not finish B
        ws.send_json({"type": "ping"})
        got = recv_until(ws, lambda m: m["type"] in ("pong", "stopped"))
        assert got[-1]["type"] == "pong"


def test_fact_sentences_from_products():
    price = fact_sentences("이거 얼마예요?", PRODUCTS)
    assert price and "99,000원" in price[0] and "129,000원" in price[0]
    comp = fact_sentences("구성품이 뭐예요?", PRODUCTS)
    assert comp and all(c in comp[0] for c in PRODUCTS["products"][0]["components"])
    assert fact_sentences("배송은 며칠 걸려요?", PRODUCTS) == []


# ---------- websocket ----------
def test_page_and_health():
    with client() as c:
        assert c.get("/").status_code == 200
        assert c.get("/api/health").json()["provider"] == "fake"
        assert c.get("/api/product").json()["broadcast"] == 99000


def test_chat_streams_sentences_before_done_and_max_three():
    with client() as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "a", "source": "chat", "mode": "answer", "text": "안녕하세요"})
        got = recv_until(ws, lambda m: m["type"] == "done")
        types = [m["type"] for m in got]
        assert types.index("sentence") < types.index("done")
        sents = [m for m in got if m["type"] == "sentence"]
        # quick acknowledgement first, flagged, then 1~3 real answer sentences
        assert sents[0].get("ack") is True
        sentences = [m["text"] for m in sents if not m.get("ack")]
        assert 1 <= len(sentences) <= 3
        assert "token" not in types  # unfiltered model text never goes to the browser


def test_price_question_first_sentence_is_from_file():
    with client() as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "p", "source": "chat", "text": "가격이 얼마예요?"})
        got = recv_until(ws, lambda m: m["type"] == "sentence")
        assert "99,000원" in got[-1]["text"]
        assert not got[-1].get("ack")  # fact line is instant already, no acknowledgement


def test_quick_ack_off_and_ack_repeats_dropped(monkeypatch):
    monkeypatch.setattr(config, "QUICK_ACK", False)
    with client() as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "a", "source": "chat", "text": "안녕"})
        got = recv_until(ws, lambda m: m["type"] == "done")
        assert not any(m.get("ack") for m in got)
    monkeypatch.setattr(config, "QUICK_ACK", True)
    fake = SlowFake(chunks=["네, 고객님! ", "흡입력은 2단계로 조절됩니다. ", "지금 만나보세요!"])
    with client(fake) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "b", "source": "chat", "text": "흡입력 어때요?"})
        got = recv_until(ws, lambda m: m["type"] == "done")
        texts = [m["text"] for m in got if m["type"] == "sentence" and not m.get("ack")]
        assert texts == ["흡입력은 2단계로 조절됩니다.", "지금 만나보세요!"]


def test_price_mention_after_fact_is_kept():
    fake = SlowFake(chunks=["오늘 방송가 99,000원이니 서두르세요! ", "정가 129,000원에서 99,000원입니다. "])
    with client(fake) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "p", "source": "chat", "text": "얼마예요?"})
        got = recv_until(ws, lambda m: m["type"] == "done")
        texts = [m["text"] for m in got if m["type"] == "sentence"]
        assert "오늘 방송가 99,000원이니 서두르세요!" in texts      # mentions price once: kept
        assert "정가 129,000원에서 99,000원입니다." not in texts     # restates the fact line: dropped


def test_bare_filler_after_fact_line_is_dropped():
    fake = SlowFake(chunks=["네, 고객님. ", "가볍고 편하게 쓰실 수 있어요!"])
    with client(fake) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "p", "source": "chat", "text": "얼마예요?"})
        got = recv_until(ws, lambda m: m["type"] == "done")
        texts = [m["text"] for m in got if m["type"] == "sentence"]
        assert "네, 고객님." not in texts and texts[-1] == "가볍고 편하게 쓰실 수 있어요!"


def test_echo_mode_skips_llm_and_reads_verbatim():
    fake = SlowFake()
    text = "오늘 방송 끝까지 함께해 주셔서 감사합니다 여러분 정말 고맙습니다. 다음 주에 또 만나요! 안녕히 계세요."
    with client(fake) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "e", "source": "mic", "mode": "echo", "text": text})
        got = recv_until(ws, lambda m: m["type"] == "done")
        assert [m["text"] for m in got if m["type"] == "sentence"] == [text]
        assert fake.calls == 0


def test_queue_waits_for_spoken_then_runs_next():
    with client() as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "a", "source": "chat", "text": "첫 질문"})
        ws.send_json({"type": "input", "id": "b", "source": "chat", "text": "두번째 질문"})
        got = recv_until(ws, lambda m: m["type"] == "done" and m["id"] == "a")
        assert not any(m["type"] == "start" and m["id"] == "b" for m in got)
        ws.send_json({"type": "spoken", "id": "a"})
        got = recv_until(ws, lambda m: m["type"] == "start")
        assert got[-1]["id"] == "b"


def test_mic_input_interrupts_and_jumps_queue():
    with client(SlowFake(delay=0.2)) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "a", "source": "chat", "text": "채팅1"})
        ws.send_json({"type": "input", "id": "b", "source": "chat", "text": "채팅2"})
        recv_until(ws, lambda m: m["type"] == "start" and m["id"] == "a")
        ws.send_json({"type": "input", "id": "m", "source": "mic", "mode": "answer", "text": "마이크 질문"})
        got = recv_until(ws, lambda m: m["type"] == "start" and m["id"] in ("m", "b"))
        assert {"type": "stopped", "id": "a", "reason": "interrupt"} in got
        assert got[-1]["id"] == "m"


def test_stop_only_current_and_ignores_other_id():
    with client(SlowFake(delay=0.2)) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "a", "source": "chat", "text": "채팅1"})
        ws.send_json({"type": "input", "id": "b", "source": "chat", "text": "채팅2"})
        recv_until(ws, lambda m: m["type"] == "start" and m["id"] == "a")
        ws.send_json({"type": "stop", "id": "zzz"})  # ignored
        ws.send_json({"type": "stop", "id": "a"})
        got = recv_until(ws, lambda m: m["type"] == "start" and m["id"] == "b")
        stops = [m for m in got if m["type"] == "stopped"]
        assert stops == [{"type": "stopped", "id": "a", "reason": "stop"}]


def test_stop_after_done_while_speaking_does_not_cancel_next():
    with client() as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "a", "source": "chat", "text": "채팅1"})
        ws.send_json({"type": "input", "id": "b", "source": "chat", "text": "채팅2"})
        recv_until(ws, lambda m: m["type"] == "done" and m["id"] == "a")
        ws.send_json({"type": "stop", "id": "a"})
        got = recv_until(ws, lambda m: m["type"] == "done" and m["id"] == "b")
        assert sum(1 for m in got if m["type"] == "start" and m["id"] == "b") == 1
        assert not any(m["type"] == "stopped" and m["id"] == "b" for m in got)


def test_empty_input_and_llm_error_are_friendly():
    from server.llm import LLMError

    class Broken(FakeProvider):
        async def stream(self, system, messages):
            raise LLMError("로컬 AI 서버(Ollama)에 연결할 수 없습니다.")
            yield  # pragma: no cover

    with client(Broken()) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"type": "input", "id": "x", "source": "chat", "text": "   "})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "input", "id": "y", "source": "chat", "text": "배송 며칠이에요?"})
        got = recv_until(ws, lambda m: m["type"] == "done")
        err = [m for m in got if m["type"] == "error"]
        assert err and "Ollama" in err[0]["message"] and "Traceback" not in err[0]["message"]
