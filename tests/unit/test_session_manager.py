"""Unit tests for the session manager's lifecycle and reconnect loop."""

import asyncio
import time
from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.base import ExecutionGateway
from trading_platform.gateways.session import (
    SessionError,
    SessionManager,
    SessionPolicy,
    SessionState,
)


class FlakyGateway(ExecutionGateway):
    """A gateway that drops its connection after a configurable number of calls."""

    def __init__(self, *, connect_attempts: int = 0) -> None:
        self.name = f"gw-{connect_attempts}"
        self._calls_before_drop = connect_attempts
        self._calls = 0
        self._connected = True
        self.last_activity = time.monotonic()
        self.disconnected = False
        self.reconnect_called = False

    async def _bump(self) -> None:
        self._calls += 1
        self.last_activity = time.monotonic()
        if self._calls_before_drop is not None and self._calls > self._calls_before_drop:
            self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def submit_order(self, request: OrderRequest) -> str:
        await self._bump()
        return "X-1"

    async def cancel_order(self, order_id: str) -> None:
        await self._bump()

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        await self._bump()

    async def get_open_orders(self) -> list[str]:
        await self._bump()
        return []

    async def get_positions(self) -> dict[str, int]:
        await self._bump()
        return {}

    async def disconnect(self) -> None:
        self.disconnected = True
        self._connected = False

    async def reconnect(self) -> None:
        self.reconnect_called = True
        self._connected = True


def make_request() -> OrderRequest:
    return OrderRequest(
        account_id="acct-1",
        user_id="u1",
        instrument=Instrument(
            instrument_id="inst-1",
            exchange=Exchange.NSE,
            symbol="NIFTY",
            instrument_type=InstrumentType.FUTURES,
        ),
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=10,
    )


def make_flaky_factory(drop_after: int = 0):
    """Return a factory that always yields a fresh FlakyGateway."""
    created: list[FlakyGateway] = []

    async def factory() -> FlakyGateway:
        gw = FlakyGateway(connect_attempts=drop_after)
        created.append(gw)
        return gw

    return factory, created


async def wait_for(predicate, timeout: float = 2.0) -> None:
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not met within timeout")


class TestConnect:
    async def test_start_connects_and_reaches_connected(self) -> None:
        factory, created = make_flaky_factory()
        manager = SessionManager(factory)
        await manager.start()
        await wait_for(lambda: manager.state == SessionState.CONNECTED)
        assert manager.is_connected is True
        assert len(created) == 1
        await manager.stop()

    async def test_failed_factory_stays_disconnected(self) -> None:
        async def factory() -> ExecutionGateway:
            raise ConnectionError("exchange down")

        manager = SessionManager(factory)
        await manager.start()
        await wait_for(lambda: manager.state in (SessionState.DISCONNECTED, SessionState.FAILED))
        assert manager.is_connected is False
        with pytest.raises(SessionError):
            await manager.submit_order(make_request())
        await manager.stop()


class TestReconnect:
    async def test_dropped_connection_triggers_reconnect(self) -> None:
        created: list[FlakyGateway] = []

        async def factory() -> FlakyGateway:
            # First gateway drops after 2 operations; replacements stay up.
            drop_after = 1 if not created else None
            gw = FlakyGateway(connect_attempts=drop_after)
            created.append(gw)
            return gw

        manager = SessionManager(factory, policy=SessionPolicy(check_interval_seconds=0.01))
        await manager.start()
        await wait_for(lambda: manager.state == SessionState.CONNECTED)
        assert manager._active is created[0]

        # First operation is fine; the second drops the connection.
        await manager.submit_order(make_request())
        await manager.submit_order(make_request())
        await wait_for(lambda: manager.reconnect_count >= 1)
        await wait_for(lambda: manager.state == SessionState.CONNECTED)
        assert manager.is_connected is True
        # Reused the same gateway via reconnect(), not rebuilt from the factory.
        assert created[0].reconnect_called is True
        assert len(created) == 1
        await manager.stop()

    async def test_reconnect_uses_gateway_reconnect_method(self) -> None:
        created: list[FlakyGateway] = []

        async def factory() -> FlakyGateway:
            gw = FlakyGateway(connect_attempts=1 if not created else None)
            created.append(gw)
            return gw

        manager = SessionManager(factory, policy=SessionPolicy(check_interval_seconds=0.01))
        await manager.start()
        await wait_for(lambda: manager.state == SessionState.CONNECTED)
        await manager.submit_order(make_request())
        await manager.submit_order(make_request())
        await wait_for(lambda: manager.reconnect_count >= 1)
        await wait_for(lambda: manager.state == SessionState.CONNECTED)
        # reconnect() was called on the active gateway (preferred path).
        assert created[0].reconnect_called is True
        assert len(created) == 1
        await manager.stop()

    async def test_state_change_callbacks_fire(self) -> None:
        transitions: list[tuple[str, str]] = []
        factory, _created = make_flaky_factory()
        manager = SessionManager(
            factory,
            on_state_change=lambda prev, new: transitions.append((prev, new)),
        )
        await manager.start()
        await wait_for(lambda: manager.state == SessionState.CONNECTED)
        await manager.stop()
        assert ("CONNECTING", "CONNECTED") in transitions
        assert transitions[-1] == ("CONNECTED", "STOPPED")


class TestDelegation:
    async def test_calls_forward_to_active_gateway(self) -> None:
        gw = FlakyGateway(connect_attempts=None)

        async def factory() -> FlakyGateway:
            return gw

        manager = SessionManager(factory)
        await manager.start()
        await wait_for(lambda: manager.state == SessionState.CONNECTED)
        order_id = await manager.submit_order(make_request())
        assert order_id == "X-1"
        assert gw._calls == 1
        await manager.stop()

    async def test_calls_raise_when_not_connected(self) -> None:
        async def factory() -> ExecutionGateway:
            raise ConnectionError("down")

        manager = SessionManager(factory)
        await manager.start()
        await wait_for(lambda: manager.state != SessionState.CONNECTED)
        with pytest.raises(SessionError):
            await manager.submit_order(make_request())
        await manager.stop()

    async def test_stop_disconnects_active_gateway(self) -> None:
        gw = FlakyGateway(connect_attempts=None)

        async def factory() -> FlakyGateway:
            return gw

        manager = SessionManager(factory)
        await manager.start()
        await wait_for(lambda: manager.state == SessionState.CONNECTED)
        await manager.stop()
        assert gw.disconnected is True
        assert manager.state == SessionState.STOPPED
