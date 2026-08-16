"""REST API routes for the trading terminal backend."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from trading_platform.api.context import AppContext, get_context
from trading_platform.domain.models import (
    ExecutionRequest,
    Instrument,
    Order,
    OrderRequest,
    Position,
    Trade,
)
from trading_platform.market_data import MarketDataProvider
from trading_platform.oms.services import (
    OrderInWrongStateError,
    OrderNotFoundError,
)

router = APIRouter(prefix="/api")
ContextDep = Annotated[AppContext, Depends(get_context)]


@router.post("/orders")
async def create_order(request: OrderRequest, ctx: ContextDep) -> dict:
    response = await ctx.oms.create_order(request)
    if response.accepted:
        # Auto-send validated orders to the execution gateway so simulated
        # fills can flow back through the OMS.
        await ctx.oms.send_order(response.order_id)
    return {
        "order_id": response.order_id,
        "client_order_id": response.client_order_id,
        "status": response.status.value,
        "accepted": response.accepted,
        "message": response.message,
    }


@router.get("/orders")
async def list_orders(ctx: ContextDep, user_id: str | None = None) -> list[dict]:
    return [_serialize_order(o) for o in ctx.oms.list_orders(user_id=user_id)]


@router.get("/orders/{order_id}")
async def get_order(order_id: str, ctx: ContextDep) -> dict:
    try:
        return _serialize_order(ctx.oms.get_order(order_id))
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/orders/{order_id}/events")
async def get_order_events(order_id: str, ctx: ContextDep) -> list[dict]:
    try:
        ctx.oms.get_order(order_id)
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [
        {
            "event_type": e.event_type,
            "previous_status": e.previous_status.value if e.previous_status else None,
            "new_status": e.new_status.value if e.new_status else None,
            "occurred_at": e.occurred_at.isoformat(),
        }
        for e in ctx.oms.get_order_events(order_id)
    ]


@router.post("/orders/{order_id}/cancel")
async def cancel_order(order_id: str, ctx: ContextDep) -> dict:
    try:
        return _serialize_order(await ctx.oms.cancel_order(order_id))
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OrderInWrongStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/positions")
async def list_positions(ctx: ContextDep, account_id: str | None = None) -> list[dict]:
    positions = ctx.position_engine.store().all()
    if account_id is not None:
        positions = [p for p in positions if p.account_id == account_id]
    return [_serialize_position(p) for p in positions]


@router.get("/trades")
async def list_trades(ctx: ContextDep, order_id: str | None = None) -> list[dict]:
    return [_serialize_trade(t) for t in ctx.oms.list_trades(order_id=order_id)]


@router.post("/executions")
async def create_execution(request: ExecutionRequest, ctx: ContextDep) -> dict:
    from trading_platform.execution.algorithms import build_algorithm

    state = await ctx.execution_engine.start(
        request, algorithm=build_algorithm(request.algorithm)
    )
    return {
        "execution_id": state.execution_id,
        "status": state.status.value,
        "executed_quantity": state.executed_quantity,
        "remaining_quantity": state.remaining_quantity,
        "target_quantity": state.target_quantity,
    }


@router.get("/executions")
async def list_executions(ctx: ContextDep) -> list[dict]:
    return [
        {
            "execution_id": state.execution_id,
            "status": state.status.value,
            "target_quantity": state.target_quantity,
            "executed_quantity": state.executed_quantity,
            "remaining_quantity": state.remaining_quantity,
            "start_time": state.start_time.isoformat(),
            "end_time": state.end_time.isoformat() if state.end_time else None,
        }
        for state in ctx.execution_engine.list_executions()
    ]


@router.get("/executions/{execution_id}")
async def get_execution(execution_id: str, ctx: ContextDep) -> dict:
    from trading_platform.execution.services import ExecutionNotFoundError

    try:
        state = ctx.execution_engine.get_execution(execution_id)
    except ExecutionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="execution not found") from exc
    return {
        "execution_id": state.execution_id,
        "status": state.status.value,
        "executed_quantity": state.executed_quantity,
        "remaining_quantity": state.remaining_quantity,
        "target_quantity": state.target_quantity,
    }


# -------------------------------------------------------------- observability


@router.get("/portfolio")
async def get_portfolio(ctx: ContextDep) -> dict:
    positions = ctx.position_engine.store().all()
    total_unrealized = sum(p.unrealized_pnl for p in positions)
    total_realized = sum(p.realized_pnl for p in positions)
    return {
        "account_id": positions[0].account_id if positions else None,
        "positions": [_serialize_position(p) for p in positions],
        "total_unrealized_pnl": str(total_unrealized),
        "total_realized_pnl": str(total_realized),
        "position_count": len(positions),
    }


@router.get("/metrics")
async def get_metrics(ctx: ContextDep) -> dict:
    """Operational metrics: order pipeline, fills, trades and executions."""
    orders = ctx.oms.list_orders()
    trades = ctx.oms.list_trades()
    from trading_platform.domain.enums import OrderStatus

    by_status = {status.value: 0 for status in OrderStatus}
    for order in orders:
        by_status[order.status.value] = by_status.get(order.status.value, 0) + 1

    open_orders = [
        o
        for o in orders
        if o.status
        in (
            OrderStatus.VALIDATED,
            OrderStatus.PENDING_SEND,
            OrderStatus.SENT,
            OrderStatus.ACKNOWLEDGED,
            OrderStatus.PARTIALLY_FILLED,
        )
    ]
    filled_quantity = sum(o.filled_quantity for o in orders)
    traded_notional = sum(t.price * t.quantity for t in trades)
    executions = ctx.execution_engine.list_executions()

    return {
        "total_orders": len(orders),
        "open_orders": len(open_orders),
        "filled_orders": by_status.get("FILLED", 0),
        "rejected_orders": by_status.get("REJECTED", 0),
        "cancelled_orders": by_status.get("CANCELLED", 0),
        "filled_quantity": filled_quantity,
        "trades": len(trades),
        "traded_notional": str(traded_notional),
        "executions": len(executions),
        "status_breakdown": {k: v for k, v in by_status.items() if v},
    }


# ------------------------------------------------------------- market data


def _market_instrument(symbol: str) -> Instrument:
    """Resolve a symbol to the platform instrument configured for market data."""
    from trading_platform.application.market_service import MARKET_INSTRUMENTS

    for instrument in MARKET_INSTRUMENTS:
        if instrument.symbol == symbol:
            return instrument
    raise HTTPException(status_code=404, detail=f"no market data for symbol {symbol}")


def _market_provider(ctx: ContextDep) -> MarketDataProvider:
    provider = ctx.extra.get("market_data")
    if provider is None:
        raise HTTPException(status_code=503, detail="market data provider is not running")
    return provider


@router.get("/market-data/{symbol}/snapshot")
async def market_snapshot(symbol: str, ctx: ContextDep) -> dict:
    instrument = _market_instrument(symbol)
    snapshot = await _market_provider(ctx).get_snapshot(instrument)
    if snapshot is None:
        raise HTTPException(status_code=404, detail=f"no snapshot for {symbol}")
    return {
        "instrument_id": snapshot.instrument_id,
        "symbol": snapshot.symbol,
        "exchange": snapshot.exchange.value,
        "last_price": str(snapshot.last_price) if snapshot.last_price else None,
        "bid_price": str(snapshot.bid_price) if snapshot.bid_price else None,
        "bid_quantity": snapshot.bid_quantity,
        "ask_price": str(snapshot.ask_price) if snapshot.ask_price else None,
        "ask_quantity": snapshot.ask_quantity,
        "volume": snapshot.volume,
        "timestamp": snapshot.timestamp.isoformat(),
    }


@router.get("/market-data/{symbol}/quote")
async def market_quote(symbol: str, ctx: ContextDep) -> dict:
    instrument = _market_instrument(symbol)
    quote = await _market_provider(ctx).get_quote(instrument)
    if quote is None:
        raise HTTPException(status_code=404, detail=f"no quote for {symbol}")
    return {
        "instrument_id": quote.instrument_id,
        "symbol": quote.symbol,
        "exchange": quote.exchange.value,
        "bid_price": str(quote.bid_price) if quote.bid_price else None,
        "bid_quantity": quote.bid_quantity,
        "ask_price": str(quote.ask_price) if quote.ask_price else None,
        "ask_quantity": quote.ask_quantity,
        "timestamp": quote.timestamp.isoformat(),
    }


@router.get("/market-data/{symbol}/last-price")
async def market_last_price(symbol: str, ctx: ContextDep) -> dict:
    instrument = _market_instrument(symbol)
    price = await _market_provider(ctx).get_last_price(instrument)
    return {"symbol": symbol, "last_price": str(price)}


def _serialize_order(order: Order) -> dict:
    return {
        "order_id": order.order_id,
        "client_order_id": order.client_order_id,
        "parent_order_id": order.parent_order_id,
        "strategy_id": order.strategy_id,
        "user_id": order.user_id,
        "account_id": order.account_id,
        "exchange": order.exchange.value,
        "symbol": order.symbol,
        "instrument_id": order.instrument_id,
        "side": order.side.value,
        "order_type": order.order_type.value,
        "quantity": order.quantity,
        "filled_quantity": order.filled_quantity,
        "remaining_quantity": order.remaining_quantity,
        "price": str(order.price) if order.price is not None else None,
        "status": order.status.value,
        "average_fill_price": str(order.average_fill_price),
        "exchange_order_id": order.exchange_order_id,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
    }


def _serialize_trade(trade: Trade) -> dict:
    return {
        "trade_id": trade.trade_id,
        "order_id": trade.order_id,
        "execution_id": trade.execution_id,
        "symbol": trade.symbol,
        "exchange": trade.exchange.value,
        "side": trade.side.value,
        "quantity": trade.quantity,
        "price": str(trade.price),
        "executed_at": trade.executed_at.isoformat(),
    }


def _serialize_position(position: Position) -> dict:
    return {
        "account_id": position.account_id,
        "instrument_id": position.instrument_id,
        "exchange": position.exchange.value,
        "symbol": position.symbol,
        "quantity": position.quantity,
        "average_cost": str(position.average_cost),
        "realized_pnl": str(position.realized_pnl),
        "unrealized_pnl": str(position.unrealized_pnl),
        "last_price": str(position.last_price) if position.last_price is not None else None,
        "updated_at": position.updated_at.isoformat(),
    }