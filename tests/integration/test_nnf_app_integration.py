"""App-level integration: the loopback NNF gateway wired into the live app.

Runs the real FastAPI app with ``TRADING_GATEWAY_BACKEND=nnf_loopback`` and
proves the full path: REST order submission -> NNF sign-on/session -> NNF
adapter -> loopback transport -> FakeExchangeServer -> order confirmation ->
unsolicited 2222 TRADE_CONFIRMATION -> OMS execution handling -> FILLED ->
persisted trade -> updated position -> WebSocket OrderFilled event.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from trading_platform.api.context import get_context, reset_context
from trading_platform.application.services import build_context
from trading_platform.config import Settings, settings
from trading_platform.main import app


@pytest.fixture
def nnf_app():
    """Run the app with the loopback NNF gateway as the execution backend."""
    settings.gateway_backend = "nnf_loopback"
    reset_context()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_context()
        settings.gateway_backend = "paper"


@pytest.fixture
def paper_app():
    reset_context()
    try:
        build_context(Settings(partial_fill_probability=0.0, market_price="100", sim_seed=1))
        with TestClient(app) as client:
            yield client
    finally:
        reset_context()


def make_order_payload() -> dict:
    return {
        "client_order_id": "co-nnf-1",
        "user_id": "user-1",
        "account_id": "acct-1",
        "instrument": {
            "instrument_id": "inst-1",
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


def _await_terminal(client: TestClient, order_id: str, tries: int = 200) -> dict:
    for _ in range(tries):
        body = client.get(f"/api/orders/{order_id}").json()
        if body["status"] in ("FILLED", "CANCELLED", "REJECTED"):
            return body
        asyncio.run(asyncio.sleep(0.01))
    raise AssertionError(f"order {order_id} never reached terminal state")


class TestDefaultBackend:
    def test_paper_remains_the_default_backend(self) -> None:
        assert Settings().gateway_backend == "paper"

    def test_paper_gateway_still_works(self, paper_app: TestClient) -> None:
        created = paper_app.post("/api/orders", json=make_order_payload()).json()
        assert created["accepted"] is True
        body = _await_terminal(paper_app, created["order_id"])
        assert body["status"] == "FILLED"


class TestNNFAppLifecycle:
    def test_rest_order_flows_to_filled_over_nnf(self, nnf_app: TestClient) -> None:
        created = nnf_app.post("/api/orders", json=make_order_payload()).json()
        assert created["accepted"] is True
        assert created["status"] == "VALIDATED"

        body = _await_terminal(nnf_app, created["order_id"])
        assert body["status"] == "FILLED"
        assert body["filled_quantity"] == 75
        assert body["remaining_quantity"] == 0
        assert body["average_fill_price"] == "120"
        assert body["exchange_order_id"] == "NNF-0000000001"

    def test_fill_persists_trade_and_updates_position(self, nnf_app: TestClient) -> None:
        created = nnf_app.post("/api/orders", json=make_order_payload()).json()
        _await_terminal(nnf_app, created["order_id"])

        trades = nnf_app.get("/api/trades").json()
        assert len(trades) == 1
        assert trades[0]["order_id"] == created["order_id"]
        assert trades[0]["quantity"] == 75
        assert trades[0]["price"] == "120"

        positions = nnf_app.get("/api/positions").json()
        assert len(positions) == 1
        assert positions[0]["quantity"] == 75
        assert positions[0]["average_cost"] == "120"

    def test_ws_receives_position_updated(self, nnf_app: TestClient) -> None:
        with nnf_app.websocket_connect("/ws/positions") as websocket:
            created = nnf_app.post("/api/orders", json=make_order_payload()).json()
            assert created["accepted"] is True
            # The OMS publishes PositionUpdated (via the position engine) as
            # soon as the fill applies; the loopback fill drives it.
            for _ in range(200):
                message = websocket.receive_json()
                if message["event_type"] == "PositionUpdated":
                    assert message["quantity"] == 75
                    return
            raise AssertionError("PositionUpdated never observed")


class TestNNFResourceShutdown:
    def test_nnf_resources_shutdown_after_lifespan(self) -> None:
        settings.gateway_backend = "nnf_loopback"
        reset_context()
        adapter = None
        server = None
        try:
            with TestClient(app) as client:
                ctx = get_context()
                adapter = ctx.extra["nnf_adapter"]
                server = ctx.extra["nnf_server"]
                assert adapter.is_connected is True
                # Prove the wiring really uses the NNF session.
                created = client.post("/api/orders", json=make_order_payload()).json()
                _await_terminal(client, created["order_id"])
        finally:
            reset_context()
            settings.gateway_backend = "paper"

        # After the lifespan exits, the adapter is signed off and the
        # exchange server is stopped (no background task outlives the app).
        assert adapter is not None
        assert server is not None
        assert adapter.is_connected is False
        with pytest.raises(RuntimeError):
            _ = server.bound_port
