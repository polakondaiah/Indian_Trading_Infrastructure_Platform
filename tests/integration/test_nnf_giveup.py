"""Integration tests for Chapter 14 give-up confirmations.

The loopback exchange streams a synthetic give-up approve (4506) and reject
(4507) confirmation to a signed-on client, and the client decodes each
GIVEUP_RESPONSE with its ``giveup_flag`` and trade identifiers.
"""

from trading_platform.gateways.nnf.loopback import FakeExchangeServer, LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    GiveUpApproveConfirmationMessage,
    GiveUpRejectConfirmationMessage,
    SignOnMessage,
)


def _header(code: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=40)


async def _sign_on(transport: LoopbackTransport) -> None:
    await transport.send(encode(SignOnMessage(header=_header(2300), user_id=7)))
    await transport.receive()


class TestGiveUpConfirmation:
    async def test_approve_confirmation_streams(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await server.push_give_up(order_number=3, approve=True)
            header, message = decode(await transport.receive())
            assert header.transaction_code == 4506
            assert isinstance(message, GiveUpApproveConfirmationMessage)
            assert message.giveup_flag == "A"
            assert message.order_number == 3
            assert message.symbol == "NIFTY"
            assert message.fill_volume == 75
            assert message.fill_price == 12000
            assert message.participant == "CM001"
        finally:
            await transport.close()
            await server.close()

    async def test_reject_confirmation_streams(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await server.push_give_up(order_number=5, approve=False)
            header, message = decode(await transport.receive())
            assert header.transaction_code == 4507
            assert isinstance(message, GiveUpRejectConfirmationMessage)
            assert message.giveup_flag == "R"
            assert message.order_number == 5
        finally:
            await transport.close()
            await server.close()

    async def test_give_up_frame_decodes_via_codec(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await server.push_give_up(approve=True)
            raw = await transport.receive()
            # The frame survives re-encode/decode round trips.
            header, message = decode(encode(decode(raw)[1]))
            assert header.transaction_code == 4506
            assert isinstance(message, GiveUpApproveConfirmationMessage)
        finally:
            await transport.close()
            await server.close()