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
gateway. Phase 3 adds a full offline NNF protocol layer (codec, adapter, and a
loopback exchange over real TCP). Live NSE NNF connectivity over a real socket
is a later phase; the `ExecutionGateway` abstraction is designed so the NNF
adapter plugs in without touching the OMS or domain layers.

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
2. **Phase 2 (complete):** market-driven paper execution (bid/ask fills,
   partial fills), simulated market data feed + REST/WS market-data endpoints,
   position mark-to-market, POV observed-volume sizing, persistent-storage
   wiring with a PAPER-001 dev seed, a React + TypeScript + Vite trading
   terminal, and an offline NNF protocol foundation (message header, sign-on,
   order-entry codec, spec-derived synthetic fixtures, offline adapter).
3. **Phase 3 (current):** full offline NNF protocol layer built from the NSE
   NNF v9.49 specification: complete 316-byte MS_OE_REQUEST field map with
   layout invariants, codec for the full response/confirmation message set
   (order confirmations, modification/cancellation and their rejections,
   order error, price confirmation/modification, sign-off, heartbeat, message
   download records, invalid-length response), validation mappers for
   modifications and cancellations, a synthetic-but-faithful exchange and
   transport over a real asyncio TCP loopback (127.0.0.1, ephemeral port)
   with length-based framing and partial-read handling, and a NNF adapter that
   completes the sign-on handshake and awaits exchange confirmations. The OMS
   drives this adapter unchanged as a normal `ExecutionGateway`.
4. **Phase 4:** live broker/exchange gateways (NNF over a real socket),
   Redis-backed event bus, order routing, FIX/NNF reconnection handling, more
   algorithm families (VWAP, Iceberg), advanced risk controls.

## NNF protocol coverage (Phase 3)

Implemented against the NSE NNF v9.49 specification (appendix transcode list
and Table 26 field maps):

- **Sign-on:** 2300 in / 2301 out (278-byte MS_SIGNON).
- **Order entry:** 2000 in; 2073 order confirmation, 2231 order error.
- **Order modification:** 2040 in; 2074 modification confirmation,
  2042 modification reject.
- **Order cancellation:** 2070 in; 2075 cancellation confirmation,
  2072 cancellation reject.
- **Price:** 2012 price confirmation, 2013 price modification (106-byte
  MS_PRICE_MODIFICATION with broker/trader id, order number, token, price).
- **Session:** 2320 sign-off request, 2321 sign-off response, 23506 heartbeat,
  2322 invalid-message-length response, 2302 MS_ERROR_RESPONSE (182 bytes).
- **Message download:** 7000 request; 7011 header, 7021 data, 7031 trailer
  records.
- **Trades (unsolicited):** 2222 trade confirmation, 2212 stop-loss
  notification, 2282/2286 trade cancel confirm/reject, 2287/2288 trade
  modify confirm/reject (all 296-byte MS_TRADE_CONFIRM per spec Table 37).
  Fills arrive on the interactive connection and are dispatched by the
  adapter's background reader to the same `on_execution` callback the paper
  gateway uses, so the OMS applies fills, records trades and updates
  positions unchanged.

The `FakeExchangeServer` keeps deterministic session/order state, assigns
incrementing NNF order numbers, and validates every modification/cancellation
against the referenced order (unknown, already-cancelled, and double-cancel
are rejected with the appropriate transcode). With `auto_fill` enabled it
pushes unsolicited trade confirmations after an order confirmation (full or
split via `fill_chunks`); `fill()` injects a manual fill. The loopback
exercises the wire protocol and transport integration only.

**Intentionally unsupported (no live NSE compatibility):** real NSE socket
connectivity/credentials, the exchange encryption and MD5 hashing, the market
broadcast chapter (BCAST_* packets and compression), the 234-byte
MS_TRADE_INQ_DATA trade-error structure (2223), real instrument-master token
sourcing, trimmed structures (20000/20040/20070/20073/20074/20075), and the
Redis event bus.