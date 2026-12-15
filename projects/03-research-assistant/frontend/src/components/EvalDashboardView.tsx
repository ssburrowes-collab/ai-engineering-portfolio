import React, { useEffect, useRef, useState } from "react";
import { Play, Square, X } from "lucide-react";
import { triggerEvalRun } from "../api";
import {
  fmtNum,
  fmtPct,
  formatShortDate,
  type EvalRunReport,
  type EvalRunSummary,
  type ModelInfo,
  type ResearchDepth,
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
  const [depth, setDepth] = useState<ResearchDepth>("deep");
  const [model, setModel] = useState(defaultModel);
  const [modelTouched, setModelTouched] = useState(false);
  const [maxCostStr, setMaxCostStr] = useState("0.25");
  const [busy, setBusy] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [confirmLive, setConfirmLive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastReport, setLastReport] = useState<EvalRunReport | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (models.length === 0 || modelTouched) return;
    if (models.some((m) => m.id === defaultModel)) {
      setModel(defaultModel);
    } else {
      setModel(models[0].id);
    }
  }, [defaultModel, models, modelTouched]);

  useEffect(() => {
    if (!busy) {
      setElapsedSec(0);
      return;
    }
    const id = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [busy]);

  const validateCost = (): { ok: true; value: number | undefined } | { ok: false } => {
    const trimmed = maxCostStr.trim();
    if (trimmed === "") {
      if (mode === "live") {
        setError("Max Cost ($) is required for live OpenRouter evaluation runs.");
        return { ok: false };
      }
      return { ok: true, value: undefined };
    }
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

    const controller = new AbortController();
    abortRef.current = controller;
    setConfirmLive(false);
    setBusy(true);
    try {
      const report = await triggerEvalRun(
        {
          mode,
          depth,
          model: model || defaultModel,
          max_cost_usd: parsed.value,
        },
        controller.signal,
      );
      setLastReport(report);
      await onRefresh();
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setError("Evaluation run cancelled.");
      } else {
        setError(err instanceof Error ? err.message : "Eval run failed");
      }
    } finally {
      abortRef.current = null;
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

  const selectedModel = models.find((m) => m.id === model);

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
        <h2>Run 12-topic golden research suite</h2>
        <div className="form-grid-4">
          <label className="field">
            <span>Evaluation mode</span>
            <select
              aria-label="Evaluation mode"
              value={mode}
              onChange={(e) => {
                setMode(e.target.value as "mock" | "live");
                setConfirmLive(false);
              }}
              disabled={busy}
            >
              <option value="mock">Mock mode ($0.00 offline)</option>
              <option value="live" disabled={!openrouterConfigured}>
                Live (OpenRouter{openrouterConfigured ? "" : " - key required"})
              </option>
            </select>
          </label>

          <label className="field">
            <span>Research depth</span>
            <select
              aria-label="Evaluation depth"
              value={depth}
              onChange={(e) => setDepth(e.target.value as ResearchDepth)}
              disabled={busy}
            >
              <option value="deep">Deep (3 sub-questions, 6 sources)</option>
              <option value="shallow">Shallow (1 query, 2 sources)</option>
            </select>
          </label>

          <label className="field">
            <span>Model</span>
            <select
              aria-label="Evaluation model"
              value={model}
              onChange={(e) => {
                setModelTouched(true);
                setModel(e.target.value);
              }}
              disabled={busy || models.length === 0}
            >
              {models.length === 0 ? (
                <option value="">Loading models...</option>
              ) : (
                models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="field">
            <span>Max Cost ($)</span>
            <input
              type="number"
              step="0.05"
              min="0"
              value={maxCostStr}
              onChange={(e) => setMaxCostStr(e.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        {mode === "live" && (
          <div className="info-banner" role="note">
            Live mode runs 12 topics against OpenRouter
            {selectedModel
              ? ` (${selectedModel.label}: $${selectedModel.prompt_per_1m_usd}/1M in, $${selectedModel.completion_per_1m_usd}/1M out)`
              : ""}
            . Execution stops early if spend reaches Max Cost ($).
          </div>
        )}

        <div className="row mt-md" role="status" aria-live="polite">
          {!confirmLive ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleRunClick}
              disabled={busy}
            >
              <Play size={14} aria-hidden="true" />
              <span>{busy ? `Running (${elapsedSec}s)...` : "Run Evaluation"}</span>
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

          {busy && (
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => abortRef.current?.abort()}
            >
              <Square size={13} aria-hidden="true" />
              <span>Cancel run</span>
            </button>
          )}
        </div>
      </div>

      {lastReport && (
        <div className="card" aria-live="polite">
          <div className="row-between mb-sm">
            <h2>
              Latest run details: <code>{lastReport.summary.run_id}</code> (
              {lastReport.summary.passed_count}/{lastReport.summary.case_count} passed)
            </h2>
            <button type="button" className="btn btn-sm" onClick={() => setLastReport(null)}>
              Hide details
            </button>
          </div>
          {lastReport.results.length === 0 ? (
            <p className="muted">No topic results recorded (aborted before first case).</p>
          ) : (
            <div className="table-wrap">
              <table className="responsive-table">
                <thead>
                  <tr>
                    <th scope="col">Case ID</th>
                    <th scope="col">Status</th>
                    <th scope="col" className="text-right">
                      Score
                    </th>
                    <th scope="col" className="text-right">
                      Latency
                    </th>
                    <th scope="col" className="text-right">
                      Cost
                    </th>
                    <th scope="col">Error</th>
                  </tr>
                </thead>
                <tbody>
                  {lastReport.results.map((c) => (
                    <tr key={c.case_id}>
                      <td data-label="Case ID">
                        <code>{c.case_id}</code>
                      </td>
                      <td data-label="Status">
                        <span className={c.passed ? "badge badge-ok" : "badge badge-error"}>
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
                  <th scope="col">Run ID</th>
                  <th scope="col">Model</th>
                  <th scope="col">Prompt</th>
                  <th scope="col">Mode</th>
                  <th scope="col" className="text-right">
                    Pass Rate
                  </th>
                  <th scope="col" className="text-right">
                    Mean Score
                  </th>
                  <th scope="col" className="text-right">
                    Source Recall
                  </th>
                  <th scope="col" className="text-right">
                    Citation Validity
                  </th>
                  <th scope="col" className="text-right">
                    p50 / p95
                  </th>
                  <th scope="col" className="text-right">
                    Cost
                  </th>
                  <th scope="col">Created</th>
                  <th scope="col">Status</th>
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
                      <span className="badge badge-muted">{r.mode}</span>
                    </td>
                    <td data-label="Pass Rate" className="text-right num">
                      {fmtPct(r.case_count ? r.passed_count / r.case_count : 0)} ({r.passed_count}/
                      {r.case_count})
                    </td>
                    <td data-label="Mean Score" className="text-right num">
                      {fmtNum(r.mean_score, 3)}
                    </td>
                    <td data-label="Source Recall" className="text-right num">
                      {fmtNum(r.extra_metrics?.mean_source_recall, 3)}
                    </td>
                    <td data-label="Citation Validity" className="text-right num">
                      {fmtNum(r.extra_metrics?.citation_validity_rate, 3)}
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
