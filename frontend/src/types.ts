export type Side = "BUY" | "SELL";
export type OrderType = "MARKET" | "LIMIT";

export interface Instrument {
  instrument_id: string;
  exchange: string;
  symbol: string;
  instrument_type: string;
  lot_size: number;
}

export interface OrderRequest {
  client_order_id: string;
  user_id: string;
  account_id: string;
  instrument: Instrument;
  side: Side;
  order_type: OrderType;
  quantity: number;
  price: number | null;
}

export interface Order {
  order_id: string;
  client_order_id: string;
  strategy_id: string | null;
  user_id: string;
  account_id: string;
  exchange: string;
  symbol: string;
  instrument_id: string;
  side: Side;
  order_type: OrderType;
  quantity: number;
  filled_quantity: number;
  remaining_quantity: number;
  price: string | null;
  status: string;
  average_fill_price: string;
  exchange_order_id: string;
  created_at: string;
  updated_at: string;
}

export interface Position {
  account_id: string;
  instrument_id: string;
  exchange: string;
  symbol: string;
  quantity: number;
  average_cost: string;
  realized_pnl: string;
  unrealized_pnl: string;
  last_price: string | null;
  updated_at: string;
}

export interface MarketSnapshot {
  instrument_id: string;
  symbol: string;
  exchange: string;
  last_price: string | null;
  bid_price: string | null;
  bid_quantity: number;
  ask_price: string | null;
  ask_quantity: number;
  volume: number;
  timestamp: string;
}

export interface MarketDataEvent {
  event_type: string;
  order_id?: string | null;
  occurred_at: string;
  payload: Record<string, unknown>;
  symbol?: string;
  bid_price?: number | null;
  ask_price?: number | null;
  bid_quantity?: number;
  ask_quantity?: number;
  price?: number | null;
  quantity?: number;
  volume?: number;
  last_price?: number | null;
}

export interface ExecutionState {
  execution_id: string;
  target_quantity: number;
  executed_quantity: number;
  remaining_quantity: number;
  status: string;
  start_time: string;
  end_time: string | null;
}

export interface CreateOrderResponse {
  order_id: string;
  accepted: boolean;
  status: string;
}

export interface CreateExecutionRequest {
  execution_id: string;
  user_id: string;
  account_id: string;
  instrument: Instrument;
  side: Side;
  target_quantity: number;
  algorithm: string;
  order_type: OrderType;
  limit_price: number | null;
  slice_count?: number | null;
  participation_rate?: number | null;
}

export interface MarketDataTopic {
  symbol: string;
  snapshot: MarketSnapshot;
}

export interface Health {
  status: string;
  context?: string;
  gateway_backend?: string;
  gateway_connected?: boolean;
  session_active?: boolean | null;
  market_data_ready?: boolean | null;
  market_symbols?: string[];
  open_orders?: number | null;
}

export interface Portfolio {
  account_id: string | null;
  positions: Position[];
  total_unrealized_pnl: string;
  total_realized_pnl: string;
  position_count: number;
}

export interface Metrics {
  total_orders: number;
  open_orders: number;
  filled_orders: number;
  rejected_orders: number;
  cancelled_orders: number;
  filled_quantity: number;
  trades: number;
  traded_notional: string;
  executions: number;
  status_breakdown: Record<string, number>;
}