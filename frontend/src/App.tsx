import { useEffect, useState } from "react";
import { api } from "./api";
import MarketWatch from "./components/MarketWatch";
import OrderEntry from "./components/OrderEntry";
import OrderBlotter from "./components/OrderBlotter";
import Positions from "./components/Positions";
import ActivityMonitor from "./components/ActivityMonitor";
import { useMarketDataTopic } from "./hooks/useMarketDataTopic";
import type { Order, Position } from "./types";

const WATCHED_SYMBOLS = ["NIFTY", "RELIANCE"];

export default function App() {
  const [orders, setOrders] = useState<Order[]>([]);
  const [positions, setPositions] = useState<Position[]>([]);
  const [health, setHealth] = useState<string>("connecting");
  const market = useMarketDataTopic();

  useEffect(() => {
    let cancelled = false;
    const refresh = async () => {
      try {
        const [orderList, positionList] = await Promise.all([
          api.listOrders(),
          api.listPositions(),
        ]);
        if (cancelled) return;
        setOrders(orderList);
        setPositions(positionList);
        setHealth("connected");
      } catch {
        if (!cancelled) setHealth("disconnected");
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
    setOrders(await api.listOrders());
  };

  return (
    <div className="app">
      <header className="app-header">
        <h1>Trading Terminal</h1>
        <span className={`health health-${health}`}>{health}</span>
      </header>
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
        <section className="panel panel-wide">
          <ActivityMonitor events={market.events} />
        </section>
      </main>
    </div>
  );
}