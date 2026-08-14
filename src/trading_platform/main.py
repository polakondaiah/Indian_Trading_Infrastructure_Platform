"""FastAPI application entrypoint."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from trading_platform.api import routes, websocket
from trading_platform.api.context import get_context
from trading_platform.application.services import build_context
from trading_platform.config import settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Build once; tests may pre-inject a context via set_context.
    try:
        get_context()
    except RuntimeError:
        build_context(settings)
    await websocket.start_broadcast()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(routes.router)
    app.include_router(websocket.router)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()