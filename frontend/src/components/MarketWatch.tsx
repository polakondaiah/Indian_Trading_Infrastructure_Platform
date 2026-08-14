import { useEffect, useState } from "react";
import { api } from "../api";
import type { MarketSnapshot } from "../types";

interface Props {
  symbols: string[];
}

export default function MarketWatch({ symbols }: Props) {
  const [snapshots, setSnapshots] = useState<Record<string, MarketSnapshot>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const refresh = async () => {
      try {
        const entries = await Promise.all(
          symbols.map(async (symbol) => {
            const snapshot = await api.marketSnapshot(symbol);
            return [symbol, snapshot] as const;
          }),
        );
        if (cancelled) return;
        setSnapshots(Object.fromEntries(entries));
        setError(null);
      } catch (err) {
        if (!cancelled) setError((err as Error).message);
      }
    };
    refresh();
    const timer = window.setInterval(refresh, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [symbols]);

  return (
    <div>
      <h2>Market Watch</h2>
      {error && <div className="error">{error}</div>}
      <table>
        <thead>
          <tr>
            <th>Symbol</th>
            <th>Last</th>
            <th>Bid</th>
            <th>Ask</th>
            <th>Volume</th>
          </tr>
        </thead>
        <tbody>
          {symbols.map((symbol) => {
            const snap = snapshots[symbol];
            return (
              <tr key={symbol}>
                <td>{symbol}</td>
                <td>{snap?.last_price ?? "-"}</td>
                <td>{snap?.bid_price ?? "-"}</td>
                <td>{snap?.ask_price ?? "-"}</td>
                <td>{snap?.volume ?? 0}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}