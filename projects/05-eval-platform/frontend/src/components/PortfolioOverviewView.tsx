import { Activity, AlertTriangle, CheckCircle2, Database } from "lucide-react";
import { fmtNum, fmtPct, type ProjectEvalOverview, type ProjectRunSummary } from "../types";

interface Props {
  projects: ProjectEvalOverview[];
  runs: ProjectRunSummary[];
  onSelectProjectForCompare: (projectId: string) => void;
}

export function PortfolioOverviewView({
  projects,
  runs,
  onSelectProjectForCompare,
}: Props) {
  const totalRuns = projects.reduce((acc, p) => acc + p.run_count, 0);
  const activeProjects = projects.filter((p) => p.run_count > 0).length;

  return (
    <div>
      <div className="kpi-grid">
        <div className="card kpi-card">
          <div className="muted">Tracked builds</div>
          <div className="kpi-value">{projects.length}</div>
        </div>
        <div className="card kpi-card">
          <div className="muted">Builds with eval runs</div>
          <div className="kpi-value">{activeProjects}</div>
        </div>
        <div className="card kpi-card">
          <div className="muted">Total recorded runs</div>
          <div className="kpi-value">{totalRuns}</div>
        </div>
      </div>

      <div className="card">
        <div className="section-header">
          <h2>
            <Database size={18} /> Portfolio eval scorecard
          </h2>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Project</th>
                <th>Suite</th>
                <th>Runs</th>
                <th>Latest model</th>
                <th>Prompt</th>
                <th>Pass rate</th>
                <th>Mean score</th>
                <th>p50 latency</th>
                <th>Cost (USD)</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {projects.map((p) => {
                const latest = p.latest_run;
                return (
                  <tr key={p.project_id}>
                    <td>
                      <div className="cell-title">{p.label}</div>
                      <div className="muted small">{p.project_id}</div>
                    </td>
                    <td>
                      <code>{p.suite_name}</code>
                    </td>
                    <td>{p.run_count}</td>
                    <td>{latest ? <code>{latest.model}</code> : <span className="muted">-</span>}</td>
                    <td>
                      {latest ? (
                        <div className="row" style={{ gap: 6 }}>
                          <code>{latest.prompt_version}</code>
                          {latest.stopped_early_budget && (
                            <span className="badge badge-warn">Budget Cap Reached</span>
                          )}
                        </div>
                      ) : (
                        <span className="muted">No runs yet</span>
                      )}
                    </td>
                    <td>
                      {latest ? (
                        <span
                          className={`badge ${
                            typeof latest.pass_rate === "number" && latest.pass_rate >= 0.8
                              ? "badge-ok"
                              : "badge-warn"
                          }`}
                        >
                          {fmtPct(latest.pass_rate)}
                        </span>
                      ) : (
                        "-"
                      )}
                    </td>
                    <td>{latest ? fmtNum(latest.mean_score, 3) : "-"}</td>
                    <td>{latest ? `${fmtNum(latest.p50_latency_ms, 0)} ms` : "-"}</td>
                    <td>{latest ? `$${fmtNum(latest.total_cost_usd, 4)}` : "-"}</td>
                    <td>
                      <button
                        type="button"
                        className="btn"
                        disabled={p.run_count < 2}
                        onClick={() => onSelectProjectForCompare(p.project_id)}
                      >
                        Compare
                      </button>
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
            <Activity size={18} /> Recent eval runs
          </h2>
        </div>
        {runs.length === 0 ? (
          <p className="muted">No evaluation runs recorded yet. Run an experiment in the Prompt A/B Lab tab.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Project</th>
                  <th>Run ID</th>
                  <th>Model</th>
                  <th>Prompt</th>
                  <th>Mode</th>
                  <th>Pass rate</th>
                  <th>Mean score</th>
                  <th>Cost</th>
                </tr>
              </thead>
              <tbody>
                {runs.slice(0, 15).map((r) => (
                  <tr key={`${r.project_id}-${r.run_id}`}>
                    <td>{r.project_label}</td>
                    <td>
                      <code>{r.run_id}</code>
                    </td>
                    <td>
                      <code>{r.model}</code>
                    </td>
                    <td>
                      <code>{r.prompt_version}</code>
                    </td>
                    <td>{r.mode}</td>
                    <td>
                      <span className="inline-status">
                        {typeof r.pass_rate === "number" && r.pass_rate >= 0.8 ? (
                          <CheckCircle2 size={14} className="icon-ok" />
                        ) : (
                          <AlertTriangle size={14} className="icon-warn" />
                        )}
                        {fmtPct(r.pass_rate)} ({r.passed_cases}/{r.total_cases})
                      </span>
                    </td>
                    <td>{fmtNum(r.mean_score, 3)}</td>
                    <td>${fmtNum(r.total_cost_usd, 4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
