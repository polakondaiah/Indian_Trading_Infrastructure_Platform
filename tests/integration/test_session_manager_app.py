"""App-level integration: SessionManager auto-reconnects the NNF adapter.

Runs the real FastAPI app with ``TRADING_GATEWAY_BACKEND=nnf_router`` and
``TRADING_NNF_SESSION_MANAGER=true``: the composer wraps the loopback NNF
adapter in a SessionManager. After a dropped socket the manager detects the
dead session, calls the adapter's ``reconnect()`` (fresh transport, re-sign-on),
and order flow resumes without restarting the app.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from trading_platform.api.context import get_context, reset_context
from trading_platform.config import settings
from trading_platform.gateways.session import SessionManager
from trading_platform.main import app


@pytest.fixture
def session_app():
    """Run the app with the NNF adapter wrapped in a SessionManager."""
    settings.gateway_backend = "nnf_router"
    settings.nnf_session_manager = True
    settings.nnf_heartbeat_interval_seconds = 0.1
    settings.partial_fill_probability = 0.0
    reset_context()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_context()
        settings.gateway_backend = "paper"
        settings.nnf_session_manager = False
        settings.nnf_heartbeat_interval_seconds = 1.0


def make_order_payload(client_order_id: str = "co-sess-1") -> dict:
    return {
        "client_order_id": client_order_id,
        "user_id": "user-1",
        "account_id": "acct-1",
        "instrument": {
            "instrument_id": "inst-nse",
            "exchange": "NSE",
            "symbol": "NIFTY",
            "instrument_type": "FUTURES",
            "lot_size": 25,
        },
        "side": "BUY",
        "order_type": "LIMIT",
        "quantity": 75,
        "price": "120.00",
    }


def _await_terminal(client: TestClient, order_id: str, tries: int = 300) -> dict:
    for _ in range(tries):
        body = client.get(f"/api/orders/{order_id}").json()
        if body["status"] in ("FILLED", "CANCELLED", "REJECTED"):
            return body
        asyncio.run(asyncio.sleep(0.01))
    raise AssertionError(f"order {order_id} never reached terminal state")


def _wait_until(predicate, timeout: float = 5.0) -> None:
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        asyncio.run(asyncio.sleep(0.02))
    raise AssertionError("condition not met within timeout")


class TestSessionManagerWiring:
    def test_context_exposes_session_manager(self, session_app: TestClient) -> None:
        manager = get_context().extra["nnf_session_manager"]
        assert isinstance(manager, SessionManager)
        assert manager.is_connected is True

    def test_orders_flow_through_session_manager(self, session_app: TestClient) -> None:
        created = session_app.post("/api/orders", json=make_order_payload()).json()
        assert created["accepted"] is True
        body = _await_terminal(session_app, created["order_id"])
        assert body["status"] == "FILLED"
        assert body["exchange_order_id"] == "NNF-0000000001"

    def test_dropped_connection_auto_reconnects(self, session_app: TestClient) -> None:
        ctx = get_context()
        manager = ctx.extra["nnf_session_manager"]
        adapter = ctx.extra["nnf_adapter"]
        transport = ctx.extra["nnf_transport"]
        assert manager.is_connected is True

        # Fill one order before the drop.
        created = session_app.post("/api/orders", json=make_order_payload()).json()
        _await_terminal(session_app, created["order_id"])

        # Drop the underlying socket and wait for the manager to reconnect.
        asyncio.run(transport.close())
        _wait_until(lambda: not adapter.is_connected, timeout=2.0)
        assert adapter.is_connected is False
        assert manager.is_connected is False

        _wait_until(lambda: manager.is_connected)
        assert manager.reconnect_count >= 1

        # Order flow resumes on the re-established session (new exchange number).
        created = session_app.post(
            "/api/orders", json=make_order_payload(client_order_id="co-sess-2")
        ).json()
        assert created["accepted"] is True
        body = _await_terminal(session_app, created["order_id"])
        assert body["status"] == "FILLED"
        assert body["exchange_order_id"] == "NNF-0000000002"
