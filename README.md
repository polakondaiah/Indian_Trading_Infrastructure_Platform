# Indian Trading Infrastructure Platform

A modular trading infrastructure platform covering the three layers of a typical
trading stack:

- **Trading Terminal** – FastAPI REST + WebSocket surface for order placement,
  cancellation, and live position/order streaming.
- **Order Management System (OMS)** – the single source of truth for orders:
  risk validation, a controlled order state machine, immutable event trail, and
  persistence.
- **Algorithmic Execution Engine** – order-slicing algorithms (Immediate, TWAP,
  POV) that break a parent order into child orders routed through the OMS.

Phase 1 delivers a production-quality OMS core with a deterministic paper
gateway. Real exchange connectivity (e.g. the NSE NNF protocol) is a later
phase; the `ExecutionGateway` abstraction is designed so a future NNF adapter
plugs in without touching the OMS or domain layers.

## Architecture

```
                Trading Terminal (FastAPI + React/Vite frontend)
               REST  /api/...        WebSocket /ws/{orders|positions|executions|market-data}
                    |                          |
                    v                          v
   Execution Engine  ->  OMS  ->  Risk Engine   ->  Event Bus -> terminal + store
          |                |
          v                v
   Algorithms     State Machine (order lifecycle)
   (TWAP/POV)           |
                        v
              Execution Gateway  (paper today, NNF foundation)
                        |
                        v
                 Domain events -> Trades -> Position Engine (mark-to-market)
                                                    ^
                                                    | last price
                                         Simulated Market Data Provider
```

Key design constraints:

- **Exchange-neutral domain.** Domain models use platform enums; only gateways
  translate to/from external encodings.
- **OMS is the source of truth.** No UI or algorithm talks to a gateway
  directly; everything passes through the OMS.
- **Controlled state machine.** Orders move through an explicit transition
  table; invalid transitions raise `InvalidTransitionError`.
- **Immutable events.** `order_events` is append-only and stores the full
  lifecycle for audit and replay.
- **Deterministic simulation.** The paper gateway and market data provider are
  seeded so tests and demos are reproducible.
- **Market-driven fills.** When a market data provider is wired in, paper
  orders fill against live bid/ask quantities; without one, the reference-price
  behaviour applies unchanged (backward compatible).

## Layout

```
src/trading_platform/
  domain/          enums, models, events, order state machine, market models
  oms/             OMS service, risk engine, repositories (in-memory + SQLAlchemy)
  gateways/        base interface, paper simulator, NNF protocol foundation
  positions/       average-cost position accounting, mark-to-market, P&L
  market_data/     provider abstraction + deterministic simulated provider
  execution/       algorithms (Immediate, TWAP, POV) + ExecutionEngine
  api/             REST routes, WebSocket hub, app context
  application/     composition root (build_context), market service loop
  infrastructure/  event bus, database (engine/session/ORM models + seed)
  config/          Settings (env prefix TRADING_)

tests/
  unit/            state machine, event bus, risk, paper gateway, positions,
                   OMS, execution algorithms/engine, market data, POV,
                   NNF protocol codec/fixtures/adapter
  integration/     API + WebSocket, market-data API/WS, persistence wiring,
                   end-to-end market -> paper -> OMS -> position flow
frontend/
  src/             React + TypeScript + Vite trading terminal
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Run

Start infrastructure (Postgres + Redis) if you want persistent storage:

```bash
docker compose up -d
cp .env.example .env   # adjust TRADING_DATABASE_URL if needed
```

Run the API with the default in-memory wiring (market data loop auto-starts):

```bash
uvicorn trading_platform.main:app --reload
```

Open http://localhost:8000/docs for the Swagger UI.

Run the trading terminal:

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173 (proxies /api and /ws to :8000)
```

Market data endpoints (simulated, seeded):

```bash
curl http://localhost:8000/api/market-data/NIFTY/snapshot
curl http://localhost:8000/api/market-data/NIFTY/quote
curl http://localhost:8000/api/market-data/NIFTY/last-price
```

WebSocket topics: `/ws/orders`, `/ws/positions`, `/ws/executions`, `/ws/market-data`.

Place an order (auto-sends to the market-driven paper gateway):

```bash
curl -X POST http://localhost:8000/api/orders \
  -H 'Content-Type: application/json' \
  -d '{"client_order_id":"co-1","user_id":"user-1","account_id":"acct-1",
       "instrument":{"instrument_id":"inst-1","exchange":"NSE","symbol":"NIFTY",
       "instrument_type":"FUTURES","lot_size":25},
       "side":"BUY","order_type":"MARKET","quantity":100,"price":null}'
```

## Tests, lint, types

```bash
pytest -q                 # 183 tests
ruff check src tests
mypy src
cd frontend && npm run build   # tsc --noEmit + vite build
```

## Phase roadmap

1. **Phase 1 (complete):** OMS core, risk engine, state machine, deterministic
   paper gateway, persistence, REST + WebSocket terminal, TWAP/POV execution
   engine.
2. **Phase 2 (current):** market-driven paper execution (bid/ask fills,
   partial fills), simulated market data feed + REST/WS market-data endpoints,
   position mark-to-market, POV observed-volume sizing, persistent-storage
   wiring with a PAPER-001 dev seed, a React + TypeScript + Vite trading
   terminal, and an offline NNF protocol foundation (message header, sign-on,
   order-entry codec, spec-derived synthetic fixtures, offline adapter).
3. **Phase 3:** live broker/exchange gateways (NNF over a real socket),
   Redis-backed event bus, order routing, FIX/NNF reconnection handling, more
   algorithm families (VWAP, Iceberg), advanced risk controls.