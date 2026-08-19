"""Integration tests for the Phase H Chapter 9 broadcast families over TCP.

Two delivery paths are proven:

- The BcastPackData envelope stream carries the broadcast-header families
  (7201/17201/7207/7203/7220/7338/7206).
- The interactive session carries the MESSAGE_HEADER master-data families
  (6013/7325/7326) and the Chapter 13 reset-userid pair (5584/5585).
"""

import asyncio

from trading_platform.gateways.nnf.loopback import (
    BroadcastInstrumentConfig,
    FakeBroadcastServer,
    FakeExchangeServer,
    LoopbackTransport,
)
from trading_platform.gateways.nnf.protocol.broadcast import (
    unpack_broadcast_envelope,
)
from trading_platform.gateways.nnf.protocol.codec import NNFCodec, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    SignOnMessage,
)

codec = NNFCodec()

_ENVELOPE_SIZE = 516


def _header(code: int, length: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=length)


async def _sign_on(transport: LoopbackTransport) -> None:
    await transport.send(encode(SignOnMessage(header=_header(2300, 278), user_id=7)))
    await transport.receive()


class TestPhaseHBroadcastStream:
    async def test_broadcast_stream_carries_new_families(self) -> None:
        server = FakeBroadcastServer(
            instruments=[
                BroadcastInstrumentConfig(
                    token=2885,
                    symbol="NIFTY",
                    reference_price=12000,
                    tick_size_paise=5,
                    lot_size=75,
                )
            ],
            interval_seconds=0.005,
            seed=7,
            master_data_interval_ticks=2,
        )
        await server.start()
        reader, writer = await asyncio.open_connection(
            "127.0.0.1", server.bound_port
        )
        seen: set[int] = set()
        buffer = b""
        try:
            for _ in range(120):
                chunk = await reader.read(65536)
                if not chunk:
                    break
                buffer += chunk
                while len(buffer) >= _ENVELOPE_SIZE:
                    envelope, buffer = (
                        buffer[:_ENVELOPE_SIZE],
                        buffer[_ENVELOPE_SIZE:],
                    )
                    _net_id, packets = unpack_broadcast_envelope(envelope)
                    for packet in packets:
                        header, _ = codec.decode_broadcast(packet)
                        seen.add(header.transaction_code)
        finally:
            writer.close()
            await server.close()
        expected = {7200, 7201, 17201, 7207, 7203, 7220, 7338, 7206, 7305, 6511, 5294, 7211}
        assert expected.issubset(seen)


class TestPhaseHInteractiveMasterData:
    async def test_sign_on_pushes_master_data_and_reset_user(self) -> None:
        server = FakeExchangeServer(push_master_data_on_sign_on=True)
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await transport.send(
                encode(SignOnMessage(header=_header(2300, 278), user_id=7))
            )
            header, message = codec.decode(await transport.receive())
            assert header.transaction_code == 2301
            seen: set[int] = set()
            for _ in range(3):
                header, message = codec.decode(await transport.receive())
                seen.add(header.transaction_code)
            assert seen == {6013, 7325, 7326}

            request = SignOnMessage(
                header=_header(5584, 278), user_id=7
            )
            await transport.send(encode(request))
            header, message = codec.decode(await transport.receive())
            assert header.transaction_code == 5585
            assert message.user_id == 7
        finally:
            await transport.close()
            await server.close()

    async def test_default_server_does_not_push_master_data(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            # Without the flag the next request is answered directly.
            request = SignOnMessage(header=_header(5584, 278), user_id=7)
            await transport.send(encode(request))
            header, message = codec.decode(await transport.receive())
            assert header.transaction_code == 5585
        finally:
            await transport.close()
            await server.close()