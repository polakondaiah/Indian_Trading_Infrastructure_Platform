"""Session management for execution gateways.

FIX-style session lifecycle applied to any :class:`ExecutionGateway`: a
:class:`SessionManager` owns one active gateway, keeps it alive with
heartbeat-driven liveness checks, and automatically reconnects with exponential
backoff when the underlying connection drops. State transitions are exposed
through an optional callback so terminals and supervisors can react.

Reconnection semantics:

- On startup (and after every disconnect) the manager builds a fresh gateway
  from ``session_factory``.
- While connected, liveness is probed every ``check_interval_seconds`` using
  the gateway's ``last_activity`` timestamp (when available) and its
  ``is_connected`` flag.
- When the connection is lost the manager enters RECONNECTING and either calls
  the gateway's own ``reconnect()`` (preferred: lets a protocol adapter re-sign
  on and recover missed messages) or rebuilds the gateway from the factory.
- After ``max_attempts`` consecutive failures the session is marked FAILED and
  the manager keeps retrying with backoff until stopped.

The manager implements :class:`ExecutionGateway` itself and forwards every call
to the active gateway, so it can be dropped into the composition root or an
:class:`~.OrderRouter` without changing the OMS.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal

from trading_platform.domain.models import Execution, OrderRequest
from trading_platform.gateways.base import ExecutionGateway


class SessionState:
    """Lifecycle states of a managed session."""

    STOPPED = "STOPPED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    RECONNECTING = "RECONNECTING"
    DISCONNECTED = "DISCONNECTED"
    FAILED = "FAILED"


#: Called with (previous_state, new_state) whenever the session state changes.
StateChangeCallback = Callable[[str, str], None]

#: Builds a fresh, connected execution gateway.
SessionFactory = Callable[[], Awaitable[ExecutionGateway]]

#: Receives unsolicited executions (fills) from the active gateway.
ExecutionHandler = Callable[[Execution], Awaitable[object]]


@dataclass
class SessionPolicy:
    """Tuning knobs for the session manager's reconnect loop."""

    #: How often to probe liveness while connected.
    check_interval_seconds: float = 0.2
    #: A gateway is considered dead when no activity was seen for this long.
    heartbeat_timeout_seconds: float = 2.0
    #: Consecutive failed reconnect attempts before the session is FAILED.
    max_attempts: int = 5
    #: Base delay for exponential backoff between reconnect attempts.
    backoff_base_seconds: float = 0.05
    #: Upper bound on the backoff delay.
    backoff_max_seconds: float = 1.0


class SessionError(Exception):
    """Raised when an operation is attempted while no session is active."""


