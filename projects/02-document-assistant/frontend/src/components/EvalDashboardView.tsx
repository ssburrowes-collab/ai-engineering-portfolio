import React, { useEffect, useState } from "react";
import { Play } from "lucide-react";
import { triggerEvalRun } from "../api";
import {
  fmtNum,
  fmtPct,
  type ChunkStrategy,
  type EvalRunSummary,
  type ModelInfo,
  type RetrievalMode,
} from "../types";

interface Props {
  runs: EvalRunSummary[];
  models: ModelInfo[];
  defaultModel: string;
  openrouterConfigured: boolean;
  onRefresh: () => Promise<void>;
}

export const EvalDashboardView: React.FC<Props> = ({
  runs,
  models,
  defaultModel,
  openrouterConfigured,
  onRefresh,
}) => {
  const [mode, setMode] = useState<"mock" | "live">(openrouterConfigured ? "live" : "mock");
  const [retrievalMode, setRetrievalMode] = useState<RetrievalMode>("hybrid");
  const [chunkStrategy, setChunkStrategy] = useState<ChunkStrategy>("paragraph");
  const [model, setModel] = useState(defaultModel);
  useEffect(() => {
    if (defaultModel) setModel(defaultModel);
  }, [defaultModel]);
  useEffect(() => {
    if (openrouterConfigured) setMode("live");
  }, [openrouterConfigured]);
  const [maxCostStr, setMaxCostStr] = useState("0.25");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleRun = async () => {
    setBusy(true);
    setError(null);
    try {
      const parsedCost = maxCostStr.trim() === "" ? undefined : Number(maxCostStr);
      await triggerEvalRun({
        mode,
        retrieval_mode: retrievalMode,
        chunk_strategy: chunkStrategy,
        model: model || defaultModel,
        max_cost_usd: typeof parsedCost === "number" && Number.isFinite(parsedCost) ? parsedCost : undefined,
      });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Eval run failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      <div className="card">
        <div className="row">
          <select value={mode} onChange={(e) => setMode(e.target.value as "mock" | "live")}>
            <option value="mock">Mock mode</option>
            <option value="live" disabled={!openrouterConfigured}>
              Live (OpenRouter)
            </option>
          </select>

          <select
            value={retrievalMode}
            onChange={(e) => setRetrievalMode(e.target.value as RetrievalMode)}
          >
            <option value="hybrid">Hybrid</option>
            <option value="bm25">BM25</option>
            <option value="vector">Vector</option>
          </select>

          <select
            value={chunkStrategy}
            onChange={(e) => setChunkStrategy(e.target.value as ChunkStrategy)}
          >
            <option value="paragraph">Paragraph</option>
            <option value="fixed">Fixed</option>
          </select>

          <select value={model} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>

          <label>
            Max Cost ($):{" "}
            <input
              type="number"
              step="0.05"
              min="0"
              value={maxCostStr}
              onChange={(e) => setMaxCostStr(e.target.value)}
              style={{ width: 80 }}
            />
          </label>

          <button type="button" className="btn btn-primary" onClick={handleRun} disabled={busy}>
            <Play size={14} /> Run Evaluation
          </button>
        </div>
      </div>

      <div className="card">
        <h3>Evaluation runs ({runs.length})</h3>
        {runs.length === 0 ? (
          <p style={{ color: "var(--muted)" }}>No evaluation runs recorded yet.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Model / Config</th>
                <th>Mode</th>
                <th>Pass Rate</th>
                <th>Mean Score</th>
                <th>Recall@K</th>
                <th>MRR</th>
                <th>P50</th>
                <th>Cost</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.run_id}>
                  <td>{r.run_id}</td>
                  <td>{r.model}</td>
                  <td>{r.mode}</td>
                  <td>{fmtPct(r.case_count ? r.passed_count / r.case_count : 0)}</td>
                  <td>{fmtNum(r.mean_score, 3)}</td>
                  <td>{fmtNum(r.extra_metrics?.mean_recall_at_k, 3)}</td>
                  <td>{fmtNum(r.extra_metrics?.mean_mrr, 3)}</td>
                  <td>{typeof r.p50_latency_ms === "number" ? `${r.p50_latency_ms}ms` : "n/a"}</td>
                  <td>${fmtNum(r.total_cost_usd, 4)}</td>
                  <td>
                    {r.aborted_by_budget ? (
                      <span className="badge badge-warn">Budget Cap Reached</span>
                    ) : (
                      <span className="badge badge-ok">Completed</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
