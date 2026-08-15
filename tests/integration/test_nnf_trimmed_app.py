"""Integration tests: loopback trimmed protocol and trade mod/cancel.

Covers the real TCP path for the trimmed (pack(2)) structures and the
MS_TRADE_INQ_DATA family:

- trimmed order entry (20000) -> trimmed order confirmation (20073)
- trimmed order mod (20040)   -> trimmed mod confirmation (20074)
- trimmed order cancel (20070) -> trimmed cxl confirmation (20075)
- trimmed auto-fill pushes unsolicited trimmed trade confirmations (20222)
- TRADE_MOD_IN (5445)   -> TRADE_MODIFY_CONFIRM (2287) / TRADE_ERROR (2223)
- TRADE_CANCEL_IN (5440) -> TRADE_CANCEL_OUT (5441)

The loopback server validates protocol and transport integration only; it is
not a substitute for NSE compatibility.
"""

import pytest

from trading_platform.gateways.nnf import (
    FakeExchangeServer,
    LoopbackTransport,
)
from trading_platform.gateways.nnf.protocol.codec import NNFCodec
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    TRADE_CANCEL_IN,
    TRADE_MOD_IN,
    TRIMMED_BOARD_LOT_IN_TR,
    TRIMMED_ORDER_CANCEL_IN_TR,
    TRIMMED_ORDER_CONFIRMATION_TR,
    TRIMMED_ORDER_CXL_CONFIRMATION_TR,
    TRIMMED_ORDER_MOD_CONFIRMATION_TR,
    TRIMMED_ORDER_MOD_IN_TR,
    TRIMMED_TRADE_CONFIRMATION_TR,
    SignOnMessage,
    TradeCancellationOutMessage,
    TradeErrorResponseMessage,
    TradeInquiryMessage,
    TradeModificationConfirmationMessage,
    TrimmedModCxlMessage,
    TrimmedOrderEntryMessage,
    TrimmedOrderResponseMessage,
    TrimmedTradeConfirmationMessage,
)

codec = NNFCodec()


@pytest.fixture
async def loopback_server() -> object:
    server = FakeExchangeServer(auto_fill=True)
    await server.start()
    yield server
    await server.close()


@pytest.fixture
async def signed_transport(loopback_server: FakeExchangeServer) -> LoopbackTransport:
    transport = LoopbackTransport(port=loopback_server.bound_port)
    await transport.connect()
    await transport.send(
        codec.encode(
            SignOnMessage(
                header=MESSAGE_HEADER(transaction_code=2300, message_length=278),
                user_id=7,
                broker_id="BR001",
            )
        )
    )
    codec.decode(await transport.receive())  # 2301 sign-on response
    yield transport
    await transport.close()


async def _send_trimmed_order_entry(
    transport: LoopbackTransport,
) -> TrimmedOrderResponseMessage:
    await transport.send(
        codec.encode(
            TrimmedOrderEntryMessage(
                transaction_code=TRIMMED_BOARD_LOT_IN_TR,
                user_id=7,
                token_no=123456,
                symbol="NIFTY",
                price=12000,
                volume=75,
                broker_id="BR001",
            )
        )
    )
    tc, message = codec.decode_trimmed(await transport.receive())
    assert tc == TRIMMED_ORDER_CONFIRMATION_TR
    assert isinstance(message, TrimmedOrderResponseMessage)
    return message


