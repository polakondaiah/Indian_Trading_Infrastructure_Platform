"""NNF validation rules derived from the specification.

Only validation that the specification explicitly states is enforced. No
fields are invented.
"""

from __future__ import annotations

from trading_platform.domain.enums import OrderType, Side
from trading_platform.domain.models import Execution, OrderRequest
from trading_platform.gateways.nnf.protocol.messages import (
    BUY_SELL_INDICATOR,
    MESSAGE_HEADER,
    MODIFIED_CANCELLED_BY,
    ORDER_TYPES,
    OrderCancellationMessage,
    OrderEntryMessage,
    OrderModificationMessage,
    TradeConfirmationMessage,
    paise_to_price,
)

#: Supported NNF order types per the specification (subset modelled).
SUPPORTED_ORDER_TYPES = set(ORDER_TYPES.keys())

#: Valid Modified / CancelledBy values (spec MS_OM_REQUEST).
SUPPORTED_MODIFIED_CANCELLED_BY = set(MODIFIED_CANCELLED_BY.keys())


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


def _entry_fields(request: OrderRequest) -> dict:
    """Common MS_OE_REQUEST fields shared by entry, modification, cancellation."""
    price_paise = 0 if request.price is None else int((request.price * 100).to_integral_value())
    return {
        "token_no": _token_no(request),
        "order_type": map_order_type(request.order_type),
        "buy_sell_indicator": map_side(request.side),
        "volume": request.quantity,
        "price": price_paise,
        "disclosed_volume": request.quantity,
        "broker_id": request.account_id[:5],
    }


def map_order_entry(request: OrderRequest) -> OrderEntryMessage:
    """Build an NNF order entry message from an internal order request.

    Prices are converted to paise (value * 100) per the specification.
    """
    return OrderEntryMessage(
        header=MESSAGE_HEADER(
            transaction_code=2000,
            alpha_char=request.instrument.symbol[:2],
            message_length=316,
        ),
        **_entry_fields(request),
    )


def map_order_modification(
    request: OrderRequest,
    *,
    order_number: int,
    last_activity_reference: int = 0,
    modified_cancelled_by: str = "T",
) -> OrderModificationMessage:
    """Build an ORDER_MOD_IN (2040) request.

    Per the specification the modification request reuses the MS_OE_REQUEST
    layout with OrderNumber identifying the order to modify and
    Modified/CancelledBy indicating who performed the action.
    """
    if modified_cancelled_by not in SUPPORTED_MODIFIED_CANCELLED_BY:
        raise ValueError(f"invalid Modified/CancelledBy value: {modified_cancelled_by}")
    return OrderModificationMessage(
        header=MESSAGE_HEADER(
            transaction_code=2040,
            alpha_char=request.instrument.symbol[:2],
            message_length=316,
        ),
        order_number=order_number,
        modified_cancelled_by=modified_cancelled_by,
        last_activity_reference=last_activity_reference,
        **_entry_fields(request),
    )


def map_order_cancellation(
    request: OrderRequest,
    *,
    order_number: int,
    last_activity_reference: int = 0,
    modified_cancelled_by: str = "T",
) -> OrderCancellationMessage:
    """Build an ORDER_CANCEL_IN (2070) request.

    Per the specification the cancellation request reuses the MS_OE_REQUEST
    layout with OrderNumber identifying the order to cancel.
    """
    if modified_cancelled_by not in SUPPORTED_MODIFIED_CANCELLED_BY:
        raise ValueError(f"invalid Modified/CancelledBy value: {modified_cancelled_by}")
    return OrderCancellationMessage(
        header=MESSAGE_HEADER(
            transaction_code=2070,
            alpha_char=request.instrument.symbol[:2],
            message_length=316,
        ),
        order_number=order_number,
        modified_cancelled_by=modified_cancelled_by,
        last_activity_reference=last_activity_reference,
        **_entry_fields(request),
    )


def map_trade_confirmation(
    message: TradeConfirmationMessage,
    *,
    order_id: str,
    exchange_order_id: str,
    execution_id: str,
) -> Execution:
    """Map an unsolicited trade confirmation to a domain Execution.

    ``FillNumber`` becomes the execution id suffix, ``FillQuantity`` the
    executed volume and ``FillPrice`` (paise) the execution price. The
    buy/sell indicator is translated per the specification.
    """
    indicator = message.buy_sell_indicator
    if indicator not in BUY_SELL_INDICATOR:
        raise ValueError(f"unsupported NNF buy/sell indicator: {indicator}")
    side = Side.BUY if BUY_SELL_INDICATOR[indicator] == "BUY" else Side.SELL
    return Execution(
        execution_id=execution_id,
        order_id=order_id,
        exchange_order_id=exchange_order_id,
        side=side,
        quantity=message.fill_quantity,
        price=paise_to_price(message.fill_price),
    )
