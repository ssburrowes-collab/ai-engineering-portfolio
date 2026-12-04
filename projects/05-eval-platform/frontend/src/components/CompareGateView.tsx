import { useEffect, useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { evaluateGate } from "../api";
import {
  fmtPct,
  type GatePolicy,
  type GateVerdict,
  type ProjectEvalOverview,
  type ProjectRunSummary,
} from "../types";

interface Props {
  projects: ProjectEvalOverview[];
  runs: ProjectRunSummary[];
  initialProjectId?: string;
}

const DEFAULT_POLICY: GatePolicy = {
  min_pass_rate: 0.8,
  max_score_drop: 0.05,
  max_p50_latency_increase_ms: 1000,
  max_cost_usd: 0.25,
};

export function CompareGateView({ projects, runs, initialProjectId }: Props) {
  const [projectId, setProjectId] = useState<string>(
    initialProjectId || projects[0]?.project_id || "05-eval-platform",
  );
  const [baselineId, setBaselineId] = useState<string>("");
  const [candidateId, setCandidateId] = useState<string>("");
  const [policy, setPolicy] = useState<GatePolicy>(DEFAULT_POLICY);
  const [verdict, setVerdict] = useState<GateVerdict | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialProjectId) {
      setProjectId(initialProjectId);
    }
  }, [initialProjectId]);

  const projectRuns = runs.filter((r) => r.project_id === projectId);

  useEffect(() => {
    const ids = new Set(projectRuns.map((r) => r.run_id));
    if (projectRuns.length >= 2) {
      if (!candidateId || !ids.has(candidateId)) {
        setCandidateId(projectRuns[0].run_id);
      }
      if (!baselineId || !ids.has(baselineId)) {
        setBaselineId(projectRuns[1].run_id);
      }
    } else if (projectRuns.length === 1) {
      if (!candidateId || !ids.has(candidateId)) setCandidateId(projectRuns[0].run_id);
      if (!baselineId || !ids.has(baselineId)) setBaselineId(projectRuns[0].run_id);
    } else {
      setBaselineId("");
      setCandidateId("");
    }
  }, [projectId, runs]);

  async function handleEvaluate() {
    if (!baselineId || !candidateId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await evaluateGate({
        project_id: projectId,
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
        policy,
      });
      setVerdict(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="card">
        <h2>Compare runs & regression gate</h2>
        <div className="form-grid">
          <label className="field">
            <span>Project</span>
            <select
              aria-label="Project"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setVerdict(null);
              }}
            >
              {projects.map((p) => (
                <option key={p.project_id} value={p.project_id}>
                  {p.label} ({p.run_count} runs)
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span>Baseline run</span>
            <select
              aria-label="Baseline run"
              value={baselineId}
              onChange={(e) => setBaselineId(e.target.value)}
              disabled={projectRuns.length === 0}
            >
              {projectRuns.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.prompt_version} / {r.model} / {fmtPct(r.pass_rate)})
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span>Candidate run</span>
            <select
              aria-label="Candidate run"
              value={candidateId}
              onChange={(e) => setCandidateId(e.target.value)}
              disabled={projectRuns.length === 0}
            >
              {projectRuns.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.prompt_version} / {r.model} / {fmtPct(r.pass_rate)})
                </option>
              ))}
            </select>
          </label>
        </div>

        <h3 style={{ marginTop: 16 }}>Gate policy thresholds</h3>
        <div className="form-grid-4">
          <label className="field">
            <span>Min pass rate (0-1)</span>
            <input
              type="number"
              step="0.05"
              min="0"
              max="1"
              value={policy.min_pass_rate}
              onChange={(e) =>
                setPolicy((p) => ({ ...p, min_pass_rate: Number(e.target.value) }))
              }
            />
          </label>
          <label className="field">
            <span>Max score drop (0-1)</span>
            <input
              type="number"
              step="0.01"
              min="0"
              max="1"
              value={policy.max_score_drop}
              onChange={(e) =>
                setPolicy((p) => ({ ...p, max_score_drop: Number(e.target.value) }))
              }
            />
          </label>
          <label className="field">
            <span>Max p50 latency delta (ms)</span>
            <input
              type="number"
              step="50"
              min="0"
              value={policy.max_p50_latency_increase_ms}
              onChange={(e) =>
                setPolicy((p) => ({
                  ...p,
                  max_p50_latency_increase_ms: Number(e.target.value),
                }))
              }
            />
          </label>
          <label className="field">
            <span>Max run cost (USD)</span>
            <input
              type="number"
              step="0.05"
              min="0"
              value={policy.max_cost_usd}
              onChange={(e) =>
                setPolicy((p) => ({ ...p, max_cost_usd: Number(e.target.value) }))
              }
            />
          </label>
        </div>

        <div className="row" style={{ marginTop: 16 }}>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || !baselineId || !candidateId}
            onClick={handleEvaluate}
          >
            {busy ? "Evaluating..." : "Evaluate regression gate"}
          </button>
          {projectRuns.length === 0 && (
            <span className="muted">No runs stored for this project yet.</span>
          )}
        </div>

        {error && (
          <div className="error-banner" role="alert" style={{ marginTop: 12 }}>
            {error}
          </div>
        )}
      </div>

      {verdict && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
            <div className="row">
              {verdict.passed ? (
                <ShieldCheck size={20} className="icon-ok" />
              ) : (
                <ShieldAlert size={20} className="icon-danger" />
              )}
              <h3 style={{ margin: 0 }}>Regression gate verdict</h3>
            </div>
            <span
              className={`badge ${verdict.passed ? "badge-ok" : "badge-danger"}`}
              data-testid="gate-verdict-badge"
            >
              {verdict.passed ? "PASS" : "FAIL"}
            </span>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Check</th>
                  <th>Actual</th>
                  <th>Threshold</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {verdict.checks.map((c) => (
                  <tr key={c.name}>
                    <td>
                      <code>{c.name}</code>
                    </td>
                    <td>{c.actual}</td>
                    <td>{c.threshold}</td>
                    <td>
                      <span className={`badge ${c.passed ? "badge-ok" : "badge-danger"}`}>
                        {c.passed ? "PASS" : "FAIL"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="grid-2" style={{ marginTop: 16 }}>
            <div>
              <h4>Regressed cases ({verdict.regressed_cases.length})</h4>
              {verdict.regressed_cases.length === 0 ? (
                <p className="muted">None</p>
              ) : (
                <ul>
                  {verdict.regressed_cases.map((id) => (
                    <li key={id}>
                      <code>{id}</code>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <h4>Improved cases ({verdict.improved_cases.length})</h4>
              {verdict.improved_cases.length === 0 ? (
                <p className="muted">None</p>
              ) : (
                <ul>
                  {verdict.improved_cases.map((id) => (
                    <li key={id}>
                      <code>{id}</code>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <details style={{ marginTop: 12 }}>
            <summary>Markdown CI report</summary>
            <pre className="code-block">{verdict.markdown_report}</pre>
          </details>
        </div>
      )}
    </div>
  );
}
