import { useEffect, useRef, useState } from "react";
import type { MarketDataEvent } from "../types";

export function useMarketDataTopic() {
  const [events, setEvents] = useState<MarketDataEvent[]>([]);
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    const socket = new WebSocket(`ws://${window.location.host}/ws/market-data`);
    socketRef.current = socket;
    socket.onmessage = (message) => {
      try {
        const data = JSON.parse(message.data as string) as MarketDataEvent;
        setEvents((prev) => [data, ...prev].slice(0, 100));
      } catch {
        // ignore malformed frames
      }
    };
    return () => {
      socket.close();
    };
  }, []);

  return { events, socket: socketRef.current };
}
