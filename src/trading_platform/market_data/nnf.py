"""NNF broadcast market data provider.

Implements :class:`MarketDataProvider` fed by decoded NNF broadcast packets
(BCAST_MBO_MBP 7200, BCAST_ONLY_MBP 7208, BCAST_TICKER_AND_MKT_INDEX 7202).

The provider is the market-data half of the NNF gateway: broadcast packets
arrive from a broadcast stream, are decoded by the protocol layer and applied
via :meth:`ingest`. Applying a packet updates the per-instrument quote,
last price, traded volume, snapshot and (for MBP packets) level-2 order book,
then publishes the corresponding domain events so terminals and algorithms
observe live market data.

Token resolution: broadcast packets carry exchange tokens, not platform
instrument ids. The provider maps token -> instrument id (and symbol) through
a lookup supplied at construction time, mirroring how the NNF order path
translates tokens on the interactive side.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal

from trading_platform.domain.events import (
    DomainEvent,
    MarketSnapshotUpdated,
    MarketTradeReceived,
    OrderBookUpdated,
    QuoteUpdated,
)
from trading_platform.domain.models import (
    Instrument,
    MarketSnapshot,
    MarketTrade,
    OrderBook,
    OrderBookLevel,
    Quote,
)
from trading_platform.gateways.nnf.protocol.messages import (
    BcastCasRefPriceMessage,
    BcastEnhncdMarketWatchMessage,
    BcastEnhncdUnderlyingOiMessage,
    BcastIndexMapTableMessage,
    BcastIndexMasterChangeMessage,
    BcastIndicesMessage,
    BcastIndustryIndicesMessage,
    BcastLimitPriceProtectionRangeMessage,
    BcastMarketWatchMessage,
    BcastMboMbpMessage,
    BcastOnlyMbpMessage,
    BcastTickerMessage,
    BcastUnderlyingOiMessage,
    BroadcastContMessage,
    BroadcastSystemInfoMessage,
    BroadcastTurnoverExceededMessage,
    BroadcastVctMessage,
    GeneralMessageBroadcastMessage,
    GlobalContractsMessage,
    GlobalIndicesMessage,
    InstrumentMasterUpdateMessage,
    MbpInfo,
    MbpInformation,
    OnlyMbpData,
    ParticipantMasterUpdateMessage,
    SecurityMasterUpdateMessage,
    SecurityOpenMessage,
    SecurityStatusUpdateMessage,
    SpreadCombinationMasterUpdateMessage,
    SpreadMbpMessage,
    TraderInteractiveMessage,
)
from trading_platform.market_data import MarketDataProvider

#: bb_buy_sell_flag value indicating a buy (bid) level in only-MBP packets.
_BUY_FLAG = 1
_SELL_FLAG = 2


class NNFBroadcastMarketDataProvider(MarketDataProvider):
    """Applies NNF broadcast packets to a live quote/trade/snapshot store."""

    def __init__(
        self,
        token_to_instrument: dict[int, Instrument],
        *,
        tick_size: Decimal = Decimal("0.05"),
    ) -> None:
        self._token_map = dict(token_to_instrument)
        self._tick_size = tick_size
        self._consumers: list[Callable[[DomainEvent], Awaitable[None]]] = []
        self._quotes: dict[str, Quote] = {}
        self._trades: dict[str, list[MarketTrade]] = {}
        self._snapshots: dict[str, MarketSnapshot] = {}
        self._books: dict[str, OrderBook] = {}
        self._last_price: dict[str, Decimal] = {}
        self._volume: dict[str, int] = {}
        #: Master-data caches fed by Chapter 9 broadcast packets.
        self._securities: dict[int, SecurityMasterUpdateMessage] = {}
        self._instrument_master: dict[int, InstrumentMasterUpdateMessage] = {}
        self._participants: dict[str, ParticipantMasterUpdateMessage] = {}
        self._market_statuses: dict[int, BroadcastVctMessage] = {}
        self._security_status: dict[int, list[int]] = {}
        self._broker_alerts: list[BroadcastTurnoverExceededMessage] = []
        self._general_messages: list[GeneralMessageBroadcastMessage] = []
        self._trader_messages: list[TraderInteractiveMessage] = []
        self._continuity: BroadcastContMessage | None = None
        #: Latest spread market-by-price deltas keyed by leg-1 token.
        self._spread_mb: dict[int, SpreadMbpMessage] = {}
        #: Latest spread combination master updates keyed by (token1, token2).
        self._spread_master: dict[tuple[int, int], SpreadCombinationMasterUpdateMessage] = {}
        #: Latest market-watch snapshots keyed by token (7201/17201).
        self._market_watch: dict[int, object] = {}
        #: Latest multiple / industry index packets (7207/7203).
        self._indices: BcastIndicesMessage | None = None
        self._industry_indices: BcastIndustryIndicesMessage | None = None
        #: Latest global indices / contracts (7732/7733).
        self._global_indices: GlobalIndicesMessage | None = None
        self._global_contracts: GlobalContractsMessage | None = None
        #: Latest underlying OI packets (7130/17130).
        self._underlying_oi: BcastUnderlyingOiMessage | None = None
        self._enhncd_underlying_oi: BcastEnhncdUnderlyingOiMessage | None = None
        #: Latest limit protection range (7220) and CAS reference prices (7338).
        self._limit_protection: BcastLimitPriceProtectionRangeMessage | None = None
        self._ref_prices: dict[int, int] = {}
        #: Latest security open prices keyed by token (6013).
        self._open_prices: dict[int, int] = {}
        #: Latest index master change / map table (7325/7326).
        self._index_master: BcastIndexMasterChangeMessage | None = None
        self._index_map_table: BcastIndexMapTableMessage | None = None
        #: Latest broadcast system information (7206).
        self._system_info: BroadcastSystemInfoMessage | None = None
        #: All events published since construction (test observability).
        self.events: list[DomainEvent] = []

    @property
    def instruments(self) -> list[Instrument]:
        return list(self._token_map.values())

    def instrument_for_token(self, token: int) -> Instrument | None:
        return self._token_map.get(token)

    # ------------------------------------------------------------ ingestion

    def ingest(self, message: object) -> list[DomainEvent]:
        """Apply a decoded broadcast message and publish domain events."""
        if isinstance(message, BcastMboMbpMessage):
            return self._ingest_mbo_mbp(message)
        if isinstance(message, BcastOnlyMbpMessage):
            return self._ingest_only_mbp(message)
        if isinstance(message, BcastTickerMessage):
            return self._ingest_ticker(message)
        if isinstance(message, SecurityMasterUpdateMessage):
            self._securities[message.token] = message
            return []
        if isinstance(message, InstrumentMasterUpdateMessage):
            self._instrument_master[message.instrument_id] = message
            return []
        if isinstance(message, ParticipantMasterUpdateMessage):
            self._participants[message.participant_id] = message
            return []
        if isinstance(message, BroadcastVctMessage):
            self._market_statuses[message.token] = message
            return []
        if isinstance(message, SecurityStatusUpdateMessage):
            for record in message.records:
                self._security_status[record.token] = list(record.statuses)
            return []
        if isinstance(message, BroadcastTurnoverExceededMessage):
            self._broker_alerts.append(message)
            return []
        if isinstance(message, GeneralMessageBroadcastMessage):
            self._general_messages.append(message)
            return []
        if isinstance(message, TraderInteractiveMessage):
            self._trader_messages.append(message)
            return []
        if isinstance(message, BroadcastContMessage):
            self._continuity = message
            return []
        if isinstance(message, SpreadMbpMessage):
            self._spread_mb[message.token1] = message
            return []
        if isinstance(message, SpreadCombinationMasterUpdateMessage):
            self._spread_master[(message.token1, message.token2)] = message
            return []
        if isinstance(message, (BcastMarketWatchMessage, BcastEnhncdMarketWatchMessage)):
            for watch_record in message.records:
                self._market_watch[watch_record.token] = watch_record
            return []
        if isinstance(message, BcastIndicesMessage):
            self._indices = message
            return []
        if isinstance(message, BcastIndustryIndicesMessage):
            self._industry_indices = message
            return []
        if isinstance(message, GlobalIndicesMessage):
            self._global_indices = message
            return []
        if isinstance(message, GlobalContractsMessage):
            self._global_contracts = message
            return []
        if isinstance(message, BcastUnderlyingOiMessage):
            self._underlying_oi = message
            return []
        if isinstance(message, BcastEnhncdUnderlyingOiMessage):
            self._enhncd_underlying_oi = message
            return []
        if isinstance(message, BcastLimitPriceProtectionRangeMessage):
            self._limit_protection = message
            return []
        if isinstance(message, BcastCasRefPriceMessage):
            for ref_record in message.records:
                self._ref_prices[ref_record.token] = ref_record.reference_price
            return []
        if isinstance(message, SecurityOpenMessage):
            self._open_prices[message.token] = message.opening_price
            return []
        if isinstance(message, BcastIndexMasterChangeMessage):
            self._index_master = message
            return []
        if isinstance(message, BcastIndexMapTableMessage):
            self._index_map_table = message
            return []
        if isinstance(message, BroadcastSystemInfoMessage):
            self._system_info = message
            return []
        raise ValueError(f"unsupported broadcast message: {type(message).__name__}")

    def _ingest_mbo_mbp(self, message: BcastMboMbpMessage) -> list[DomainEvent]:
        instrument = self._token_map.get(message.token)
        if instrument is None:
            return []
        produced: list[DomainEvent] = []

        now = datetime.now(UTC)
        last_price = _price(message.last_traded_price)
        volume = message.volume_traded_today
        self._last_price[instrument.instrument_id] = last_price
        self._volume[instrument.instrument_id] = volume

        # The five best buy prices come first, then five best sell prices.
        bids = [rec for rec in message.mbp_records[:5] if rec.price > 0]
        asks = [rec for rec in message.mbp_records[5:] if rec.price > 0]
        best_bid = bids[0] if bids else None
        best_ask = asks[0] if asks else None

        quote = Quote(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            bid_price=_price(best_bid.price) if best_bid else None,
            bid_quantity=best_bid.quantity if best_bid else 0,
            ask_price=_price(best_ask.price) if best_ask else None,
            ask_quantity=best_ask.quantity if best_ask else 0,
            timestamp=now,
        )
        self._quotes[instrument.instrument_id] = quote

        snapshot = MarketSnapshot(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            last_price=last_price,
            bid_price=quote.bid_price,
            bid_quantity=quote.bid_quantity,
            ask_price=quote.ask_price,
            ask_quantity=quote.ask_quantity,
            volume=volume,
            timestamp=now,
        )
        self._snapshots[instrument.instrument_id] = snapshot

        if message.last_trade_quantity > 0:
            trade = MarketTrade(
                instrument_id=instrument.instrument_id,
                symbol=instrument.symbol,
                exchange=instrument.exchange,
                price=last_price,
                quantity=message.last_trade_quantity,
                timestamp=now,
            )
            self._trades.setdefault(instrument.instrument_id, []).append(trade)
            produced.append(
                MarketTradeReceived(
                    instrument_id=instrument.instrument_id,
                    symbol=instrument.symbol,
                    price=float(last_price),
                    quantity=trade.quantity,
                    occurred_at=now,
                )
            )

        book = OrderBook(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            bids=[_level(rec) for rec in bids],
            asks=[_level(rec) for rec in asks],
            timestamp=now,
        )
        self._books[instrument.instrument_id] = book

        produced.extend(
            [
                QuoteUpdated(
                    instrument_id=instrument.instrument_id,
                    symbol=instrument.symbol,
                    bid_price=float(quote.bid_price) if quote.bid_price else None,
                    bid_quantity=quote.bid_quantity,
                    ask_price=float(quote.ask_price) if quote.ask_price else None,
                    ask_quantity=quote.ask_quantity,
                    occurred_at=now,
                ),
                _book_updated(book),
                self._snapshot_event(snapshot),
            ]
        )
        for event in produced:
            self._dispatch(event)
        return produced

    def _ingest_only_mbp(self, message: BcastOnlyMbpMessage) -> list[DomainEvent]:
        produced: list[DomainEvent] = []
        for record in message.records:
            instrument = self._token_map.get(record.token)
            if instrument is None:
                continue
            produced.extend(self._apply_only_mbp_record(record, instrument))
        return produced

    def _apply_only_mbp_record(
        self, record: OnlyMbpData, instrument: Instrument
    ) -> list[DomainEvent]:
        produced: list[DomainEvent] = []
        now = datetime.now(UTC)
        last_price = _price(record.last_traded_price)
        self._last_price[instrument.instrument_id] = last_price
        self._volume[instrument.instrument_id] = record.volume_traded_today

        bids = [
            lv
            for lv in record.mbp_information
            if lv.bb_buy_sell_flag == _BUY_FLAG and lv.price > 0
        ]
        asks = [
            lv
            for lv in record.mbp_information
            if lv.bb_buy_sell_flag == _SELL_FLAG and lv.price > 0
        ]
        best_bid = bids[0] if bids else None
        best_ask = asks[0] if asks else None

        quote = Quote(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            bid_price=_price(best_bid.price) if best_bid else None,
            bid_quantity=best_bid.quantity if best_bid else 0,
            ask_price=_price(best_ask.price) if best_ask else None,
            ask_quantity=best_ask.quantity if best_ask else 0,
            timestamp=now,
        )
        self._quotes[instrument.instrument_id] = quote

        snapshot = MarketSnapshot(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            last_price=last_price,
            bid_price=quote.bid_price,
            bid_quantity=quote.bid_quantity,
            ask_price=quote.ask_price,
            ask_quantity=quote.ask_quantity,
            volume=record.volume_traded_today,
            timestamp=now,
        )
        self._snapshots[instrument.instrument_id] = snapshot

        if record.last_trade_quantity > 0:
            trade = MarketTrade(
                instrument_id=instrument.instrument_id,
                symbol=instrument.symbol,
                exchange=instrument.exchange,
                price=last_price,
                quantity=record.last_trade_quantity,
                timestamp=now,
            )
            self._trades.setdefault(instrument.instrument_id, []).append(trade)
            produced.append(
                MarketTradeReceived(
                    instrument_id=instrument.instrument_id,
                    symbol=instrument.symbol,
                    price=float(last_price),
                    quantity=trade.quantity,
                    occurred_at=now,
                )
            )

        book = OrderBook(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            bids=[_level_info(lv) for lv in bids],
            asks=[_level_info(lv) for lv in asks],
            timestamp=now,
        )
        self._books[instrument.instrument_id] = book

        produced.extend(
            [
                QuoteUpdated(
                    instrument_id=instrument.instrument_id,
                    symbol=instrument.symbol,
                    bid_price=float(quote.bid_price) if quote.bid_price else None,
                    bid_quantity=quote.bid_quantity,
                    ask_price=float(quote.ask_price) if quote.ask_price else None,
                    ask_quantity=quote.ask_quantity,
                    occurred_at=now,
                ),
                _book_updated(book),
                self._snapshot_event(snapshot),
            ]
        )
        for event in produced:
            self._dispatch(event)
        return produced

    def _ingest_ticker(self, message: BcastTickerMessage) -> list[DomainEvent]:
        produced: list[DomainEvent] = []
        now = datetime.now(UTC)
        for record in message.records:
            instrument = self._token_map.get(record.token)
            if instrument is None or record.fill_volume <= 0:
                continue
            price = _price(record.fill_price)
            trade = MarketTrade(
                instrument_id=instrument.instrument_id,
                symbol=instrument.symbol,
                exchange=instrument.exchange,
                price=price,
                quantity=record.fill_volume,
                timestamp=now,
            )
            self._trades.setdefault(instrument.instrument_id, []).append(trade)
            self._last_price[instrument.instrument_id] = price
            self._volume[instrument.instrument_id] = (
                self._volume.get(instrument.instrument_id, 0) + record.fill_volume
            )
            event = MarketTradeReceived(
                instrument_id=instrument.instrument_id,
                symbol=instrument.symbol,
                price=float(price),
                quantity=trade.quantity,
                occurred_at=now,
            )
            self._dispatch(event)
            produced.append(event)
        return produced

    # ------------------------------------------------------- provider API

    async def get_last_price(self, instrument: Instrument) -> Decimal:
        return self._last_price.get(instrument.instrument_id, Decimal("0"))

    async def get_volume(self, instrument: Instrument) -> int:
        return self._volume.get(instrument.instrument_id, 0)

    async def get_quote(self, instrument: Instrument) -> Quote | None:
        return self._quotes.get(instrument.instrument_id)

    async def get_snapshot(self, instrument: Instrument) -> MarketSnapshot | None:
        return self._snapshots.get(instrument.instrument_id)

    async def get_book(self, instrument: Instrument) -> OrderBook | None:
        return self._books.get(instrument.instrument_id)

    async def get_book_for_symbol(self, symbol: str) -> OrderBookUpdated | None:
        """Return the latest depth as an event, or None if no book exists."""
        for instrument in self._token_map.values():
            if instrument.symbol.upper() == symbol.upper():
                book = self._books.get(instrument.instrument_id)
                return _book_updated(book) if book is not None else None
        return None

    # ---------------------------------------------------- master-data API

    def get_security(self, token: int) -> SecurityMasterUpdateMessage | None:
        return self._securities.get(token)

    def get_instrument_master(
        self, instrument_id: int
    ) -> InstrumentMasterUpdateMessage | None:
        return self._instrument_master.get(instrument_id)

    def get_participant(
        self, participant_id: str
    ) -> ParticipantMasterUpdateMessage | None:
        return self._participants.get(participant_id)

    def get_market_status(self, token: int) -> BroadcastVctMessage | None:
        return self._market_statuses.get(token)

    def get_security_status(self, token: int) -> list[int] | None:
        return self._security_status.get(token)

    def get_broker_alerts(self) -> list[BroadcastTurnoverExceededMessage]:
        return list(self._broker_alerts)

    def get_general_messages(self) -> list[GeneralMessageBroadcastMessage]:
        return list(self._general_messages)

    def get_trader_messages(self) -> list[TraderInteractiveMessage]:
        return list(self._trader_messages)

    def get_continuity(self) -> BroadcastContMessage | None:
        return self._continuity

    def is_outage_active(self) -> bool:
        """DR-45 outage state: a start-of-outage (5294, status=1) has been
        received and no end-of-outage (status=0) has arrived yet."""
        continuity = self._continuity
        return continuity is not None and continuity.status == 1

    def get_spread_mbp(self, token: int) -> SpreadMbpMessage | None:
        return self._spread_mb.get(token)

    def get_spread_master(
        self, token1: int, token2: int
    ) -> SpreadCombinationMasterUpdateMessage | None:
        return self._spread_master.get((token1, token2))

    def get_market_watch(self, token: int) -> object | None:
        return self._market_watch.get(token)

    def get_indices(self) -> BcastIndicesMessage | None:
        return self._indices

    def get_industry_indices(self) -> BcastIndustryIndicesMessage | None:
        return self._industry_indices

    def get_global_indices(self) -> GlobalIndicesMessage | None:
        return self._global_indices

    def get_global_contracts(self) -> GlobalContractsMessage | None:
        return self._global_contracts

    def get_underlying_oi(self) -> BcastUnderlyingOiMessage | None:
        return self._underlying_oi

    def get_enhncd_underlying_oi(self) -> BcastEnhncdUnderlyingOiMessage | None:
        return self._enhncd_underlying_oi

    def get_limit_protection(self) -> BcastLimitPriceProtectionRangeMessage | None:
        return self._limit_protection

    def get_ref_price(self, token: int) -> int | None:
        return self._ref_prices.get(token)

    def get_open_price(self, token: int) -> int | None:
        return self._open_prices.get(token)

    def get_index_master(self) -> BcastIndexMasterChangeMessage | None:
        return self._index_master

    def get_index_map_table(self) -> BcastIndexMapTableMessage | None:
        return self._index_map_table

    def get_system_info(self) -> BroadcastSystemInfoMessage | None:
        return self._system_info

    async def subscribe(
        self, consumer: Callable[[DomainEvent], Awaitable[None]]
    ) -> None:
        self._consumers.append(consumer)

    async def subscribe_market_data(self, instrument: Instrument) -> None:
        snapshot = self._snapshots.get(instrument.instrument_id)
        if snapshot is not None:
            self._dispatch(self._snapshot_event(snapshot))

    # ------------------------------------------------------------- helpers

    def _snapshot_event(self, snapshot: MarketSnapshot) -> MarketSnapshotUpdated:
        return MarketSnapshotUpdated(
            instrument_id=snapshot.instrument_id,
            symbol=snapshot.symbol,
            last_price=float(snapshot.last_price) if snapshot.last_price else None,
            bid_price=float(snapshot.bid_price) if snapshot.bid_price else None,
            ask_price=float(snapshot.ask_price) if snapshot.ask_price else None,
            volume=snapshot.volume,
            occurred_at=snapshot.timestamp,
        )

    def _dispatch(self, event: DomainEvent) -> None:
        """Record and forward an event to registered consumers.

        Mirrors :class:`SimulatedMarketDataProvider` semantics: async
        consumers are scheduled on the running loop; without one the live
        event is dropped but ``events`` remains the audit trail.
        """
        self.events.append(event)
        for consumer in list(self._consumers):
            result = consumer(event)
            if hasattr(result, "__await__"):
                with contextlib.suppress(RuntimeError):
                    loop = asyncio.get_running_loop()
                    loop.create_task(self._drive(consumer, event, result))

    async def _drive(
        self,
        consumer: Callable[[DomainEvent], Awaitable[None]],
        event: DomainEvent,
        coroutine: Awaitable[None],
    ) -> None:
        with contextlib.suppress(Exception):
            await coroutine


def _price(paise: int) -> Decimal:
    return Decimal(paise) / 100


def _level(info: MbpInfo) -> OrderBookLevel:
    return OrderBookLevel(
        price=_price(info.price), quantity=info.quantity, order_count=info.no_of_orders
    )


def _level_info(info: MbpInformation) -> OrderBookLevel:
    return OrderBookLevel(
        price=_price(info.price),
        quantity=info.quantity,
        order_count=info.number_of_orders,
    )


def _book_updated(book: OrderBook) -> OrderBookUpdated:
    return OrderBookUpdated(
        instrument_id=book.instrument_id,
        symbol=book.symbol,
        bids=[_level_dict(level) for level in book.bids],
        asks=[_level_dict(level) for level in book.asks],
        occurred_at=book.timestamp,
    )


def _level_dict(level: OrderBookLevel) -> dict[str, float | int]:
    return {
        "price": float(level.price),
        "quantity": level.quantity,
        "order_count": level.order_count,
    }
