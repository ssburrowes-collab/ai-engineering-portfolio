import React, { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ExternalLink, RotateCcw, Search, Square, X } from "lucide-react";
import { startResearch } from "../api";
import {
  fmtNum,
  formatShortDate,
  formatTraceStatus,
  isSafeHttpUrl,
  type ModelInfo,
  type ResearchDepth,
  type ResearchRunRecord,
  type ResearchRunSummary,
  type SearchMode,
  type TraceStep,
} from "../types";

interface Props {
  models: ModelInfo[];
  defaultModel: string;
  activeRun: ResearchRunRecord | null;
  recentRuns: ResearchRunSummary[];
  onOpenRun: (runId: string) => Promise<void>;
  onClearRun: () => void;
  onRunComplete: (record: ResearchRunRecord) => Promise<void>;
}

const PRESET_TOPICS = [
  "Utility-scale LFP battery grid storage",
  "Hybrid RAG with BM25 and Reciprocal Rank Fusion",
  "SQLite WAL concurrency for local-first AI apps",
  "Evaluating LLM agents with deterministic graders",
];

const PIPELINE_STAGES: Array<TraceStep["stage"]> = [
  "plan",
  "search",
  "fetch",
  "synthesize",
  "verify",
];

function stageBadgeClass(status: TraceStep["status"]): string {
  if (status === "ok") return "badge badge-ok";
  if (status === "budget_cap") return "badge badge-warn";
  if (status === "error") return "badge badge-error";
  return "badge badge-muted";
}

