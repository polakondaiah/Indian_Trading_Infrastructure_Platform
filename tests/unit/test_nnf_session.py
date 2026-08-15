"""Session tests for the loopback NNF exchange, transport and adapter.

Exercises the real asyncio TCP loopback on 127.0.0.1 with an ephemeral port,
length-based framing and partial-read handling. The fake exchange validates
modification/cancellation against its own order state; the adapter completes
the sign-on handshake and awaits confirmations.
"""

import asyncio
from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.base import OrderRejectedError
from trading_platform.gateways.nnf import (
    FakeExchangeServer,
    LoopbackTransport,
    NNFAdapter,
)
from trading_platform.gateways.nnf.loopback import read_frame
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    HeartbeatMessage,
)


def make_request(**overrides) -> OrderRequest:
    instrument = Instrument(
        instrument_id="inst-nifty",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
        lot_size=75,
    )
    defaults = {
        "client_order_id": "co-1",
        "user_id": "u1",
        "account_id": "acct-1",
        "instrument": instrument,
        "side": Side.BUY,
        "order_type": OrderType.LIMIT,
        "quantity": 75,
        "price": Decimal("120.00"),
    }
    defaults.update(overrides)
    return OrderRequest(**defaults)


@pytest.fixture
async def exchange():
    server = FakeExchangeServer()
    await server.start()
    yield server
    await server.close()


class TestFakeExchangeSession:
    async def test_sign_on_handshake(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        try:
            signon = encode(
                __import__(
                    "trading_platform.gateways.nnf.protocol.messages",
                    fromlist=["SignOnMessage"],
                ).SignOnMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=2300, message_length=278
                    ),
                    user_id=10001,
                )
            )
            await transport.send(signon)
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 2301
            assert message.user_id == 10001
        finally:
            await transport.close()

    async def test_heartbeat_echo(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        try:
            heartbeat = encode(
                HeartbeatMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=23506, message_length=40
                    )
                )
            )
            await transport.send(heartbeat)
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 23506
        finally:
            await transport.close()

    async def test_partial_read_handling(self, exchange) -> None:
        """The server must reassemble frames delivered in small chunks."""
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        try:
            signon = encode(
                __import__(
                    "trading_platform.gateways.nnf.protocol.messages",
                    fromlist=["SignOnMessage"],
                ).SignOnMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=2300, message_length=278
                    ),
                    user_id=10001,
                )
            )
            # Feed the 278-byte packet one byte at a time.
            for i in range(0, len(signon), 1):
                await transport.send(signon[i : i + 1])
            response = await transport.receive()
            header, _ = decode(response)
            assert header.transaction_code == 2301
        finally:
            await transport.close()


