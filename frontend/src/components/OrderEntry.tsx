import { useState } from "react";
import { api } from "../api";
import type { OrderType, Side } from "../types";

interface Props {
  onOrderPlaced: () => Promise<void>;
}

const INSTRUMENTS = [
  {
    instrument_id: "inst-nifty",
    exchange: "NSE",
    symbol: "NIFTY",
    instrument_type: "FUTURES",
    lot_size: 25,
  },
  {
    instrument_id: "inst-reliance",
    exchange: "NSE",
    symbol: "RELIANCE",
    instrument_type: "EQUITY",
    lot_size: 1,
  },
];

export default function OrderEntry({ onOrderPlaced }: Props) {
  const [symbol, setSymbol] = useState(INSTRUMENTS[0].symbol);
  const [side, setSide] = useState<Side>("BUY");
  const [orderType, setOrderType] = useState<OrderType>("MARKET");
  const [quantity, setQuantity] = useState(25);
  const [price, setPrice] = useState<string>("100");
  const [status, setStatus] = useState<string>("");

  const instrument =
    INSTRUMENTS.find((i) => i.symbol === symbol) ?? INSTRUMENTS[0];

  const submit = async () => {
    setStatus("submitting...");
    try {
      const resp = await api.createOrder({
        client_order_id: `web-${Date.now()}`,
        user_id: "user-1",
        account_id: "acct-1",
        instrument,
        side,
        order_type: orderType,
        quantity,
        price: orderType === "LIMIT" ? Number(price) : null,
      });
      setStatus(`order ${resp.order_id} ${resp.status}`);
      await onOrderPlaced();
    } catch (err) {
      setStatus((err as Error).message);
    }
  };

  return (
    <div>
      <h2>Order Entry</h2>
      <div className="form-row">
        <label>
          Symbol
          <select value={symbol} onChange={(e) => setSymbol(e.target.value)}>
            {INSTRUMENTS.map((i) => (
              <option key={i.instrument_id} value={i.symbol}>
                {i.symbol}
              </option>
            ))}
          </select>
        </label>
        <label>
          Side
          <select value={side} onChange={(e) => setSide(e.target.value as Side)}>
            <option value="BUY">BUY</option>
            <option value="SELL">SELL</option>
          </select>
        </label>
        <label>
          Type
          <select
            value={orderType}
            onChange={(e) => setOrderType(e.target.value as OrderType)}
          >
            <option value="MARKET">MARKET</option>
            <option value="LIMIT">LIMIT</option>
          </select>
        </label>
        <label>
          Qty
          <input
            type="number"
            min={1}
            value={quantity}
            onChange={(e) => setQuantity(Number(e.target.value))}
          />
        </label>
        {orderType === "LIMIT" && (
          <label>
            Price
            <input
              type="number"
              step="0.05"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
          </label>
        )}
      </div>
      <button onClick={submit}>Place Order</button>
      {status && <div className="status">{status}</div>}
    </div>
  );
}