#!/usr/bin/env bash
#
# go_live.sh — one-file launcher for the Indian Trading Infrastructure Platform
# -----------------------------------------------------------------------------
# Run this ONE file and the whole project goes live:
#
#   bash go_live.sh                 # paper gateway (default)
#   bash go_live.sh --nnf           # run over the offline NNF loopback gateway
#   bash go_live.sh --infra         # also start Postgres + Redis via docker compose
#   bash go_live.sh --stop          # stop everything started by this script
#
# What it does:
#   1. Checks prerequisites (Python >= 3.12, Node/npm) and creates .venv
#   2. Installs backend + frontend dependencies (idempotent, first run only)
#   3. Starts the FastAPI backend  (http://localhost:8000  -> logs/backend.log)
#   4. Starts the Vite frontend     (http://localhost:5173 -> logs/frontend.log)
#   5. Waits for both to be up, then runs live smoke tests (REST + fills)
#   6. Tails the live logs so you can SEE how it works; Ctrl+C stops all
#
# Logs (created in ./logs/): setup.log, backend.log, frontend.log, smoke.log
# Tip: run inside tmux (tmux new -s live) and detach with Ctrl+B D — the
# services keep running; reattach with tmux attach -t live.
# -----------------------------------------------------------------------------
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

LOGS="$ROOT/logs"
mkdir -p "$LOGS"
TS="$(date +%Y%m%d_%H%M%S)"

BACKEND_PORT="${PORT:-8000}"
FRONTEND_PORT="${FEPORT:-5173}"
GATEWAY="paper"          # paper | nnf_loopback | nnf_router
USE_INFRA=0
MODE="run"

BACKEND_PID=""
FRONTEND_PID=""

log()  { echo "[$(date +%H:%M:%S)] $*"; }
warn() { log "WARN: $*"; }
fail() { log "ERROR: $*"; echo; tail -n 25 "$LOGS/setup.log" 2>/dev/null; exit 1; }

# ---------------------------------------------------------------- arguments
for arg in "$@"; do
  case "$arg" in
    --nnf)  GATEWAY="nnf_loopback" ;;
    --router) GATEWAY="nnf_router" ;;
    --infra) USE_INFRA=1 ;;
    --stop) MODE="stop" ;;
    -h|--help)
      sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *) warn "unknown argument '$arg' (ignored)" ;;
  esac
done

# ---------------------------------------------------------------- stop mode
stop_all() {
  log "Stopping services..."
  for pf in "$LOGS"/backend.pid "$LOGS"/frontend.pid; do
    [ -f "$pf" ] && kill "$(cat "$pf")" 2>/dev/null && log "killed $(basename "$pf" .pid) (pid $(cat "$pf"))"
  done
  # fallback: kill by pattern (idempotent, ignores non-matches)
  pkill -f "uvicorn trading_platform.main" 2>/dev/null && log "killed lingering uvicorn"
  pkill -f "vite.*--port $FRONTEND_PORT" 2>/dev/null && log "killed lingering vite"
  if [ "$USE_INFRA" = "1" ]; then
    log "Stopping docker compose services..."
    docker compose down >/dev/null 2>&1 && log "docker compose down: ok" || warn "docker compose down failed/skipped"
  fi
  log "All stopped. Logs remain in $LOGS"
}
if [ "$MODE" = "stop" ]; then stop_all; exit 0; fi

log "=== Indian Trading Infrastructure Platform — go-live ($TS) ==="
log "Project root : $ROOT"
log "Gateway      : $GATEWAY"
log "Backend      : http://localhost:$BACKEND_PORT"
log "Frontend     : http://localhost:$FRONTEND_PORT"
{
  echo "== go-live $TS =="; echo "gateway=$GATEWAY"
} > "$LOGS/setup.log"

# ---------------------------------------------------------------- prereqs
command -v python3 >/dev/null 2>&1 || fail "python3 not found — install Python >= 3.12"
PY=python3
if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)' >/dev/null 2>&1; then
  PY=python3.12
  "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)' >/dev/null 2>&1 \
    || fail "Python >= 3.12 required (found $(python3 --version 2>&1))"
fi
log "Python       : $("$PY" --version 2>&1)"

HAS_NODE=0
if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
  HAS_NODE=1
  log "Node         : $(node --version 2>&1), npm $(npm --version 2>&1)"
else
  warn "Node/npm not found — frontend will be skipped (backend + smoke tests still run)"
fi

# ---------------------------------------------------------------- optional infra
if [ "$USE_INFRA" = "1" ]; then
  if command -v docker >/dev/null 2>&1; then
    log "Starting Postgres + Redis via docker compose (logs -> logs/setup.log)"
    docker compose up -d >> "$LOGS/setup.log" 2>&1 || warn "docker compose up failed — continuing with in-memory defaults"
  else
    warn "--infra requested but docker not found — continuing with in-memory defaults"
  fi
