import type { Order } from "../types";

interface Props {
  orders: Order[];
}

export default function OrderBlotter({ orders }: Props) {
  return (
    <div>
      <h2>Order Blotter</h2>
      <table>
        <thead>
          <tr>
            <th>Order</th>
            <th>Symbol</th>
            <th>Side</th>
            <th>Type</th>
            <th>Qty</th>
            <th>Filled</th>
            <th>Price</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {orders.length === 0 && (
            <tr>
              <td colSpan={8} className="empty">
                No orders yet
              </td>
            </tr>
          )}
          {orders.map((order) => (
            <tr key={order.order_id}>
              <td>{order.client_order_id}</td>
              <td>{order.symbol}</td>
              <td>{order.side}</td>
              <td>{order.order_type}</td>
              <td>{order.quantity}</td>
              <td>{order.filled_quantity}</td>
              <td>{order.average_fill_price}</td>
              <td>
                <span className={`pill pill-${order.status.toLowerCase()}`}>
                  {order.status}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}