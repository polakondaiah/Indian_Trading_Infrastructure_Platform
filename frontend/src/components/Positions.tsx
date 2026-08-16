import type { Position } from "../types";

interface Props {
  positions: Position[];
}

export default function Positions({ positions }: Props) {
  const totalUnrealized = positions.reduce(
    (sum, p) => sum + Number(p.unrealized_pnl),
    0,
  );
  const totalRealized = positions.reduce(
    (sum, p) => sum + Number(p.realized_pnl),
    0,
  );

  return (
    <div>
      <h2>Positions</h2>
      <table>
        <thead>
          <tr>
            <th>Symbol</th>
            <th>Qty</th>
            <th>Avg Cost</th>
            <th>Last</th>
            <th>Unrealized</th>
            <th>Realized</th>
          </tr>
        </thead>
        <tbody>
          {positions.length === 0 && (
            <tr>
              <td colSpan={6} className="empty">
                No positions
              </td>
            </tr>
          )}
          {positions.map((position) => {
            const pnl = Number(position.unrealized_pnl);
            return (
              <tr key={position.instrument_id}>
                <td>{position.symbol}</td>
                <td>{position.quantity}</td>
                <td>{position.average_cost}</td>
                <td>{position.last_price ?? "-"}</td>
                <td className={pnl >= 0 ? "positive" : "negative"}>
                  {position.unrealized_pnl}
                </td>
                <td>{position.realized_pnl}</td>
              </tr>
            );
          })}
          {positions.length > 0 && (
            <tr className="total-row">
              <td>Total</td>
              <td />
              <td />
              <td />
              <td className={totalUnrealized >= 0 ? "positive" : "negative"}>
                {totalUnrealized.toFixed(2)}
              </td>
              <td>{totalRealized.toFixed(2)}</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}