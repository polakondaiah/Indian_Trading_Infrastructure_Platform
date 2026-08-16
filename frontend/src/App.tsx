import { useEffect, useState } from "react";
import { api } from "./api";
import MarketWatch from "./components/MarketWatch";
import OrderEntry from "./components/OrderEntry";
import OrderBlotter from "./components/OrderBlotter";
import Positions from "./components/Positions";
import ActivityMonitor from "./components/ActivityMonitor";
import Executions from "./components/Executions";
import MetricsStrip from "./components/MetricsStrip";
import { useMarketDataTopic } from "./hooks/useMarketDataTopic";
import type {
  ExecutionState,
  Health,
  Metrics,
  Order,
  Position,
} from "./types";

const WATCHED_SYMBOLS = ["NIFTY", "RELIANCE"];

export default function App() {
  const [orders, setOrders] = useState<Order[]>([]);
  const [positions, setPositions] = useState<Position[]>([]);
  const [executions, setExecutions] = useState<ExecutionState[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [healthState, setHealthState] = useState<string>("connecting");
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const market = useMarketDataTopic();

  useEffect(() => {
    let cancelled = false;
    const refresh = async () => {
      try {
        const [orderList, positionList, executionList, healthBody, metricsBody] =
          await Promise.all([
            api.listOrders(),
            api.listPositions(),
            api.listExecutions(),
            api.health(),
            api.metrics(),
          ]);
        if (cancelled) return;
        setOrders(orderList);
        setPositions(positionList);
        setExecutions(executionList);
        setHealth(healthBody);
        setMetrics(metricsBody);
        setHealthState("connected");
      } catch {
        if (!cancelled) setHealthState("disconnected");
      }
    };
    refresh();
    const timer = window.setInterval(refresh, 3000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  const onOrderPlaced = async () => {
    const [orderList, positionList] = await Promise.all([
      api.listOrders(),
      api.listPositions(),
    ]);
    setOrders(orderList);
    setPositions(positionList);
  };

  const onExecuted = async () => {
    const [executionList, orderList] = await Promise.all([
      api.listExecutions(),
      api.listOrders(),
    ]);
    setExecutions(executionList);
    setOrders(orderList);
  };

  return (
    <div className="app">
      <header className="app-header">
        <h1>Trading Terminal</h1>
        <span className={`health health-${healthState}`}>{healthState}</span>
      </header>
      <MetricsStrip health={health} metrics={metrics} />
      <main className="grid">
        <section className="panel">
          <MarketWatch symbols={WATCHED_SYMBOLS} />
        </section>
        <section className="panel">
          <OrderEntry onOrderPlaced={onOrderPlaced} />
        </section>
        <section className="panel">
          <OrderBlotter orders={orders} />
        </section>
        <section className="panel">
          <Positions positions={positions} />
        </section>
        <section className="panel">
          <Executions executions={executions} onExecuted={onExecuted} />
        </section>
        <section className="panel panel-wide">
          <ActivityMonitor events={market.events} />
        </section>
      </main>
    </div>
  );
}
