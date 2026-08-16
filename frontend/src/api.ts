import type {
  CreateExecutionRequest,
  CreateOrderResponse,
  ExecutionState,
  Health,
  MarketSnapshot,
  Metrics,
  Order,
  OrderRequest,
  Portfolio,
  Position,
} from "./types";

const BASE = "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!resp.ok) {
    const body = await resp.text();
    throw new Error(`API ${resp.status}: ${body}`);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  health: () =>
    fetch("/health").then((resp) => resp.json() as Promise<Health>),
  createOrder: (order: OrderRequest) =>
    request<CreateOrderResponse>("/orders", {
      method: "POST",
      body: JSON.stringify(order),
    }),
  listOrders: () => request<Order[]>("/orders"),
  listPositions: () => request<Position[]>("/positions"),
  listTrades: () => request<unknown[]>("/trades"),
  portfolio: () => request<Portfolio>("/portfolio"),
  metrics: () => request<Metrics>("/metrics"),
  marketSnapshot: (symbol: string) =>
    request<MarketSnapshot>(`/market-data/${symbol}/snapshot`),
  marketQuote: (symbol: string) =>
    request<Record<string, unknown>>(`/market-data/${symbol}/quote`),
  createExecution: (execution: CreateExecutionRequest) =>
    request<ExecutionState>("/executions", {
      method: "POST",
      body: JSON.stringify(execution),
    }),
  getExecution: (executionId: string) =>
    request<ExecutionState>(`/executions/${executionId}`),
  listExecutions: () => request<ExecutionState[]>("/executions"),
};