fi

# ---------------------------------------------------------------- backend deps
if [ ! -d "$ROOT/.venv" ]; then
  log "Creating virtualenv .venv ..."
  "$PY" -m venv "$ROOT/.venv" >> "$LOGS/setup.log" 2>&1 || fail "venv creation failed (install python3-venv?)"
fi
VENV_PY="$ROOT/.venv/bin/python"
if ! "$VENV_PY" -c 'import fastapi, uvicorn, pydantic' >/dev/null 2>&1; then
  log "Installing backend dependencies (pip install -e \".[dev]\") ..."
  "$ROOT/.venv/bin/pip" install -q -e ".[dev]" >> "$LOGS/setup.log" 2>&1 \
    || fail "pip install failed — see $LOGS/setup.log"
  log "Backend dependencies installed."
else
  log "Backend dependencies already installed."
fi

# ---------------------------------------------------------------- frontend deps
if [ "$HAS_NODE" = "1" ] && [ ! -d "$ROOT/frontend/node_modules" ]; then
  log "Installing frontend dependencies (npm install) ..."
  (cd "$ROOT/frontend" && npm install) >> "$LOGS/setup.log" 2>&1 \
    || warn "npm install failed — see $LOGS/setup.log; frontend may not start"
  log "Frontend dependencies installed."
elif [ "$HAS_NODE" = "1" ]; then
  log "Frontend dependencies already installed."
fi

# ---------------------------------------------------------------- start backend
if curl -sf "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null 2>&1; then
  log "Backend already responding on :$BACKEND_PORT — reusing it (not started by this script)."
else
  log "Starting backend (uvicorn, gateway=$GATEWAY) ..."
  TRADING_GATEWAY_BACKEND="$GATEWAY" \
    nohup "$VENV_PY" -m uvicorn trading_platform.main:app \
      --host 0.0.0.0 --port "$BACKEND_PORT" >> "$LOGS/backend.log" 2>&1 &
  BACKEND_PID=$!
  echo "$BACKEND_PID" > "$LOGS/backend.pid"
  log "Backend pid $BACKEND_PID (log -> logs/backend.log)"
fi

# wait for health
log "Waiting for backend health ..."
BACKEND_UP=0
for _ in $(seq 1 90); do
  if curl -sf "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null 2>&1; then BACKEND_UP=1; break; fi
  if ! kill -0 "${BACKEND_PID:-0}" 2>/dev/null && [ -n "$BACKEND_PID" ]; then
    log "Backend process died — last log lines:"
    tail -n 30 "$LOGS/backend.log"; exit 1
  fi
  sleep 1
done
if [ "$BACKEND_UP" = "0" ]; then
  log "Backend did not become healthy in time — last log lines:"
  tail -n 30 "$LOGS/backend.log"; exit 1
fi
log "Backend is UP.  $(curl -s "http://127.0.0.1:$BACKEND_PORT/health")"

# ---------------------------------------------------------------- start frontend
if [ "$HAS_NODE" = "1" ]; then
  if curl -sf "http://127.0.0.1:$FRONTEND_PORT/" >/dev/null 2>&1; then
    log "Frontend already responding on :$FRONTEND_PORT — reusing it."
  else
    log "Starting frontend (vite dev server) ..."
    ( cd "$ROOT/frontend" && nohup npm run dev -- --host 0.0.0.0 --port "$FRONTEND_PORT" >> "$LOGS/frontend.log" 2>&1 & echo $! > "$LOGS/frontend.pid" )
    FRONTEND_PID="$(cat "$LOGS/frontend.pid" 2>/dev/null || echo '')"
    log "Frontend pid ${FRONTEND_PID:-unknown} (log -> logs/frontend.log)"
    for _ in $(seq 1 60); do
      curl -sf "http://127.0.0.1:$FRONTEND_PORT/" >/dev/null 2>&1 && break
      sleep 1
    done
    curl -sf "http://127.0.0.1:$FRONTEND_PORT/" >/dev/null 2>&1 \
      && log "Frontend is UP at http://localhost:$FRONTEND_PORT" \
      || warn "Frontend not responding yet — check logs/frontend.log (backend is still fine)"
  fi
fi

# ---------------------------------------------------------------- smoke tests
log "Running live smoke tests (results -> logs/smoke.log) ..."
GATEWAY="$GATEWAY" "$VENV_PY" - "$BACKEND_PORT" > "$LOGS/smoke.log" 2>&1 <<'PYEOF'
import json, os, sys, time, urllib.error, urllib.request

base = f"http://127.0.0.1:{sys.argv[1]}"
gateway = os.environ.get("GATEWAY", "paper")

