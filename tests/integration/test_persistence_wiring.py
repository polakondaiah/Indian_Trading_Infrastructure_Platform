"""Tests for the persistent storage wiring in the composition root."""

import pytest

from trading_platform.application.services import build_context
from trading_platform.config import Settings
from trading_platform.infrastructure.database.models import (
    AccountModel,
    InstrumentModel,
    RiskLimitModel,
)
from trading_platform.infrastructure.database.seed import DEV_ACCOUNT_ID


@pytest.fixture
def persistent_context(tmp_path):
    db_file = tmp_path / "wiring.db"
    settings = Settings(
        use_persistent_storage=True,
        database_url=f"sqlite:///{db_file}",
        partial_fill_probability=0.0,
    )
    context = build_context(settings)
    yield context, settings
    session = context.extra["session"]
    if session is not None:
        session.commit()
        session.close()


class TestPersistentWiring:
    def test_session_wired_into_context(self, persistent_context) -> None:
        context, settings = persistent_context
        assert context.extra["session"] is not None

    def test_seed_created_dev_account(self, persistent_context) -> None:
        context, settings = persistent_context
        session = context.extra["session"]
        account = session.get(AccountModel, DEV_ACCOUNT_ID)
        assert account is not None
        assert account.name == "Paper Development Account"

    def test_seed_created_instruments(self, persistent_context) -> None:
        context, settings = persistent_context
        session = context.extra["session"]
        nifty = session.get(InstrumentModel, "inst-nifty")
        reliance = session.get(InstrumentModel, "inst-reliance")
        assert nifty is not None and nifty.symbol == "NIFTY"
        assert reliance is not None and reliance.symbol == "RELIANCE"

    def test_seed_created_risk_limit_for_dev_account(self, persistent_context) -> None:
        context, settings = persistent_context
        session = context.extra["session"]
        limit = (
            session.query(RiskLimitModel)
            .filter(RiskLimitModel.account_id == DEV_ACCOUNT_ID)
            .first()
        )
        assert limit is not None
        assert limit.max_position_quantity > 0

    def test_oms_operates_over_sqlalchemy_repos(self, persistent_context) -> None:
        from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
        from trading_platform.domain.models import Instrument, OrderRequest

        context, settings = persistent_context
        instrument = Instrument(
            instrument_id="inst-nifty",
            exchange=Exchange.NSE,
            symbol="NIFTY",
            instrument_type=InstrumentType.FUTURES,
        )
        request = OrderRequest(
            client_order_id="co-wiring-1",
            user_id="u1",
            account_id="acct-1",
            instrument=instrument,
            side=Side.BUY,
            order_type=OrderType.MARKET,
            quantity=10,
            price=None,
        )
        import asyncio

        response = asyncio.run(context.oms.create_order(request))
        assert response.accepted is True
        order = context.oms.get_order(response.order_id)
        assert order.instrument_id == "inst-nifty"


class TestNonPersistentWiring:
    def test_in_memory_context_has_no_session(self, tmp_path) -> None:
        context = build_context(Settings(use_persistent_storage=False))
        assert context.extra["session"] is None