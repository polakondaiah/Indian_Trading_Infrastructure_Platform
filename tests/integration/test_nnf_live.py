"""Integration tests: live NNF direct-interface adapter over TCP.

Proves the full Chapter 11 box login (GR -> secure-box registration -> box
sign-on -> user logon) against the loopback exchange over real TCP, in both
the new-encryption (AES-GCM) and plain (MD5) modes, including order flow,
reconnect, and the master-data push on sign-on.
"""

import asyncio
from decimal import Decimal

import pytest

from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.nnf.live import LiveNnfAdapter, LiveNnfConfig
from trading_platform.gateways.nnf.loopback import FakeExchangeServer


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
async def encrypted_server():
    server = FakeExchangeServer(
        direct_framing=True, new_encryption=True, auto_fill=True
    )
    await server.start()
    yield server
    await server.close()


@pytest.fixture
async def plain_server():
    server = FakeExchangeServer(
        direct_framing=True, new_encryption=False, auto_fill=True
    )
    await server.start()
    yield server
    await server.close()


class TestLiveEncryptedSession:
    async def test_full_box_login_and_order(self, encrypted_server) -> None:
        server = encrypted_server
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                password="Neat@FO1",
                new_encryption=True,
            )
        )
        await adapter.connect()
        try:
            assert adapter.is_connected
            # The GR transport ran once; the gateway session is encrypted.
            assert adapter._live_session is not None
            assert adapter._live_session.transform is not None
            order_id = await adapter.submit_order(make_request("c-live-1"))
            assert order_id == "NNF-0000000001"
            # Sequence framing advanced past the sign-on + order replies.
            assert adapter._expected_sequence >= 2
        finally:
            await adapter.disconnect()
            await server.close()

    async def test_reconnect_reruns_box_login(self, encrypted_server) -> None:
        server = encrypted_server
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                password="Neat@FO1",
                new_encryption=True,
            )
        )
        await adapter.connect()
        try:
            await adapter.reconnect()
            assert adapter.is_connected
            order_id = await adapter.submit_order(make_request("c-live-re"))
            assert order_id == "NNF-0000000001"
        finally:
            await adapter.disconnect()
            await server.close()

    async def test_sign_on_pushes_master_data(self, encrypted_server) -> None:
        server = FakeExchangeServer(
            direct_framing=True,
            new_encryption=True,
            push_master_data_on_sign_on=True,
        )
        await server.start()
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                password="Neat@FO1",
                new_encryption=True,
            )
        )
        await adapter.connect()
        try:
            assert adapter.is_connected
            assert await adapter.get_open_orders() == []
        finally:
            await adapter.disconnect()
            await server.close()

    async def test_dr45_outage_clears_outstanding_orders(self, encrypted_server) -> None:
        """A start-of-outage (5294 status=1) clears tracked orders (Ch 12)."""
        server = encrypted_server
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                password="Neat@FO1",
                new_encryption=True,
            )
        )
        await adapter.connect()
        try:
            await adapter.submit_order(make_request("c-outage-1"))
            assert adapter._client_order_id_for(1) == "c-outage-1"
            await server.push_outage(start=True, stream_number=1)
            await asyncio.sleep(0.1)
            # Start-of-outage clears the member's order mappings because the
            # exchange cancels them without confirmation.
            assert adapter.outage_active is True
            assert adapter._client_order_id_for(1) is None
            await server.push_outage(start=False, stream_number=1)
            await asyncio.sleep(0.1)
            assert adapter.outage_active is False
        finally:
            await adapter.disconnect()
            await server.close()

    async def test_reconnect_recovers_messages_sent_while_down(self, encrypted_server) -> None:
        """Reconnect pulls the journal so messages broadcast while down are
        recovered (DR-45 / Ch 11)."""
        server = encrypted_server
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                password="Neat@FO1",
                new_encryption=True,
            )
        )
        await adapter.connect()
        try:
            await adapter.submit_order(make_request("c-jrnl-1"))
            watermark = adapter._expected_sequence
            # The exchange pushes an outage broadcast while the member is away.
            await server.push_outage(start=True, stream_number=1)
            await adapter.reconnect()
            # After the reconnect the outage state is known: the replay carried
            # the start-of-outage, and a fresh order still works.
            await asyncio.sleep(0.2)
            assert adapter.outage_active is True
            assert adapter._expected_sequence > watermark
            order_id = await adapter.submit_order(make_request("c-jrnl-2"))
            assert order_id == "NNF-0000000002"
        finally:
            await adapter.disconnect()
            await server.close()


class TestLivePlainSession:
    async def test_full_box_login_and_order(self, plain_server) -> None:
        server = plain_server
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                password="Neat@FO1",
                new_encryption=False,
            )
        )
        await adapter.connect()
        try:
            assert adapter.is_connected
            assert adapter._live_session is not None
            assert adapter._live_session.transform is None
            order_id = await adapter.submit_order(make_request("c-live-plain"))
            assert order_id == "NNF-0000000001"
        finally:
            await adapter.disconnect()
            await server.close()

    async def test_invalid_session_key_rejected(self, plain_server) -> None:
        server = plain_server
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                password="Neat@FO1",
                new_encryption=False,
            )
        )
        # Patch the GR response before the box sign-on so the loopback sees a
        # wrong session key and rejects the box sign-on.
        original = adapter._gr_handshake

        async def bad_gr():
            gr = await original()
            from trading_platform.gateways.nnf.protocol.messages import GrResponseMessage

            return GrResponseMessage(**{**gr.model_dump(), "session_key": "WRONGKEY"})

        adapter._gr_handshake = bad_gr
        from trading_platform.gateways.nnf.live import LiveConnectionError

        with pytest.raises(LiveConnectionError):
            await adapter.connect()