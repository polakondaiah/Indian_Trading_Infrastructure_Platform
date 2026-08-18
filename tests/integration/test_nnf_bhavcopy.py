"""Integration tests: Chapter 8 bhavcopy stream over the loopback exchange.

The loopback exchange can push a synthetic end-of-day bhavcopy sequence
(header 1833 'H', statistics 1833 'R', index reports 1836/1837/1838 and
trailer 1833 'T') to connected clients via ``push_bhavcopy``.
"""

from trading_platform.gateways.nnf import FakeExchangeServer, LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    SignOnMessage,
)


def _header(code: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=278)


async def _sign_on(transport: LoopbackTransport) -> None:
    await transport.send(encode(SignOnMessage(header=_header(2300), user_id=7)))
    await transport.receive()


class TestBhavcopyLoopback:
    async def test_bhavcopy_sequence_streams(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await server.push_bhavcopy()
            seen: list[tuple[int, str]] = []
            for _ in range(6):
                header, message = decode(await transport.receive())
                seen.append((header.transaction_code, message.message_type))
            assert seen == [
                (1833, "H"),
                (1833, "R"),
                (1836, "R"),
                (1837, "R"),
                (1838, "R"),
                (1833, "T"),
            ]
        finally:
            await transport.close()
            await server.close()

    async def test_market_stats_payload(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await server.push_bhavcopy()
            for _ in range(2):
                header, message = decode(await transport.receive())
            assert header.transaction_code == 1833
            assert message.number_of_records == 1
            assert message.mkt_stats[0].closing_price == 150
        finally:
            await transport.close()
            await server.close()