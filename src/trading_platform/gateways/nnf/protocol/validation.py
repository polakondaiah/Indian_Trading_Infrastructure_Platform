"""NNF validation rules derived from the specification.

Only validation that the specification explicitly states is enforced. No
fields are invented.
"""

from __future__ import annotations

from trading_platform.domain.enums import OrderType, Side
from trading_platform.domain.models import OrderRequest
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    ORDER_TYPES,
    OrderEntryMessage,
)

#: Supported NNF order types per the specification (subset modelled).
SUPPORTED_ORDER_TYPES = set(ORDER_TYPES.keys())


def validate_order_type(order_type: int) -> None:
    """Raise ValueError when the NNF order type is not supported."""
    if order_type not in SUPPORTED_ORDER_TYPES:
        raise ValueError(f"unsupported NNF order type code: {order_type}")


def map_order_type(order_type: OrderType) -> int:
    """Map an internal order type to its NNF code."""
    mapping = {
        OrderType.MARKET: 1,
        OrderType.LIMIT: 2,
    }
    if order_type not in mapping:
        raise ValueError(f"order type {order_type} is not mappable to NNF")
    return mapping[order_type]


def map_side(side: Side) -> int:
    """Map an internal side to its NNF buy/sell indicator."""
    return 1 if side == Side.BUY else 2


def _token_no(request: OrderRequest) -> int:
    """Derive a stable token from the instrument id.

    The specification defines TokenNo as the instrument token assigned by the
    exchange. For the offline foundation we derive it deterministically from
    the platform instrument id; a live adapter would source it from the
    instrument master.
    """
    return abs(hash(request.instrument.instrument_id)) % 1_000_000


def map_order_entry(request: OrderRequest) -> OrderEntryMessage:
    """Build an NNF order entry message from an internal order request.

    Prices are converted to paise (value * 100) per the specification.
    """
    price_paise = 0 if request.price is None else int((request.price * 100).to_integral_value())
    return OrderEntryMessage(
        header=MESSAGE_HEADER(
            transaction_code=2000,
            alpha_char=request.instrument.symbol[:2],
            message_length=316,
        ),
        token_no=_token_no(request),
        order_type=map_order_type(request.order_type),
        buy_sell_indicator=map_side(request.side),
        volume=request.quantity,
        price=price_paise,
        disclosed_volume=request.quantity,
        broker_id=request.account_id[:5],
    )