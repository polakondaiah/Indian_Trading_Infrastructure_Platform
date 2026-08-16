import { useState } from "react";
import { api } from "../api";
import type { ExecutionState } from "../types";

interface Props {
  executions: ExecutionState[];
  onExecuted: () => Promise<void>;
}

const ALGORITHMS = ["TWAP", "VWAP", "POV", "ICEBERG"];

export default function Executions({ executions, onExecuted }: Props) {
  const [algorithm, setAlgorithm] = useState("TWAP");
  const [quantity, setQuantity] = useState(100);
  const [sliceCount, setSliceCount] = useState(5);
  const [participation, setParticipation] = useState(10);
  const [status, setStatus] = useState("");

  const submit = async () => {
    setStatus("submitting...");
    try {
      const payload = {
        execution_id: `web-${Date.now()}`,
        user_id: "user-1",
        account_id: "acct-1",
        instrument: {
          instrument_id: "inst-nifty",
          exchange: "NSE",
          symbol: "NIFTY",
          instrument_type: "FUTURES",
          lot_size: 25,
        },
        side: "BUY" as const,
        target_quantity: quantity,
        algorithm,
        order_type: "MARKET" as const,
        limit_price: null,
        slice_count: algorithm === "POV" ? null : sliceCount,
        participation_rate: algorithm === "POV" ? participation : null,
      };
      const resp = await api.createExecution(payload);
      setStatus(`execution ${resp.execution_id} ${resp.status}`);
      await onExecuted();
    } catch (err) {
      setStatus((err as Error).message);
    }
  };

  return (
    <div>
      <h2>Algorithmic Execution</h2>
      <div className="form-row">
        <label>
          Algorithm
          <select
            value={algorithm}
            onChange={(e) => setAlgorithm(e.target.value)}
          >
            {ALGORITHMS.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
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
        {algorithm !== "POV" && (
          <label>
            Slices
            <input
              type="number"
              min={1}
              value={sliceCount}
              onChange={(e) => setSliceCount(Number(e.target.value))}
            />
          </label>
        )}
        {algorithm === "POV" && (
          <label>
            Participation %
            <input
              type="number"
              min={1}
              max={100}
              value={participation}
              onChange={(e) => setParticipation(Number(e.target.value))}
            />
          </label>
        )}
      </div>
      <button onClick={submit}>Run Algorithm</button>
      {status && <div className="status">{status}</div>}

      <table>
        <thead>
          <tr>
            <th>Execution</th>
            <th>Target</th>
            <th>Executed</th>
            <th>Remaining</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {executions.length === 0 && (
            <tr>
              <td colSpan={5} className="empty">
                No executions yet
              </td>
            </tr>
          )}
          {executions.map((execution) => (
            <tr key={execution.execution_id}>
              <td>{execution.execution_id}</td>
              <td>{execution.target_quantity}</td>
              <td>{execution.executed_quantity}</td>
              <td>{execution.remaining_quantity}</td>
              <td>
                <span className={`pill pill-${execution.status.toLowerCase()}`}>
                  {execution.status}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
