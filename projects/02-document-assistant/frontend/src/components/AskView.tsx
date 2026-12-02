import React, { useEffect, useState } from "react";
import { Send } from "lucide-react";
import { askQuestion } from "../api";
import { fmtNum, type AskResponse, type ModelInfo, type RetrievalMode } from "../types";

interface Props {
  models: ModelInfo[];
  defaultModel: string;
}

export const AskView: React.FC<Props> = ({ models, defaultModel }) => {
  const [question, setQuestion] = useState("");
  const [retrievalMode, setRetrievalMode] = useState<RetrievalMode>("hybrid");
  const [model, setModel] = useState(defaultModel);
  useEffect(() => {
    if (defaultModel) setModel(defaultModel);
  }, [defaultModel]);
  const [topK, setTopK] = useState(5);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conversationId, setConversationId] = useState<string | undefined>(undefined);
  const [messages, setMessages] = useState<AskResponse[]>([]);
  const [selectedCiteIndex, setSelectedCiteIndex] = useState<number | null>(null);
  const [activeMessage, setActiveMessage] = useState<AskResponse | null>(null);

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const resp = await askQuestion({
        question: question.trim(),
        retrieval_mode: retrievalMode,
        top_k: topK,
        model: model || defaultModel,
        conversation_id: conversationId,
      });
      setConversationId(resp.conversation_id);
      setMessages((prev) => [...prev, resp]);
      setActiveMessage(resp);
      setSelectedCiteIndex(resp.citations[0]?.index ?? null);
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ask request failed");
    } finally {
      setBusy(false);
    }
  };

  const renderAnswerWithChips = (msg: AskResponse) => {
    const parts = msg.answer.split(/(\[\d+\])/g);
    return parts.map((part, idx) => {
      const m = part.match(/^\[(\d+)\]$/);
      if (!m) return <React.Fragment key={idx}>{part}</React.Fragment>;
      const citeNum = Number(m[1]);
      return (
        <button
          key={idx}
          type="button"
          className="citation-chip"
          onClick={() => {
            setActiveMessage(msg);
            setSelectedCiteIndex(citeNum);
          }}
        >
          [{citeNum}]
        </button>
      );
    });
  };

  return (
    <div className="grid-2">
      <div>
        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form className="card" onSubmit={handleAsk}>
          <div className="row" style={{ marginBottom: 10 }}>
            <select
              aria-label="Retrieval mode"
              value={retrievalMode}
              onChange={(e) => setRetrievalMode(e.target.value as RetrievalMode)}
            >
              <option value="hybrid">Hybrid (BM25 + Vector RRF)</option>
              <option value="bm25">BM25 only</option>
              <option value="vector">Vector only</option>
            </select>

            <select
              aria-label="Model"
              value={model}
              onChange={(e) => setModel(e.target.value)}
            >
              {models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>

            <label>
              Top-K:{" "}
              <input
                type="number"
                min={1}
                max={15}
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value) || 5)}
                style={{ width: 64 }}
              />
            </label>
          </div>

          <div className="row">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask a question about your indexed documents..."
              style={{ flex: 1 }}
              disabled={busy}
            />
            <button type="submit" className="btn btn-primary" disabled={busy}>
              <Send size={14} /> Ask
            </button>
          </div>
        </form>

        {messages.map((msg) => (
          <div key={msg.message_id} className="card">
            <div style={{ fontWeight: 600, marginBottom: 6 }}>Q: {msg.question}</div>
            {msg.abstained && (
              <div style={{ marginBottom: 6 }}>
                <span className="badge badge-warn">Abstained</span>{" "}
                {msg.abstain_reason && (
                  <span style={{ fontSize: 12, color: "var(--muted)" }}>{msg.abstain_reason}</span>
                )}
              </div>
            )}
            {msg.hallucinated_citations.length > 0 && (
              <div style={{ marginBottom: 6 }}>
                <span className="badge badge-warn">
                  Unverified citations: {msg.hallucinated_citations.join(", ")}
                </span>
              </div>
            )}
            <div style={{ lineHeight: 1.5 }}>{renderAnswerWithChips(msg)}</div>
            <div style={{ marginTop: 8, fontSize: 12, color: "var(--muted)" }}>
              Mode: {msg.retrieval_mode} | Latency:{" "}
              {typeof msg.latency_ms === "number" ? `${msg.latency_ms}ms` : "n/a"} | Cost: $
              {fmtNum(msg.cost_usd, 5)}
            </div>
          </div>
        ))}
      </div>

      <div className="card">
        <h3>Source Inspector</h3>
        {!activeMessage ? (
          <p style={{ color: "var(--muted)" }}>
            Submit a question and click any citation chip to inspect retrieved evidence.
          </p>
        ) : (
          <div>
            {activeMessage.retrieved_chunks.map((rc) => {
              const isSelected = selectedCiteIndex === rc.rank;
              return (
                <div
                  key={rc.chunk.id}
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
                    [{rc.rank}] {rc.chunk.filename} (p. {rc.chunk.page_number}
                    {rc.chunk.section_heading ? `, ${rc.chunk.section_heading}` : ""})
                  </div>
                  <div style={{ fontSize: 12, color: "var(--muted)", margin: "2px 0 6px" }}>
                    Final: {fmtNum(rc.final_score, 4)} | RRF: {fmtNum(rc.rrf_score, 4)} | BM25: #
                    {rc.bm25_rank ?? "-"} ({fmtNum(rc.bm25_score, 4)}) | Vec: #{rc.vector_rank ?? "-"}{" "}
                    ({fmtNum(rc.vector_score, 4)})
                  </div>
                  <div style={{ whiteSpace: "pre-wrap" }}>{rc.chunk.text}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
