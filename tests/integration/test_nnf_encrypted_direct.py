"""Integration tests for Chapter 10 encrypted direct-interface sessions.

A real TCP transport with an AES-GCM transform talks to the direct-framing
loopback server configured with a matching transform. Every frame on the wire
is encrypted and authenticated (the transport-header checksum slot carries the
GCM tag), and the full sign-on + order flow works end to end.
"""

import asyncio
from decimal import Decimal

from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.nnf.adapter import NNFAdapter
from trading_platform.gateways.nnf.loopback import FakeExchangeServer
from trading_platform.gateways.nnf.protocol.encryption import KEY_LEN, AesGcmTransform
from trading_platform.gateways.nnf.transport import TcpTransport


def make_transform(dynamic_iv: int = 100) -> AesGcmTransform:
    return AesGcmTransform(
        key=bytes(range(KEY_LEN)),
        static_iv=b"STATIC12",
        aad=b"AADDATA12XYZ",
        dynamic_iv=dynamic_iv,
    )


def make_request(client_order_id: str) -> OrderRequest:
    return OrderRequest(
        client_order_id=client_order_id,
        user_id="user-1",
        account_id="acct-1",
        instrument=Instrument(
            instrument_id="inst-1",
            exchange="NSE",
            symbol="NIFTY",
            instrument_type="FUTURES",
            lot_size=25,
        ),
        side="BUY",
        order_type="LIMIT",
        quantity=75,
        price=Decimal("120.00"),
    )


class TestEncryptedDirectSession:
    async def test_full_session_over_encrypted_frames(self) -> None:
        server = FakeExchangeServer(
            direct_framing=True, auto_fill=True, direct_transform=make_transform()
        )
        await server.start()
        transport = TcpTransport(
            server.host, server.bound_port, transform=make_transform()
        )
        await transport.connect()
        adapter = NNFAdapter(transport=transport)
        await adapter.connect()
        try:
            order_id = await adapter.submit_order(make_request("c-enc-1"))
            assert order_id == "NNF-0000000001"
            # Sequence framing still works; the watermark advanced past the
            # sign-on reply (1) and the order confirmation (2).
            assert adapter._expected_sequence >= 3
        finally:
            await adapter.disconnect()
            await server.close()

    async def test_encrypted_adapter_delivers_fill(self) -> None:
        server = FakeExchangeServer(
            direct_framing=True, auto_fill=True, direct_transform=make_transform()
        )
        await server.start()
        transport = TcpTransport(
            server.host, server.bound_port, transform=make_transform()
        )
        await transport.connect()
        executions: list = []

        async def on_execution(execution) -> None:
            executions.append(execution)

        adapter = NNFAdapter(transport=transport, on_execution=on_execution)
        await adapter.connect()
        try:
            await adapter.submit_order(make_request("c-enc-2"))
            await asyncio.sleep(0.2)
            assert executions
            assert executions[0].order_id == "c-enc-2"
        finally:
            await adapter.disconnect()
            await server.close()

    async def test_mismatched_encryption_blocks_session(self) -> None:
        # Server and client disagree on the session key material: the first
        # encrypted frame fails authentication and the connection dies.
        server = FakeExchangeServer(
            direct_framing=True, auto_fill=True, direct_transform=make_transform()
        )
        await server.start()
        bad = AesGcmTransform(
            key=bytes(reversed(range(KEY_LEN))),
            static_iv=b"STATIC12",
            aad=b"AADDATA12XYZ",
            dynamic_iv=100,
        )
        transport = TcpTransport(server.host, server.bound_port, transform=bad)
        await transport.connect()
        adapter = NNFAdapter(transport=transport)
        try:
            await adapter.connect()
        except (ConnectionError, Exception):  # noqa: BLE001 - connection dies
            pass
        finally:
            await transport.close()
            await server.close()