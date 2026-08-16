"""Core trading domain models.

These models are exchange-neutral: they express trading intent and state
without reference to any specific exchange or broker. Gateways translate
between these models and external protocol encodings (e.g. the NNF binary
protocol described in the NSE spec).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from trading_platform.domain.enums import (
    Exchange,
    ExecutionAlgorithmType,
    ExecutionState,
    InstrumentType,
    OrderStatus,
    OrderType,
    Side,
)


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid.uuid4().hex


def _money() -> Decimal:
    return Decimal("0")


class Instrument(BaseModel):
    """A tradable instrument.

    ``instrument_id`` is the platform-internal identifier. Exchange-specific
    identifiers (e.g. the NNF contract token) belong on gateway adapters.
    """

    model_config = ConfigDict(frozen=True)

    instrument_id: str = Field(default_factory=new_id)
    exchange: Exchange
    symbol: str
    instrument_type: InstrumentType = InstrumentType.EQUITY
    tick_size: Decimal = Decimal("0.05")
    lot_size: int = 1
    currency: str = "INR"


class OrderRequest(BaseModel):
    """Intent to place an order, as submitted by a client or algorithm."""

    client_order_id: str = Field(default_factory=new_id)
    account_id: str
    user_id: str
    strategy_id: str | None = None
    parent_order_id: str | None = None

    instrument: Instrument
    side: Side
    order_type: OrderType
    quantity: int = Field(gt=0)
    price: Decimal | None = None
    trigger_price: Decimal | None = None
    time_in_force: str = "DAY"
    #: Optional tag carried through for the risk engine (e.g. algorithm name).
    client_metadata: dict[str, str] = Field(default_factory=dict)


class Order(BaseModel):
    """An order managed by the OMS. The OMS is the source of truth.

    Instances are immutable once created except for the execution-fill
    bookkeeping updated by the OMS state machine.
    """

    model_config = ConfigDict(validate_assignment=True)

    order_id: str = Field(default_factory=new_id)
    client_order_id: str
    parent_order_id: str | None = None
    strategy_id: str | None = None
    user_id: str
    account_id: str

    exchange: Exchange
    symbol: str
    instrument_id: str
    instrument_type: InstrumentType

    side: Side
    order_type: OrderType
    quantity: int
    filled_quantity: int = 0
    remaining_quantity: int = 0
    price: Decimal | None = None
    trigger_price: Decimal | None = None

    status: OrderStatus = OrderStatus.NEW
    average_fill_price: Decimal = Field(default_factory=_money)
    exchange_order_id: str | None = None

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @classmethod
    def from_request(cls, request: OrderRequest) -> Order:
        return cls(
            client_order_id=request.client_order_id,
            parent_order_id=request.parent_order_id,
            strategy_id=request.strategy_id,
            user_id=request.user_id,
            account_id=request.account_id,
            exchange=request.instrument.exchange,
            symbol=request.instrument.symbol,
            instrument_id=request.instrument.instrument_id,
            instrument_type=request.instrument.instrument_type,
            side=request.side,
            order_type=request.order_type,
            quantity=request.quantity,
            remaining_quantity=request.quantity,
            price=request.price,
            trigger_price=request.trigger_price,
        )


class OrderResponse(BaseModel):
    """Acknowledgement returned to the caller after order submission."""

    order_id: str
    client_order_id: str
    status: OrderStatus
    accepted: bool
    message: str = ""


class Execution(BaseModel):
    """A fill (or fill attempt) reported by an execution gateway.

    ``quantity`` > 0 indicates a fill; the OMS turns executions into trades
    and updates order fill bookkeeping.
    """

    execution_id: str = Field(default_factory=new_id)
    order_id: str
    exchange_order_id: str | None = None
    side: Side
    quantity: int = Field(gt=0)
    price: Decimal
    commission: Decimal = Field(default_factory=_money)
    executed_at: datetime = Field(default_factory=utc_now)
    #: Filled price may be a reference/last price for market orders.
    is_indicative: bool = False


class Trade(BaseModel):
    """An immutable record of a fill against an order."""

    trade_id: str = Field(default_factory=new_id)
    order_id: str
    execution_id: str
    account_id: str
    user_id: str
    instrument_id: str
    exchange: Exchange
    symbol: str
    side: Side
    quantity: int
    price: Decimal
    commission: Decimal = Field(default_factory=_money)
    executed_at: datetime = Field(default_factory=utc_now)


class Position(BaseModel):
    """Current holdings for an (account, instrument)."""

    account_id: str
    instrument_id: str
    exchange: Exchange
    symbol: str
    quantity: int = 0
    average_cost: Decimal = Field(default_factory=_money)
    realized_pnl: Decimal = Field(default_factory=_money)
    unrealized_pnl: Decimal = Field(default_factory=_money)
    last_price: Decimal | None = None
    updated_at: datetime = Field(default_factory=utc_now)


class Portfolio(BaseModel):
    """Aggregate view over a user's positions."""

    account_id: str
    positions: list[Position] = Field(default_factory=list)
    total_unrealized_pnl: Decimal = Field(default_factory=_money)
    total_realized_pnl: Decimal = Field(default_factory=_money)


