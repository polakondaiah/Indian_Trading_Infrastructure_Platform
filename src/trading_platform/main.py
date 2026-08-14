"""FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from trading_platform.api import routes, websocket
from trading_platform.api.context import get_context
from trading_platform.application.market_service import (
    build_market_provider,
    run_market_loop,
)
from trading_platform.application.services import build_context
from trading_platform.config import settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Build once; tests may pre-inject a context via set_context.
    market_task: asyncio.Task[None] | None = None
    try:
        get_context()
    except RuntimeError:
        provider = build_market_provider(settings)
        context = build_context(settings, market_data=provider)
        context.extra["market_data"] = provider
        market_task = asyncio.create_task(run_market_loop(context, provider))

    await websocket.start_broadcast()
    try:
        yield
    finally:
        if market_task is not None:
            market_task.cancel()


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