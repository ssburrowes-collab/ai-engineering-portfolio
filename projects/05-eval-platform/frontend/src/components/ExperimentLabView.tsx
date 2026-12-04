import { useEffect, useState } from "react";
import { FlaskConical } from "lucide-react";
import { runExperiment } from "../api";
import { fmtNum, fmtPct, passRate, type EvalRunReport, type ModelInfo } from "../types";

interface Props {
  models: ModelInfo[];
  defaultModel: string;
  openrouterConfigured: boolean;
  onRunComplete: () => void;
}

export function ExperimentLabView({
  models,
  defaultModel,
  openrouterConfigured,
  onRunComplete,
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
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<EvalRunReport | null>(null);

  useEffect(() => {
    if (defaultModel && !modelTouched) {
      setModel(defaultModel);
    }
  }, [defaultModel, modelTouched]);

  async function handleRun() {
    setBusy(true);
    setError(null);
    const trimmed = maxCostStr.trim();
    const parsedMaxCost = trimmed === "" ? undefined : Number(trimmed);
    if (parsedMaxCost !== undefined && (!Number.isFinite(parsedMaxCost) || parsedMaxCost < 0)) {
      setError("Max cost must be a non-negative number.");
      setBusy(false);
      return;
    }
    try {
      const res = await runExperiment({
        mode,
        prompt_version: promptVersion,
        model,
        use_llm_judge: mode === "live" ? useLlmJudge : false,
        max_cost_usd: parsedMaxCost,
      });
      setReport(res);
      onRunComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const summary = report?.summary;
  const pr = summary ? passRate(summary) : 0;

  return (
    <div>
      <div className="card">
        <h2>
          <FlaskConical size={18} /> Prompt A/B experiment lab
        </h2>
        <p className="muted">
          Run the 10-case <code>prompt-ab-golden-v1</code> support triage suite comparing{" "}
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
              value={maxCostStr}
              onChange={(e) => setMaxCostStr(e.target.value)}
            />
          </label>
        </div>

        <div className="row" style={{ marginTop: 12 }}>
          <label className="checkbox-label">
            <input
              type="checkbox"
              disabled={mode === "mock"}
              checked={mode === "live" && useLlmJudge}
              onChange={(e) => setUseLlmJudge(e.target.checked)}
            />
            <span>Include LLM-as-Judge rubric (10% score weight, live mode only)</span>
          </label>
        </div>

        <div className="row" style={{ marginTop: 16 }}>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={handleRun}
          >
            {busy ? "Running experiment..." : "Run prompt A/B eval"}
          </button>
        </div>

        {error && (
          <div className="error-banner" role="alert" style={{ marginTop: 12 }}>
            {error}
          </div>
        )}
      </div>

      {report && summary && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
            <h3 style={{ margin: 0 }}>
              Run <code>{summary.run_id}</code> ({summary.prompt_version} / {summary.model})
            </h3>
            <div className="row">
              {summary.aborted_by_budget && (
                <span className="badge badge-warn">Budget Cap Reached</span>
              )}
              <span className={`badge ${pr >= 0.8 ? "badge-ok" : "badge-warn"}`}>
                Pass rate {fmtPct(pr)}
              </span>
            </div>
          </div>

          <div className="kpi-grid">
            <div className="kpi-mini">
              <div className="muted small">Passed</div>
              <div className="kpi-value-sm">
                {summary.passed_count}/{summary.case_count}
              </div>
            </div>
            <div className="kpi-mini">
              <div className="muted small">Mean score</div>
              <div className="kpi-value-sm">{fmtNum(summary.mean_score, 3)}</div>
            </div>
            <div className="kpi-mini">
              <div className="muted small">p50 latency</div>
              <div className="kpi-value-sm">{fmtNum(summary.p50_latency_ms, 0)} ms</div>
            </div>
            <div className="kpi-mini">
              <div className="muted small">Total cost</div>
              <div className="kpi-value-sm">${fmtNum(summary.total_cost_usd, 4)}</div>
            </div>
          </div>

          <div className="table-wrap" style={{ marginTop: 12 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Case ID</th>
                  <th>Status</th>
                  <th>Score</th>
                  <th>Latency</th>
                  <th>Cost</th>
                  <th>Error</th>
                </tr>
              </thead>
              <tbody>
                {report.results.map((r) => (
                  <tr key={r.case_id}>
                    <td>
                      <code>{r.case_id}</code>
                    </td>
                    <td>
                      <span className={`badge ${r.passed ? "badge-ok" : "badge-danger"}`}>
                        {r.passed ? "PASS" : "FAIL"}
                      </span>
                    </td>
                    <td>{fmtNum(r.score, 3)}</td>
                    <td>{fmtNum(r.latency_ms, 0)} ms</td>
                    <td>${fmtNum(r.cost_usd, 4)}</td>
                    <td className="muted small">{r.error || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
