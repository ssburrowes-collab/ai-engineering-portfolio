import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Loader2,
  Play,
  Square,
  X,
} from "lucide-react";
import { fetchEvalRun, triggerEvalRun } from "../api";
import {
  fmtNum,
  fmtPct,
  type ChunkStrategy,
  type EvalRunReport,
  type EvalRunSummary,
  type ModelInfo,
  type RetrievalMode,
} from "../types";
import { formatApiError, formatTimestamp, parseModelConfig } from "../utils";

interface Props {
  runs: EvalRunSummary[];
  models: ModelInfo[];
  defaultModel: string;
  openrouterConfigured: boolean;
  isLoading?: boolean;
  onRefresh: () => Promise<void>;
}

type ModeFilter = "all" | "live" | "mock";
type EvalSort = "newest" | "pass_rate" | "mean_score";

export const EvalDashboardView: React.FC<Props> = ({
  runs,
  models,
  defaultModel,
  openrouterConfigured,
  isLoading = false,
  onRefresh,
}) => {
  const [mode, setMode] = useState<"mock" | "live">(openrouterConfigured ? "live" : "mock");
  const [retrievalMode, setRetrievalMode] = useState<RetrievalMode>("hybrid");
  const [chunkStrategy, setChunkStrategy] = useState<ChunkStrategy>("paragraph");
  const [model, setModel] = useState(defaultModel);
  useEffect(() => {
    if (defaultModel) setModel(defaultModel);
  }, [defaultModel]);
  useEffect(() => {
    if (openrouterConfigured) setMode("live");
  }, [openrouterConfigured]);

  const [maxCostStr, setMaxCostStr] = useState("0.25");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [modeFilter, setModeFilter] = useState<ModeFilter>("all");
  const [sortBy, setSortBy] = useState<EvalSort>("newest");

  const [expandedRunId, setExpandedRunId] = useState<string | null>(null);
  const [loadingRunId, setLoadingRunId] = useState<string | null>(null);
  const [reportCache, setReportCache] = useState<Record<string, EvalRunReport>>({});
  const abortControllerRef = useRef<AbortController | null>(null);

  const parsedCost = maxCostStr.trim() === "" ? undefined : Number(maxCostStr);
  const costError = useMemo(() => {
    if (mode === "live") {
      if (parsedCost === undefined || !Number.isFinite(parsedCost) || parsedCost <= 0) {
        return "Live runs require a positive USD budget cap (for example, 0.25).";
      }
    } else if (parsedCost !== undefined && (!Number.isFinite(parsedCost) || parsedCost < 0)) {
      return "Max cost must be 0 or greater.";
    }
    return null;
  }, [mode, parsedCost]);

  const filteredRuns = useMemo(() => {
    const list =
      modeFilter === "all" ? [...runs] : runs.filter((r) => r.mode === modeFilter);
    list.sort((a, b) => {
      if (sortBy === "pass_rate") {
        const ra = a.case_count ? a.passed_count / a.case_count : 0;
        const rb = b.case_count ? b.passed_count / b.case_count : 0;
        return rb - ra;
      }
      if (sortBy === "mean_score") return b.mean_score - a.mean_score;
      return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    });
    return list;
  }, [runs, modeFilter, sortBy]);

  const handleRun = async () => {
    if (costError || busy) return;
    const controller = new AbortController();
    abortControllerRef.current = controller;
    setBusy(true);
    setError(null);
    setStatusMessage(null);
    try {
      const report = await triggerEvalRun(
        {
          mode,
          retrieval_mode: retrievalMode,
          chunk_strategy: chunkStrategy,
          model: model || defaultModel,
          max_cost_usd:
            typeof parsedCost === "number" && Number.isFinite(parsedCost)
              ? parsedCost
              : undefined,
        },
        controller.signal
      );
      setReportCache((prev) => ({ ...prev, [report.summary.run_id]: report }));
      setExpandedRunId(report.summary.run_id);
      await onRefresh();
      const passRate = fmtPct(
        report.summary.case_count
          ? report.summary.passed_count / report.summary.case_count
          : 0
      );
      setStatusMessage(
        `Evaluation complete: ${report.summary.passed_count}/${report.summary.case_count} passed (${passRate}), mean score ${fmtNum(report.summary.mean_score, 3)}.`
      );
    } catch (err) {
      setError(formatApiError(err, "Evaluation run failed."));
    } finally {
      abortControllerRef.current = null;
      setBusy(false);
    }
  };

  const handleCancel = () => {
    abortControllerRef.current?.abort();
  };

  const handleToggleDetails = async (runId: string) => {
    if (expandedRunId === runId) {
      setExpandedRunId(null);
      return;
    }
    setExpandedRunId(runId);
    if (reportCache[runId]) return;

    setLoadingRunId(runId);
    setError(null);
    try {
      const report = await fetchEvalRun(runId);
      setReportCache((prev) => ({ ...prev, [runId]: report }));
    } catch (err) {
      setError(formatApiError(err, "Failed to load evaluation case details."));
    } finally {
      setLoadingRunId(null);
    }
  };

  return (
    <div>
      {error && (
        <div className="error-banner" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => setError(null)}
            aria-label="Dismiss error"
          >
            <X size={14} aria-hidden="true" /> Dismiss
          </button>
        </div>
      )}

      {statusMessage && (
        <div className="status-banner" role="status" aria-live="polite">
          <span>{statusMessage}</span>
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => setStatusMessage(null)}
            aria-label="Dismiss status message"
          >
            <X size={14} aria-hidden="true" /> Dismiss
          </button>
        </div>
      )}

      <div className="card">
        <div className="toolbar-grid">
          <div className="field">
            <label className="field-label" htmlFor="eval-mode">
              Execution mode
            </label>
            <select
              id="eval-mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as "mock" | "live")}
              disabled={busy}
            >
              <option value="mock">Free test run (Mock)</option>
              <option value="live" disabled={!openrouterConfigured}>
                Live (OpenRouter)
              </option>
            </select>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="eval-retrieval">
              Retrieval
            </label>
            <select
              id="eval-retrieval"
              value={retrievalMode}
              onChange={(e) => setRetrievalMode(e.target.value as RetrievalMode)}
              disabled={busy}
            >
              <option value="hybrid">Hybrid (Keyword + Meaning)</option>
              <option value="bm25">Keyword (BM25)</option>
              <option value="vector">Meaning (Vector)</option>
            </select>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="eval-chunking">
              Chunking
            </label>
            <select
              id="eval-chunking"
              value={chunkStrategy}
              onChange={(e) => setChunkStrategy(e.target.value as ChunkStrategy)}
              disabled={busy}
            >
              <option value="paragraph">Paragraph-aware</option>
              <option value="fixed">Fixed window</option>
            </select>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="eval-model">
              Model
            </label>
            <select
              id="eval-model"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              disabled={busy}
            >
              {models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="eval-max-cost">
              Max Cost ($)
            </label>
            <input
              id="eval-max-cost"
              type="number"
              step="0.05"
              min="0"
              value={maxCostStr}
              onChange={(e) => setMaxCostStr(e.target.value)}
              disabled={busy}
              style={{ width: 100 }}
            />
          </div>

          <div className="row">
            {busy && (
              <button type="button" className="btn" onClick={handleCancel}>
                <Square size={13} aria-hidden="true" /> Cancel
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleRun}
              disabled={busy || Boolean(costError)}
              aria-busy={busy}
            >
              {busy ? (
                <>
                  <Loader2 size={14} className="spin" aria-hidden="true" /> Running...
                </>
              ) : (
                <>
                  <Play size={14} aria-hidden="true" /> Run Evaluation
                </>
              )}
            </button>
          </div>
        </div>

        <div className="muted-text" style={{ marginTop: 10 }}>
          {costError ? (
            <span style={{ color: "var(--danger)", fontWeight: 500 }}>{costError}</span>
          ) : mode === "live" ? (
            <>
              Runs the 20-question golden QA suite against OpenRouter with a hard spend cap of{" "}
              <strong className="mono">${fmtNum(parsedCost, 2)}</strong>.
            </>
          ) : (
            <>Runs the 20-question golden QA suite locally in mock mode (no API cost).</>
          )}
        </div>
      </div>

      <div className="card">
        <div className="section-header-row">
          <h2 className="section-heading">Evaluation runs ({runs.length})</h2>

          {runs.length > 0 && (
            <div className="row" style={{ gap: 8 }}>
              <label className="sr-only" htmlFor="eval-filter-mode">
                Filter runs by mode
              </label>
              <select
                id="eval-filter-mode"
                value={modeFilter}
                onChange={(e) => setModeFilter(e.target.value as ModeFilter)}
              >
                <option value="all">All modes</option>
                <option value="live">Live only</option>
                <option value="mock">Mock only</option>
              </select>

              <label className="sr-only" htmlFor="eval-sort">
                Sort evaluation runs
              </label>
              <select
                id="eval-sort"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as EvalSort)}
              >
                <option value="newest">Sort: Newest</option>
                <option value="pass_rate">Sort: Pass rate</option>
                <option value="mean_score">Sort: Mean score</option>
              </select>
            </div>
          )}
        </div>

        {isLoading ? (
          <div aria-busy="true" aria-label="Loading evaluation runs">
            <div className="skeleton-line" style={{ width: "100%" }} />
            <div className="skeleton-line" style={{ width: "90%" }} />
            <div className="skeleton-line" style={{ width: "84%" }} />
          </div>
        ) : runs.length === 0 ? (
          <p className="muted-text" style={{ margin: 0 }}>
            No evaluation runs recorded yet. Choose a configuration above and click Run Evaluation
            to benchmark retrieval recall, citation validity, and abstention accuracy.
          </p>
        ) : filteredRuns.length === 0 ? (
          <p className="muted-text" style={{ margin: 0 }}>
            No {modeFilter} evaluation runs found.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th style={{ width: 32 }}>
                    <span className="sr-only">Expand</span>
                  </th>
                  <th>Model &amp; Config</th>
                  <th>Run / Time</th>
                  <th>Mode</th>
                  <th className="num" title="Percentage of golden QA cases that passed">
                    Pass Rate
                  </th>
                  <th className="num" title="Average composite score across all cases">
                    Mean Score
                  </th>
                  <th className="num" title="Share of cases where the expected source appeared in top K chunks">
                    Recall@K
                  </th>
                  <th className="num" title="Mean Reciprocal Rank of the first relevant chunk">
                    MRR
                  </th>
                  <th className="num" title="Median (50th percentile) end-to-end latency">
                    P50
                  </th>
                  <th className="num">Cost</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {filteredRuns.map((r) => {
                  const isExpanded = expandedRunId === r.run_id;
                  const report = reportCache[r.run_id];
                  const { modelName, tags } = parseModelConfig(r.model);
                  return (
                    <React.Fragment key={r.run_id}>
                      <tr className={isExpanded ? "row-active" : undefined}>
                        <td>
                          <button
                            type="button"
                            className="btn btn-sm btn-ghost"
                            style={{ padding: "4px 6px", minHeight: 32 }}
                            onClick={() => handleToggleDetails(r.run_id)}
                            aria-expanded={isExpanded}
                            aria-label={`Inspect cases for run ${r.run_id}`}
                          >
                            {isExpanded ? (
                              <ChevronDown size={15} aria-hidden="true" />
                            ) : (
                              <ChevronRight size={15} aria-hidden="true" />
                            )}
                          </button>
                        </td>
                        <td>
                          <div style={{ fontWeight: 500 }}>{modelName}</div>
                          {tags.length > 0 && (
                            <div className="row" style={{ gap: 4, marginTop: 4 }}>
                              {tags.map((t) => (
                                <span key={t} className="badge badge-neutral">
                                  {t}
                                </span>
                              ))}
                            </div>
                          )}
                        </td>
                        <td>
                          <div>{formatTimestamp(r.created_at)}</div>
                          <div className="mono muted-text">{r.run_id}</div>
                        </td>
                        <td>
                          <span className="badge badge-neutral">{r.mode}</span>
                        </td>
                        <td className="num">
                          {fmtPct(r.case_count ? r.passed_count / r.case_count : 0)}
                        </td>
                        <td className="num">{fmtNum(r.mean_score, 3)}</td>
                        <td className="num">{fmtNum(r.extra_metrics?.mean_recall_at_k, 3)}</td>
                        <td className="num">{fmtNum(r.extra_metrics?.mean_mrr, 3)}</td>
                        <td className="num">
                          {typeof r.p50_latency_ms === "number" ? `${r.p50_latency_ms}ms` : "n/a"}
                        </td>
                        <td className="num">${fmtNum(r.total_cost_usd, 4)}</td>
                        <td>
                          {r.aborted_by_budget ? (
                            <span className="badge badge-warn">Budget Cap Reached</span>
                          ) : (
                            <span className="badge badge-ok">Completed</span>
                          )}
                        </td>
                      </tr>

                      {isExpanded && (
                        <tr>
                          <td colSpan={11} className="eval-detail-cell">
                            {loadingRunId === r.run_id ? (
                              <div className="row muted-text" role="status">
                                <Loader2 size={14} className="spin" aria-hidden="true" /> Loading
                                per-case results...
                              </div>
                            ) : !report || report.results.length === 0 ? (
                              <div className="muted-text">
                                No per-case details recorded for this run.
                              </div>
                            ) : (
                              <table className="eval-case-table">
                                <thead>
                                  <tr>
                                    <th>Case</th>
                                    <th>Result</th>
                                    <th className="num">Score</th>
                                    <th>Field Scores</th>
                                    <th className="num">Latency</th>
                                    <th className="num">Cost</th>
                                    <th>Error</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {report.results.map((c) => (
                                    <tr key={c.case_id}>
                                      <td className="mono">{c.case_id}</td>
                                      <td>
                                        {c.passed ? (
                                          <span className="badge badge-ok">Pass</span>
                                        ) : (
                                          <span className="badge badge-warn">Fail</span>
                                        )}
                                      </td>
                                      <td className="num">{fmtNum(c.score, 3)}</td>
                                      <td className="mono">
                                        {Object.entries(c.field_scores || {})
                                          .map(([k, v]) => `${k}:${fmtNum(v, 2)}`)
                                          .join(" · ") || "n/a"}
                                      </td>
                                      <td className="num">{c.latency_ms}ms</td>
                                      <td className="num">${fmtNum(c.cost_usd, 5)}</td>
                                      <td style={{ color: c.error ? "var(--danger)" : "var(--muted)" }}>
                                        {c.error || "-"}
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
