import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, FlaskConical, GitCompare, Square } from "lucide-react";
import { getExperimentConfig, runExperiment } from "../api";
import {
  fmtNum,
  fmtPct,
  passRate,
  type EvalRunReport,
  type ExperimentConfigResponse,
  type ModelInfo,
} from "../types";

interface Props {
  models: ModelInfo[];
  defaultModel: string;
  openrouterConfigured: boolean;
  onRunComplete: () => void;
  onCompareRuns: (projectId: string, baselineId: string, candidateId: string) => void;
}

export function ExperimentLabView({
  models,
  defaultModel,
  openrouterConfigured,
  onRunComplete,
  onCompareRuns,
}: Props) {
  const [mode, setMode] = useState<"mock" | "live">("mock");
  const [promptVersion, setPromptVersion] = useState<"v1_naive" | "v2_structured">(
    "v2_structured",
  );
  const [model, setModel] = useState<string>(defaultModel || "openai/gpt-4o-mini");
  const [modelTouched, setModelTouched] = useState(false);
  const [useLlmJudge, setUseLlmJudge] = useState<boolean>(false);
  const [maxCostStr, setMaxCostStr] = useState<string>("0.25");
  const [busy, setBusy] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<EvalRunReport | null>(null);
  const [sessionRuns, setSessionRuns] = useState<EvalRunReport[]>([]);
  const [expandedCase, setExpandedCase] = useState<string | null>(null);
  const [config, setConfig] = useState<ExperimentConfigResponse | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (defaultModel && !modelTouched) {
      setModel(defaultModel);
    }
  }, [defaultModel, modelTouched]);

  useEffect(() => {
    let active = true;
    void getExperimentConfig()
      .then((res) => {
        if (active) setConfig(res);
      })
      .catch(() => {
        // optional inspector; non-blocking if unavailable
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!busy) {
      setElapsedSec(0);
      return;
    }
    const id = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [busy]);

  const selectedModelInfo = models.find((m) => m.id === model);
  const caseCount = config?.cases.length ?? 10;
  const liveCallCount = useLlmJudge ? caseCount * 2 : caseCount;

  function parseMaxCost(): { ok: true; value: number | undefined } | { ok: false } {
    const trimmed = maxCostStr.trim();
    const parsedMaxCost = trimmed === "" ? undefined : Number(trimmed);
    if (parsedMaxCost !== undefined && (!Number.isFinite(parsedMaxCost) || parsedMaxCost < 0)) {
      setError("Max cost must be a non-negative number.");
      return { ok: false };
    }
    return { ok: true, value: parsedMaxCost };
  }

  async function executeSingle(version: "v1_naive" | "v2_structured", signal: AbortSignal) {
    const parsed = parseMaxCost();
    if (!parsed.ok) return null;
    const res = await runExperiment(
      {
        mode,
        prompt_version: version,
        model,
        use_llm_judge: mode === "live" ? useLlmJudge : false,
        max_cost_usd: parsed.value,
      },
      signal,
    );
    setReport(res);
    setSessionRuns((prev) => [res, ...prev].slice(0, 6));
    setExpandedCase(null);
    return res;
  }

  async function handleRun() {
    setError(null);
    const parsed = parseMaxCost();
    if (!parsed.ok) return;

    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    try {
      const res = await executeSingle(promptVersion, controller.signal);
      if (res) onRunComplete();
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setError("Experiment cancelled.");
      } else {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  }

  async function handleRunPair() {
    setError(null);
    const parsed = parseMaxCost();
    if (!parsed.ok) return;

    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    try {
      const v1 = await executeSingle("v1_naive", controller.signal);
      if (!v1 || controller.signal.aborted) return;
      const v2 = await executeSingle("v2_structured", controller.signal);
      if (v2) onRunComplete();
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setError("A/B pair run cancelled.");
      } else {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  }

  function handleCancel() {
    abortRef.current?.abort();
  }

  const summary = report?.summary;
  const pr = summary ? passRate(summary) : 0;
  const latestV1 = sessionRuns.find((r) => r.summary.prompt_version === "v1_naive");
  const latestV2 = sessionRuns.find((r) => r.summary.prompt_version === "v2_structured");

  return (
    <div>
      <div className="card">
        <h2>
          <FlaskConical size={18} aria-hidden="true" /> Prompt A/B experiment lab
        </h2>
        <p className="muted">
          Run the {caseCount}-case <code>prompt-ab-golden-v1</code> support triage suite comparing{" "}
          <code>v1_naive</code> against <code>v2_structured</code>.
        </p>

        <div className="form-grid-4">
          <label className="field">
            <span>Prompt version</span>
            <select
              aria-label="Prompt version"
              value={promptVersion}
              onChange={(e) =>
                setPromptVersion(e.target.value as "v1_naive" | "v2_structured")
              }
            >
              <option value="v1_naive">v1_naive</option>
              <option value="v2_structured">v2_structured</option>
            </select>
          </label>

          <label className="field">
            <span>Mode</span>
            <select
              aria-label="Mode"
              value={mode}
              onChange={(e) => {
                const next = e.target.value as "mock" | "live";
                setMode(next);
                if (next === "mock") setUseLlmJudge(false);
              }}
            >
              <option value="mock">mock (offline deterministic)</option>
              <option value="live" disabled={!openrouterConfigured}>
                live (OpenRouter{openrouterConfigured ? "" : " - key missing"})
              </option>
            </select>
          </label>

          <label className="field">
            <span>Model</span>
            <select
              aria-label="Model"
              value={model}
              onChange={(e) => {
                setModelTouched(true);
                setModel(e.target.value);
              }}
            >
              {models.length > 0 ? (
                models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label} ({m.id})
                  </option>
                ))
              ) : (
                <option value={model}>{model}</option>
              )}
            </select>
          </label>

          <label className="field">
            <span>Max cost cap (USD)</span>
            <input
              aria-label="Max cost cap (USD)"
              type="number"
              step="0.05"
              min="0"
              placeholder="0.25 (default)"
              value={maxCostStr}
              onChange={(e) => setMaxCostStr(e.target.value)}
            />
            <span className="muted small">
              {mode === "mock"
                ? "$0.00 in mock mode; enter 0 to test budget abort."
                : "Blank uses server default ($0.25)."}
            </span>
          </label>
        </div>

        <div className="row mt-sm">
          <label className="checkbox-label">
            <input
              type="checkbox"
              disabled={mode === "mock"}
              checked={mode === "live" && useLlmJudge}
              onChange={(e) => setUseLlmJudge(e.target.checked)}
            />
            <span>
              Include LLM-as-Judge rubric (10% score weight, live mode only; offline mode uses
              deterministic term coverage)
            </span>
          </label>
        </div>

        {mode === "live" && (
          <div className="info-banner" role="note">
            Live OpenRouter run: {liveCallCount} API calls per prompt
            {selectedModelInfo
              ? ` | ${selectedModelInfo.label}: $${selectedModelInfo.prompt_per_1m_usd}/1M input, $${selectedModelInfo.completion_per_1m_usd}/1M output`
              : ""}
            . Spend stops early if cumulative cost reaches the cap.
          </div>
        )}

        <div className="row mt-md">
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={handleRun}
          >
            {busy ? `Running (${elapsedSec}s)...` : "Run prompt A/B eval"}
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy}
            onClick={handleRunPair}
          >
            Run A/B pair (v1_naive + v2_structured)
          </button>
          {busy && (
            <button
              type="button"
              className="btn btn-danger-outline"
              onClick={handleCancel}
            >
              <Square size={14} aria-hidden="true" />
              <span>Cancel run</span>
            </button>
          )}
        </div>

        <details className="disclosure mt-md">
          <summary>Prompts, scoring weights, and golden suite ({caseCount} tickets)</summary>
          <p className="muted small mt-sm">
            Weighted score: 35% JSON schema validity + 35% priority/owner routing + 20% required
            term coverage + 10% rubric score. A case passes when score &ge; 0.80 with 1.00 schema
            validity and 1.00 routing accuracy.
          </p>
          {config ? (
            <>
              <div className="grid-2 mt-sm">
                <div>
                  <div className="small cell-title">v1_naive.txt</div>
                  <pre className="code-block">{config.prompts.v1_naive}</pre>
                </div>
                <div>
                  <div className="small cell-title">v2_structured.txt</div>
                  <pre className="code-block">{config.prompts.v2_structured}</pre>
                </div>
              </div>
              <div className="mt-md">
                <div className="small cell-title mb-xs">Golden tickets</div>
                <div className="table-wrap">
                  <table className="data-table responsive-table">
                    <thead>
                      <tr>
                        <th>Case</th>
                        <th>Ticket</th>
                        <th>Priority</th>
                        <th>Owner</th>
                      </tr>
                    </thead>
                    <tbody>
                      {config.cases.map((c) => (
                        <tr key={c.case_id}>
                          <td data-label="Case">
                            <code>{c.case_id}</code>
                          </td>
                          <td data-label="Ticket">{c.ticket}</td>
                          <td data-label="Priority">
                            <code>{c.expected_priority}</code>
                          </td>
                          <td data-label="Owner">
                            <code>{c.expected_owner}</code>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          ) : (
            <p className="muted small mt-sm">Prompt templates will appear once loaded from the API.</p>
          )}
        </details>

        {error && (
          <div className="error-banner mt-md" role="alert">
            {error}
          </div>
        )}
      </div>

      {latestV1 && latestV2 && (
        <div className="card">
          <div className="row-between">
            <div>
              <h3 className="drawer-title">Session A/B pair ready to gate</h3>
              <div className="muted small num">
                <code>v1_naive</code> ({fmtNum(latestV1.summary.mean_score, 3)},{" "}
                {fmtPct(passRate(latestV1.summary))}) &rarr; <code>v2_structured</code> (
                {fmtNum(latestV2.summary.mean_score, 3)}, {fmtPct(passRate(latestV2.summary))})
              </div>
            </div>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() =>
                onCompareRuns(
                  "05-eval-platform",
                  latestV1.summary.run_id,
                  latestV2.summary.run_id,
                )
              }
            >
              <GitCompare size={15} aria-hidden="true" />
              <span>Compare in Gate</span>
            </button>
          </div>
        </div>
      )}

      {report && summary && (
        <div className="card" aria-live="polite">
          <div className="row-between mb-md">
            <h3 className="drawer-title">
              Run <code>{summary.run_id}</code> ({summary.prompt_version} / {summary.model})
            </h3>
            <div className="row">
              {summary.aborted_by_budget && (
                <span className="badge badge-warn">Budget Cap Reached</span>
              )}
              <span className={`badge ${pr >= 0.8 ? "badge-ok" : "badge-danger"}`}>
                Pass rate {fmtPct(pr)}
              </span>
            </div>
          </div>

          {summary.aborted_by_budget && (
            <div className="warn-banner" role="status">
              Budget cap reached after {report.results.length} of {caseCount} cases. Remaining
              cases were skipped to keep spend within the configured limit.
            </div>
          )}

          <div className="kpi-grid kpi-grid-compact">
            <div className="kpi-mini">
              <div className="muted small">Passed</div>
              <div className="kpi-value-sm num">
                {summary.passed_count}/{summary.case_count}
              </div>
            </div>
            <div className="kpi-mini">
              <div className="muted small">Mean score</div>
              <div className="kpi-value-sm num">{fmtNum(summary.mean_score, 3)}</div>
            </div>
            <div className="kpi-mini">
              <div className="muted small">p50 latency</div>
              <div className="kpi-value-sm num">{fmtNum(summary.p50_latency_ms, 0)} ms</div>
            </div>
            <div className="kpi-mini">
              <div className="muted small">Total cost</div>
              <div className="kpi-value-sm num">${fmtNum(summary.total_cost_usd, 4)}</div>
            </div>
          </div>

          {report.results.length === 0 ? (
            <div className="skeleton-block mt-md">
              No cases completed in this run
              {summary.aborted_by_budget
                ? " because the cost cap was reached before the first case."
                : "."}
            </div>
          ) : (
            <div className="case-accordion mt-md">
              {report.results.map((r) => {
                const isOpen = expandedCase === r.case_id;
                return (
                  <div key={r.case_id} className="case-item">
                    <button
                      type="button"
                      className="case-item-header"
                      aria-expanded={isOpen}
                      onClick={() => setExpandedCase(isOpen ? null : r.case_id)}
                    >
                      <span className="row">
                        {isOpen ? (
                          <ChevronDown size={15} aria-hidden="true" />
                        ) : (
                          <ChevronRight size={15} aria-hidden="true" />
                        )}
                        <code>{r.case_id}</code>
                        <span className={`badge ${r.passed ? "badge-ok" : "badge-danger"}`}>
                          {r.passed ? "PASS" : "FAIL"}
                        </span>
                      </span>
                      <span className="muted small num">
                        score {fmtNum(r.score, 3)} | {fmtNum(r.latency_ms, 0)} ms | $
                        {fmtNum(r.cost_usd, 4)}
                      </span>
                    </button>
                    {isOpen && (
                      <div className="case-item-body">
                        {r.error && (
                          <div className="error-banner" role="alert">
                            Case error: {r.error}
                          </div>
                        )}
                        {Object.keys(r.field_scores || {}).length > 0 && (
                          <div className="metric-chips mb-sm">
                            {Object.entries(r.field_scores).map(([fk, fv]) => (
                              <div key={fk} className="metric-chip">
                                <span className="muted small">{fk.replace(/_/g, " ")}</span>
                                <strong className="num">{fmtNum(fv, 3)}</strong>
                              </div>
                            ))}
                          </div>
                        )}
                        <div className="grid-2">
                          <div>
                            <div className="small muted mb-xs">Predicted</div>
                            <pre className="code-block">
                              {JSON.stringify(r.predicted, null, 2)}
                            </pre>
                          </div>
                          <div>
                            <div className="small muted mb-xs">Expected</div>
                            <pre className="code-block">
                              {JSON.stringify(r.expected, null, 2)}
                            </pre>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
