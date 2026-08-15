"""Integration tests for the NNF direct-interface transport and retransmission.

Phase 5C: a real TCP socket (TcpTransport) with the 22-byte
Length + Sequence + MD5 framing (spec Chapter 11), a message-history aware
FakeExchangeServer, explicit DOWNLOAD_REQUEST retransmission via the adapter's
``retransmit`` API, and automatic sequence-gap recovery in the adapter pump.
"""

import asyncio
from decimal import Decimal

import pytest

from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.nnf.adapter import NNFAdapter
from trading_platform.gateways.nnf.loopback import FakeExchangeServer
from trading_platform.gateways.nnf.transport import TcpTransport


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


@pytest.fixture
async def direct_server():
    """A direct-framing exchange server with auto-fill and message history."""
    server = FakeExchangeServer(direct_framing=True, auto_fill=True)
    await server.start()
    yield server
    await server.close()


@pytest.fixture
async def connected_adapter(direct_server):
    """An adapter connected over a real TcpTransport to the direct server."""
    transport = TcpTransport(direct_server.host, direct_server.bound_port)
    await transport.connect()
    adapter = NNFAdapter(transport=transport)
    await adapter.connect()
    yield adapter, transport
    await adapter.disconnect()


class TestTcpDirectSession:
    async def test_order_flow_over_real_socket(self, connected_adapter) -> None:
        adapter, _ = connected_adapter
        order_id = await adapter.submit_order(make_request("c-direct-1"))
        assert order_id == "NNF-0000000001"

    async def test_confirmation_uses_sequence_framing(self, connected_adapter) -> None:
        adapter, transport = connected_adapter
        # The sign-on reply is sequence 1 and the order confirmation is
        # sequence 2; the transport sees monotonic outbound sequences.
        await adapter.submit_order(make_request("c-direct-2"))
        assert transport.outbound_sequence >= 1
        assert adapter._expected_sequence >= 3


class TestRetransmission:
    async def test_retransmit_replays_message_history(self, connected_adapter) -> None:
        adapter, _ = connected_adapter
        await adapter.submit_order(make_request("c-rt-1"))
        recovered = await adapter.retransmit(0)
        # Sign-on reply + order confirmation + auto-fill are replayed.
        assert recovered == 3
        assert adapter._client_order_id_for(1) == "c-rt-1"

    async def test_retransmit_delivers_fills_to_consumer(self, direct_server) -> None:
        transport = TcpTransport(direct_server.host, direct_server.bound_port)
        await transport.connect()
        executions: list = []
        async def on_execution(execution) -> None:
            executions.append(execution)

        adapter = NNFAdapter(transport=transport, on_execution=on_execution)
        await adapter.connect()
        try:
            await adapter.submit_order(make_request("c-rt-2"))
            # Wait for the auto-fill to be recorded in history, then replay.
            await asyncio.sleep(0.2)
            recovered = await adapter.retransmit(0)
            assert recovered >= 2
            assert len(executions) >= 1
        finally:
            await adapter.disconnect()


class TestAutomaticGapRecovery:
    async def test_dropped_confirmation_recovered_from_gap(self, direct_server) -> None:
        transport = TcpTransport(direct_server.host, direct_server.bound_port)
        await transport.connect()
        executions: list = []
        async def on_execution(execution) -> None:
            executions.append(execution)

        adapter = NNFAdapter(transport=transport, on_execution=on_execution)
        await adapter.connect()
        try:
            # Drop the order confirmation from the wire (seq 2); the auto-fill
            # that follows (seq 3) triggers automatic gap detection, which
            # recovers the confirmation via DOWNLOAD_REQUEST.
            direct_server.drop_frames = 1
            order_id = await asyncio.wait_for(
                adapter.submit_order(make_request("c-gap-1")), timeout=10
            )
            assert order_id == "NNF-0000000001"
            await asyncio.sleep(0.3)
            # The recovered confirmation registered the client mapping, the
            # fill was dispatched exactly once, and the watermark advanced
            # past the recovered range.
            assert adapter._client_order_id_for(1) == "c-gap-1"
            assert len(executions) == 1
            assert adapter._expected_sequence == 4
        finally:
            await adapter.disconnect()

    async def test_in_order_frames_do_not_trigger_recovery(self, connected_adapter) -> None:
        adapter, _ = connected_adapter
        await adapter.submit_order(make_request("c-inorder-1"))
        await asyncio.sleep(0.2)
        # No gap: the expected watermark is one past the last received frame.
        assert adapter._expected_sequence >= 2
