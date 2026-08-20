# Indian Trading Infrastructure Platform — Project Explanation

> Open `docs/project_visualization.html` in a browser for the interactive visual companion to this document (pure inline SVG, no dependencies).

## 1. What it is

A modular, exchange-neutral **trading infrastructure platform** for the Indian market, built
in Python (FastAPI) with a React/TypeScript trading terminal. It implements the three layers of
a real trading stack:

1. **Trading Terminal** — FastAPI REST + WebSocket surface + React UI for order placement,
   cancellation, and live order/position/execution/market-data streaming.
2. **Order Management System (OMS)** — the single source of truth for orders: risk validation,
   an explicit order **state machine**, an immutable event trail, and persistence.
3. **Algorithmic Execution Engine** — order-slicing algorithms (Immediate, TWAP, POV) that break
   a parent order into child orders routed through the OMS.

The headline feature is a **complete offline implementation of the NSE NNF (NNF = NSE's
proprietary feed/order protocol, "NNF v9.49")** — including a real asyncio TCP loopback
"fake exchange" — so the entire order path (REST → OMS → NNF codec → wire framing → fake
exchange → trade confirmation back to OMS → position update) is exercised end-to-end **without
any live NSE connection**. Live NSE connectivity is a later phase; the `ExecutionGateway`
abstraction is designed so the NNF adapter plugs in without touching the OMS/domain layers.

## 2. Architecture at a glance

```
                Trading Terminal (FastAPI + React/Vite frontend)
               REST  /api/...         WebSocket /ws/{orders|positions|executions|market-data}
                    |                          |
                    v                          v
   Execution Engine  ->  OMS  ->  Risk Engine   ->  Event Bus -> terminal + store
          |                |
          v                v
   Algorithms     State Machine (order lifecycle)
   (TWAP/POV)           |
                        v
              Execution Gateway  (paper today, NNF loopback selectable)
                        |
                        v
                 Domain events -> Trades -> Position Engine (mark-to-market)
                                                    ^
                                                    | last price
                                         Simulated Market Data Provider
```

Key design constraints:

- **Exchange-neutral domain.** Domain models use platform enums; only the gateway layer
  translates to/from external encodings (e.g. NNF transcodes).
- **OMS is the source of truth.** No UI or algorithm talks to a gateway directly; everything
  passes through the OMS.
- **Controlled state machine.** Orders move through an explicit transition table; invalid
  transitions raise `InvalidTransitionError`.
- **Immutable events.** `order_events` is append-only — full lifecycle for audit and replay.
- **Deterministic simulation.** Paper gateway + market data provider are seeded so tests and
  demos are reproducible.
- **Market-driven fills.** With a market data provider wired in, paper orders fill against live
  bid/ask quantities; without one, reference-price behaviour applies (backward compatible).

## 3. Order lifecycle (state machine)

Orders flow through an explicit, validated transition table (excerpt):

```
NEW ──start_validation──▶ VALIDATING ──validate──▶ VALIDATED ──send──▶ PENDING_SEND ──send──▶ SENT
                             │                        │                                        │
                             │ reject                 │ reject                                │ acknowledge
                             ▼                        ▼                                        ▼
                          REJECTED                REJECTED                               ACKNOWLEDGED ──fill──▶ FILLED
                                                                                        │  ▲            ──fill──▶ PARTIALLY_FILLED ──fill──▶ FILLED
                                                                                        │  │
                                                                                        │  └──cancel_confirm──▶ CANCELLED
                                                                                        └────cancel_request──▶ PENDING_CANCEL ──cancel_reject──▶ (back)
```

Every transition produces a domain event (`OrderEvent`) that is persisted to the append-only
`order_events` store; invalid transitions raise `InvalidTransitionError`.

## 4. The NNF loopback path (the flagship flow)

Set `TRADING_GATEWAY_BACKEND=nnf_loopback` and the whole app runs over the offline NNF stack.
The lifespan starts a `FakeExchangeServer`, connects a real asyncio TCP `LoopbackTransport`,
signs on the `NNFAdapter` (2300/2301 handshake), and registers the OMS as the adapter's
execution handler. With `TRADING_NNF_AUTO_FILL=true` (default), the loopback pushes unsolicited
2222 trade confirmations after each order confirmation:

```
REST /api/orders -> OMS -> NNFAdapter -> LoopbackTransport -> FakeExchangeServer
  -> 2073 order confirmation
  -> 2222 TRADE_CONFIRMATION (unsolicited fill)
  -> adapter on_execution -> OMS FILLED -> trade + execution persisted
  -> position updated -> PositionUpdated WebSocket event
```

Order ids come back as `NNF-0000000001`, … from the loopback exchange.

### NNF protocol layers (all offline, spec-faithful)

| Layer | Module | Responsibility |
|---|---|---|
| Messages | `gateways/nnf/protocol/messages.py` | 316-byte `MS_OE_REQUEST` field map, `MS_SIGNON`, `MS_TRADE_CONFIRM` (296 B), etc. |
| Codec | `gateways/nnf/protocol/codec.py` | pack/unpack for the full response/confirmation message set |
| Framing | `gateways/nnf/protocol/framing.py` | length-based framing with partial-read handling, checksum slot |
| Encryption | `gateways/nnf/protocol/encryption.py` | AES-256-GCM transform (32 B key, 16 B IV, 12 B AAD, 16 B tag), pluggable `FrameTransform` |
| Validation | `gateways/nnf/protocol/validation.py` | modification/cancellation mappers + reject reasons |
| Transport | `gateways/nnf/transport.py` | `TcpTransport` with pluggable transform |
| Adapter | `gateways/nnf/adapter.py` | sign-on handshake, background reader, `on_execution` callback |
| Loopback | `gateways/nnf/loopback.py` | `FakeExchangeServer` over real TCP (ephemeral port), auto-fill, session/order state |

