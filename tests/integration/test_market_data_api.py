"""Integration tests for market data REST + WebSocket endpoints."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from trading_platform.application.market_service import (
    MARKET_INSTRUMENTS,
    build_market_provider,
)
from trading_platform.application.services import build_context
from trading_platform.config import Settings
from trading_platform.main import app


@pytest.fixture
def market_client():
    provider = build_market_provider(Settings(sim_seed=5, market_price="100"))
    provider.simulate_step()
    context = build_context(Settings(partial_fill_probability=0.0), market_data=provider)
    context.extra["market_data"] = provider
    with TestClient(app) as test_client:
        yield test_client, provider


class TestMarketDataREST:
    def test_snapshot_returns_live_state(self, market_client) -> None:
        client, _ = market_client
        resp = client.get("/api/market-data/NIFTY/snapshot")
        assert resp.status_code == 200
        body = resp.json()
        assert body["symbol"] == "NIFTY"
        assert body["last_price"] is not None
        assert float(body["last_price"]) > 0

    def test_quote_returns_bid_ask(self, market_client) -> None:
        client, _ = market_client
        resp = client.get("/api/market-data/RELIANCE/quote")
        assert resp.status_code == 200
        body = resp.json()
        assert body["bid_price"] is not None
        assert body["ask_price"] is not None
        assert float(body["ask_price"]) >= float(body["bid_price"])

    def test_last_price_returns_price(self, market_client) -> None:
        client, _ = market_client
        resp = client.get("/api/market-data/NIFTY/last-price")
        assert resp.status_code == 200
        assert float(resp.json()["last_price"]) > 0

    def test_unknown_symbol_404(self, market_client) -> None:
        client, _ = market_client
        resp = client.get("/api/market-data/UNKNOWN/snapshot")
        assert resp.status_code == 404

    def test_snapshot_for_every_configured_instrument(self, market_client) -> None:
        client, _ = market_client
        for instrument in MARKET_INSTRUMENTS:
            resp = client.get(f"/api/market-data/{instrument.symbol}/snapshot")
            assert resp.status_code == 200


class TestMarketDataWebSocket:
    def test_market_data_topic_streams_events(self, market_client) -> None:
        client, _ = market_client
        from trading_platform.api.websocket import _forward
        from trading_platform.domain.events import QuoteUpdated

        event = QuoteUpdated(
            instrument_id="inst-nifty",
            symbol="NIFTY",
            bid_price=100.0,
            bid_quantity=10,
            ask_price=101.0,
            ask_quantity=10,
        )
        with client.websocket_connect("/ws/market-data") as ws:
            asyncio.run(_forward(event))
            data = json.loads(ws.receive_text())
            assert data["event_type"] == "QuoteUpdated"

    def test_invalid_topic_closed(self, market_client) -> None:
        client, _ = market_client
        from starlette.websockets import WebSocketDisconnect

        with pytest.raises(WebSocketDisconnect), client.websocket_connect(
            "/ws/not-a-topic"
        ) as ws:
            ws.receive_text()