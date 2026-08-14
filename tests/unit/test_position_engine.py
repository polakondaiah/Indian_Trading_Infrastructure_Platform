"""Unit tests for the position accounting engine."""

from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, Side
from trading_platform.domain.models import Trade
from trading_platform.positions import InMemoryPositionStore, PositionEngine


def make_trade(
    *, side: Side, quantity: int, price: str, order_id: str = "o1"
) -> Trade:
    return Trade(
        order_id=order_id,
        execution_id="e1",
        account_id="acct-1",
        user_id="u1",
        instrument_id="inst-1",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        side=side,
        quantity=quantity,
        price=Decimal(price),
    )


def make_engine() -> tuple[PositionEngine, InMemoryPositionStore]:
    store = InMemoryPositionStore()
    return PositionEngine(store), store


class TestBuyAccounting:
    def test_initial_buy_sets_position(self) -> None:
        engine, _ = make_engine()
        pos = engine.apply_trade(make_trade(side=Side.BUY, quantity=100, price="100"))
        assert pos.quantity == 100
        assert pos.average_cost == Decimal("100")

    def test_weighted_average_cost(self) -> None:
        engine, _ = make_engine()
        engine.apply_trade(make_trade(side=Side.BUY, quantity=100, price="100"))
        pos = engine.apply_trade(make_trade(side=Side.BUY, quantity=50, price="110"))
        assert pos.quantity == 150
        # (100*100 + 50*110) / 150 = (10000 + 5500) / 150 = 15500/150 = 103.333...
        assert pos.average_cost == Decimal("15500") / Decimal("150")


class TestSellAccounting:
    def test_partial_sell_keeps_average_cost(self) -> None:
        engine, _ = make_engine()
        engine.apply_trade(make_trade(side=Side.BUY, quantity=100, price="100"))
        pos = engine.apply_trade(make_trade(side=Side.SELL, quantity=75, price="120"))
        assert pos.quantity == 25
        assert pos.average_cost == Decimal("100")
        # realized = (120 - 100) * 75 = 1500
        assert pos.realized_pnl == Decimal("1500")

    def test_full_close_books_realized_pnl(self) -> None:
        engine, _ = make_engine()
        engine.apply_trade(make_trade(side=Side.BUY, quantity=100, price="100"))
        pos = engine.apply_trade(make_trade(side=Side.SELL, quantity=100, price="120"))
        assert pos.quantity == 0
        assert pos.realized_pnl == Decimal("2000")

    def test_sell_at_loss_books_negative_pnl(self) -> None:
        engine, _ = make_engine()
        engine.apply_trade(make_trade(side=Side.BUY, quantity=100, price="100"))
        pos = engine.apply_trade(make_trade(side=Side.SELL, quantity=50, price="80"))
        assert pos.realized_pnl == Decimal("-1000")

    def test_cannot_sell_more_than_position(self) -> None:
        engine, _ = make_engine()
        engine.apply_trade(make_trade(side=Side.BUY, quantity=10, price="100"))
        with pytest.raises(ValueError):
            engine.apply_trade(make_trade(side=Side.SELL, quantity=20, price="100"))


class TestMarketPrices:
    def test_unrealized_pnl_updates_with_last_price(self) -> None:
        engine, _ = make_engine()
        engine.apply_trade(make_trade(side=Side.BUY, quantity=100, price="100"))
        pos = engine.update_market_price("acct-1", "inst-1", Decimal("110"))
        assert pos is not None
        assert pos.unrealized_pnl == Decimal("1000")

    def test_update_market_price_missing_position_returns_none(self) -> None:
        engine, _ = make_engine()
        assert engine.update_market_price("acct-1", "nope", Decimal("1")) is None


class TestStore:
    def test_positions_are_keyed_by_account_and_instrument(self) -> None:
        engine, store = make_engine()
        engine.apply_trade(make_trade(side=Side.BUY, quantity=10, price="100"))
        assert len(store.all()) == 1
        assert engine.get_position("acct-1", "inst-1") is not None
        assert engine.get_position("acct-2", "inst-1") is None

    def test_position_is_updated_not_recreated(self) -> None:
        engine, store = make_engine()
        engine.apply_trade(make_trade(side=Side.BUY, quantity=10, price="100"))
        engine.apply_trade(make_trade(side=Side.BUY, quantity=10, price="100"))
        assert len(store.all()) == 1


class TestOnUpdateCallback:
    def test_apply_trade_notifies_subscriber(self) -> None:
        positions = []
        store = InMemoryPositionStore()
        engine = PositionEngine(store, on_update=positions.append)
        engine.apply_trade(make_trade(side=Side.BUY, quantity=10, price="100"))
        assert len(positions) == 1
        assert positions[0].quantity == 10

    def test_mark_to_market_notifies_subscriber(self) -> None:
        positions = []
        store = InMemoryPositionStore()
        engine = PositionEngine(store, on_update=positions.append)
        engine.apply_trade(make_trade(side=Side.BUY, quantity=100, price="100"))
        positions.clear()
        engine.update_market_price("acct-1", "inst-1", Decimal("105"))
        assert len(positions) == 1
        assert positions[0].last_price == Decimal("105")
        assert positions[0].unrealized_pnl == Decimal("500")

    def test_update_market_price_missing_position_no_notify(self) -> None:
        positions = []
        store = InMemoryPositionStore()
        engine = PositionEngine(store, on_update=positions.append)
        assert engine.update_market_price("acct-1", "nope", Decimal("1")) is None
        assert positions == []

    def test_no_callback_is_safe(self) -> None:
        store = InMemoryPositionStore()
        engine = PositionEngine(store)
        engine.apply_trade(make_trade(side=Side.BUY, quantity=10, price="100"))
        assert engine.get_position("acct-1", "inst-1") is not None