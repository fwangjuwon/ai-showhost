"""Settings read from .env (server side only; nothing here is sent to the browser)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:4b").strip()

PRODUCTS_PATH = Path(os.getenv("PRODUCTS_PATH", ROOT / "data" / "products.json"))
WEB_DIR = ROOT / "web"

MAX_INPUT_CHARS = _int("MAX_INPUT_CHARS", 300)
MAX_QUEUE = _int("MAX_QUEUE", 20)
MAX_SENTENCES = _int("MAX_SENTENCES", 3)
# Read a short acknowledgement ("네, 고객님!") at once while the model thinks. 0 = off.
QUICK_ACK = _int("QUICK_ACK", 1) == 1
# How long the server waits for the browser to finish speaking an answer
# before moving on to the next queued input.
SPOKEN_TIMEOUT_SEC = _int("SPOKEN_TIMEOUT_SEC", 60)
# How long the queue stays paused after the mic button is pressed.
MIC_HOLD_TIMEOUT_SEC = _int("MIC_HOLD_TIMEOUT_SEC", 15)