export const ResearchStudioView: React.FC<Props> = ({
  models,
  defaultModel,
  activeRun,
  recentRuns,
  onOpenRun,
  onClearRun,
  onRunComplete,
}) => {
  const [topic, setTopic] = useState("");
  const [searchMode, setSearchMode] = useState<SearchMode>("corpus");
  const [depth, setDepth] = useState<ResearchDepth>("deep");
  const [model, setModel] = useState(defaultModel);
  const [modelTouched, setModelTouched] = useState(false);
  const [maxCostStr, setMaxCostStr] = useState("0.10");
  const [busy, setBusy] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [selectedSourceIdx, setSelectedSourceIdx] = useState<number | null>(null);
  const [expandedSources, setExpandedSources] = useState<Record<string, boolean>>({});

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (models.length === 0 || modelTouched) return;
    if (models.some((m) => m.id === defaultModel)) {
      setModel(defaultModel);
    } else {
      setModel(models[0].id);
    }
  }, [defaultModel, models, modelTouched]);

  useEffect(() => {
    setSelectedSourceIdx(activeRun?.sources[0]?.index ?? null);
    setExpandedSources({});
    setError(null);
  }, [activeRun?.run_id]);

  useEffect(() => {
    if (!busy) {
      setElapsedSec(0);
      return;
    }
    const id = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [busy]);

  const unverifiedSet = useMemo(() => {
    const raw = activeRun?.report.unverified_citations ?? [];
    const out = new Set<number>();
    for (const item of raw) {
      const m = String(item).match(/(\d+)/);
      if (m) out.add(Number(m[1]));
    }
    return out;
  }, [activeRun?.report.unverified_citations]);

  const citationByIndex = useMemo(() => {
    const map = new Map<number, string>();
    for (const c of activeRun?.report.citations ?? []) {
      if (c.excerpt) map.set(c.index, c.excerpt);
    }
    return map;
  }, [activeRun?.report.citations]);

  const executeResearch = async (rawTopic: string) => {
    const trimmed = rawTopic.trim();
    if (trimmed.length < 3) {
      setError("Enter at least 3 characters for the research topic.");
      return;
    }
    const trimmedCost = maxCostStr.trim();
    const parsedCost = trimmedCost === "" ? undefined : Number(trimmedCost);
    if (parsedCost !== undefined && (!Number.isFinite(parsedCost) || parsedCost < 0)) {
      setError("Max cost ($) must be a non-negative number.");
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    setError(null);
    try {
      const rec = await startResearch(
        {
          topic: trimmed,
          search_mode: searchMode,
          depth,
          model: model || defaultModel,
          max_cost_usd: parsedCost,
        },
        controller.signal,
      );
      setSelectedSourceIdx(rec.sources[0]?.index ?? null);
      await onRunComplete(rec);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setError("Research run cancelled.");
      } else {
        setError(err instanceof Error ? err.message : "Research run failed");
      }
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await executeResearch(topic);
  };

  const handleCitationClick = (num: number) => {
    setSelectedSourceIdx(num);
    const el = document.getElementById(`source-card-${num}`);
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  };

  const renderWithChips = (text: string) => {
    const parts = text.split(/(\[\d+\])/g);
    return parts.map((part, i) => {
      const m = part.match(/^\[(\d+)\]$/);
      if (!m) return <React.Fragment key={i}>{part}</React.Fragment>;
      const num = Number(m[1]);
      const isUnverified =
        unverifiedSet.has(num) || !(activeRun?.sources.some((s) => s.index === num) ?? false);
      const isSelected = selectedSourceIdx === num;
      return (
        <button
          key={i}
          type="button"
          className={`citation-chip${isUnverified ? " unverified" : ""}`}
          aria-pressed={isSelected}
          title={
            isUnverified
              ? `Citation [${num}] could not be verified against fetched sources`
              : `Inspect source [${num}]`
          }
          onClick={() => handleCitationClick(num)}
        >
          [{num}]
        </button>
      );
    });
  };

  const traceByStage = useMemo(() => {
    const map = new Map<TraceStep["stage"], TraceStep>();
    for (const step of activeRun?.trace ?? []) {
      map.set(step.stage, step);
    }
    return map;
  }, [activeRun?.trace]);

  const activeStageIdx = Math.min(PIPELINE_STAGES.length - 1, Math.floor(elapsedSec / 3));

  return (
    <div>
      {error && (
        <div className="error-banner" role="alert">
          <div className="row-between">
            <span>{error}</span>
            <button
              type="button"
              className="btn btn-sm"
              aria-label="Dismiss error"
              onClick={() => setError(null)}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      <form className="card" onSubmit={handleSubmit}>
        <label htmlFor="topic-input" className="field mb-sm">
          <span>Research topic</span>
        </label>
        <div className="row mb-md">
          <input
            id="topic-input"
            type="text"
            className="topic-input"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="Enter a research topic..."
            disabled={busy}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy || topic.trim().length < 3}
          >
            <Search size={14} aria-hidden="true" />
            <span>{busy ? `Researching (${elapsedSec}s)...` : "Run Research"}</span>
          </button>
          {busy && (
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => abortRef.current?.abort()}
            >
              <Square size={13} aria-hidden="true" />
              <span>Cancel</span>
            </button>
          )}
          {activeRun && !busy && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                onClearRun();
                setTopic("");
              }}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>New research</span>
            </button>
          )}
        </div>

        <div className="form-grid-4">
          <label className="field">
            <span>Search mode</span>
            <select
              aria-label="Search mode"
              value={searchMode}
              onChange={(e) => setSearchMode(e.target.value as SearchMode)}
              disabled={busy}
            >
              <option value="corpus">Offline Corpus (deterministic)</option>
              <option value="web">Live Web (DuckDuckGo + Wikipedia)</option>
            </select>
          </label>

          <label className="field">
            <span>Research depth</span>
            <select
              aria-label="Research depth"
              value={depth}
              onChange={(e) => setDepth(e.target.value as ResearchDepth)}
              disabled={busy}
            >
              <option value="deep">Deep (3 sub-questions, 6 sources)</option>
              <option value="shallow">Shallow (1 query, 2 sources)</option>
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
              disabled={busy || models.length === 0}
            >
              {models.length === 0 ? (
                <option value="">Loading models...</option>
              ) : (
                models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label} (${m.prompt_per_1m_usd}/${m.completion_per_1m_usd} per 1M)
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="field">
            <span>Max cost ($)</span>
            <input
              type="number"
              step="0.05"
              min="0"
              value={maxCostStr}
              onChange={(e) => setMaxCostStr(e.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        {searchMode === "web" && (
          <div className="info-banner" role="note">
            Live Web queries DuckDuckGo and Wikipedia with SSRF-safe page fetching (private IPs
            blocked, 8s timeout, 500 KB max body) and enforces the Max cost ($) cap.
          </div>
        )}

        {busy && (
          <div className="pipeline-strip mt-md" role="status" aria-live="polite">
            <span className="small muted">Running state machine ({elapsedSec}s):</span>
            {PIPELINE_STAGES.map((stage, i) => (
              <span key={stage} className="pipeline-stage">
                <span
                  className={
                    i < activeStageIdx
                      ? "badge badge-ok"
                      : i === activeStageIdx
                        ? "badge badge-warn"
                        : "badge badge-muted"
                  }
                >
                  {stage}
                </span>
                {i < PIPELINE_STAGES.length - 1 && <span className="muted">&rarr;</span>}
              </span>
            ))}
          </div>
        )}
      </form>

      {!activeRun && !busy && (
        <div className="card">
          <h2>Start a citation-verified research run</h2>
          <p className="muted brief-prose">
            Each run executes a deterministic five-stage state machine (<code>plan</code> &rarr;{" "}
            <code>search</code> &rarr; <code>fetch</code> &rarr; <code>synthesize</code> &rarr;{" "}
            <code>verify</code>) and checks every inline <code>[N]</code> citation against the
            fetched source texts. Pick a preset topic covered by the 10-article Offline Corpus or
            reopen a saved run below.
          </p>

          <div className="chip-row mb-md">
            {PRESET_TOPICS.map((preset) => (
              <button
                key={preset}
                type="button"
                className="chip-btn"
                onClick={() => {
                  setTopic(preset);
                  void executeResearch(preset);
                }}
              >
                {preset}
              </button>
            ))}
          </div>

          {recentRuns.length > 0 && (
            <div>
              <h3>Recent saved runs</h3>
              <div className="chip-row">
                {recentRuns.slice(0, 4).map((r) => (
                  <button
                    key={r.run_id}
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void onOpenRun(r.run_id)}
                  >
                    {r.topic} ({r.depth})
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {activeRun && (
        <div className="grid-2">
          <div>
            <div className="card">
              <div className="row-between mb-sm">
                <h2>{activeRun.topic}</h2>
                <div className="row">
                  {activeRun.report.insufficient_evidence && (
                    <span className="badge badge-warn">Insufficient Evidence</span>
                  )}
                  {activeRun.budget_exceeded && (
                    <span className="badge badge-warn">Budget Cap Reached</span>
                  )}
                </div>
              </div>

              <div className="pipeline-strip" aria-label="Completed pipeline stages">
                {PIPELINE_STAGES.map((stage, i) => {
                  const step = traceByStage.get(stage);
                  return (
                    <span key={stage} className="pipeline-stage">
                      <span className={step ? stageBadgeClass(step.status) : "badge badge-muted"}>
                        {stage}: {step ? formatTraceStatus(step.status) : "Pending"}
                      </span>
                      {i < PIPELINE_STAGES.length - 1 && <span className="muted">&rarr;</span>}
                    </span>
                  );
                })}
              </div>

              {activeRun.report.unverified_citations.length > 0 && (
                <div className="warn-banner" role="status">
                  <strong>
                    Unverified citations: {activeRun.report.unverified_citations.join(", ")}
                  </strong>{" "}
                  (these reference indices were cited in the draft but did not match a verified
                  fetched source).
                </div>
              )}

              {activeRun.subquestions.length > 0 && (
                <div className="mb-md">
                  <h3>Planned sub-questions ({activeRun.subquestions.length})</h3>
                  <ul className="brief-prose">
                    {activeRun.subquestions.map((q, idx) => (
                      <li key={idx}>{q}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="brief-prose">
                <h3>Executive summary</h3>
                <p>{renderWithChips(activeRun.report.executive_summary)}</p>

                {activeRun.report.sections.map((sec, idx) => (
                  <div key={idx}>
                    <h4>{sec.heading}</h4>
                    <p>{renderWithChips(sec.body)}</p>
                  </div>
                ))}

                {activeRun.report.findings.length > 0 && (
                  <div>
                    <h4>Findings</h4>
                    <ul>
                      {activeRun.report.findings.map((f, idx) => (
                        <li key={idx}>{renderWithChips(f)}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {activeRun.report.evidence_gaps.length > 0 && (
                  <div className="gaps-callout">
                    <h4>
                      <AlertTriangle size={14} aria-hidden="true" /> Evidence gaps
                    </h4>
                    <ul>
                      {activeRun.report.evidence_gaps.map((g, idx) => (
                        <li key={idx}>{renderWithChips(g)}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              <div className="muted small mt-md num">
                Model: <code>{activeRun.model}</code> | Depth: {activeRun.depth} | Mode:{" "}
                {activeRun.search_mode} | Latency:{" "}
                {typeof activeRun.total_latency_ms === "number"
                  ? `${activeRun.total_latency_ms}ms`
                  : "n/a"}{" "}
                | Tokens: {activeRun.total_prompt_tokens ?? 0}/
                {activeRun.total_completion_tokens ?? 0} | Cost: $
                {fmtNum(activeRun.total_cost_usd, 5)} | {formatShortDate(activeRun.created_at)}
              </div>
            </div>

            <div className="card">
              <h2>Agent Trace</h2>
              <div className="table-wrap">
                <table className="responsive-table">
                  <thead>
                    <tr>
                      <th scope="col">Stage</th>
                      <th scope="col">Status</th>
                      <th scope="col">Detail</th>
                      <th scope="col" className="text-right">
                        Tokens
                      </th>
                      <th scope="col" className="text-right">
                        Latency
                      </th>
                      <th scope="col" className="text-right">
                        Cost
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeRun.trace.map((step, idx) => (
                      <tr key={idx}>
                        <td data-label="Stage">
                          <code>{step.stage}</code>
                        </td>
                        <td data-label="Status">
                          <span className={stageBadgeClass(step.status)}>
                            {formatTraceStatus(step.status)}
                          </span>
                        </td>
                        <td data-label="Detail">{step.detail}</td>
                        <td data-label="Tokens" className="text-right num">
                          {step.prompt_tokens ?? 0}/{step.completion_tokens ?? 0}
                        </td>
                        <td data-label="Latency" className="text-right num">
                          {typeof step.latency_ms === "number" ? `${step.latency_ms}ms` : "n/a"}
                        </td>
                        <td data-label="Cost" className="text-right num">
                          ${fmtNum(step.cost_usd, 5)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div className="card source-inspector">
            <h2>Source Inspector ({activeRun.sources.length})</h2>
            {activeRun.sources.length === 0 ? (
              <p className="muted">No sources fetched for this topic.</p>
            ) : (
              activeRun.sources.map((src) => {
                const isSelected = selectedSourceIdx === src.index;
                const isExpanded = Boolean(expandedSources[src.source_id]);
                const excerpt = citationByIndex.get(src.index);
                const needsTruncation = src.content.length > 400;
                const displayContent = isExpanded ? src.content : src.content.slice(0, 400);

                return (
                  <div
                    key={src.source_id}
                    id={`source-card-${src.index}`}
                    aria-current={isSelected ? "true" : undefined}
                    className={`source-item${isSelected ? " selected" : ""}`}
                  >
                    <div className="row-between">
                      <strong>
                        [{src.index}] {src.title}
                      </strong>
                      <div className="row">
                        {isSelected && <span className="badge badge-ok">Selected</span>}
                        <span
                          className={
                            src.status === "ok"
                              ? "badge badge-ok"
                              : src.status === "fallback"
                                ? "badge badge-warn"
                                : "badge badge-error"
                          }
                        >
                          {src.status}
                        </span>
                      </div>
                    </div>

                    <div className="small muted mt-sm">
                      <code>{src.source_id}</code>
                      {src.subquestion ? ` | Sub-question: ${src.subquestion}` : ""}
                    </div>

                    <div className="mt-sm">
                      {isSafeHttpUrl(src.url) ? (
                        <a
                          href={src.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="source-link"
                        >
                          {src.url} <ExternalLink size={12} aria-hidden="true" />
                        </a>
                      ) : (
                        <span className="small muted">{src.url}</span>
                      )}
                    </div>

                    {excerpt && (
                      <div className="source-excerpt">
                        <div className="small muted">Verified excerpt:</div>
                        <div>{excerpt}</div>
                      </div>
                    )}

                    <div className="mt-sm small" style={{ whiteSpace: "pre-wrap" }}>
                      {displayContent}
                      {needsTruncation && !isExpanded ? "..." : ""}
                    </div>

                    {needsTruncation && (
                      <button
                        type="button"
                        className="btn btn-sm mt-sm"
                        onClick={() =>
                          setExpandedSources((prev) => ({
                            ...prev,
                            [src.source_id]: !prev[src.source_id],
                          }))
                        }
                      >
                        {isExpanded
                          ? "Show less"
                          : `Show full source (${src.content.length} chars)`}
                      </button>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
};
