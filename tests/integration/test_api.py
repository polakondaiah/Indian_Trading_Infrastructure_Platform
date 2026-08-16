"""API integration tests: REST + WebSocket against the FastAPI app."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from trading_platform.application.services import build_context
from trading_platform.config import Settings
from trading_platform.main import app


@pytest.fixture
def client():
    build_context(Settings(partial_fill_probability=0.0, market_price="100", sim_seed=1))
    with TestClient(app) as test_client:
        yield test_client


def make_order_payload() -> dict:
    return {
        "client_order_id": "co-api-1",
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
        "order_type": "MARKET",
        "quantity": 100,
        "price": None,
    }


class TestOrdersAPI:
    def test_health(self, client: TestClient) -> None:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_create_order(self, client: TestClient) -> None:
        resp = client.post("/api/orders", json=make_order_payload())
        assert resp.status_code == 200
        body = resp.json()
        assert body["accepted"] is True
        assert body["status"] == "VALIDATED"

    def test_get_order(self, client: TestClient) -> None:
        created = client.post("/api/orders", json=make_order_payload()).json()
        resp = client.get(f"/api/orders/{created['order_id']}")
        assert resp.status_code == 200
        assert resp.json()["order_id"] == created["order_id"]

    def test_get_missing_order_404(self, client: TestClient) -> None:
        resp = client.get("/api/orders/does-not-exist")
        assert resp.status_code == 404

    def test_order_events(self, client: TestClient) -> None:
        created = client.post("/api/orders", json=make_order_payload()).json()
        resp = client.get(f"/api/orders/{created['order_id']}/events")
        assert resp.status_code == 200
        event_types = [e["event_type"] for e in resp.json()]
        assert event_types[:3] == [
            "OrderCreated",
            "OrderValidationStarted",
            "OrderValidated",
        ]
        # Auto-send drives the order through SENT/ACKNOWLEDGED and into fills.
        assert "OrderSent" in event_types
        assert "OrderAcknowledged" in event_types

    def test_cancel_order(self, client: TestClient) -> None:
        payload = make_order_payload()
        payload["order_type"] = "LIMIT"
        payload["price"] = "50"
        created = client.post("/api/orders", json=payload).json()
        resp = client.post(f"/api/orders/{created['order_id']}/cancel")
        assert resp.status_code == 200
        assert resp.json()["status"] == "CANCELLED"


class TestMarketData:
    def test_positions_after_order(self, client: TestClient) -> None:
        created = client.post("/api/orders", json=make_order_payload()).json()
        order_id = created["order_id"]
        # The paper gateway fills in background; wait for terminal state.
        _await_terminal(client, order_id)
        positions = client.get("/api/positions").json()
        assert len(positions) == 1
        assert positions[0]["quantity"] == 100
        assert positions[0]["average_cost"] == "100"

    def test_trades_after_order(self, client: TestClient) -> None:
        created = client.post("/api/orders", json=make_order_payload()).json()
        _await_terminal(client, created["order_id"])
        trades = client.get("/api/trades").json()
        assert len(trades) == 1
        assert trades[0]["quantity"] == 100


class TestExecutionsAPI:
    def test_create_twap_execution(self, client: TestClient) -> None:
        payload = {
            "execution_id": "exec-1",
            "user_id": "user-1",
            "account_id": "acct-1",
            "instrument": {
                "instrument_id": "inst-1",
                "exchange": "NSE",
                "symbol": "NIFTY",
                "instrument_type": "FUTURES",
            },
            "side": "BUY",
            "target_quantity": 100,
            "algorithm": "TWAP",
            "slice_count": 5,
            "order_type": "MARKET",
        }
        resp = client.post("/api/executions", json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "COMPLETED"
        assert body["executed_quantity"] == 100

    def test_get_execution_not_found(self, client: TestClient) -> None:
        resp = client.get("/api/executions/nope")
        assert resp.status_code == 404

    def test_list_executions(self, client: TestClient) -> None:
        payload = {
            "execution_id": "exec-list-1",
            "user_id": "user-1",
            "account_id": "acct-1",
            "instrument": {
                "instrument_id": "inst-1",
                "exchange": "NSE",
                "symbol": "NIFTY",
                "instrument_type": "FUTURES",
            },
            "side": "BUY",
            "target_quantity": 50,
            "algorithm": "VWAP",
            "slice_count": 5,
            "order_type": "MARKET",
        }
        client.post("/api/executions", json=payload)
        executions = client.get("/api/executions").json()
        assert len(executions) == 1
        body = executions[0]
        assert body["execution_id"] == "exec-list-1"
        assert body["status"] == "COMPLETED"
        assert body["executed_quantity"] == 50


class TestObservability:
    def test_portfolio_summary(self, client: TestClient) -> None:
        created = client.post("/api/orders", json=make_order_payload()).json()
        _await_terminal(client, created["order_id"])
        portfolio = client.get("/api/portfolio").json()
        assert portfolio["position_count"] == 1
        assert portfolio["positions"][0]["symbol"] == "NIFTY"
        assert portfolio["total_unrealized_pnl"] == "0"
        assert portfolio["total_realized_pnl"] == "0"

    def test_portfolio_empty(self, client: TestClient) -> None:
        portfolio = client.get("/api/portfolio").json()
        assert portfolio["position_count"] == 0
        assert portfolio["positions"] == []
        assert portfolio["account_id"] is None

    def test_metrics(self, client: TestClient) -> None:
        created = client.post("/api/orders", json=make_order_payload()).json()
        _await_terminal(client, created["order_id"])
        metrics = client.get("/api/metrics").json()
        assert metrics["total_orders"] == 1
        assert metrics["filled_orders"] == 1
        assert metrics["open_orders"] == 0
        assert metrics["trades"] == 1
        assert metrics["filled_quantity"] == 100
        assert metrics["traded_notional"] == "10000"

    def test_health_details(self, client: TestClient) -> None:
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["gateway_backend"] == "paper"
        assert body["gateway_connected"] is True
        assert body["open_orders"] == 0


class TestWebSocket:
    def test_ws_orders_receives_order_events(self, client: TestClient) -> None:
        with client.websocket_connect("/ws/orders") as websocket:
            client.post("/api/orders", json=make_order_payload())
            message = websocket.receive_json()
            assert message["event_type"] == "OrderCreated"

    def test_ws_invalid_topic_rejected(self, client: TestClient) -> None:
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect("/ws/not-a-topic") as websocket,
        ):
            websocket.receive_text()


def _await_terminal(client: TestClient, order_id: str, tries: int = 100) -> None:
    for _ in range(tries):
        body = client.get(f"/api/orders/{order_id}").json()
        if body["status"] in ("FILLED", "CANCELLED", "REJECTED"):
            return
        asyncio.run(asyncio.sleep(0.01))
    raise AssertionError(f"order {order_id} never reached terminal state")