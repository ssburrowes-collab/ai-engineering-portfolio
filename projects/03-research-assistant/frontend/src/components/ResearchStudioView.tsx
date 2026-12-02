import React, { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { startResearch } from "../api";
import {
  fmtNum,
  type ModelInfo,
  type ResearchDepth,
  type ResearchRunRecord,
  type SearchMode,
} from "../types";

interface Props {
  models: ModelInfo[];
  defaultModel: string;
  activeRun: ResearchRunRecord | null;
  onRunComplete: (record: ResearchRunRecord) => Promise<void>;
}

export const ResearchStudioView: React.FC<Props> = ({
  models,
  defaultModel,
  activeRun,
  onRunComplete,
}) => {
  const [topic, setTopic] = useState("");
  const [searchMode, setSearchMode] = useState<SearchMode>("corpus");
  const [depth, setDepth] = useState<ResearchDepth>("deep");
  const [model, setModel] = useState(defaultModel);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedSourceIdx, setSelectedSourceIdx] = useState<number | null>(null);

  useEffect(() => {
    if (models.length > 0 && !models.some((m) => m.id === defaultModel)) {
      setModel(models[0].id);
    } else if (defaultModel) {
      setModel(defaultModel);
    }
  }, [defaultModel, models]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!topic.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const rec = await startResearch({
        topic: topic.trim(),
        search_mode: searchMode,
        depth,
        model: model || defaultModel,
      });
      setSelectedSourceIdx(rec.sources[0]?.index ?? null);
      await onRunComplete(rec);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Research run failed");
    } finally {
      setBusy(false);
    }
  };

  const renderWithChips = (text: string) => {
    const parts = text.split(/(\[\d+\])/g);
    return parts.map((part, i) => {
      const m = part.match(/^\[(\d+)\]$/);
      if (!m) return <React.Fragment key={i}>{part}</React.Fragment>;
      const num = Number(m[1]);
      return (
        <button
          key={i}
          type="button"
          className="citation-chip"
          onClick={() => setSelectedSourceIdx(num)}
        >
          [{num}]
        </button>
      );
    });
  };

  return (
    <div>
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      <form className="card" onSubmit={handleSubmit}>
        <div className="row" style={{ marginBottom: 10 }}>
          <select
            aria-label="Search mode"
            value={searchMode}
            onChange={(e) => setSearchMode(e.target.value as SearchMode)}
          >
            <option value="corpus">Offline Corpus (deterministic)</option>
            <option value="web">Live Web (DuckDuckGo + Wikipedia)</option>
          </select>

          <select
            aria-label="Research depth"
            value={depth}
            onChange={(e) => setDepth(e.target.value as ResearchDepth)}
          >
            <option value="deep">Deep (3 sub-questions, 6 sources)</option>
            <option value="shallow">Shallow (1 query, 2 sources)</option>
          </select>

          <select aria-label="Model" value={model} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </div>

        <div className="row">
          <input
            type="text"
            minLength={3}
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="Enter a research topic..."
            style={{ flex: 1 }}
            disabled={busy}
          />
          <button type="submit" className="btn btn-primary" disabled={busy}>
            <Search size={14} /> Run Research
          </button>
        </div>
      </form>

      {activeRun && (
        <div className="grid-2">
          <div>
            <div className="card">
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
                <h2 style={{ margin: 0, fontSize: 18 }}>{activeRun.topic}</h2>
                <div className="row">
                  {activeRun.report.insufficient_evidence && (
                    <span className="badge badge-warn">Insufficient Evidence</span>
                  )}
                  {activeRun.budget_exceeded && (
                    <span className="badge badge-warn">Budget Cap Reached</span>
                  )}
                </div>
              </div>

              {activeRun.report.unverified_citations.length > 0 && (
                <div style={{ marginBottom: 8 }}>
                  <span className="badge badge-warn">
                    Unverified citations: {activeRun.report.unverified_citations.join(", ")}
                  </span>
                </div>
              )}

              <h3>Executive summary</h3>
              <p style={{ lineHeight: 1.5 }}>{renderWithChips(activeRun.report.executive_summary)}</p>

              {activeRun.report.sections.map((sec, idx) => (
                <div key={idx} style={{ marginTop: 12 }}>
                  <h4>{sec.heading}</h4>
                  <p style={{ lineHeight: 1.5 }}>{renderWithChips(sec.body)}</p>
                </div>
              ))}

              {activeRun.report.findings.length > 0 && (
                <div style={{ marginTop: 12 }}>
                  <h4>Findings</h4>
                  <ul>
                    {activeRun.report.findings.map((f, idx) => (
                      <li key={idx}>{renderWithChips(f)}</li>
                    ))}
                  </ul>
                </div>
              )}

              {activeRun.report.evidence_gaps.length > 0 && (
                <div style={{ marginTop: 12 }}>
                  <h4>Evidence gaps</h4>
                  <ul>
                    {activeRun.report.evidence_gaps.map((g, idx) => (
                      <li key={idx}>{g}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div style={{ marginTop: 12, fontSize: 12, color: "var(--muted)" }}>
                Depth: {activeRun.depth} | Mode: {activeRun.search_mode} | Latency:{" "}
                {typeof activeRun.total_latency_ms === "number"
                  ? `${activeRun.total_latency_ms}ms`
                  : "n/a"}{" "}
                | Cost: ${fmtNum(activeRun.total_cost_usd, 5)}
              </div>
            </div>

            <div className="card">
              <h3>Agent Trace</h3>
              <table>
                <thead>
                  <tr>
                    <th>Stage</th>
                    <th>Status</th>
                    <th>Detail</th>
                    <th>Latency</th>
                    <th>Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {activeRun.trace.map((step, idx) => (
                    <tr key={idx}>
                      <td>{step.stage}</td>
                      <td>{step.status}</td>
                      <td>{step.detail}</td>
                      <td>
                        {typeof step.latency_ms === "number" ? `${step.latency_ms}ms` : "n/a"}
                      </td>
                      <td>${fmtNum(step.cost_usd, 5)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <h3>Source Inspector ({activeRun.sources.length})</h3>
            {activeRun.sources.length === 0 ? (
              <p style={{ color: "var(--muted)" }}>No sources fetched for this topic.</p>
            ) : (
              activeRun.sources.map((src) => {
                const isSelected = selectedSourceIdx === src.index;
                return (
                  <div
                    key={src.source_id}
                    style={{
                      border: isSelected ? "2px solid var(--accent)" : "1px solid var(--border)",
                      borderRadius: 6,
                      padding: 10,
                      marginBottom: 10,
                      background: isSelected ? "var(--accent-soft)" : "transparent",
                      fontSize: 13,
                    }}
                  >
                    <div style={{ fontWeight: 600 }}>
                      [{src.index}] {src.title} ({src.source_id})
                    </div>
                    <div style={{ fontSize: 12, color: "var(--muted)", margin: "2px 0 6px" }}>
                      {src.url}
                    </div>
                    <div style={{ whiteSpace: "pre-wrap" }}>{src.content.slice(0, 400)}</div>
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
