"""FastAPI app: serves the page and the /ws WebSocket. Run: uvicorn server.main:app --port 8000"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from . import config
from .llm import make_provider
from .prompt import allowed_numbers, build_system_prompt, load_products
from .session import Session

log = logging.getLogger("showhost")


def create_app(provider=None) -> FastAPI:
    state: dict = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        products = load_products(config.PRODUCTS_PATH)
        state["provider"] = provider or make_provider()
        state["system"] = build_system_prompt(products)
        state["allowed"] = allowed_numbers(products)
        state["products"] = products
        warm = getattr(state["provider"], "warmup", None)
        task = asyncio.create_task(warm()) if warm else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="AI 쇼호스트 PoC", lifespan=lifespan)

    @app.get("/api/health")
    async def health():
        p = state["provider"]
        return {"ok": True, "provider": p.name, "model": getattr(p, "model", None)}

    @app.get("/api/product")
    async def product():
        """Public product facts for the on-screen bar (from products.json)."""
        items = state["products"].get("products") or [{}]
        p, price = items[0], items[0].get("price", {})
        return {"name": p.get("name"), "regular": price.get("regular"), "broadcast": price.get("broadcast")}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        await websocket.accept()
        lock = asyncio.Lock()

        async def send(msg: dict) -> None:
            async with lock:
                with contextlib.suppress(Exception):
                    await websocket.send_json(msg)

        session = Session(send, state["provider"], state["system"], state["allowed"], state["products"])
        worker = asyncio.create_task(session.run())
        try:
            while True:
                msg = await websocket.receive_json()
                if isinstance(msg, dict):
                    await session.handle(msg)
        except (WebSocketDisconnect, RuntimeError):
            pass
        except ValueError:
            log.warning("bad message from browser")
        finally:
            worker.cancel()
            if session.current_task:
                session.current_task.cancel()

    app.mount("/", StaticFiles(directory=config.WEB_DIR, html=True), name="web")
    return app


app = create_app()