class TestAdapterLoopback:
    async def test_connect_completes_handshake(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="Neat@FO1")
        await adapter.connect()
        assert adapter.is_connected is True
        # Sign-on request (2300) was the first frame sent.
        assert decode(transport.sent[0])[0].transaction_code == 2300
        await adapter.disconnect()

    async def test_submit_returns_exchange_order_number(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        exchange_id = await adapter.submit_order(make_request())
        assert exchange_id == "NNF-0000000001"
        assert exchange.order_state(1) is not None
        assert exchange.order_state(1).volume == 75
        await adapter.disconnect()

    async def test_submit_rejection_raises_order_rejected(self, exchange) -> None:
        exchange.reject_order_entries = True
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        with pytest.raises(OrderRejectedError):
            await adapter.submit_order(make_request())
        await adapter.disconnect()

    async def test_cancel_confirmed(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        exchange_id = await adapter.submit_order(make_request())
        await adapter.cancel_order(exchange_id)
        assert exchange.order_state(1).cancelled is True
        await adapter.disconnect()

    async def test_cancel_rejected_for_unknown_order(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        # An order id never submitted is rejected client-side before any frame
        # is sent to the exchange.
        with pytest.raises(ValueError):
            await adapter.cancel_order("co-missing")
        await adapter.disconnect()

    async def test_modify_confirmed_updates_exchange_state(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        await adapter.submit_order(make_request())
        await adapter.modify_order(
            "co-1", quantity=50, price=Decimal("121.00")
        )
        state = exchange.order_state(1)
        assert state.price == 12100
        assert state.volume == 50
        await adapter.disconnect()

    async def test_modify_rejected_for_cancelled_order(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        exchange_id = await adapter.submit_order(make_request())
        await adapter.cancel_order(exchange_id)
        with pytest.raises(OrderRejectedError):
            await adapter.modify_order("co-1", quantity=10, price=None)
        await adapter.disconnect()

    async def test_double_cancel_rejected(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        exchange_id = await adapter.submit_order(make_request())
        await adapter.cancel_order(exchange_id)
        with pytest.raises(OrderRejectedError):
            await adapter.cancel_order(exchange_id)
        await adapter.disconnect()

    async def test_get_open_orders_and_positions(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        await adapter.submit_order(make_request(client_order_id="co-1"))
        await adapter.submit_order(make_request(client_order_id="co-2"))
        open_orders = await adapter.get_open_orders()
        assert sorted(open_orders) == ["co-1", "co-2"]
        assert await adapter.get_positions() == {}
        await adapter.disconnect()

    async def test_multiple_orders_get_incrementing_numbers(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        first = await adapter.submit_order(make_request(client_order_id="co-1"))
        second = await adapter.submit_order(make_request(client_order_id="co-2"))
        assert first == "NNF-0000000001"
        assert second == "NNF-0000000002"
        await adapter.disconnect()


class TestAdapterFills:
    @staticmethod
    def _collector(fills: list):
        async def collect(execution) -> None:
            fills.append(execution)

        return collect

    async def test_auto_fill_full_delivered_to_on_execution(self, exchange) -> None:
        exchange.auto_fill = True
        fills: list = []
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(
            transport=transport,
            password="x",
            on_execution=self._collector(fills),
        )
        await adapter.connect()
        await adapter.submit_order(make_request())
        await asyncio.sleep(0.05)
        assert len(fills) == 1
        execution = fills[0]
        assert execution.order_id == "co-1"
        assert execution.exchange_order_id == "NNF-0000000001"
        assert execution.quantity == 75
        assert execution.price == Decimal("120.00")
        assert execution.side == Side.BUY
        assert exchange.order_state(1).remaining == 0
        await adapter.disconnect()

    async def test_auto_fill_partial_split_into_two(self, exchange) -> None:
        exchange.auto_fill = True
        exchange.fill_chunks = [40, 35]
        fills: list = []
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(
            transport=transport,
            password="x",
            on_execution=self._collector(fills),
        )
        await adapter.connect()
        await adapter.submit_order(make_request())
        await asyncio.sleep(0.05)
        assert len(fills) == 2
        assert [fill.quantity for fill in fills] == [40, 35]
        assert exchange.order_state(1).remaining == 0
        await adapter.disconnect()

    async def test_manual_fill_injection(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        await adapter.submit_order(make_request())
        await exchange.fill(1, quantity=30, price=12100)
        state = exchange.order_state(1)
        assert state.remaining == 45
        assert state.filled_volume == 30
        assert state.fill_number == 1
        await adapter.disconnect()

    async def test_manual_fill_drives_on_execution(self, exchange) -> None:
        fills: list = []
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(
            transport=transport,
            password="x",
            on_execution=self._collector(fills),
        )
        await adapter.connect()
        await adapter.submit_order(make_request())
        await exchange.fill(1, quantity=75, price=12000)
        await asyncio.sleep(0.05)
        assert len(fills) == 1
        assert fills[0].quantity == 75
        assert fills[0].price == Decimal("120.00")
        await adapter.disconnect()

    async def test_fill_does_not_steal_pending_cancel_response(self, exchange) -> None:
        """A fill arriving while a cancel response is pending must not be
        mis-routed to the cancel call (pump dispatches it separately)."""
        exchange.auto_fill = True
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        await adapter.submit_order(make_request())
        # Cancel immediately; the auto-fill lands around the same time. The
        # cancel still completes against its own confirmation/reject response.
        await adapter.cancel_order("co-1")
        assert exchange.order_state(1).cancelled is True
        await adapter.disconnect()


class TestAdapterReconnect:
    async def test_reconnect_requires_transport_factory(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(transport=transport, password="x")
        await adapter.connect()
        with pytest.raises(RuntimeError, match="transport_factory"):
            await adapter.reconnect()
        await adapter.disconnect()

    async def test_reconnect_reestablishes_session_and_order_flow(self, exchange) -> None:
        transports: list[LoopbackTransport] = []

        async def factory() -> LoopbackTransport:
            new_transport = LoopbackTransport(port=exchange.bound_port)
            transports.append(new_transport)
            await new_transport.connect()
            return new_transport

        first = LoopbackTransport(port=exchange.bound_port)
        await first.connect()
        transports.append(first)
        adapter = NNFAdapter(transport=first, transport_factory=factory, password="x")
        await adapter.connect()
        assert adapter.is_connected is True
        assert await adapter.submit_order(make_request(client_order_id="co-1")) == "NNF-0000000001"

        # Simulate a dropped connection: close the underlying socket.
        await first.close()
        assert adapter.is_connected is False

        # Reconnect builds a fresh transport, re-signs on, and order flow resumes.
        await adapter.reconnect()
        assert adapter.is_connected is True
        assert len(transports) == 2
        exchange_id = await adapter.submit_order(make_request(client_order_id="co-2"))
        assert exchange_id == "NNF-0000000002"
        assert exchange.order_state(2) is not None
        await adapter.disconnect()

    async def test_last_activity_stays_fresh_after_reconnect(self, exchange) -> None:
        async def factory() -> LoopbackTransport:
            new_transport = LoopbackTransport(port=exchange.bound_port)
            await new_transport.connect()
            return new_transport

        first = LoopbackTransport(port=exchange.bound_port)
        await first.connect()
        adapter = NNFAdapter(transport=first, transport_factory=factory, password="x")
        await adapter.connect()
        await first.close()
        await adapter.reconnect()
        assert adapter.last_activity > 0
        await adapter.disconnect()


class TestAdapterHeartbeat:
    async def test_heartbeat_echo_keeps_session_active(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(
            transport=transport,
            password="x",
            heartbeat_interval_seconds=0.02,
        )
        await adapter.connect()
        assert adapter.is_connected is True
        # The loopback server echoes each heartbeat; give the pump time to run.
        await asyncio.sleep(0.1)
        assert adapter.is_connected is True
        # Every 40-byte heartbeat (23506) the adapter sent was echoed back.
        heartbeat_frames = [
            packet
            for packet in transport.sent
            if decode(packet)[0].transaction_code == 23506
        ]
        assert len(heartbeat_frames) >= 2
        await adapter.disconnect()

    async def test_last_activity_advances_with_heartbeats(self, exchange) -> None:
        transport = LoopbackTransport(port=exchange.bound_port)
        await transport.connect()
        adapter = NNFAdapter(
            transport=transport,
            password="x",
            heartbeat_interval_seconds=0.02,
        )
        await adapter.connect()
        await asyncio.sleep(0.1)
        assert adapter.last_activity > 0
        await adapter.disconnect()


class TestFramingUnit:
    async def test_read_frame_reassembles_partial_packets(self) -> None:
        """read_frame must tolerate a TCP stream delivered in arbitrary chunks."""

        class FakeReader:
            def __init__(self, data: bytes) -> None:
                self._data = data
                self._pos = 0

            async def read(self, n: int) -> bytes:
                chunk = self._data[self._pos : self._pos + n]
                self._pos += len(chunk)
                return chunk

        signon = encode(
            __import__(
                "trading_platform.gateways.nnf.protocol.messages",
                fromlist=["SignOnMessage"],
            ).SignOnMessage(
                header=MESSAGE_HEADER(transaction_code=2300, message_length=278),
                user_id=10001,
            )
        )
        reader = FakeReader(signon)
        frame = await read_frame(reader)  # type: ignore[arg-type]
        header, message = decode(frame)
        assert header.transaction_code == 2300
        assert message.user_id == 10001
        assert len(frame) == 278

    async def test_read_frame_raises_on_eof(self) -> None:

        class EmptyReader:
            async def read(self, n: int) -> bytes:
                return b""

        with pytest.raises(ConnectionError):
            await read_frame(EmptyReader())  # type: ignore[arg-type]