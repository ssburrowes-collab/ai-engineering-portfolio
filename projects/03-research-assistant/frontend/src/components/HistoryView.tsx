import React, { useMemo, useState } from "react";
import { FolderOpen, RefreshCw, Trash2, X } from "lucide-react";
import { deleteResearchRun } from "../api";
import { fmtNum, formatShortDate, type ResearchRunSummary } from "../types";

interface Props {
  loading: boolean;
  runs: ResearchRunSummary[];
  activeRunId: string | null;
  onOpenRun: (runId: string) => Promise<void>;
  onRefresh: () => Promise<void>;
}

export const HistoryView: React.FC<Props> = ({
  loading,
  runs,
  activeRunId,
  onOpenRun,
  onRefresh,
}) => {
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const filteredRuns = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return runs;
    return runs.filter((r) =>
      `${r.topic} ${r.model} ${r.search_mode} ${r.depth}`.toLowerCase().includes(q),
    );
  }, [runs, searchQuery]);

  const handleOpen = async (runId: string) => {
    setBusyId(runId);
    setError(null);
    try {
      await onOpenRun(runId);
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (runId: string) => {
    setBusyId(runId);
    setError(null);
    try {
      await deleteResearchRun(runId);
      setConfirmDeleteId(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusyId(null);
    }
  };

  const handleManualRefresh = async () => {
    setRefreshing(true);
    try {
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div className="card">
      <div className="row-between mb-md">
        <h2>Saved research runs ({runs.length})</h2>
        <div className="row">
          <input
            type="search"
            aria-label="Filter saved runs"
            placeholder="Filter by topic or model..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          <button
            type="button"
            className="btn btn-sm"
            disabled={refreshing}
            onClick={() => void handleManualRefresh()}
          >
            <RefreshCw size={14} aria-hidden="true" />
            <span>{refreshing ? "Refreshing..." : "Refresh"}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="error-banner" role="alert">
          <div className="row-between">
            <span>{error}</span>
            <button
              type="button"
              className="btn btn-sm"
              aria-label="Dismiss error"
              onClick={() => setError(null)}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {loading && runs.length === 0 ? (
        <div className="skeleton-block">Loading saved research runs...</div>
      ) : filteredRuns.length === 0 ? (
        <p className="muted">
          {runs.length === 0
            ? "No research runs saved yet."
            : "No saved runs match your filter."}
        </p>
      ) : (
        <div className="table-wrap">
          <table className="responsive-table">
            <thead>
              <tr>
                <th scope="col">Topic</th>
                <th scope="col">Model</th>
                <th scope="col">Mode / Depth</th>
                <th scope="col" className="text-right">
                  Latency
                </th>
                <th scope="col" className="text-right">
                  Cost
                </th>
                <th scope="col">Created</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredRuns.map((r) => {
                const isActive = activeRunId === r.run_id;
                const isBusy = busyId === r.run_id;
                return (
                  <tr key={r.run_id}>
                    <td data-label="Topic">
                      <div className="row">
                        <span>{r.topic}</span>
                        {isActive && <span className="badge badge-ok">Open</span>}
                        {r.budget_exceeded && (
                          <span className="badge badge-warn">Budget Cap Reached</span>
                        )}
                      </div>
                    </td>
                    <td data-label="Model">
                      <code>{r.model}</code>
                    </td>
                    <td data-label="Mode / Depth">
                      <span className="badge badge-muted">
                        {r.search_mode} / {r.depth}
                      </span>
                    </td>
                    <td data-label="Latency" className="text-right num">
                      {typeof r.total_latency_ms === "number" ? `${r.total_latency_ms}ms` : "n/a"}
                    </td>
                    <td data-label="Cost" className="text-right num">
                      ${fmtNum(r.total_cost_usd, 5)}
                    </td>
                    <td data-label="Created" className="muted small">
                      {formatShortDate(r.created_at)}
                    </td>
                    <td data-label="Actions">
                      <div className="row">
                        <button
                          type="button"
                          className="btn btn-sm"
                          aria-label={`Open run ${r.topic}`}
                          disabled={isBusy}
                          onClick={() => void handleOpen(r.run_id)}
                        >
                          <FolderOpen size={13} aria-hidden="true" />
                          <span>{isBusy ? "Opening..." : "Open"}</span>
                        </button>
                        {confirmDeleteId === r.run_id ? (
                          <>
                            <button
                              type="button"
                              className="btn btn-sm btn-danger-solid"
                              disabled={isBusy}
                              onClick={() => void handleDelete(r.run_id)}
                            >
                              {isBusy ? "Deleting..." : "Confirm delete"}
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={isBusy}
                              onClick={() => setConfirmDeleteId(null)}
                            >
                              Keep
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            aria-label={`Delete run ${r.topic}`}
                            disabled={isBusy}
                            onClick={() => setConfirmDeleteId(r.run_id)}
                          >
                            <Trash2 size={13} aria-hidden="true" />
                            <span>Delete</span>
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
