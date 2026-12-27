"""Cut streamed text into complete sentences so speech can start early."""
from __future__ import annotations

import re

# A sentence ends at . ! ? … (or a run of them) followed by whitespace,
# or at a newline. "1.5kg" and "99,000원." are safe: a dot inside a number
# is followed by a digit, not whitespace.
_END = re.compile(r"[.!?…。！？~]+[\"'”’)\]]*(?=\s)|\n+")


class SentenceSplitter:
    def __init__(self) -> None:
        self.buf = ""

    def feed(self, text: str) -> list[str]:
        self.buf += text
        out: list[str] = []
        while True:
            m = _END.search(self.buf)
            if not m:
                break
            sentence = self.buf[: m.end()].strip()
            self.buf = self.buf[m.end():]
            if _has_words(sentence):
                out.append(sentence)
        return out

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.strip(), ""
        return [rest] if _has_words(rest) else []


def _has_words(s: str) -> bool:
    return bool(re.search(r"[0-9A-Za-z가-힣]", s))
