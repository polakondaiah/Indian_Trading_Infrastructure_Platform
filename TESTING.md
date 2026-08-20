# Testing the Platform — Runbook

This guide tells you exactly how to verify the platform works, what output to
expect, and how to interpret failures. It covers the four quality gates plus a
live smoke test (REST, WebSocket, and the NNF loopback path).

> Status note (verified 2026-08-19): a **static wiring audit** of the codebase
> passed — the FastAPI entrypoint (`main.py`) imports only definitions that
> exist, config defaults boot with **zero external services** (in-memory
> repositories, paper gateway, in-memory event bus), REST + WebSocket routes
> are registered, and the test suite (~255 tests) is self-contained (no
> `conftest.py` needed; `asyncio_mode = "auto"` comes from `pyproject.toml`).
> Execution of the commands below requires a working shell on your machine.

---

## 0. Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | ≥ 3.12 | `python3 --version` |
| Node.js + npm | ≥ 18 (ideally 20+) | `node --version` |
| Docker (optional) | any recent | only needed for Postgres/Redis |

Nothing else is required: the default configuration runs fully in memory.

## 1. Setup

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

cd frontend
npm install
cd ..
```

Expected: `pip install` completes without errors (FastAPI, SQLAlchemy,
cryptography, etc. are downloaded); `npm install` prints a dependency tree and
creates `frontend/node_modules`.

Optional (persistent storage / Redis event bus):

```bash
docker compose up -d          # starts postgres:16 + redis:7
cp .env.example .env          # edit TRADING_DATABASE_URL if needed
```

## 2. Quality gates (run from the repo root)

### 2.1 Unit + integration tests

```bash
python -m pytest -q
```

**Expected:** `255 passed` (or a number very close to it) in a few minutes,
with **zero failures**. The suite covers:

- state machine transitions & `InvalidTransitionError`
- OMS risk engine, append-only `order_events`, fills, cancels
- paper gateway fills/rejects/partial fills (seeded → reproducible)
- position engine average-cost accounting, mark-to-market, P&L
- execution algorithms: Immediate, TWAP, POV (and VWAP/Iceberg builders)
- NNF codec/framing/encryption round-trips, byte-length invariants
- NNF loopback over real TCP: sign-on handshake, auto-fill, partial fills,
  modify/cancel rejects (unknown / already-cancelled / double-cancel)
- NNF spec chapters: 3 (system info/portfolio/update-LDB), 4 (batch cancel,
  kill switch), 5/6 (spread + 2L/3L), 7 (freeze/OI/violation), 8 (bhavcopy),
  13 (CM-BM), 14 (give-up), 15 (immediate ack), direct-interface login
- REST/WebSocket API integration, persistence wiring, Redis event bus
  (fakeredis, no server needed)

**If a test fails:** the last line shows the failing test name and an
assertion diff. Run just that file to iterate:

```bash
python -m pytest tests/unit/test_state_machine.py -q -x
```

### 2.2 Lint

```bash
ruff check src tests
```

**Expected:** `All checks passed!` — no E/F/I/UP/B/SIM/ANN violations.

### 2.3 Type checking

```bash
mypy src
```

**Expected:** `Success: no issues found in N source files`.

### 2.4 Frontend build (type check + bundle)

```bash
cd frontend && npm run build
```

**Expected:** `tsc --noEmit` passes, then Vite emits the bundle:
`dist/index.html`, `dist/assets/*.js`, `✓ built in …s`.

## 3. Live smoke test

### 3.1 Boot the API (default: paper gateway, in-memory)

```bash
uvicorn trading_platform.main:app --reload
# or: python -m uvicorn trading_platform.main:app
```

Wait for `Application startup complete.` (the market-data loop auto-starts).

### 3.2 Health check

```bash
curl -s http://localhost:8000/health
```

**Expected:**
```json
{"status":"ok","gateway_backend":"paper","gateway_connected":true,
 "session_active":true,"market_data_ready":true,"market_symbols":["NIFTY","RELIANCE",...],
 "open_orders":0}
```

### 3.3 Market data (simulated, seeded)

```bash
curl -s http://localhost:8000/api/market-data/NIFTY/snapshot
curl -s http://localhost:8000/api/market-data/NIFTY/quote
curl -s http://localhost:8000/api/market-data/NIFTY/last-price
```

**Expected:** JSON with symbol `NIFTY`, exchange `NSE`, bid/ask/last prices.

### 3.4 Place an order (full paper round-trip)

```bash
curl -s -X POST http://localhost:8000/api/orders \
  -H 'Content-Type: application/json' \
  -d '{"client_order_id":"co-1","user_id":"user-1","account_id":"acct-1",
       "instrument":{"instrument_id":"inst-1","exchange":"NSE","symbol":"NIFTY",
       "instrument_type":"FUTURES","lot_size":25},
       "side":"BUY","order_type":"MARKET","quantity":100,"price":null}'
```

**Expected:** `"accepted": true` and `"status": "SENT"` (auto-sent to the
gateway). Then:

```bash
curl -s http://localhost:8000/api/orders
curl -s http://localhost:8000/api/positions
curl -s http://localhost:8000/api/executions
```

**Expected:** the order reaches `FILLED` (paper gateway fills market orders at
market price), a position `NIFTY +100` appears, and an execution record exists.
All of this is also pushed live over WebSocket:

```bash
# terminal 1
python - <<'EOF'
import asyncio, json, websockets
async def main():
    async with websockets.connect("ws://localhost:8000/ws/positions") as ws:
        for _ in range(5):
            print(await ws.recv())
asyncio.run(main())
EOF
```

### 3.5 NNF loopback path (the flagship flow)

Restart the API with the NNF backend:

```bash
TRADING_GATEWAY_BACKEND=nnf_loopback uvicorn trading_platform.main:app --reload
```

The lifespan now starts the `FakeExchangeServer` over a real asyncio TCP
loopback, signs on the NNF adapter (2300/2301), and auto-fills orders.

```bash
curl -s http://localhost:8000/health
# → "gateway_backend":"nnf_loopback","gateway_connected":true

curl -s -X POST http://localhost:8000/api/orders \
  -H 'Content-Type: application/json' \
  -d '{"client_order_id":"co-nnf-1","user_id":"user-1","account_id":"acct-1",
       "instrument":{"instrument_id":"inst-1","exchange":"NSE","symbol":"NIFTY",
       "instrument_type":"FUTURES","lot_size":25},
       "side":"BUY","order_type":"MARKET","quantity":100,"price":null}'

curl -s http://localhost:8000/api/orders
```

**Expected:** the order id comes back as `NNF-0000000001`, status ends at
`FILLED` via the unsolicited **2222 TRADE_CONFIRMATION** from the loopback
exchange, a trade + execution are persisted, and the position updates.

### 3.6 Web UI

```bash
cd frontend && npm run dev
```

Open http://localhost:5173 — you should see the trading terminal: market watch
(NIFTY/RELIANCE ticking), order entry, blotter, positions, executions, and an
activity/metrics strip. Place an order and watch it fill in real time.

### 3.7 Swagger UI

Open http://localhost:8000/docs — every REST endpoint is listed and
invocable from the browser.

## 4. Troubleshooting quick reference

| Symptom | Likely cause | Fix |
|---|---|---|
| `ModuleNotFoundError: trading_platform` | package not installed | `pip install -e ".[dev]"` |
| `Address already in use` on :8000 | another server running | `lsof -i :8000` and kill, or `--port 8001` |
| `pytest` collects 0 tests | wrong venv / cwd | run from repo root, activate venv |
| Postgres/Redis refused | optional services down | `docker compose up -d` (or keep defaults — not needed) |
| Frontend proxy errors | backend not running | start uvicorn on :8000 first |
| Health `"status":"degraded"` | market loop or gateway not up | check startup logs for the failing branch |
| NNF order stuck, not FILLED | auto-fill disabled | run with `TRADING_NNF_AUTO_FILL=true` |

## 5. Verdict checklist

- [ ] `pytest -q` → 255 passed
- [ ] `ruff check src tests` → All checks passed
- [ ] `mypy src` → Success
- [ ] `npm run build` → tsc + vite built
- [ ] `/health` → status ok, backend paper
- [ ] POST order → SENT → FILLED; position +100; execution recorded
- [ ] `nnf_loopback` → order id `NNF-0000000001`, FILLED
- [ ] WebSocket `/ws/positions` pushes PositionUpdated
- [ ] UI on :5173 renders and streams live data
