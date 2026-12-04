import { useEffect, useRef, useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { evaluateGate, listRuns } from "../api";
import {
  fmtPct,
  passRate,
  type GatePolicy,
  type GateVerdict,
  type ProjectEvalOverview,
  type ProjectRunSummary,
} from "../types";

interface Props {
  projects: ProjectEvalOverview[];
  initialProjectId?: string;
  refreshToken: number;
}

interface PolicyStrings {
  min_pass_rate: string;
  max_score_drop: string;
  max_p50_latency_increase_ms: string;
  max_cost_usd: string;
}

const DEFAULT_POLICY_STRINGS: PolicyStrings = {
  min_pass_rate: "0.80",
  max_score_drop: "0.05",
  max_p50_latency_increase_ms: "1000",
  max_cost_usd: "0.25",
};

export function CompareGateView({ projects, initialProjectId, refreshToken }: Props) {
  const [projectId, setProjectId] = useState<string>(
    initialProjectId || projects[0]?.project_id || "05-eval-platform",
  );
  const [projectRuns, setProjectRuns] = useState<ProjectRunSummary[]>([]);
  const [baselineId, setBaselineId] = useState<string>("");
  const [candidateId, setCandidateId] = useState<string>("");
  const [policyInputs, setPolicyInputs] = useState<PolicyStrings>(DEFAULT_POLICY_STRINGS);
  const [verdict, setVerdict] = useState<GateVerdict | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runsSeqRef = useRef(0);
  const evalSeqRef = useRef(0);

  useEffect(() => {
    if (initialProjectId) {
      setProjectId(initialProjectId);
      setVerdict(null);
      evalSeqRef.current += 1;
    }
  }, [initialProjectId]);

  useEffect(() => {
    if (!projectId) return;
    const seq = ++runsSeqRef.current;
    let active = true;
    void listRuns(projectId, 100)
      .then((res) => {
        if (!active || seq !== runsSeqRef.current) return;
        const fetched = res.runs;
        setProjectRuns(fetched);
        const ids = new Set(fetched.map((r) => r.run_id));
        if (fetched.length >= 2) {
          setCandidateId((prev) => (prev && ids.has(prev) ? prev : fetched[0].run_id));
          setBaselineId((prev) =>
            prev && ids.has(prev) && prev !== fetched[0].run_id ? prev : fetched[1].run_id,
          );
        } else if (fetched.length === 1) {
          setCandidateId(fetched[0].run_id);
          setBaselineId(fetched[0].run_id);
        } else {
          setCandidateId("");
          setBaselineId("");
        }
      })
      .catch((err) => {
        if (!active || seq !== runsSeqRef.current) return;
        setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      active = false;
    };
  }, [projectId, refreshToken]);

  function parsePolicy(): GatePolicy | null {
    const minPass = Number(policyInputs.min_pass_rate);
    const maxDrop = Number(policyInputs.max_score_drop);
    const maxLat = Number(policyInputs.max_p50_latency_increase_ms);
    const maxCost = Number(policyInputs.max_cost_usd);

    if (!Number.isFinite(minPass) || minPass < 0 || minPass > 1) {
      setError("Min pass rate must be between 0 and 1.");
      return null;
    }
    if (!Number.isFinite(maxDrop) || maxDrop < 0 || maxDrop > 1) {
      setError("Max score drop must be between 0 and 1.");
      return null;
    }
    if (!Number.isFinite(maxLat) || !Number.isInteger(maxLat) || maxLat < 0) {
      setError("Max p50 latency delta must be a non-negative integer.");
      return null;
    }
    if (!Number.isFinite(maxCost) || maxCost < 0) {
      setError("Max run cost must be a non-negative number.");
      return null;
    }
    return {
      min_pass_rate: minPass,
      max_score_drop: maxDrop,
      max_p50_latency_increase_ms: maxLat,
      max_cost_usd: maxCost,
    };
  }

  async function handleEvaluate() {
    if (!baselineId || !candidateId) return;
    setError(null);
    const policy = parsePolicy();
    if (!policy) return;

    const seq = ++evalSeqRef.current;
    setBusy(true);
    try {
      const res = await evaluateGate({
        project_id: projectId,
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
        policy,
      });
      if (seq !== evalSeqRef.current) return;
      setVerdict(res);
    } catch (err) {
      if (seq !== evalSeqRef.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (seq === evalSeqRef.current) {
        setBusy(false);
      }
    }
  }

  function updatePolicyField(key: keyof PolicyStrings, value: string) {
    setPolicyInputs((prev) => ({ ...prev, [key]: value }));
    setVerdict(null);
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
                evalSeqRef.current += 1;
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
              onChange={(e) => {
                setBaselineId(e.target.value);
                setVerdict(null);
              }}
              disabled={projectRuns.length === 0}
            >
              {projectRuns.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.prompt_version} / {r.model} / {fmtPct(passRate(r))})
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span>Candidate run</span>
            <select
              aria-label="Candidate run"
              value={candidateId}
              onChange={(e) => {
                setCandidateId(e.target.value);
                setVerdict(null);
              }}
              disabled={projectRuns.length === 0}
            >
              {projectRuns.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.prompt_version} / {r.model} / {fmtPct(passRate(r))})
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
              value={policyInputs.min_pass_rate}
              onChange={(e) => updatePolicyField("min_pass_rate", e.target.value)}
            />
          </label>
          <label className="field">
            <span>Max score drop (0-1)</span>
            <input
              type="number"
              step="0.01"
              min="0"
              max="1"
              value={policyInputs.max_score_drop}
              onChange={(e) => updatePolicyField("max_score_drop", e.target.value)}
            />
          </label>
          <label className="field">
            <span>Max p50 latency delta (ms)</span>
            <input
              type="number"
              step="50"
              min="0"
              value={policyInputs.max_p50_latency_increase_ms}
              onChange={(e) => updatePolicyField("max_p50_latency_increase_ms", e.target.value)}
            />
          </label>
          <label className="field">
            <span>Max run cost (USD)</span>
            <input
              type="number"
              step="0.05"
              min="0"
              value={policyInputs.max_cost_usd}
              onChange={(e) => updatePolicyField("max_cost_usd", e.target.value)}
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
