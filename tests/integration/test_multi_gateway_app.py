"""App-level integration: multi-gateway routing via the OrderRouter.

Runs the real FastAPI app with ``TRADING_GATEWAY_BACKEND=nnf_router``: the
composer routes NSE futures orders to the loopback NNF adapter and every other
order to the paper gateway. Proves both orders fill end to end and that the
exchange order ids come from the correct gateway, while the OMS sees a single
ExecutionGateway (the router).
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from trading_platform.api.context import get_context, reset_context
from trading_platform.config import settings
from trading_platform.gateways.router import OrderRouter
from trading_platform.main import app


@pytest.fixture
def routed_app():
    """Run the app with NNF-for-NSE / paper-default routing."""
    settings.gateway_backend = "nnf_router"
    settings.partial_fill_probability = 0.0
    reset_context()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_context()
        settings.gateway_backend = "paper"


def make_order_payload(**overrides) -> dict:
    payload = {
        "client_order_id": "co-router-1",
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
    payload.update(overrides)
    return payload


def _await_terminal(client: TestClient, order_id: str, tries: int = 200) -> dict:
    for _ in range(tries):
        body = client.get(f"/api/orders/{order_id}").json()
        if body["status"] in ("FILLED", "CANCELLED", "REJECTED"):
            return body
        asyncio.run(asyncio.sleep(0.01))
    raise AssertionError(f"order {order_id} never reached terminal state")


class TestRouterWiring:
    def test_context_exposes_router(self, routed_app: TestClient) -> None:
        router = get_context().extra["order_router"]
        assert isinstance(router, OrderRouter)
        assert [route.name for route in router.routes] == ["nnf", "paper"]

    def test_nse_futures_flow_over_nnf(self, routed_app: TestClient) -> None:
        created = routed_app.post("/api/orders", json=make_order_payload()).json()
        assert created["accepted"] is True

        body = _await_terminal(routed_app, created["order_id"])
        assert body["status"] == "FILLED"
        assert body["filled_quantity"] == 75
        assert body["exchange_order_id"] == "NNF-0000000001"

    def test_non_nse_order_flows_over_paper(self, routed_app: TestClient) -> None:
        payload = make_order_payload(
            client_order_id="co-bse",
            instrument={
                "instrument_id": "inst-bse",
                "exchange": "BSE",
                "symbol": "SENSEX",
                "instrument_type": "FUTURES",
                "lot_size": 25,
            },
        )
        created = routed_app.post("/api/orders", json=payload).json()
        assert created["accepted"] is True

        body = _await_terminal(routed_app, created["order_id"])
        assert body["status"] == "FILLED"
        assert body["filled_quantity"] == 75
        assert body["exchange_order_id"].startswith("PAPER-")

    def test_equity_order_falls_back_to_paper(self, routed_app: TestClient) -> None:
        payload = make_order_payload(
            client_order_id="co-eq",
            instrument={
                "instrument_id": "inst-eq",
                "exchange": "NSE",
                "symbol": "TCS",
                "instrument_type": "EQUITY",
                "lot_size": 1,
            },
        )
        created = routed_app.post("/api/orders", json=payload).json()
        assert created["accepted"] is True

        body = _await_terminal(routed_app, created["order_id"])
        assert body["status"] == "FILLED"
        assert body["exchange_order_id"].startswith("PAPER-")

    def test_both_orders_route_and_fill_in_one_session(self, routed_app: TestClient) -> None:
        for payload in (
            make_order_payload(client_order_id="co-nse"),
            make_order_payload(
                client_order_id="co-bse",
                instrument={
                    "instrument_id": "inst-bse",
                    "exchange": "BSE",
                    "symbol": "SENSEX",
                    "instrument_type": "FUTURES",
                    "lot_size": 25,
                },
            ),
        ):
            created = routed_app.post("/api/orders", json=payload).json()
            assert created["accepted"] is True
            body = _await_terminal(routed_app, created["order_id"])
            assert body["status"] == "FILLED"

        trades = routed_app.get("/api/trades").json()
        assert len(trades) == 2
        exchanges = {trade["exchange"] for trade in trades}
        assert exchanges == {"NSE", "BSE"}


class TestRouterShutdown:
    def test_nnf_resources_shutdown_after_lifespan(self) -> None:
        settings.gateway_backend = "nnf_router"
        reset_context()
        adapter = None
        server = None
        try:
            with TestClient(app) as _client:
                ctx = get_context()
                adapter = ctx.extra["nnf_adapter"]
                server = ctx.extra["nnf_server"]
                assert adapter.is_connected is True
        finally:
            reset_context()
            settings.gateway_backend = "paper"

        assert adapter is not None
        assert server is not None
        assert adapter.is_connected is False
        with pytest.raises(RuntimeError):
            _ = server.bound_port
