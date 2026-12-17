import { useCallback, useEffect, useState } from "react";
import { Play, RefreshCw } from "lucide-react";
import {
  compareEvalRuns,
  fetchEvalRun,
  fetchEvalRuns,
  triggerEvalRun,
} from "../api";
import type { ModelsStatus } from "../App";
import type {
  EvalComparison,
  EvalRunReport,
  EvalRunSummary,
  ModelInfo,
} from "../types";

interface EvalDashboardViewProps {
  models: ModelInfo[];
  modelsStatus: ModelsStatus;
  defaultModel: string;
  initialRunId?: string | null;
  onSelectedRunChange?: (runId: string | null) => void;
  onRetryModels: () => void;
}

function deltaClass(val: number | null, invertGood = false): string {
  if (val === null || val === 0) return "";
  const isGood = invertGood ? val < 0 : val > 0;
  return isGood ? "delta-pos" : "delta-neg";
}

export function EvalDashboardView({
  models,
  modelsStatus,
  defaultModel,
  initialRunId = null,
  onSelectedRunChange,
  onRetryModels,
}: EvalDashboardViewProps) {
  const [runs, setRuns] = useState<EvalRunSummary[]>([]);
  const [loadingRuns, setLoadingRuns] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [selectedRun, setSelectedRun] = useState<EvalRunReport | null>(null);
  const [baselineId, setBaselineId] = useState<string>("");
  const [candidateId, setCandidateId] = useState<string>("");
  const [comparison, setComparison] = useState<EvalComparison | null>(null);
  const [runModel, setRunModel] = useState<string>(defaultModel);
  const [userPickedModel, setUserPickedModel] = useState(false);
  const [runMode, setRunMode] = useState<"mock" | "live">("mock");
  const [maxCost, setMaxCost] = useState<string>("0.25");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!userPickedModel && defaultModel) {
      setRunModel(defaultModel);
    }
  }, [defaultModel, userPickedModel]);

  useEffect(() => {
    onSelectedRunChange?.(selectedRun?.summary.run_id ?? null);
  }, [selectedRun, onSelectedRunChange]);

  const loadRunDetail = useCallback(async (runId: string) => {
    setLoadingDetail(true);
    try {
      const rep = await fetchEvalRun(runId);
      setSelectedRun(rep);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load eval run.");
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  const loadRuns = useCallback(async () => {
    setLoadingRuns(true);
    setError(null);
    try {
      const list = await fetchEvalRuns();
      setRuns(list);
      if (list.length > 0) {
        const targetId =
          initialRunId && list.some((r) => r.run_id === initialRunId)
            ? initialRunId
            : list[0].run_id;
        const detail = await fetchEvalRun(targetId);
        setSelectedRun(detail);
      }
      if (list.length >= 2) {
        setCandidateId((prev) => prev || list[0].run_id);
        setBaselineId((prev) => prev || list[1].run_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load eval runs.");
    } finally {
      setLoadingRuns(false);
    }
  }, [initialRunId]);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  useEffect(() => {
    if (!baselineId || !candidateId || baselineId === candidateId) {
      setComparison(null);
      return;
    }
    compareEvalRuns(baselineId, candidateId)
      .then(setComparison)
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Comparison failed.")
      );
  }, [baselineId, candidateId]);

  async function handleRunEval() {
    setRunning(true);
    setError(null);
    const parsedMaxCost = maxCost.trim() === "" ? 0.25 : Number(maxCost);
    try {
      const report = await triggerEvalRun({
        model: runModel || defaultModel,
        mode: runMode,
        max_cost_usd: Number.isFinite(parsedMaxCost) ? parsedMaxCost : 0.25,
      });
      setSelectedRun(report);
      const list = await fetchEvalRuns();
      setRuns(list);
      if (list.length >= 2) {
        setCandidateId(list[0].run_id);
        setBaselineId(list[1].run_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Eval run failed.");
    } finally {
      setRunning(false);
    }
  }

  const activeSummary = selectedRun?.summary ?? runs[0] ?? null;

  return (
    <div className="stack">
      <div className="view-header">
        <div>
          <h1 className="view-title">
            Evaluation Suite Runner
            {activeSummary ? ` (${activeSummary.case_count} Golden Invoices)` : ""}
          </h1>
          <p className="view-subtitle">
            Compare model extraction accuracy, routing accuracy, latency, and USD cost.
          </p>
        </div>
      </div>

      <div className="card stack">
        <div className="row eval-runner-bar">
          <div className="field" style={{ minWidth: 210, flex: "1 1 220px" }}>
            <label htmlFor="eval-model">Model</label>
            <div className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
              <select
                id="eval-model"
                style={{ flex: 1, minWidth: 190 }}
                value={models.length > 0 ? runModel : ""}
                disabled={modelsStatus !== "ready" || models.length === 0}
                onChange={(e) => {
                  setUserPickedModel(true);
                  setRunModel(e.target.value);
                }}
              >
                {modelsStatus === "loading" && (
                  <option value="">Loading models...</option>
                )}
                {modelsStatus === "error" && (
                  <option value="">Models unavailable</option>
                )}
                {modelsStatus === "ready" && models.length === 0 && (
                  <option value="">No models configured</option>
                )}
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
              {modelsStatus === "error" && (
                <button
                  type="button"
                  className="btn"
                  onClick={onRetryModels}
                  aria-label="Retry loading models"
                >
                  <RefreshCw size={13} aria-hidden="true" />
                </button>
              )}
            </div>
          </div>

          <div className="field" style={{ minWidth: 165 }}>
            <label htmlFor="eval-mode">Mode</label>
            <select
              id="eval-mode"
              value={runMode}
              onChange={(e) => setRunMode(e.target.value as "mock" | "live")}
            >
              <option value="mock">Mock ($0.00)</option>
              <option value="live">Live (OpenRouter)</option>
            </select>
          </div>

          <div className="field" style={{ width: 120 }}>
            <label htmlFor="eval-cap">Max Cost ($)</label>
            <input
              id="eval-cap"
              type="number"
              step="0.05"
              className="mono num"
              value={maxCost}
              onChange={(e) => setMaxCost(e.target.value)}
            />
          </div>

          <button
            type="button"
            className="btn btn-primary"
            style={{ alignSelf: "flex-end" }}
            disabled={running || modelsStatus === "error"}
            onClick={handleRunEval}
          >
            <Play size={14} aria-hidden="true" /> {running ? "Running..." : "Run Eval"}
          </button>
        </div>

        <span className="field-hint">
          Live runs stop early if cumulative spend reaches Max Cost ($). Mock runs execute
          locally at $0.00.
        </span>

        {error && (
          <div className="banner banner-error banner-with-action" role="alert">
            <span>{error}</span>
            <button
              type="button"
              className="btn btn-compact"
              onClick={() => void loadRuns()}
            >
              <RefreshCw size={13} aria-hidden="true" /> Retry
            </button>
          </div>
        )}
      </div>

      {activeSummary && (
        <div className="stack">
          {activeSummary.aborted_by_budget && (
            <div className="banner banner-warn">
              <span className="pill pill-needs_review">Budget Cap Reached</span>{" "}
              Run {activeSummary.run_id} stopped early at $
              {activeSummary.total_cost_usd.toFixed(4)}.
            </div>
          )}
          <div className="card" style={{ padding: 0, overflow: "hidden" }}>
            <div className="ledger-strip ledger-strip-flush">
              <div className="ledger-cell">
                <div className="kpi-label">Mean Score</div>
                <div className="kpi-value mono">
                  {(activeSummary.mean_score * 100).toFixed(1)}%
                </div>
              </div>
              <div className="ledger-cell">
                <div className="kpi-label">Routing Accuracy</div>
                <div className="kpi-value mono">
                  {((activeSummary.extra_metrics.routing_accuracy ?? 0) * 100).toFixed(1)}%
                </div>
              </div>
              <div className="ledger-cell">
                <div className="kpi-label">Passed Cases</div>
                <div className="kpi-value mono">
                  {activeSummary.passed_count} / {activeSummary.case_count}
                </div>
              </div>
              <div className="ledger-cell">
                <div className="kpi-label">Latency (p50 / p95)</div>
                <div className="kpi-value mono" style={{ fontSize: 18 }}>
                  {activeSummary.p50_latency_ms} / {activeSummary.p95_latency_ms} ms
                </div>
              </div>
              <div className="ledger-cell">
                <div className="kpi-label">Total Cost</div>
                <div className="kpi-value mono">
                  ${activeSummary.total_cost_usd.toFixed(4)}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {selectedRun && (
        <div className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 className="card-title" style={{ margin: 0 }}>
              Per-Case Results ({selectedRun.summary.run_id})
            </h2>
            {loadingDetail && (
              <span className="status-badge" role="status" aria-live="polite">
                Loading run...
              </span>
            )}
          </div>
          {selectedRun.results.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--text-muted)" }}>
              No individual case results were returned for this run.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="responsive-table">
                <thead>
                  <tr>
                    <th>Case ID</th>
                    <th>Result</th>
                    <th className="num">Score</th>
                    <th className="num">Latency</th>
                    <th className="num">Cost</th>
                    <th>Tags / Error</th>
                  </tr>
                </thead>
                <tbody>
                  {selectedRun.results.map((c) => (
                    <tr key={c.case_id}>
                      <td data-label="Case ID" className="mono">
                        {c.case_id}
                      </td>
                      <td data-label="Result">
                        <span
                          className={`pill ${
                            c.passed ? "pill-approved" : "pill-rejected"
                          }`}
                        >
                          {c.passed ? "Pass" : "Fail"}
                        </span>
                      </td>
                      <td data-label="Score" className="mono num">
                        {(c.score * 100).toFixed(1)}%
                      </td>
                      <td data-label="Latency" className="mono num">
                        {c.latency_ms} ms
                      </td>
                      <td data-label="Cost" className="mono num">
                        ${c.cost_usd.toFixed(5)}
                      </td>
                      <td data-label="Tags / Error">
                        {c.error ? (
                          <span style={{ color: "var(--err)", fontSize: 12 }}>
                            {c.error}
                          </span>
                        ) : c.tags.length > 0 ? (
                          <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                            {c.tags.join(", ")}
                          </span>
                        ) : (
                          <span style={{ color: "var(--text-muted)" }}>-</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <div className="card stack">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2 className="card-title" style={{ margin: 0 }}>
            Run History
          </h2>
          {loadingRuns && (
            <span className="status-badge" role="status" aria-live="polite">
              Loading history...
            </span>
          )}
        </div>
        <div className="table-wrap">
          <table className="responsive-table">
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Model</th>
                <th>Mode</th>
                <th className="num">Passed</th>
                <th className="num">Mean Score</th>
                <th className="num">p50 / p95</th>
                <th className="num">Cost</th>
              </tr>
            </thead>
            <tbody>
              {runs.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ color: "var(--text-muted)" }}>
                    {loadingRuns
                      ? "Loading evaluation runs..."
                      : "No evaluation runs recorded yet."}
                  </td>
                </tr>
              ) : (
                runs.map((r) => (
                  <tr
                    key={r.run_id}
                    className={`clickable ${
                      selectedRun?.summary.run_id === r.run_id ? "selected-row" : ""
                    }`}
                    aria-selected={selectedRun?.summary.run_id === r.run_id}
                    onClick={() => void loadRunDetail(r.run_id)}
                  >
                    <td data-label="Run ID" className="mono">
                      <button
                        type="button"
                        className="row-trigger mono"
                        onClick={(e) => {
                          e.stopPropagation();
                          void loadRunDetail(r.run_id);
                        }}
                      >
                        {r.run_id}
                      </button>
                    </td>
                    <td data-label="Model" className="mono">
                      {r.model}
                    </td>
                    <td data-label="Mode" className="mono">
                      {r.mode}
                      {r.aborted_by_budget && (
                        <>
                          {" "}
                          <span className="pill pill-needs_review">
                            Budget Cap Reached
                          </span>
                        </>
                      )}
                    </td>
                    <td data-label="Passed" className="mono num">
                      {r.passed_count}/{r.case_count}
                    </td>
                    <td data-label="Mean Score" className="mono num">
                      {(r.mean_score * 100).toFixed(1)}%
                    </td>
                    <td data-label="p50 / p95" className="mono num">
                      {r.p50_latency_ms} / {r.p95_latency_ms} ms
                    </td>
                    <td data-label="Cost" className="mono num">
                      ${r.total_cost_usd.toFixed(4)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {runs.length >= 2 && (
        <div className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 className="card-title" style={{ margin: 0 }}>
              Baseline vs Candidate Comparison
            </h2>
            <div className="row">
              <div className="field">
                <label htmlFor="baseline-select">Baseline</label>
                <select
                  id="baseline-select"
                  value={baselineId}
                  onChange={(e) => setBaselineId(e.target.value)}
                >
                  {runs.map((r) => (
                    <option key={r.run_id} value={r.run_id}>
                      {r.run_id} ({r.model})
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="candidate-select">Candidate</label>
                <select
                  id="candidate-select"
                  value={candidateId}
                  onChange={(e) => setCandidateId(e.target.value)}
                >
                  {runs.map((r) => (
                    <option key={r.run_id} value={r.run_id}>
                      {r.run_id} ({r.model})
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {comparison && (
            <>
              <div className="ledger-strip">
                <div className="ledger-cell">
                  <div className="kpi-label">Score Delta</div>
                  <div
                    className={`ledger-value mono ${deltaClass(comparison.score_delta)}`}
                  >
                    {comparison.score_delta >= 0 ? "+" : ""}
                    {(comparison.score_delta * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="ledger-cell">
                  <div className="kpi-label">p50 Latency Delta</div>
                  <div
                    className={`ledger-value mono ${deltaClass(
                      comparison.latency_p50_delta_ms,
                      true
                    )}`}
                  >
                    {comparison.latency_p50_delta_ms >= 0 ? "+" : ""}
                    {comparison.latency_p50_delta_ms} ms
                  </div>
                </div>
                <div className="ledger-cell">
                  <div className="kpi-label">Cost Delta</div>
                  <div
                    className={`ledger-value mono ${deltaClass(
                      comparison.cost_delta_usd,
                      true
                    )}`}
                  >
                    {comparison.cost_delta_usd >= 0 ? "+" : ""}$
                    {comparison.cost_delta_usd.toFixed(4)}
                  </div>
                </div>
              </div>

              <div className="table-wrap">
                <table className="responsive-table">
                  <thead>
                    <tr>
                      <th>Case ID</th>
                      <th className="num">Baseline Score</th>
                      <th className="num">Candidate Score</th>
                      <th className="num">Delta</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparison.case_diffs.map((d) => (
                      <tr key={d.case_id}>
                        <td data-label="Case ID" className="mono">
                          {d.case_id}
                        </td>
                        <td data-label="Baseline Score" className="mono num">
                          {typeof d.baseline_score === "number"
                            ? `${(d.baseline_score * 100).toFixed(1)}%`
                            : "n/a"}
                        </td>
                        <td data-label="Candidate Score" className="mono num">
                          {typeof d.candidate_score === "number"
                            ? `${(d.candidate_score * 100).toFixed(1)}%`
                            : "n/a"}
                        </td>
                        <td
                          data-label="Delta"
                          className={`mono num ${deltaClass(d.delta)}`}
                        >
                          {typeof d.delta === "number"
                            ? `${d.delta >= 0 ? "+" : ""}${(d.delta * 100).toFixed(1)}%`
                            : "n/a"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
