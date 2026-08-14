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
                Trading Terminal (FastAPI)
               REST  /api/...        WebSocket /ws/{orders|positions|executions}
                    |                          |
                    v                          v
   Execution Engine  ->  OMS  ->  Risk Engine   ->  Event Bus -> terminal + store
          |                |
          v                v
   Algorithms     State Machine (order lifecycle)
   (TWAP/POV)           |
                        v
              Execution Gateway  (paper today, broker/NNF later)
                        |
                        v
                 Domain events -> Trades -> Position Engine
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
- **Deterministic simulation.** The paper gateway is seeded so tests and demos
  are reproducible.

## Layout

```
src/trading_platform/
  domain/          enums, models, events, order state machine
  oms/             OMS service, risk engine, repositories (in-memory + SQLAlchemy)
  gateways/        base interface, paper simulator, broker/NNF placeholders
  positions/       average-cost position accounting and P&L
  execution/       algorithms (Immediate, TWAP, POV) + ExecutionEngine
  api/             REST routes, WebSocket hub, app context
  application/     composition root (build_context)
  infrastructure/  event bus, database (engine/session/ORM models)
  config/          Settings (env prefix TRADING_)

tests/
  unit/            state machine, event bus, risk, paper gateway, positions,
                   OMS, execution algorithms/engine
  integration/     API + WebSocket, persistence (orders/events/fills/positions)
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

Run the API with the default in-memory wiring:

```bash
uvicorn trading_platform.main:app --reload
```

Open http://localhost:8000/docs for the Swagger UI.

Place an order (auto-sends to the paper gateway):

```bash
curl -X POST http://localhost:8000/api/orders \
  -H 'Content-Type: application/json' \
  -d '{"client_order_id":"co-1","user_id":"user-1","account_id":"acct-1",
       "exchange":"NSE","symbol":"NIFTY","instrument_id":"inst-1",
       "instrument_type":"FUTURES","side":"BUY","order_type":"LIMIT",
       "quantity":100,"price":"120"}'
```

## Tests, lint, types

```bash
pytest -q                 # 108 tests
ruff check src tests
mypy src
```

## Phase roadmap

1. **Phase 1 (current):** OMS core, risk engine, state machine, deterministic
   paper gateway, persistence, REST + WebSocket terminal, TWAP/POV execution
   engine.
2. **Phase 2:** real broker/exchange gateways, NNF protocol adapter, market
   data feed, Redis-backed event bus.
3. **Phase 3:** order routing, FIX/NNF reconnection handling, more algorithm
   families (VWAP, Iceberg), advanced risk controls.