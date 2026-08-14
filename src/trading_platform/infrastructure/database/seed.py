"""Deterministic development seed data.

Only the minimal data required to run the persistent-storage path is seeded:
one development account (``PAPER-001``), the instruments it trades, and a
per-account risk limit. Seeding is idempotent.
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from trading_platform.domain.enums import Exchange, InstrumentType
from trading_platform.infrastructure.database.models import (
    AccountModel,
    InstrumentModel,
    RiskLimitModel,
)

#: Development account used by the paper/demo wiring.
DEV_ACCOUNT_ID = "PAPER-001"


def seed_development_data(session: Session) -> None:
    """Insert the minimal PAPER-001 development dataset if absent."""
    if session.get(AccountModel, DEV_ACCOUNT_ID) is None:
        session.add(
            AccountModel(
                account_id=DEV_ACCOUNT_ID,
                name="Paper Development Account",
                currency="INR",
            )
        )

    instruments = {
        "NIFTY": InstrumentModel(
            instrument_id="inst-nifty",
            exchange=Exchange.NSE.value,
            symbol="NIFTY",
            instrument_type=InstrumentType.FUTURES.value,
            tick_size=Decimal("0.05"),
            lot_size=25,
            currency="INR",
        ),
        "RELIANCE": InstrumentModel(
            instrument_id="inst-reliance",
            exchange=Exchange.NSE.value,
            symbol="RELIANCE",
            instrument_type=InstrumentType.EQUITY.value,
            tick_size=Decimal("0.05"),
            lot_size=1,
            currency="INR",
        ),
    }
    existing_instruments = set(
        session.scalars(select(InstrumentModel.instrument_id)).all()
    )
    for instrument_id, model in instruments.items():
        if instrument_id not in existing_instruments:
            session.add(model)

    if session.get(RiskLimitModel, DEV_ACCOUNT_ID) is None:
        session.add(
            RiskLimitModel(
                account_id=DEV_ACCOUNT_ID,
                max_order_quantity=100_000,
                max_order_notional=Decimal("10000000"),
                max_position_quantity=1_000_000,
                max_position_notional=Decimal("100000000"),
                allowed_instruments=[InstrumentType.FUTURES.value, InstrumentType.EQUITY.value],
                allowed_exchanges=[Exchange.NSE.value],
                trading_session_available=True,
            )
        )