class SessionManager(ExecutionGateway):
    """Keeps a single gateway connected, reconnecting it automatically.

    Delegates all :class:`ExecutionGateway` calls to the active gateway. If the
    active gateway exposes ``reconnect()`` that method is used to re-establish
    the session (letting protocol adapters re-sign on and recover missed
    messages); otherwise a fresh gateway is built from ``session_factory``.
    """

    def __init__(
        self,
        session_factory: SessionFactory,
        policy: SessionPolicy | None = None,
        on_state_change: StateChangeCallback | None = None,
    ) -> None:
        self._factory = session_factory
        self._policy = policy or SessionPolicy()
        self._on_state_change = on_state_change
        self._active: ExecutionGateway | None = None
        self._state = SessionState.STOPPED
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._reconnect_count = 0
        self._execution_handler: ExecutionHandler | None = None

    # ------------------------------------------------------------ lifecycle

    @property
    def state(self) -> str:
        return self._state

    @property
    def reconnect_count(self) -> int:
        return self._reconnect_count

    @property
    def is_connected(self) -> bool:
        active = self._active
        if active is None:
            return False
        return getattr(active, "is_connected", True) and self._state == SessionState.CONNECTED

    async def start(self) -> None:
        """Begin managing the session (connects on first tick)."""
        self._stop.clear()
        self._set_state(SessionState.CONNECTING)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        """Stop the supervisor and disconnect the active gateway."""
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        active = self._active
        if active is not None:
            disconnect = getattr(active, "disconnect", None)
            if disconnect is not None:
                with contextlib.suppress(Exception):
                    await disconnect()
        self._active = None
        self._set_state(SessionState.STOPPED)

    # ------------------------------------------------------------ execution

    def set_execution_handler(
        self, handler: ExecutionHandler
    ) -> None:
        """Register the execution callback and forward it to the active gateway.

        The handler is remembered so it can be re-applied to a freshly built
        gateway after a reconnect.
        """
        self._execution_handler = handler
        active = self._active
        if active is not None:
            set_handler = getattr(active, "set_execution_handler", None)
            if set_handler is not None:
                set_handler(handler)

    async def submit_order(self, request: OrderRequest) -> str:
        gateway = self._require_active()
        return await gateway.submit_order(request)

    async def cancel_order(self, order_id: str) -> None:
        gateway = self._require_active()
        await gateway.cancel_order(order_id)

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        gateway = self._require_active()
        await gateway.modify_order(order_id, quantity=quantity, price=price)

    async def get_open_orders(self) -> list[str]:
        gateway = self._require_active()
        return await gateway.get_open_orders()

    async def get_positions(self) -> dict[str, int]:
        gateway = self._require_active()
        return await gateway.get_positions()

    # ---------------------------------------------------------------- pump

    async def _run(self) -> None:
        try:
            while not self._stop.is_set():
                if self._active is None:
                    await self._connect_once()
                elif self._state == SessionState.CONNECTED and not self._alive():
                    await self._reconnect()
                await asyncio.sleep(self._policy.check_interval_seconds)
        except asyncio.CancelledError:
            pass

    def _alive(self) -> bool:
        active = self._active
        if active is None:
            return False
        if not getattr(active, "is_connected", True):
            return False
        last_activity = getattr(active, "last_activity", None)
        if last_activity is None:
            return True  # gateway does not report activity; trust is_connected
        return time.monotonic() - last_activity <= self._policy.heartbeat_timeout_seconds

    async def _connect_once(self) -> None:
        self._set_state(SessionState.CONNECTING)
        try:
            self._active = await self._factory()
            self._apply_execution_handler(self._active)
            self._set_state(SessionState.CONNECTED)
        except BaseException:
            self._active = None
            self._set_state(SessionState.DISCONNECTED)

    async def _reconnect(self) -> None:
        self._set_state(SessionState.RECONNECTING)
        self._reconnect_count += 1
        attempt = 0
        while not self._stop.is_set():
            attempt += 1
            try:
                active = self._active
                if active is not None and hasattr(active, "reconnect"):
                    await active.reconnect()
                else:
                    self._active = await self._factory()
                    self._apply_execution_handler(self._active)
                self._set_state(SessionState.CONNECTED)
                return
            except BaseException:
                self._active = None
                if attempt >= self._policy.max_attempts:
                    self._set_state(SessionState.FAILED)
                    await self._sleep_backoff(attempt)
                    return
                await self._sleep_backoff(attempt)
        # Stop was requested during the reconnect loop.
        self._set_state(SessionState.DISCONNECTED)

    def _apply_execution_handler(self, gateway: ExecutionGateway) -> None:
        """Forward any registered execution handler to a (new) active gateway."""
        if self._execution_handler is None:
            return
        set_handler = getattr(gateway, "set_execution_handler", None)
        if set_handler is not None:
            set_handler(self._execution_handler)

    async def _sleep_backoff(self, attempt: int) -> None:
        delay = min(
            self._policy.backoff_base_seconds * (2 ** (attempt - 1)),
            self._policy.backoff_max_seconds,
        )
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise

    def _require_active(self) -> ExecutionGateway:
        if self._active is None or self._state != SessionState.CONNECTED:
            raise SessionError(f"no active session (state={self._state})")
        return self._active

    def _set_state(self, new_state: str) -> None:
        if new_state == self._state:
            return
        previous = self._state
        self._state = new_state
        if self._on_state_change is not None:
            with contextlib.suppress(Exception):
                self._on_state_change(previous, new_state)
