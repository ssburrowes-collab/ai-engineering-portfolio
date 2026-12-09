import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, X } from "lucide-react";
import { getRun } from "../api";
import {
  fmtNum,
  fmtPct,
  formatShortDate,
  passRate,
  type EvalRunReport,
} from "../types";

interface Props {
  projectId: string | null;
  runId: string | null;
  focusCaseId?: string | null;
  onClose: () => void;
}

export function RunDetailDrawer({ projectId, runId, focusCaseId, onClose }: Props) {
  const [report, setReport] = useState<EvalRunReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedCase, setExpandedCase] = useState<string | null>(focusCaseId ?? null);

  useEffect(() => {
    setExpandedCase(focusCaseId ?? null);
  }, [focusCaseId, runId]);

  useEffect(() => {
    if (!projectId || !runId) {
      setReport(null);
      setError(null);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    void getRun(projectId, runId)
      .then((res) => {
        if (!active) return;
        setReport(res);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [projectId, runId]);

  useEffect(() => {
    if (!projectId || !runId) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [projectId, runId, onClose]);

  if (!projectId || !runId) return null;

  const summary = report?.summary;
  const pr = summary ? passRate(summary) : 0;

  return (
    <aside
      className="drawer-backdrop"
      role="dialog"
      aria-modal="false"
      aria-label={`Evaluation run ${runId} details`}
    >
      <div className="drawer-panel">
        <div className="drawer-header">
          <div>
            <h2 className="drawer-title">
              Run <code>{runId}</code>
            </h2>
            <div className="muted small">
              {projectId}
              {summary ? ` | ${summary.mode} | ${formatShortDate(summary.created_at)}` : ""}
            </div>
          </div>
          <button
            type="button"
            className="btn btn-icon"
            aria-label="Close run details"
            onClick={onClose}
          >
            <X size={16} aria-hidden="true" />
            <span>Close</span>
          </button>
        </div>

        <div className="drawer-body">
          {loading && <div className="skeleton-block">Loading run details...</div>}

          {error && (
            <div className="error-banner" role="alert">
              Failed to load run details: {error}
            </div>
          )}

          {report && summary && (
            <>
              <div className="row mb-md">
                <span className={`badge ${pr >= 0.8 ? "badge-ok" : "badge-danger"}`}>
                  {fmtPct(pr)} ({summary.passed_count}/{summary.case_count})
                </span>
                <span className="badge badge-neutral">{summary.mode}</span>
                <code>{summary.model}</code>
                <code>{summary.prompt_version}</code>
                {summary.aborted_by_budget && (
                  <span className="badge badge-warn">Budget Cap Reached</span>
                )}
              </div>

              <div className="kpi-grid kpi-grid-compact">
                <div className="kpi-mini">
                  <div className="muted small">Mean score</div>
                  <div className="kpi-value-sm num">{fmtNum(summary.mean_score, 3)}</div>
                </div>
                <div className="kpi-mini">
                  <div className="muted small">p50 / p95 latency</div>
                  <div className="kpi-value-sm num">
                    {fmtNum(summary.p50_latency_ms, 0)} / {fmtNum(summary.p95_latency_ms, 0)} ms
                  </div>
                </div>
                <div className="kpi-mini">
                  <div className="muted small">Tokens (in / out)</div>
                  <div className="kpi-value-sm num">
                    {summary.total_prompt_tokens.toLocaleString()} /{" "}
                    {summary.total_completion_tokens.toLocaleString()}
                  </div>
                </div>
                <div className="kpi-mini">
                  <div className="muted small">Total cost</div>
                  <div className="kpi-value-sm num">${fmtNum(summary.total_cost_usd, 4)}</div>
                </div>
              </div>

              {summary.extra_metrics && Object.keys(summary.extra_metrics).length > 0 && (
                <div className="subpanel mt-md">
                  <h3 className="subpanel-title">Suite metrics</h3>
                  <div className="metric-chips">
                    {Object.entries(summary.extra_metrics).map(([k, v]) => (
                      <div key={k} className="metric-chip">
                        <span className="muted small">{k.replace(/_/g, " ")}</span>
                        <strong className="num">{fmtNum(v, 3)}</strong>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="mt-md">
                <h3 className="subpanel-title">Case results ({report.results.length})</h3>
                {report.results.length === 0 ? (
                  <p className="muted">No individual cases were recorded for this run.</p>
                ) : (
                  <div className="case-accordion">
                    {report.results.map((c) => {
                      const isOpen = expandedCase === c.case_id;
                      return (
                        <div key={c.case_id} className="case-item">
                          <button
                            type="button"
                            className="case-item-header"
                            aria-expanded={isOpen}
                            onClick={() => setExpandedCase(isOpen ? null : c.case_id)}
                          >
                            <span className="row">
                              {isOpen ? (
                                <ChevronDown size={15} aria-hidden="true" />
                              ) : (
                                <ChevronRight size={15} aria-hidden="true" />
                              )}
                              <code>{c.case_id}</code>
                              <span
                                className={`badge ${c.passed ? "badge-ok" : "badge-danger"}`}
                              >
                                {c.passed ? "PASS" : "FAIL"}
                              </span>
                            </span>
                            <span className="muted small num">
                              score {fmtNum(c.score, 3)} | {fmtNum(c.latency_ms, 0)} ms | $
                              {fmtNum(c.cost_usd, 4)}
                            </span>
                          </button>

                          {isOpen && (
                            <div className="case-item-body">
                              {c.error && (
                                <div className="error-banner" role="alert">
                                  Case error: {c.error}
                                </div>
                              )}
                              {Object.keys(c.field_scores || {}).length > 0 && (
                                <div className="metric-chips mb-sm">
                                  {Object.entries(c.field_scores).map(([fk, fv]) => (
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
                                    {JSON.stringify(c.predicted, null, 2)}
                                  </pre>
                                </div>
                                <div>
                                  <div className="small muted mb-xs">Expected</div>
                                  <pre className="code-block">
                                    {JSON.stringify(c.expected, null, 2)}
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
            </>
          )}
        </div>
      </div>
    </aside>
  );
}
