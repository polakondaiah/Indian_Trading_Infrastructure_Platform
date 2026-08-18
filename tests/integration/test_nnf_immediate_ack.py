"""Integration tests for Chapter 15 immediate order acknowledgement.

The loopback exchange answers an immediate-ack request transcode (trimmed
order entry 20400, price-mod 20406, spread 20408) with the 22-byte
MS_ACK_RESPONSE before the final confirmation, as spec Chapter 15 describes.
"""

from trading_platform.gateways.nnf.loopback import FakeExchangeServer, LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import NNFCodec, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    QUICK_ACK_OC_RESP_TR,
    QUICK_ACK_OE_RESP_TR,
    QUICK_ACK_OM_RESP_TR,
    QUICK_ACK_PM_RESP_TR,
    QUICK_ACK_SP_RESP_TR,
    PriceModificationMessage,
    QuickAckResponseMessage,
    SignOnMessage,
    SpdOrderEntryMessage,
    TrimmedModCxlMessage,
    TrimmedOrderEntryMessage,
)

codec = NNFCodec()


def _header(code: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=40)


async def _sign_on(transport: LoopbackTransport) -> None:
    await transport.send(encode(SignOnMessage(header=_header(2300), user_id=7)))
    await transport.receive()


class TestImmediateAck:
    async def test_trimmed_board_lot_ack_in_gets_quick_ack(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            request = TrimmedOrderEntryMessage(
                transaction_code=20400,
                user_id=7,
                trader_id=10001,
                token_no=123456,
                symbol="NIFTY",
                nnf_field=42,
            )
            await transport.send(encode(request))
            transcode, message = codec.decode_trimmed(await transport.receive())
            assert transcode == QUICK_ACK_OE_RESP_TR
            assert isinstance(message, QuickAckResponseMessage)
            assert message.trader_id == 10001
            assert message.reference == 42
            assert message.message_length == 22
        finally:
            await transport.close()
            await server.close()

    async def test_trimmed_mod_ack_in_gets_quick_ack(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            request = TrimmedModCxlMessage(
                transaction_code=20402,
                user_id=7,
                trader_id=10001,
                token_no=123456,
                symbol="NIFTY",
                last_activity_reference=7,
            )
            await transport.send(encode(request))
            transcode, message = codec.decode_trimmed(await transport.receive())
            assert transcode == QUICK_ACK_OM_RESP_TR
            assert message.reference == 7
        finally:
            await transport.close()
            await server.close()

    async def test_trimmed_cancel_ack_in_gets_quick_ack(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            request = TrimmedModCxlMessage(
                transaction_code=20404,
                user_id=7,
                trader_id=10001,
                token_no=123456,
                symbol="NIFTY",
                last_activity_reference=9,
            )
            await transport.send(encode(request))
            transcode, _message = codec.decode_trimmed(await transport.receive())
            assert transcode == QUICK_ACK_OC_RESP_TR
        finally:
            await transport.close()
            await server.close()

    async def test_price_mod_ack_in_gets_quick_ack(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            request = PriceModificationMessage(
                header=MESSAGE_HEADER(transaction_code=20406, message_length=106),
                trader_id=10001,
                reference="0001",
                order_number=3,
            )
            await transport.send(encode(request))
            transcode, message = codec.decode_trimmed(await transport.receive())
            assert transcode == QUICK_ACK_PM_RESP_TR
            assert isinstance(message, QuickAckResponseMessage)
            assert message.reference == 1
            assert message.trader_id == 10001
        finally:
            await transport.close()
            await server.close()

    async def test_spread_ack_in_gets_quick_ack(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            request = SpdOrderEntryMessage(
                header=MESSAGE_HEADER(transaction_code=20408, message_length=480),
                trader_id=10001,
                order_number=5,
                symbol="NIFTY",
            )
            await transport.send(encode(request))
            transcode, message = codec.decode_trimmed(await transport.receive())
            assert transcode == QUICK_ACK_SP_RESP_TR
            assert isinstance(message, QuickAckResponseMessage)
            assert message.reference == 5
        finally:
            await transport.close()
            await server.close()