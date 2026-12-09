import { useMemo, useState } from "react";
import { Activity, AlertCircle, CheckCircle2, Database } from "lucide-react";
import {
  fmtNum,
  fmtPct,
  formatShortDate,
  passRate,
  type ProjectEvalOverview,
  type ProjectRunSummary,
} from "../types";

interface Props {
  loading: boolean;
  projects: ProjectEvalOverview[];
  runs: ProjectRunSummary[];
  onSelectProjectForCompare: (projectId: string) => void;
  onInspectRun: (projectId: string, runId: string) => void;
}

export function PortfolioOverviewView({
  loading,
  projects,
  runs,
  onSelectProjectForCompare,
  onInspectRun,
}: Props) {
  const [projectFilter, setProjectFilter] = useState<string>("all");
  const [modeFilter, setModeFilter] = useState<string>("all");
  const [showAllRuns, setShowAllRuns] = useState<boolean>(false);

  const totalRuns = projects.reduce((acc, p) => acc + p.run_count, 0);
  const passingProjects = projects.filter(
    (p) => p.latest_run && passRate(p.latest_run) >= 0.8 && !p.latest_run.aborted_by_budget,
  ).length;
  const totalSpendUsd = runs.reduce((acc, r) => acc + (r.total_cost_usd || 0), 0);

  const filteredRuns = useMemo(() => {
    return runs.filter((r) => {
      if (projectFilter !== "all" && r.project_id !== projectFilter) return false;
      if (modeFilter !== "all" && r.mode !== modeFilter) return false;
      return true;
    });
  }, [runs, projectFilter, modeFilter]);

  const visibleRuns = showAllRuns ? filteredRuns : filteredRuns.slice(0, 15);

  if (loading && projects.length === 0) {
    return (
      <div className="skeleton-block" role="status" aria-live="polite">
        Loading portfolio evaluation scorecard and recent runs...
      </div>
    );
  }

  return (
    <div>
      <div className="kpi-grid">
        <div className="card kpi-card">
          <div className="muted small">Tracked builds</div>
          <div className="kpi-value num">{projects.length}</div>
        </div>
        <div className="card kpi-card">
          <div className="muted small">Passing latest run (&ge;80%)</div>
          <div className="kpi-value num">
            {passingProjects}/{projects.length}
          </div>
        </div>
        <div className="card kpi-card">
          <div className="muted small">Total recorded runs</div>
          <div className="kpi-value num">{totalRuns}</div>
        </div>
        <div className="card kpi-card">
          <div className="muted small">Total recorded spend</div>
          <div className="kpi-value num">${fmtNum(totalSpendUsd, 4)}</div>
        </div>
      </div>

      <div className="card">
        <div className="section-header">
          <h2>
            <Database size={18} aria-hidden="true" /> Portfolio eval scorecard
          </h2>
          <span className="muted small">Click any run ID below to inspect per-case outputs</span>
        </div>
        <div className="table-wrap">
          <table className="data-table responsive-table">
            <thead>
              <tr>
                <th>Project</th>
                <th>Suite</th>
                <th className="text-right">Runs</th>
                <th>Mode</th>
                <th>Latest model</th>
                <th>Prompt</th>
                <th className="text-right">Pass rate</th>
                <th className="text-right">Mean score</th>
                <th className="text-right">p50 latency</th>
                <th className="text-right">Cost (USD)</th>
                <th>Updated</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {projects.map((p) => {
                const latest = p.latest_run;
                const pr = latest ? passRate(latest) : null;
                return (
                  <tr key={p.project_id}>
                    <td data-label="Project">
                      <div>
                        <div className="cell-title">{p.label}</div>
                        <div className="muted small">{p.project_id}</div>
                      </div>
                    </td>
                    <td data-label="Suite" className="nowrap">
                      <code>{p.suite_name}</code>
                    </td>
                    <td data-label="Runs" className="text-right num">
                      {p.run_count}
                    </td>
                    <td data-label="Mode">
                      {latest ? (
                        <span className="badge badge-neutral">{latest.mode}</span>
                      ) : (
                        <span className="muted">-</span>
                      )}
                    </td>
                    <td data-label="Latest model">
                      {latest ? <code>{latest.model}</code> : <span className="muted">-</span>}
                    </td>
                    <td data-label="Prompt">
                      {latest ? (
                        <div className="row">
                          <code>{latest.prompt_version}</code>
                          {latest.aborted_by_budget && (
                            <span className="badge badge-warn">Budget Cap Reached</span>
                          )}
                        </div>
                      ) : (
                        <span className="muted">No runs yet</span>
                      )}
                    </td>
                    <td data-label="Pass rate" className="text-right num">
                      {latest && pr !== null ? (
                        <span className={`badge ${pr >= 0.8 ? "badge-ok" : "badge-danger"}`}>
                          {fmtPct(pr)}
                        </span>
                      ) : (
                        "-"
                      )}
                    </td>
                    <td data-label="Mean score" className="text-right num">
                      {latest ? fmtNum(latest.mean_score, 3) : "-"}
                    </td>
                    <td data-label="p50 latency" className="text-right num nowrap">
                      {latest ? `${fmtNum(latest.p50_latency_ms, 0)} ms` : "-"}
                    </td>
                    <td data-label="Cost (USD)" className="text-right num nowrap">
                      {latest ? `$${fmtNum(latest.total_cost_usd, 4)}` : "-"}
                    </td>
                    <td data-label="Updated" className="muted small nowrap">
                      {latest ? formatShortDate(latest.created_at) : "-"}
                    </td>
                    <td data-label="Action">
                      <div className="row">
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={p.run_count < 2}
                          title={
                            p.run_count < 2
                              ? "Need at least 2 runs to compare"
                              : `Compare runs for ${p.label}`
                          }
                          onClick={() => onSelectProjectForCompare(p.project_id)}
                        >
                          Compare
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="section-header">
          <h2>
            <Activity size={18} aria-hidden="true" /> Recent eval runs
          </h2>
          <div className="row">
            <label className="field-inline">
              <span>Project</span>
              <select
                aria-label="Filter runs by project"
                value={projectFilter}
                onChange={(e) => {
                  setProjectFilter(e.target.value);
                  setShowAllRuns(false);
                }}
              >
                <option value="all">All projects</option>
                {projects.map((p) => (
                  <option key={p.project_id} value={p.project_id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-inline">
              <span>Mode</span>
              <select
                aria-label="Filter runs by mode"
                value={modeFilter}
                onChange={(e) => {
                  setModeFilter(e.target.value);
                  setShowAllRuns(false);
                }}
              >
                <option value="all">All modes</option>
                <option value="live">live</option>
                <option value="mock">mock</option>
              </select>
            </label>
          </div>
        </div>

        <div className="muted small mb-sm">
          Showing {visibleRuns.length} of {filteredRuns.length} matching runs ({runs.length} total loaded)
        </div>

        {filteredRuns.length === 0 ? (
          <p className="muted">
            No evaluation runs match the active filters. Clear filters or run an experiment in Prompt A/B Lab.
          </p>
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table responsive-table">
                <thead>
                  <tr>
                    <th>Project</th>
                    <th>Run ID</th>
                    <th>Model</th>
                    <th>Prompt</th>
                    <th>Mode</th>
                    <th className="text-right">Pass rate</th>
                    <th className="text-right">Mean score</th>
                    <th className="text-right">Cost</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleRuns.map((r) => {
                    const pr = passRate(r);
                    return (
                      <tr key={`${r.project_id}-${r.run_id}`}>
                        <td data-label="Project">{r.project_label}</td>
                        <td data-label="Run ID" className="nowrap">
                          <button
                            type="button"
                            className="btn-link"
                            onClick={() => onInspectRun(r.project_id, r.run_id)}
                          >
                            <code>{r.run_id}</code>
                          </button>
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
                        <td data-label="Pass rate" className="text-right num">
                          <span className="inline-status">
                            {pr >= 0.8 ? (
                              <CheckCircle2 size={14} className="icon-ok" aria-hidden="true" />
                            ) : (
                              <AlertCircle size={14} className="icon-danger" aria-hidden="true" />
                            )}
                            <span className={`badge ${pr >= 0.8 ? "badge-ok" : "badge-danger"}`}>
                              {fmtPct(pr)} ({r.passed_count}/{r.case_count})
                            </span>
                          </span>
                        </td>
                        <td data-label="Mean score" className="text-right num">
                          {fmtNum(r.mean_score, 3)}
                        </td>
                        <td data-label="Cost" className="text-right num nowrap">
                          ${fmtNum(r.total_cost_usd, 4)}
                        </td>
                        <td data-label="Created" className="muted small nowrap">
                          {formatShortDate(r.created_at)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {filteredRuns.length > 15 && (
              <div className="mt-md">
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setShowAllRuns((prev) => !prev)}
                >
                  {showAllRuns
                    ? "Show fewer runs"
                    : `Show all ${filteredRuns.length} matching runs`}
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
