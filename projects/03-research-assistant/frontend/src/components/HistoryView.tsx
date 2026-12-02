import React, { useState } from "react";
import { Trash2, FolderOpen } from "lucide-react";
import { deleteResearchRun } from "../api";
import { fmtNum, type ResearchRunSummary } from "../types";

interface Props {
  runs: ResearchRunSummary[];
  onOpenRun: (runId: string) => Promise<void>;
  onRefresh: () => Promise<void>;
}

export const HistoryView: React.FC<Props> = ({ runs, onOpenRun, onRefresh }) => {
  const [error, setError] = useState<string | null>(null);

  const handleDelete = async (runId: string) => {
    setError(null);
    try {
      await deleteResearchRun(runId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  return (
    <div className="card">
      <h3>Saved research runs ({runs.length})</h3>
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}
      {runs.length === 0 ? (
        <p style={{ color: "var(--muted)" }}>No research runs saved yet.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Topic</th>
              <th>Mode</th>
              <th>Depth</th>
              <th>Latency</th>
              <th>Cost</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.run_id}>
                <td>{r.topic}</td>
                <td>{r.search_mode}</td>
                <td>{r.depth}</td>
                <td>
                  {typeof r.total_latency_ms === "number" ? `${r.total_latency_ms}ms` : "n/a"}
                </td>
                <td>${fmtNum(r.total_cost_usd, 5)}</td>
                <td>
                  <div className="row">
                    <button type="button" className="btn" onClick={() => onOpenRun(r.run_id)}>
                      <FolderOpen size={13} /> Open
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger"
                      onClick={() => handleDelete(r.run_id)}
                    >
                      <Trash2 size={13} /> Delete
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
};