class RiskLimit(BaseModel):
    """Pre-trade risk configuration for an account."""

    account_id: str
    max_order_quantity: int | None = None
    max_order_notional: Decimal | None = None
    max_position_quantity: int | None = None
    max_position_notional: Decimal | None = None
    allowed_instruments: list[InstrumentType] = Field(default_factory=list)
    allowed_exchanges: list[Exchange] = Field(default_factory=list)
    trading_session_available: bool = True
    #: Cap on concurrently open (non-terminal) orders for the account.
    max_open_orders: int | None = None
    #: Cap on the cumulative notional traded by the account today.
    max_daily_traded_notional: Decimal | None = None
    #: Cap on the account's realized daily loss (a positive number).
    max_daily_loss: Decimal | None = None


class ExecutionRequest(BaseModel):
    """High-level algorithmic execution intent."""

    execution_id: str = Field(default_factory=new_id)
    user_id: str
    account_id: str
    strategy_id: str | None = None
    instrument: Instrument
    side: Side
    target_quantity: int = Field(gt=0)
    algorithm: ExecutionAlgorithmType = ExecutionAlgorithmType.IMMEDIATE
    #: TWAP / POV tuning parameters.
    duration_seconds: int | None = None
    slice_count: int | None = None
    participation_rate: Decimal | None = None
    #: ICEBERG: max visible quantity of any single child slice.
    display_quantity: int | None = None
    order_type: OrderType = OrderType.LIMIT
    limit_price: Decimal | None = None
    client_metadata: dict[str, str] = Field(default_factory=dict)


class ExecutionSlice(BaseModel):
    """One child order within an execution plan."""

    slice_id: str = Field(default_factory=new_id)
    execution_id: str
    sequence: int
    quantity: int
    order_type: OrderType
    price: Decimal | None = None
    parent_order_id: str | None = None


class ExecutionPlan(BaseModel):
    """A scheduled set of slices derived from an ExecutionRequest."""

    plan_id: str = Field(default_factory=new_id)
    execution_id: str
    slices: list[ExecutionSlice] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class ExecutionStateModel(BaseModel):
    """Mutable state of a running execution algorithm."""

    execution_id: str
    target_quantity: int
    executed_quantity: int = 0
    remaining_quantity: int = 0
    start_time: datetime = Field(default_factory=utc_now)
    end_time: datetime | None = None
    status: ExecutionState = ExecutionState.CREATED


class Quote(BaseModel):
    """Best bid/ask for an instrument at a point in time."""

    instrument_id: str
    symbol: str
    exchange: Exchange
    bid_price: Decimal | None = None
    bid_quantity: int = 0
    ask_price: Decimal | None = None
    ask_quantity: int = 0
    timestamp: datetime = Field(default_factory=utc_now)


class MarketTrade(BaseModel):
    """A single trade observed on the market."""

    instrument_id: str
    symbol: str
    exchange: Exchange
    price: Decimal
    quantity: int
    timestamp: datetime = Field(default_factory=utc_now)


class OHLCVBar(BaseModel):
    """Aggregated open/high/low/close/volume for a time bucket."""

    instrument_id: str
    symbol: str
    exchange: Exchange
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int = 0
    bucket_start: datetime = Field(default_factory=utc_now)


class MarketSnapshot(BaseModel):
    """Latest observed market state for an instrument."""

    instrument_id: str
    symbol: str
    exchange: Exchange
    last_price: Decimal | None = None
    bid_price: Decimal | None = None
    bid_quantity: int = 0
    ask_price: Decimal | None = None
    ask_quantity: int = 0
    volume: int = 0
    timestamp: datetime = Field(default_factory=utc_now)


class OrderBookLevel(BaseModel):
    """One price level in an order book (best levels first)."""

    price: Decimal
    quantity: int = 0
    order_count: int = 0


class OrderBook(BaseModel):
    """Level-2 depth-of-market snapshot for an instrument.

    ``bids`` and ``asks`` are ordered best-first (highest bid first, lowest
    ask first). The price levels are exchange-native; providers translate from
    their own depth-of-book encoding into this model.
    """

    instrument_id: str
    symbol: str
    exchange: Exchange
    bids: list[OrderBookLevel] = Field(default_factory=list)
    asks: list[OrderBookLevel] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=utc_now)