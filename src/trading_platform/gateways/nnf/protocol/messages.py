"""NNF protocol message structures.

These structures mirror the field layouts from the NSE NNF v9.49
specification (MESSAGE_HEADER, MS_SIGNON, MS_OE_REQUEST). Field offsets,
types and packet lengths are transcribed from the specification tables; no
fields are invented. Only the subset needed for the offline foundation is
modelled.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

#: Protocol epoch: seconds since midnight 1980-01-01 (spec §Guidelines).
NNF_EPOCH = datetime(1980, 1, 1, tzinfo=UTC)


def to_nnf_time(value: datetime) -> int:
    """Convert a UTC datetime to seconds since the NNF epoch."""
    return int((value.astimezone(UTC) - NNF_EPOCH).total_seconds())


def from_nnf_time(seconds: int) -> datetime:
    return NNF_EPOCH + timedelta(seconds=seconds)


def price_to_paise(value: Decimal) -> int:
    """Prices travel as paise (value * 100), rounded to nearest paise."""
    return int((value * 100).to_integral_value())


def paise_to_price(paise: int) -> Decimal:
    return Decimal(paise) / 100


# ---------------------------------------------------------------------------
# MESSAGE_HEADER (spec Table 1, 40 bytes)
# ---------------------------------------------------------------------------


class MESSAGE_HEADER(BaseModel):
    """Common 40-byte header prefixed to every NNF packet."""

    model_config = ConfigDict(validate_assignment=True)

    transaction_code: int
    log_time: int = 0
    alpha_char: str = "  "
    trader_id: int = 0
    error_code: int = 0
    timestamp: int = 0
    timestamp1: str = " " * 8
    timestamp2: str = " " * 8
    message_length: int = 40

    packet_length: ClassVar[int] = 40


# ---------------------------------------------------------------------------
# MS_SIGNON (spec Table 6, 278 bytes, transcodes 2300/2301)
# ---------------------------------------------------------------------------


class MessagePacket(BaseModel):
    """Base for fixed-length NNF packets carrying a MESSAGE_HEADER."""

    model_config = ConfigDict(validate_assignment=True)

    header: MESSAGE_HEADER

    packet_length: ClassVar[int]
    transaction_code: ClassVar[int]

    def build_header(self, message_length: int | None = None) -> MESSAGE_HEADER:
        return self.header.model_copy(
            update={"message_length": message_length or self.packet_length}
        )


# ---------------------------------------------------------------------------
# MS_SIGNON (spec Table 6, 278 bytes, transcodes 2300/2301)
# ---------------------------------------------------------------------------


class SignOnMessage(MessagePacket):
    """Logon request/response. Only the core fields are modelled."""

    user_id: int = 0
    password: str = ""
    trader_name: str = ""
    broker_id: str = ""
    branch_id: int = 0
    version_number: int = 0
    user_type: int = 0
    sequence_number: int = 0

    packet_length: ClassVar[int] = 278
    transaction_code: ClassVar[int] = 2300


# ---------------------------------------------------------------------------
# MS_OE_REQUEST (spec Table 26/27, 316 bytes, transcode 2000)
# ---------------------------------------------------------------------------
#: OrderType values from the spec (ORDER_TYPE section).
ORDER_TYPES = {
    1: "MARKET",
    2: "LIMIT",
}

#: Buy/SellIndicator values from the spec.
BUY_SELL_INDICATOR = {
    1: "BUY",
    2: "SELL",
}


class OrderEntryMessage(MessagePacket):
    """Order entry request. Only core fields used for mapping are modelled."""

    token_no: int = 0
    order_type: int = 0
    order_number: int = 0
    account_number: str = ""
    book_type: int = 0
    buy_sell_indicator: int = 0
    volume: int = 0
    price: int = 0
    trigger_price: int = 0
    disclosed_volume: int = 0
    broker_id: str = ""
    pan: str = ""
    algo_id: int = 0

    packet_length: ClassVar[int] = 316
    transaction_code: ClassVar[int] = 2000


# ---------------------------------------------------------------------------
# Supported transcode map (subset modelled in this phase).
# ---------------------------------------------------------------------------

SUPPORTED_TRANSCODES: dict[int, type[BaseModel]] = {
    2300: SignOnMessage,
    2301: SignOnMessage,
    2000: OrderEntryMessage,
}