class TestTrimmedOrderFlow:
    async def test_trimmed_order_entry_confirmation(
        self, signed_transport: LoopbackTransport
    ) -> None:
        confirmation = await _send_trimmed_order_entry(signed_transport)
        assert confirmation.order_number == 1
        assert confirmation.token_no == 123456
        assert confirmation.price == 12000
        assert confirmation.volume == 75

    async def test_trimmed_order_modification(
        self, signed_transport: LoopbackTransport
    ) -> None:
        confirmation = await _send_trimmed_order_entry(signed_transport)
        tc, _fill = codec.decode_trimmed(await signed_transport.receive())  # auto fill
        assert tc == TRIMMED_TRADE_CONFIRMATION_TR
        await signed_transport.send(
            codec.encode(
                TrimmedModCxlMessage(
                    transaction_code=TRIMMED_ORDER_MOD_IN_TR,
                    user_id=7,
                    order_number=confirmation.order_number,
                    price=12100,
                    volume=80,
                )
            )
        )
        tc, message = codec.decode_trimmed(await signed_transport.receive())
        assert tc == TRIMMED_ORDER_MOD_CONFIRMATION_TR
        assert message.price == 12100
        assert message.volume == 80
        assert message.total_volume_remaining == 80

    async def test_trimmed_order_cancellation(
        self, signed_transport: LoopbackTransport
    ) -> None:
        confirmation = await _send_trimmed_order_entry(signed_transport)
        codec.decode_trimmed(await signed_transport.receive())  # auto fill
        await signed_transport.send(
            codec.encode(
                TrimmedModCxlMessage(
                    transaction_code=TRIMMED_ORDER_CANCEL_IN_TR,
                    user_id=7,
                    order_number=confirmation.order_number,
                )
            )
        )
        tc, message = codec.decode_trimmed(await signed_transport.receive())
        assert tc == TRIMMED_ORDER_CXL_CONFIRMATION_TR
        assert message.order_number == confirmation.order_number

    async def test_trimmed_cancel_unknown_order_rejected(
        self, signed_transport: LoopbackTransport
    ) -> None:
        await signed_transport.send(
            codec.encode(
                TrimmedModCxlMessage(
                    transaction_code=TRIMMED_ORDER_CANCEL_IN_TR,
                    user_id=7,
                    order_number=9999,
                )
            )
        )
        tc, message = codec.decode_trimmed(await signed_transport.receive())
        assert tc == TRIMMED_ORDER_CXL_CONFIRMATION_TR
        assert message.reason_code == 1

    async def test_trimmed_auto_fill_pushes_trade_confirmation(
        self, signed_transport: LoopbackTransport
    ) -> None:
        await _send_trimmed_order_entry(signed_transport)
        tc, fill = codec.decode_trimmed(await signed_transport.receive())
        assert tc == TRIMMED_TRADE_CONFIRMATION_TR
        assert isinstance(fill, TrimmedTradeConfirmationMessage)
        assert fill.fill_quantity == 75
        assert fill.fill_price == 12000


class TestTradeInquiryFlow:
    async def test_trade_modification_confirmation(
        self, signed_transport: LoopbackTransport
    ) -> None:
        await _send_trimmed_order_entry(signed_transport)
        codec.decode_trimmed(await signed_transport.receive())  # auto fill
        await signed_transport.send(
            codec.encode(
                TradeInquiryMessage(
                    header=MESSAGE_HEADER(transaction_code=TRADE_MOD_IN, message_length=234),
                    token_no=123456,
                    symbol="NIFTY",
                    fill_number=1,
                    fill_quantity=75,
                    fill_price=12000,
                    trader_id=7,
                    requested_by="1",
                )
            )
        )
        header, message = codec.decode(await signed_transport.receive())
        assert header.transaction_code == 2287
        assert isinstance(message, TradeModificationConfirmationMessage)
        assert message.fill_number == 1
        assert message.fill_quantity == 75

    async def test_trade_cancellation_out(
        self, signed_transport: LoopbackTransport
    ) -> None:
        await _send_trimmed_order_entry(signed_transport)
        codec.decode_trimmed(await signed_transport.receive())  # auto fill
        await signed_transport.send(
            codec.encode(
                TradeInquiryMessage(
                    header=MESSAGE_HEADER(transaction_code=TRADE_CANCEL_IN, message_length=234),
                    token_no=123456,
                    symbol="NIFTY",
                    fill_number=1,
                    fill_quantity=75,
                    fill_price=12000,
                    trader_id=7,
                    requested_by="1",
                )
            )
        )
        header, message = codec.decode(await signed_transport.receive())
        assert header.transaction_code == 5441
        assert isinstance(message, TradeCancellationOutMessage)
        assert message.fill_number == 1

    async def test_trade_mod_unknown_order_errors(
        self, signed_transport: LoopbackTransport
    ) -> None:
        await signed_transport.send(
            codec.encode(
                TradeInquiryMessage(
                    header=MESSAGE_HEADER(transaction_code=TRADE_MOD_IN, message_length=234),
                    token_no=999999,
                    fill_number=1,
                    fill_quantity=75,
                    fill_price=12000,
                    trader_id=7,
                    requested_by="1",
                )
            )
        )
        header, message = codec.decode(await signed_transport.receive())
        assert header.transaction_code == 2223
        assert isinstance(message, TradeErrorResponseMessage)
        assert message.fill_number == 1
