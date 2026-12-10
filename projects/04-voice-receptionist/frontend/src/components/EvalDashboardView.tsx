import React, { useEffect, useState } from "react";
import { Play, X } from "lucide-react";
import { triggerEvalRun } from "../api";
import {
  fmtNum,
  fmtPct,
  formatShortDate,
  type EvalRunReport,
  type EvalRunSummary,
  type ModelInfo,
} from "../types";

interface Props {
  loading: boolean;
  runs: EvalRunSummary[];
  models: ModelInfo[];
  defaultModel: string;
  openrouterConfigured: boolean;
  onRefresh: () => Promise<void>;
}

export const EvalDashboardView: React.FC<Props> = ({
  loading,
  runs,
  models,
  defaultModel,
  openrouterConfigured,
  onRefresh,
}) => {
  const [mode, setMode] = useState<"mock" | "live">("mock");
  const [model, setModel] = useState(defaultModel);
  const [maxCostStr, setMaxCostStr] = useState("0.25");
  const [busy, setBusy] = useState(false);
  const [confirmLive, setConfirmLive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastReport, setLastReport] = useState<EvalRunReport | null>(null);

  useEffect(() => {
    if (models.length === 0) return;
    setModel((cur) => {
      if (models.some((m) => m.id === cur)) return cur;
      return models.some((m) => m.id === defaultModel) ? defaultModel : models[0].id;
    });
  }, [defaultModel, models]);

  const selectedModel = models.find((m) => m.id === model);

  const validateCost = (): { ok: true; value: number | undefined } | { ok: false } => {
    const trimmed = maxCostStr.trim();
    if (trimmed === "") return { ok: true, value: undefined };
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed) || parsed < 0) {
      setError("Max Cost ($) must be a non-negative number.");
      return { ok: false };
    }
    return { ok: true, value: parsed };
  };

  const executeRun = async () => {
    setError(null);
    const parsed = validateCost();
    if (!parsed.ok) return;

    setConfirmLive(false);
    setBusy(true);
    try {
      const report = await triggerEvalRun({
        mode,
        model: model || defaultModel,
        max_cost_usd: parsed.value,
      });
      setLastReport(report);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Eval run failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRunClick = () => {
    setError(null);
    const parsed = validateCost();
    if (!parsed.ok) return;
    if (mode === "live" && !confirmLive) {
      setConfirmLive(true);
      return;
    }
    void executeRun();
  };

  return (
    <div>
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

      <div className="card">
        <h2>Run 12-scenario evaluation suite</h2>
        <div className="row">
          <select
            aria-label="Eval mode"
            value={mode}
            onChange={(e) => {
              setMode(e.target.value as "mock" | "live");
              setConfirmLive(false);
            }}
          >
            <option value="mock">Mock mode ($0.00 offline)</option>
            <option value="live" disabled={!openrouterConfigured}>
              Live (OpenRouter{openrouterConfigured ? "" : " - OPENROUTER_API_KEY required"})
            </option>
          </select>

          <select aria-label="Eval model" value={model} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>

          <label className="field-inline">
            <span>Max Cost ($):</span>
            <input
              type="number"
              step="0.05"
              min="0"
              value={maxCostStr}
              onChange={(e) => setMaxCostStr(e.target.value)}
              style={{ width: 92 }}
            />
          </label>

          {!confirmLive ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleRunClick}
              disabled={busy}
            >
              <Play size={14} aria-hidden="true" />
              <span>{busy ? "Running..." : "Run Evaluation"}</span>
            </button>
          ) : (
            <div className="row">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void executeRun()}
                disabled={busy}
              >
                Confirm live OpenRouter run
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => setConfirmLive(false)}
                disabled={busy}
              >
                Cancel
              </button>
            </div>
          )}
        </div>

        {mode === "live" && (
          <div className="info-banner mt-sm" role="note">
            Live mode runs 12 multi-turn caller scenarios against OpenRouter
            {selectedModel
              ? ` (${selectedModel.label}: $${selectedModel.prompt_per_1m_usd}/1M in, $${selectedModel.completion_per_1m_usd}/1M out)`
              : ""}
            . Execution stops early if spend reaches Max Cost ($).
          </div>
        )}

        <details className="disclosure mt-sm">
          <summary>Metric definitions</summary>
          <p className="muted small mt-sm">
            <strong>Tool Acc</strong>: fraction of expected tool calls invoked correctly.{" "}
            <strong>State Acc</strong>: verifies post-call SQLite appointment/escalation rows match
            the scenario. <strong>p50 / p95</strong>: median and 95th-percentile scenario latency.
          </p>
        </details>
      </div>

      {lastReport && (
        <div className="card" aria-live="polite">
          <div className="row-between mb-sm">
            <h2>
              Latest run details: <code>{lastReport.summary.run_id}</code> (
              {lastReport.summary.passed_count}/{lastReport.summary.case_count} passed)
            </h2>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setLastReport(null)}
            >
              Hide details
            </button>
          </div>
          {lastReport.results.length === 0 ? (
            <p className="muted">No scenario results recorded (aborted before first case).</p>
          ) : (
            <div className="table-wrap">
              <table className="responsive-table">
                <thead>
                  <tr>
                    <th>Scenario</th>
                    <th>Status</th>
                    <th className="text-right">Score</th>
                    <th className="text-right">Latency</th>
                    <th className="text-right">Cost</th>
                    <th>Error</th>
                  </tr>
                </thead>
                <tbody>
                  {lastReport.results.map((c) => (
                    <tr key={c.case_id}>
                      <td data-label="Scenario">
                        <code>{c.case_id}</code>
                      </td>
                      <td data-label="Status">
                        <span className={c.passed ? "badge badge-ok" : "badge badge-danger"}>
                          {c.passed ? "PASS" : "FAIL"}
                        </span>
                      </td>
                      <td data-label="Score" className="text-right num">
                        {fmtNum(c.score, 3)}
                      </td>
                      <td data-label="Latency" className="text-right num">
                        {c.latency_ms}ms
                      </td>
                      <td data-label="Cost" className="text-right num">
                        ${fmtNum(c.cost_usd, 4)}
                      </td>
                      <td data-label="Error" className="muted small">
                        {c.error || "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <div className="card">
        <h2>Evaluation runs ({runs.length})</h2>
        {loading && runs.length === 0 ? (
          <div className="skeleton-block">Loading evaluation runs...</div>
        ) : runs.length === 0 ? (
          <p className="muted">No evaluation runs recorded yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="responsive-table">
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Model</th>
                  <th>Prompt</th>
                  <th>Mode</th>
                  <th className="text-right">Pass Rate</th>
                  <th className="text-right">Mean Score</th>
                  <th className="text-right">Tool Acc</th>
                  <th className="text-right">State Acc</th>
                  <th className="text-right">p50 / p95</th>
                  <th className="text-right">Cost</th>
                  <th>Created</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.run_id}>
                    <td data-label="Run ID">
                      <code>{r.run_id}</code>
                    </td>
                    <td data-label="Model">
                      <code>{r.model}</code>
                    </td>
                    <td data-label="Prompt">
                      <code>{r.prompt_version}</code>
                    </td>
                    <td data-label="Mode">
                      <span className="badge badge-neutral">{r.mode}</span>
                    </td>
                    <td data-label="Pass Rate" className="text-right num">
                      {fmtPct(r.case_count ? r.passed_count / r.case_count : 0)} ({r.passed_count}/
                      {r.case_count})
                    </td>
                    <td data-label="Mean Score" className="text-right num">
                      {fmtNum(r.mean_score, 3)}
                    </td>
                    <td data-label="Tool Acc" className="text-right num">
                      {fmtNum(r.extra_metrics?.mean_tool_accuracy, 3)}
                    </td>
                    <td data-label="State Acc" className="text-right num">
                      {fmtNum(r.extra_metrics?.mean_state_accuracy, 3)}
                    </td>
                    <td data-label="p50 / p95" className="text-right num">
                      {typeof r.p50_latency_ms === "number" ? `${r.p50_latency_ms}` : "n/a"} /{" "}
                      {typeof r.p95_latency_ms === "number" ? `${r.p95_latency_ms}ms` : "n/a"}
                    </td>
                    <td data-label="Cost" className="text-right num">
                      ${fmtNum(r.total_cost_usd, 4)}
                    </td>
                    <td data-label="Created" className="muted small">
                      {formatShortDate(r.created_at)}
                    </td>
                    <td data-label="Status">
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
          </div>
        )}
      </div>
    </div>
  );
};