**NNF coverage highlights** (from `docs/NNF_COMPLETION_PLAN.md`, against spec v9.49):
sign-on (2300/2301), order entry/mod/cxl (2000/2040/2070) with confirmations and rejects
(2073/2074/2075, 2231, 2042/2072), trades (2222/2212/2282/2286/2287/2288), message download
(7000/7011/7021/7031), broadcast quotes (7200 MBO/MBP, 7208, 7202), trimmed-NNF family
(20000/20040/20060/…), batch cancel (9002), kill switch, system info (1600/1601), portfolio
(1775/1776), update-local-DB family (7300/7304/7307/7308), spread orders + spread MBP
(2100–2136, 7211/17211), 2L/3L orders, freeze/OI/violation messages, bhavcopy (1833/11833/
1836/1837/1838/1862), master-data broadcasts (7305/7324/7306/7320/7210, 9010/9011,
6511–6571, 6501/5294/5295), CM-BM functions (5716/5717, 5730–5733, 5771/5772, 5740/5741,
5744/5745, 5738/5739, 5427/5428/5483/5484), give-up (4506/4507), immediate ack
(20401/20403/20405/…), encryption, and the Ch-11 direct-interface login sequence
(2400/2401, 23008/23009, 23000/23001, 20322).

**Intentionally unsupported** (no live-NSE compatibility): real NSE socket connectivity,
exchange encryption/MD5, market broadcast BCAST compression, 2223 trade-inquiry structure,
real instrument-master sourcing.

## 5. Package layout

```
src/trading_platform/
  domain/          enums, models, events, order state machine, market models
  oms/             OMS service, risk engine, repositories (in-memory + SQLAlchemy)
  gateways/        base interface, paper simulator, NNF protocol foundation,
                   router + session manager (multi-gateway)
  positions/       average-cost position accounting, mark-to-market, P&L
  market_data/     provider abstraction + deterministic simulated provider + NNF wiring
  execution/       algorithms (Immediate, TWAP, POV) + ExecutionEngine
  api/             REST routes, WebSocket hub, app context
  application/     composition root (build_context, build_nnf_context, market loop)
  infrastructure/  event bus (in-memory + Redis), database (ORM models + seed)
  config/          Settings (env prefix TRADING_)

frontend/src/      React + TypeScript + Vite trading terminal
tests/
  unit/            state machine, event bus, risk, paper gateway, positions, OMS,
                   execution algorithms/engine, market data, NNF codec/fixtures/adapter
  integration/     API + WebSocket, persistence wiring, e2e market->paper->OMS->positions,
                   NNF direct/encrypted/broadcast/bhavcopy/spread/giveup/ack flows
```

## 6. Tech stack

- **Backend:** Python ≥3.12, FastAPI, uvicorn, Pydantic v2 + pydantic-settings, SQLAlchemy 2,
  psycopg (Postgres), redis-py, websockets, `cryptography` (AES-256-GCM).
- **Frontend:** React 18 + TypeScript + Vite, WebSocket topics
  (`/ws/orders`, `/ws/positions`, `/ws/executions`, `/ws/market-data`).
- **Infra:** docker-compose (Postgres + Redis); in-memory wiring by default.
- **Quality gates:** `pytest -q` (255 tests), `ruff check`, `mypy src`, `npm run build`.

## 7. How to run

```bash
pip install -e ".[dev]"
uvicorn trading_platform.main:app --reload        # default: paper gateway, in-memory
TRADING_GATEWAY_BACKEND=nnf_loopback uvicorn trading_platform.main:app --reload
cd frontend && npm install && npm run dev          # http://localhost:5173
curl http://localhost:8000/api/market-data/NIFTY/snapshot
curl -X POST http://localhost:8000/api/orders -H 'Content-Type: application/json' -d '{...}'
```

## 8. Roadmap status

1. **Phase 1 (complete):** OMS core, risk engine, state machine, deterministic paper gateway,
   persistence, REST + WebSocket terminal, TWAP/POV execution engine.
2. **Phase 2 (complete):** market-driven paper execution (bid/ask fills, partial fills),
   simulated market feed + REST/WS market-data, mark-to-market, persistent-storage wiring,
   React terminal, offline NNF protocol foundation.
3. **Phase 3 (complete):** full offline NNF v9.49 protocol layer — codec, validation, framing,
   encryption, loopback exchange over real TCP, unsolicited trade-confirmation family.
4. **Phase 4 (in progress):** NNF loopback wired into the running app behind
   `TRADING_GATEWAY_BACKEND=nnf_loopback`; NNF completion plan (`docs/NNF_COMPLETION_PLAN.md`)
   tracks remaining spec chapters (broadcast families, DR reconnect, kill-switch responses,
   order-limit update, etc.).
   **Remaining:** live NNF over a real socket, Redis-backed event bus, order routing,
   FIX/NNF reconnection, more algorithms (VWAP, Iceberg), advanced risk controls.
