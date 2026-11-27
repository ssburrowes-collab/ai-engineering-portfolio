import { useEffect, useState } from "react";
import { Play } from "lucide-react";
import {
  compareEvalRuns,
  fetchEvalRun,
  fetchEvalRuns,
  triggerEvalRun,
} from "../api";
import type {
  EvalComparison,
  EvalRunReport,
  EvalRunSummary,
  ModelInfo,
} from "../types";

interface EvalDashboardViewProps {
  models: ModelInfo[];
  defaultModel: string;
}

export function EvalDashboardView({
  models,
  defaultModel,
}: EvalDashboardViewProps) {
  const [runs, setRuns] = useState<EvalRunSummary[]>([]);
  const [selectedRun, setSelectedRun] = useState<EvalRunReport | null>(null);
  const [baselineId, setBaselineId] = useState<string>("");
  const [candidateId, setCandidateId] = useState<string>("");
  const [comparison, setComparison] = useState<EvalComparison | null>(null);
  const [runModel, setRunModel] = useState<string>(defaultModel);
  const [runMode, setRunMode] = useState<"mock" | "live">("mock");
  const [maxCost, setMaxCost] = useState<string>("0.25");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadRuns() {
    const list = await fetchEvalRuns();
    setRuns(list);
    if (list.length > 0 && !selectedRun) {
      const detail = await fetchEvalRun(list[0].run_id);
      setSelectedRun(detail);
    }
    if (list.length >= 2) {
      setCandidateId((prev) => prev || list[0].run_id);
      setBaselineId((prev) => prev || list[1].run_id);
    }
  }

  useEffect(() => {
    loadRuns().catch((err) =>
      setError(err instanceof Error ? err.message : "Failed to load eval runs.")
    );
  }, []);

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
      <div className="card stack">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h2 className="card-title" style={{ marginBottom: 4 }}>
              Evaluation Suite Runner (16 Golden Invoices)
            </h2>
            <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
              Compare model extraction accuracy, routing accuracy, latency, and USD cost.
            </div>
          </div>
          <div className="row">
            <div className="field">
              <label htmlFor="eval-model">Model</label>
              <select
                id="eval-model"
                value={runModel}
                onChange={(e) => setRunModel(e.target.value)}
              >
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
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
            <div className="field" style={{ width: 110 }}>
              <label htmlFor="eval-cap">Max Cost ($)</label>
              <input
                id="eval-cap"
                type="number"
                step="0.05"
                className="mono"
                value={maxCost}
                onChange={(e) => setMaxCost(e.target.value)}
              />
            </div>
            <button
              type="button"
              className="btn btn-primary"
              style={{ alignSelf: "flex-end" }}
              disabled={running}
              onClick={handleRunEval}
            >
              <Play size={14} /> {running ? "Running..." : "Run Eval"}
            </button>
          </div>
        </div>
        {error && <div className="banner banner-error">{error}</div>}
      </div>

      {activeSummary && (
        <div className="stack">
          {activeSummary.aborted_by_budget && (
            <div className="banner banner-warn">
              <span className="pill pill-needs_review">Budget Cap Reached</span>{" "}
              Run {activeSummary.run_id} stopped early at ${activeSummary.total_cost_usd.toFixed(4)}.
            </div>
          )}
          <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">Mean Score</div>
            <div className="kpi-value mono">
              {(activeSummary.mean_score * 100).toFixed(1)}%
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Routing Accuracy</div>
            <div className="kpi-value mono">
              {((activeSummary.extra_metrics.routing_accuracy ?? 0) * 100).toFixed(1)}%
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Passed Cases</div>
            <div className="kpi-value mono">
              {activeSummary.passed_count} / {activeSummary.case_count}
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Latency (p50 / p95)</div>
            <div className="kpi-value mono" style={{ fontSize: 18 }}>
              {activeSummary.p50_latency_ms} / {activeSummary.p95_latency_ms} ms
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Total Cost</div>
            <div className="kpi-value mono">
              ${activeSummary.total_cost_usd.toFixed(4)}
            </div>
          </div>
        </div>
        </div>
      )}

      <div className="card stack">
        <h3 className="card-title" style={{ margin: 0 }}>
          Run History
        </h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Model</th>
                <th>Mode</th>
                <th>Passed</th>
                <th>Mean Score</th>
                <th>p50 / p95</th>
                <th>Cost</th>
              </tr>
            </thead>
            <tbody>
              {runs.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ color: "var(--text-muted)" }}>
                    No evaluation runs recorded yet.
                  </td>
                </tr>
              ) : (
                runs.map((r) => (
                  <tr
                    key={r.run_id}
                    className={`clickable ${
                      selectedRun?.summary.run_id === r.run_id ? "selected-row" : ""
                    }`}
                    onClick={() =>
                      fetchEvalRun(r.run_id)
                        .then((rep) => {
                          setSelectedRun(rep);
                          setError(null);
                        })
                        .catch((err) =>
                          setError(
                            err instanceof Error ? err.message : "Failed to load eval run."
                          )
                        )
                    }
                  >
                    <td className="mono">{r.run_id}</td>
                    <td className="mono">{r.model}</td>
                    <td className="mono">
                      {r.mode}
                      {r.aborted_by_budget && (
                        <>
                          {" "}
                          <span className="pill pill-needs_review">Budget Cap Reached</span>
                        </>
                      )}
                    </td>
                    <td className="mono">
                      {r.passed_count}/{r.case_count}
                    </td>
                    <td className="mono">{(r.mean_score * 100).toFixed(1)}%</td>
                    <td className="mono">
                      {r.p50_latency_ms} / {r.p95_latency_ms} ms
                    </td>
                    <td className="mono">${r.total_cost_usd.toFixed(4)}</td>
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
            <h3 className="card-title" style={{ margin: 0 }}>
              Baseline vs Candidate Comparison
            </h3>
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
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Case ID</th>
                    <th>Baseline Score</th>
                    <th>Candidate Score</th>
                    <th>Delta</th>
                  </tr>
                </thead>
                <tbody>
                  {comparison.case_diffs.map((d) => (
                    <tr key={d.case_id}>
                      <td className="mono">{d.case_id}</td>
                      <td className="mono">
                        {typeof d.baseline_score === "number"
                          ? `${(d.baseline_score * 100).toFixed(1)}%`
                          : "n/a"}
                      </td>
                      <td className="mono">
                        {typeof d.candidate_score === "number"
                          ? `${(d.candidate_score * 100).toFixed(1)}%`
                          : "n/a"}
                      </td>
                      <td className="mono">
                        {typeof d.delta === "number"
                          ? `${d.delta >= 0 ? "+" : ""}${(d.delta * 100).toFixed(1)}%`
                          : "n/a"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
