import type { MarketDataEvent } from "../types";

interface Props {
  events: MarketDataEvent[];
}

export default function ActivityMonitor({ events }: Props) {
  return (
    <div>
      <h2>Market Activity</h2>
      <div className="activity">
        {events.length === 0 && <div className="empty">Waiting for events...</div>}
        {events.map((event, index) => (
          <div key={`${event.occurred_at}-${index}`} className="activity-row">
            <span className="activity-type">{event.event_type}</span>
            <span className="activity-time">{new Date(event.occurred_at).toLocaleTimeString()}</span>
            <span className="activity-payload">
              {event.event_type === "QuoteUpdated" && (
                <>bid {String(event.bid_price)} / ask {String(event.ask_price)}</>
              )}
              {event.event_type === "MarketTradeReceived" && (
                <>trade {String(event.price)} x {String(event.quantity)}</>
              )}
              {event.event_type === "MarketSnapshotUpdated" && (
                <>last {String(event.last_price)} vol {String(event.volume)}</>
              )}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}