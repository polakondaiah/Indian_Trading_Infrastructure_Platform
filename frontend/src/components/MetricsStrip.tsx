import type { Health, Metrics } from "../types";

interface Props {
  health: Health | null;
  metrics: Metrics | null;
}

export default function MetricsStrip({ health, metrics }: Props) {
  return (
    <div className="metrics-strip">
      {health && (
        <div className="metric">
          <span className="metric-label">Backend</span>
          <span>{health.gateway_backend ?? "-"}</span>
        </div>
      )}
      {health && health.session_active !== null && (
        <div className="metric">
          <span className="metric-label">Session</span>
          <span>{health.session_active ? "active" : "down"}</span>
        </div>
      )}
      {metrics && (
        <>
          <div className="metric">
            <span className="metric-label">Open Orders</span>
            <span>{metrics.open_orders}</span>
          </div>
          <div className="metric">
            <span className="metric-label">Filled</span>
            <span>{metrics.filled_orders}</span>
          </div>
          <div className="metric">
            <span className="metric-label">Trades</span>
            <span>{metrics.trades}</span>
          </div>
          <div className="metric">
            <span className="metric-label">Executions</span>
            <span>{metrics.executions}</span>
          </div>
          <div className="metric">
            <span className="metric-label">Traded Notional</span>
            <span>{metrics.traded_notional}</span>
          </div>
        </>
      )}
    </div>
  );
}
