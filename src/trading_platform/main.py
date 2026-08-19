"""FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from trading_platform.api import routes, websocket
from trading_platform.api.context import AppContext, get_context
from trading_platform.application.market_service import (
    build_market_provider,
    run_market_loop,
)
from trading_platform.application.services import (
    build_context,
    build_live_nnf_context,
    build_nnf_context,
    build_router_context,
    shutdown_nnf_resources,
)
from trading_platform.config import settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Build once; tests may pre-inject a context via set_context.
    market_task: asyncio.Task[None] | None = None
    context: AppContext | None = None
    try:
        get_context()
    except RuntimeError:
        provider = build_market_provider(settings)
        if settings.gateway_backend == "nnf_loopback":
            context = await build_nnf_context(settings, market_data=provider)
        elif settings.gateway_backend == "nnf_router":
            context = await build_router_context(settings, market_data=provider)
        elif settings.gateway_backend == "nnf_live":
            context = await build_live_nnf_context(settings, market_data=provider)
        else:
            context = build_context(settings, market_data=provider)
        context.extra["market_data"] = provider
        market_task = asyncio.create_task(run_market_loop(context, provider))

    await websocket.start_broadcast()
    # The active context may have been pre-injected by tests; prefer it so the
    # Redis bus reader is started/stopped in both paths.
    active = get_context() if context is None else context
    redis_bus = active.extra.get("redis_bus")
    if redis_bus is not None:
        await redis_bus.start()
    try:
        yield
    finally:
        if market_task is not None:
            market_task.cancel()
        if redis_bus is not None:
            await redis_bus.stop()
        # Tear down NNF resources owned by the context (adapter -> transport
        # -> server) so no background task outlives the app lifespan.
        if "nnf_adapter" in active.extra:
            await shutdown_nnf_resources(active)


def _gateway_status(ctx: AppContext) -> dict:
    """Report the active gateway backend and session state."""
    session = ctx.extra.get("nnf_session_manager")
    adapter = ctx.extra.get("nnf_adapter")
    backend = settings.gateway_backend
    connected = False
    session_active = None
    if session is not None and hasattr(session, "active_gateway"):
        gateway = session.active_gateway
        connected = gateway is not None
        session_active = bool(getattr(gateway, "session_active", False)) if gateway else False
    elif adapter is not None:
        connected = bool(getattr(adapter, "is_connected", False))
    else:
        connected = backend in ("paper", "nnf_loopback", "nnf_router")
    return {
        "backend": backend,
        "connected": connected,
        "session_active": session_active,
    }


def _market_status(ctx: AppContext) -> dict:
    provider = ctx.extra.get("market_data")
    if provider is None:
        return {"ready": None, "symbols": []}
    instruments = getattr(provider, "instruments", None)
    if instruments is None:
        return {"ready": None, "symbols": []}
    symbols = [i.symbol for i in instruments]
    return {"ready": bool(symbols), "symbols": symbols}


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
        try:
            ctx = get_context()
        except RuntimeError:
            return {"status": "ok", "context": "uninitialised"}

        gateway = _gateway_status(ctx)
        market = _market_status(ctx)
        status = (
            "ok"
            if gateway.get("connected", False)
            and market.get("ready") is not False
            else "degraded"
        )
        return {
            "status": status,
            "gateway_backend": gateway.get("backend"),
            "gateway_connected": gateway.get("connected"),
            "session_active": gateway.get("session_active"),
            "market_data_ready": market.get("ready"),
            "market_symbols": market.get("symbols"),
            "open_orders": len(ctx.oms.list_orders()),
        }

    return app


app = create_app()