def get(path):
    with urllib.request.urlopen(base + path, timeout=5) as r:
        return json.loads(r.read())

def post(path, payload):
    req = urllib.request.Request(
        base + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())

def check(name, ok, detail=""):
    print(("PASS" if ok else "FAIL"), "-", name, detail)
    return ok

results = []
try:
    h = get("/health")
    results.append(check("health endpoint",
        h.get("status") in ("ok", "degraded") and h.get("gateway_backend") == gateway,
        json.dumps({k: h.get(k) for k in ("status", "gateway_backend", "gateway_connected", "market_data_ready")})))

    snap = get("/api/market-data/NIFTY/snapshot")
    results.append(check("market data snapshot (NIFTY)",
        snap.get("symbol") == "NIFTY" or "NIFTY" in json.dumps(snap), json.dumps(snap)[:120]))

    order = post("/api/orders", {
        "client_order_id": f"go-live-{int(time.time())}",
        "user_id": "user-1", "account_id": "acct-1",
        "instrument": {"instrument_id": "inst-1", "exchange": "NSE", "symbol": "NIFTY",
                       "instrument_type": "FUTURES", "lot_size": 25},
        "side": "BUY", "order_type": "MARKET", "quantity": 100, "price": None})
    oid = order.get("order_id", "?")
    results.append(check("place MARKET order (accepted)",
        order.get("accepted") is True, f"order_id={oid} status={order.get('status')}"))

    filled = False
    for _ in range(20):
        o = next((x for x in get("/api/orders") if x["order_id"] == oid), None)
        if o and o.get("status") == "FILLED":
            filled = True
            break
        time.sleep(1)
    results.append(check("order reached FILLED", filled,
        f"final status={o.get('status') if o else 'n/a'} (auto-fill via gateway)"))

    pos = get("/api/positions")
    nifty = [p for p in pos if p.get("instrument", {}).get("symbol") == "NIFTY"]
    qty = nifty[0].get("quantity", 0) if nifty else 0
    results.append(check("position engine updated (NIFTY long)", qty > 0,
        f"quantity={qty}"))

    ex = get("/api/executions")
    results.append(check("execution recorded", isinstance(ex, list) and len(ex) > 0,
        f"{len(ex)} execution(s)"))

    ok = all(results)
    print()
    print("SMOKE TEST:", "ALL PASS" if ok else "SOME FAILURES")
    print("gateway =", gateway, "| order_id =", oid)
    sys.exit(0 if ok else 1)
except urllib.error.HTTPError as e:
    print("FAIL - http error", e.code, e.read()[:300]); sys.exit(1)
except Exception as e:
    print("FAIL - exception:", type(e).__name__, e); sys.exit(1)
PYEOF
SMOKE_RC=$?
if [ "$SMOKE_RC" = "0" ]; then
  log "Smoke tests: ALL PASS (see logs/smoke.log)"
else
  warn "Smoke tests had failures — see logs/smoke.log and logs/backend.log"
fi

# ---------------------------------------------------------------- live view
log "Everything is live."
log "  Backend  : http://localhost:$BACKEND_PORT  (Swagger /docs)"
log "  Frontend : http://localhost:$FRONTEND_PORT"
log "  Logs     : $LOGS  (backend.log / frontend.log / smoke.log / setup.log)"
log "  Commands : $0 --stop  to shut everything down"
log "Watching live logs below (Ctrl+C stops everything). In tmux: Ctrl+B D detaches and services keep running."

CLEANED=0
cleanup() {
  [ "$CLEANED" = "1" ] && return
  CLEANED=1
  echo
  log "Ctrl+C received — shutting down..."
  if [ -n "$BACKEND_PID" ]; then kill "$BACKEND_PID" 2>/dev/null && log "backend stopped (pid $BACKEND_PID)"; fi
  if [ -n "$FRONTEND_PID" ]; then kill "$FRONTEND_PID" 2>/dev/null && log "frontend stopped (pid $FRONTEND_PID)"; fi
  # fallbacks: kill any lingering child processes by pattern
  pkill -f "uvicorn trading_platform.main" 2>/dev/null && log "killed lingering uvicorn"
  pkill -f "vite.*--port $FRONTEND_PORT" 2>/dev/null && log "killed lingering vite"
  if [ "$USE_INFRA" = "1" ]; then
    docker compose down >/dev/null 2>&1 && log "docker compose down: ok"
  fi
  log "Done. Full logs preserved in $LOGS"
}
trap cleanup EXIT INT TERM

TAIL_FILES=("$LOGS/backend.log")
[ -f "$LOGS/frontend.log" ] && TAIL_FILES+=("$LOGS/frontend.log")
tail -n 40 -F "${TAIL_FILES[@]}"
