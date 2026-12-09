import { useEffect, useRef, useState } from "react";
import { ArrowLeftRight, Check, Copy, RotateCcw, ShieldAlert, ShieldCheck } from "lucide-react";
import { compareRunsApi, evaluateGate, listRuns } from "../api";
import {
  fmtNum,
  fmtPct,
  formatCheckActual,
  formatCheckLabel,
  formatCheckThreshold,
  formatShortDate,
  passRate,
  type CompareSelectionRequest,
  type EvalComparison,
  type GatePolicy,
  type GateVerdict,
  type ProjectEvalOverview,
  type ProjectRunSummary,
} from "../types";

interface Props {
  projects: ProjectEvalOverview[];
  selection: CompareSelectionRequest | null;
  refreshToken: number;
  onInspectRun: (projectId: string, runId: string, focusCaseId?: string) => void;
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

function formatRunOption(r: ProjectRunSummary): string {
  return `${r.run_id} | ${r.mode} | ${r.prompt_version} | ${fmtPct(passRate(r))} | ${fmtNum(
    r.mean_score,
    3,
  )} | ${fmtNum(r.p50_latency_ms, 0)}ms | ${formatShortDate(r.created_at)}`;
}

export function CompareGateView({ projects, selection, refreshToken, onInspectRun }: Props) {
  const [projectId, setProjectId] = useState<string>(
    selection?.projectId || projects[0]?.project_id || "05-eval-platform",
  );
  const [projectRuns, setProjectRuns] = useState<ProjectRunSummary[]>([]);
  const [loadingRuns, setLoadingRuns] = useState<boolean>(false);
  const [baselineId, setBaselineId] = useState<string>(selection?.baselineId || "");
  const [candidateId, setCandidateId] = useState<string>(selection?.candidateId || "");
  const [policyInputs, setPolicyInputs] = useState<PolicyStrings>(DEFAULT_POLICY_STRINGS);
  const [verdict, setVerdict] = useState<GateVerdict | null>(null);
  const [comparison, setComparison] = useState<EvalComparison | null>(null);
  const [verdictStale, setVerdictStale] = useState<boolean>(false);
  const [copied, setCopied] = useState<boolean>(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runsSeqRef = useRef(0);
  const evalSeqRef = useRef(0);
  const pendingPairRef = useRef<{ baselineId?: string; candidateId?: string } | null>(null);

  useEffect(() => {
    if (!selection) return;
    setProjectId(selection.projectId);
    pendingPairRef.current = {
      baselineId: selection.baselineId,
      candidateId: selection.candidateId,
    };
    setVerdict(null);
    setComparison(null);
    setVerdictStale(false);
    setError(null);
    evalSeqRef.current += 1;
  }, [selection]);

  useEffect(() => {
    if (!projectId) return;
    const seq = ++runsSeqRef.current;
    let active = true;
    setLoadingRuns(true);
    setError(null);
    void listRuns(projectId, 100)
      .then((res) => {
        if (!active || seq !== runsSeqRef.current) return;
        const fetched = res.runs;
        setProjectRuns(fetched);
        const ids = new Set(fetched.map((r) => r.run_id));
        const pending = pendingPairRef.current;
        pendingPairRef.current = null;

        if (pending?.baselineId && pending?.candidateId && ids.has(pending.baselineId) && ids.has(pending.candidateId)) {
          setBaselineId(pending.baselineId);
          setCandidateId(pending.candidateId);
          return;
        }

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
      })
      .finally(() => {
        if (active && seq === runsSeqRef.current) {
          setLoadingRuns(false);
        }
      });
    return () => {
      active = false;
    };
  }, [projectId, refreshToken]);

  function parsePolicy(): GatePolicy | null {
    const rawMinPass = policyInputs.min_pass_rate.trim();
    const rawMaxDrop = policyInputs.max_score_drop.trim();
    const rawMaxLat = policyInputs.max_p50_latency_increase_ms.trim();
    const rawMaxCost = policyInputs.max_cost_usd.trim();

    if (!rawMinPass) {
      setError("Min pass rate is required (enter a value from 0 to 1, e.g. 0.80).");
      return null;
    }
    if (!rawMaxDrop) {
      setError("Max score drop is required (enter a value from 0 to 1, e.g. 0.05).");
      return null;
    }
    if (!rawMaxLat) {
      setError("Max p50 latency delta is required (enter a non-negative integer in ms).");
      return null;
    }
    if (!rawMaxCost) {
      setError("Max run cost is required (enter a non-negative USD amount).");
      return null;
    }

    const minPass = Number(rawMinPass);
    const maxDrop = Number(rawMaxDrop);
    const maxLat = Number(rawMaxLat);
    const maxCost = Number(rawMaxCost);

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
    if (!baselineId || !candidateId || baselineId === candidateId) return;
    setError(null);
    const policy = parsePolicy();
    if (!policy) return;

    const seq = ++evalSeqRef.current;
    setBusy(true);
    try {
      const [gateRes, cmpRes] = await Promise.all([
        evaluateGate({
          project_id: projectId,
          baseline_run_id: baselineId,
          candidate_run_id: candidateId,
          policy,
        }),
        compareRunsApi(projectId, baselineId, candidateId).catch(() => null),
      ]);
      if (seq !== evalSeqRef.current) return;
      setVerdict(gateRes);
      setComparison(cmpRes);
      setVerdictStale(false);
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
    if (verdict) setVerdictStale(true);
  }

  function handleSwapRuns() {
    if (!baselineId || !candidateId) return;
    setBaselineId(candidateId);
    setCandidateId(baselineId);
    setError(null);
    if (verdict) setVerdictStale(true);
  }

  function handleResetPolicy() {
    setPolicyInputs(DEFAULT_POLICY_STRINGS);
    setError(null);
    if (verdict) setVerdictStale(true);
  }

  async function handleCopyMarkdown() {
    if (!verdict?.markdown_report) return;
    try {
      await navigator.clipboard.writeText(verdict.markdown_report);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Could not copy to clipboard in this browser.");
    }
  }

  const sameRunSelected = Boolean(baselineId && candidateId && baselineId === candidateId);

  return (
    <div>
      <div className="card">
        <div className="section-header">
          <h2>Compare runs &amp; regression gate</h2>
          <div className="row">
            <button
              type="button"
              className="btn btn-sm"
              disabled={loadingRuns || projectRuns.length < 2}
              onClick={handleSwapRuns}
            >
              <ArrowLeftRight size={14} aria-hidden="true" />
              <span>Swap runs</span>
            </button>
            <button type="button" className="btn btn-sm" onClick={handleResetPolicy}>
              <RotateCcw size={14} aria-hidden="true" />
              <span>Reset defaults</span>
            </button>
          </div>
        </div>

        <div className="form-grid">
          <label className="field">
            <span>Project</span>
            <select
              aria-label="Project"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setVerdict(null);
                setComparison(null);
                setVerdictStale(false);
                setError(null);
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
                setError(null);
                if (verdict) setVerdictStale(true);
              }}
              disabled={loadingRuns || projectRuns.length === 0}
            >
              {loadingRuns ? (
                <option value="">Loading runs...</option>
              ) : (
                projectRuns.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {formatRunOption(r)}
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="field">
            <span>Candidate run</span>
            <select
              aria-label="Candidate run"
              value={candidateId}
              onChange={(e) => {
                setCandidateId(e.target.value);
                setError(null);
                if (verdict) setVerdictStale(true);
              }}
              disabled={loadingRuns || projectRuns.length === 0}
            >
              {loadingRuns ? (
                <option value="">Loading runs...</option>
              ) : (
                projectRuns.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {formatRunOption(r)}
                  </option>
                ))
              )}
            </select>
          </label>
        </div>

        <h3 className="section-subheading">Gate policy thresholds</h3>
        <div className="form-grid-4">
          <label className="field">
            <span>Min pass rate (0-1, e.g. 0.80 = 80%)</span>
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

        <div className="row mt-md">
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || loadingRuns || !baselineId || !candidateId || sameRunSelected}
            onClick={handleEvaluate}
          >
            {busy ? "Evaluating..." : "Evaluate regression gate"}
          </button>
          {!loadingRuns && projectRuns.length < 2 && (
            <span className="muted small">
              At least 2 runs are needed in this project to evaluate a regression gate.
            </span>
          )}
          {!loadingRuns && projectRuns.length >= 2 && sameRunSelected && (
            <span className="muted small">Select two different runs to evaluate.</span>
          )}
        </div>

        <details className="disclosure mt-md">
          <summary>How regression gating works</summary>
          <p className="muted small mt-sm">
            The gate verifies two invariants first: both runs must share the same suite name, and
            the candidate run must complete without hitting a budget cap or skipping baseline cases.
            It then checks the candidate pass rate, mean score drop, p50 latency change, and total
            USD cost against the thresholds above. CLI runs exit with code <code>0</code> on PASS
            and code <code>2</code> on FAIL.
          </p>
        </details>

        {error && (
          <div className="error-banner mt-md" role="alert">
            {error}
          </div>
        )}
      </div>

      {verdict && (
        <div className="card" aria-live="polite">
          <div className="row-between mb-md">
            <div className="row">
              {verdict.passed ? (
                <ShieldCheck size={20} className="icon-ok" aria-hidden="true" />
              ) : (
                <ShieldAlert size={20} className="icon-danger" aria-hidden="true" />
              )}
              <h3 className="drawer-title">Regression gate verdict</h3>
              {verdictStale && (
                <span className="badge badge-warn">
                  Inputs edited - re-evaluate to update
                </span>
              )}
            </div>
            <span
              className={`badge ${verdict.passed ? "badge-ok" : "badge-danger"}`}
              data-testid="gate-verdict-badge"
            >
              {verdict.passed ? "PASS" : "FAIL"}
            </span>
          </div>

          <div className="row mb-md small">
            <span>
              Baseline:{" "}
              <button
                type="button"
                className="btn-link"
                onClick={() => onInspectRun(projectId, verdict.baseline_run_id)}
              >
                <code>{verdict.baseline_run_id}</code>
              </button>
            </span>
            <span className="muted">vs</span>
            <span>
              Candidate:{" "}
              <button
                type="button"
                className="btn-link"
                onClick={() => onInspectRun(projectId, verdict.candidate_run_id)}
              >
                <code>{verdict.candidate_run_id}</code>
              </button>
            </span>
          </div>

          {comparison && (
            <div className="kpi-grid kpi-grid-compact">
              <div className="kpi-mini">
                <div className="muted small">Score delta</div>
                <div className="kpi-value-sm num">
                  {comparison.score_delta >= 0 ? "+" : ""}
                  {fmtNum(comparison.score_delta, 3)}
                </div>
                <div className="muted small num">
                  {fmtNum(comparison.baseline.mean_score, 3)} &rarr;{" "}
                  {fmtNum(comparison.candidate.mean_score, 3)}
                </div>
              </div>
              <div className="kpi-mini">
                <div className="muted small">p50 latency delta</div>
                <div className="kpi-value-sm num">
                  {comparison.latency_p50_delta_ms >= 0 ? "+" : ""}
                  {comparison.latency_p50_delta_ms} ms
                </div>
                <div className="muted small num">
                  {comparison.baseline.p50_latency_ms} ms &rarr;{" "}
                  {comparison.candidate.p50_latency_ms} ms
                </div>
              </div>
              <div className="kpi-mini">
                <div className="muted small">Cost delta</div>
                <div className="kpi-value-sm num">
                  {comparison.cost_delta_usd >= 0 ? "+" : "-"}$
                  {fmtNum(Math.abs(comparison.cost_delta_usd), 4)}
                </div>
                <div className="muted small num">
                  ${fmtNum(comparison.baseline.total_cost_usd, 4)} &rarr; $
                  {fmtNum(comparison.candidate.total_cost_usd, 4)}
                </div>
              </div>
            </div>
          )}

          <div className="table-wrap">
            <table className="data-table responsive-table">
              <thead>
                <tr>
                  <th>Check</th>
                  <th>Observed</th>
                  <th>Requirement</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {verdict.checks.map((c) => (
                  <tr key={c.name}>
                    <td data-label="Check">
                      <div className="cell-title">{formatCheckLabel(c.name)}</div>
                    </td>
                    <td data-label="Observed" className="num">
                      {formatCheckActual(c.name, c.actual)}
                    </td>
                    <td data-label="Requirement" className="num">
                      {formatCheckThreshold(c.name, c.threshold)}
                    </td>
                    <td data-label="Status">
                      <span className={`badge ${c.passed ? "badge-ok" : "badge-danger"}`}>
                        {c.passed ? "PASS" : "FAIL"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="grid-2 mt-md">
            <div className="subpanel">
              <h4 className="subpanel-title">
                Regressed cases ({verdict.regressed_cases.length})
              </h4>
              {verdict.regressed_cases.length === 0 ? (
                <p className="muted small">None</p>
              ) : (
                <ul className="list-inline">
                  {verdict.regressed_cases.map((id) => (
                    <li key={id}>
                      <button
                        type="button"
                        className="btn-link"
                        onClick={() => onInspectRun(projectId, verdict.candidate_run_id, id)}
                      >
                        <code>{id}</code>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="subpanel">
              <h4 className="subpanel-title">
                Improved cases ({verdict.improved_cases.length})
              </h4>
              {verdict.improved_cases.length === 0 ? (
                <p className="muted small">None</p>
              ) : (
                <ul className="list-inline">
                  {verdict.improved_cases.map((id) => (
                    <li key={id}>
                      <button
                        type="button"
                        className="btn-link"
                        onClick={() => onInspectRun(projectId, verdict.candidate_run_id, id)}
                      >
                        <code>{id}</code>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {comparison && comparison.case_diffs.length > 0 && (
            <details className="disclosure mt-md">
              <summary>Per-case score diffs ({comparison.case_diffs.length} cases)</summary>
              <div className="table-wrap mt-sm">
                <table className="data-table responsive-table">
                  <thead>
                    <tr>
                      <th>Case ID</th>
                      <th className="text-right">Baseline</th>
                      <th className="text-right">Candidate</th>
                      <th className="text-right">Delta</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparison.case_diffs.map((d) => {
                      const delta =
                        typeof d.score_delta === "number" ? d.score_delta : undefined;
                      return (
                        <tr key={d.case_id}>
                          <td data-label="Case ID">
                            <button
                              type="button"
                              className="btn-link"
                              onClick={() =>
                                onInspectRun(projectId, verdict.candidate_run_id, d.case_id)
                              }
                            >
                              <code>{d.case_id}</code>
                            </button>
                          </td>
                          <td data-label="Baseline" className="text-right num">
                            {fmtNum(d.baseline_score, 3)}
                          </td>
                          <td data-label="Candidate" className="text-right num">
                            {fmtNum(d.candidate_score, 3)}
                          </td>
                          <td data-label="Delta" className="text-right num">
                            {delta !== undefined
                              ? `${delta >= 0 ? "+" : ""}${delta.toFixed(3)}`
                              : "-"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </details>
          )}

          <details className="disclosure mt-md">
            <summary>Markdown CI report</summary>
            <div className="row mt-sm">
              <button type="button" className="btn btn-sm" onClick={handleCopyMarkdown}>
                {copied ? (
                  <>
                    <Check size={14} aria-hidden="true" />
                    <span>Copied</span>
                  </>
                ) : (
                  <>
                    <Copy size={14} aria-hidden="true" />
                    <span>Copy Markdown report</span>
                  </>
                )}
              </button>
            </div>
            <pre className="code-block">{verdict.markdown_report}</pre>
          </details>
        </div>
      )}
    </div>
  );
}
