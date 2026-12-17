import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  BookOpen,
  History,
  Loader2,
  Plus,
  Send,
  Square,
  X,
} from "lucide-react";
import { askQuestion, fetchConversation, fetchConversations } from "../api";
import {
  fmtNum,
  type AskResponse,
  type ConversationSummary,
  type ModelInfo,
  type RetrievalMode,
} from "../types";
import { formatApiError } from "../utils";

interface Props {
  models: ModelInfo[];
  defaultModel: string;
  documentCount: number;
  isActive: boolean;
  onGoToDocuments: () => void;
}

const STARTER_QUESTIONS = [
  "How many days of PTO do full-time employees accrue per year?",
  "What is the expense approval limit for department managers?",
  "What are the core requirements of the remote work policy?",
];

export const AskView: React.FC<Props> = ({
  models,
  defaultModel,
  documentCount,
  isActive,
  onGoToDocuments,
}) => {
  const [question, setQuestion] = useState("");
  const [retrievalMode, setRetrievalMode] = useState<RetrievalMode>("hybrid");
  const [model, setModel] = useState(defaultModel);
  useEffect(() => {
    if (defaultModel) setModel(defaultModel);
  }, [defaultModel]);

  const [topKStr, setTopKStr] = useState("5");
  const [busy, setBusy] = useState(false);
  const [loadingThread, setLoadingThread] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [conversationId, setConversationId] = useState<string | undefined>(undefined);
  const [messages, setMessages] = useState<AskResponse[]>([]);
  const [selectedCiteIndex, setSelectedCiteIndex] = useState<number | null>(null);
  const [activeMessage, setActiveMessage] = useState<AskResponse | null>(null);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const chunkCardRefs = useRef<Record<number, HTMLDivElement | null>>({});

  const refreshConversations = useCallback(async () => {
    try {
      const list = await fetchConversations();
      setConversations(list);
    } catch {
      // non-fatal if conversation history fails to load
    }
  }, []);

  useEffect(() => {
    refreshConversations();
  }, [refreshConversations]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (!isActive) return;
      const target = e.target as HTMLElement | null;
      const isEditable =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);
      if (e.key === "/" && !isEditable) {
        e.preventDefault();
        textareaRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isActive]);

  const parseTopK = (): number => {
    const parsed = Number(topKStr);
    if (!Number.isFinite(parsed)) return 5;
    return Math.min(15, Math.max(1, Math.round(parsed)));
  };

  const handleLoadConversation = async (convId: string) => {
    if (!convId) {
      handleNewConversation();
      return;
    }
    setLoadingThread(true);
    setError(null);
    try {
      const data = await fetchConversation(convId);
      setConversationId(data.conversation.id);
      setMessages(data.messages);
      const last = data.messages[data.messages.length - 1] ?? null;
      setActiveMessage(last);
      setSelectedCiteIndex(last?.citations[0]?.index ?? null);
    } catch (err) {
      setError(formatApiError(err, "Failed to load conversation."));
    } finally {
      setLoadingThread(false);
    }
  };

  const handleNewConversation = () => {
    setConversationId(undefined);
    setMessages([]);
    setActiveMessage(null);
    setSelectedCiteIndex(null);
    setError(null);
    textareaRef.current?.focus();
  };

  const submitQuestion = async (rawQuestion: string) => {
    const trimmed = rawQuestion.trim();
    if (!trimmed || busy) return;
    const clampedTopK = parseTopK();
    setTopKStr(String(clampedTopK));

    const controller = new AbortController();
    abortControllerRef.current = controller;
    setBusy(true);
    setError(null);

    try {
      const resp = await askQuestion(
        {
          question: trimmed,
          retrieval_mode: retrievalMode,
          top_k: clampedTopK,
          model: model || defaultModel,
          conversation_id: conversationId,
        },
        controller.signal
      );
      setConversationId(resp.conversation_id);
      setMessages((prev) => [...prev, resp]);
      setActiveMessage(resp);
      setSelectedCiteIndex(resp.citations[0]?.index ?? null);
      setQuestion("");
      refreshConversations();
    } catch (err) {
      setError(formatApiError(err, "Ask request failed."));
    } finally {
      abortControllerRef.current = null;
      setBusy(false);
    }
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitQuestion(question);
  };

  const handleCancel = () => {
    abortControllerRef.current?.abort();
  };

  const handleCitationClick = (msg: AskResponse, citeNum: number) => {
    setActiveMessage(msg);
    setSelectedCiteIndex(citeNum);
    requestAnimationFrame(() => {
      const el = chunkCardRefs.current[citeNum];
      if (el && typeof el.scrollIntoView === "function") {
        el.scrollIntoView({
          behavior: "smooth",
          block: "nearest",
        });
      }
    });
  };

  const renderInlineContent = (text: string, msg: AskResponse, keyPrefix: string) => {
    const tokens = text.split(/(\[\d+\]|\*\*[^*]+\*\*|`[^`]+`)/g);
    const verifiedSet = new Set(msg.citations.map((c) => c.index));
    const maxRank = msg.retrieved_chunks.length;
    const isActiveMsg = activeMessage?.message_id === msg.message_id;

    return tokens.map((token, idx) => {
      const citeMatch = token.match(/^\[(\d+)\]$/);
      if (citeMatch) {
        const citeNum = Number(citeMatch[1]);
        const isUnverified =
          !verifiedSet.has(citeNum) && (citeNum < 1 || citeNum > maxRank);
        const isSelected = isActiveMsg && selectedCiteIndex === citeNum;
        return (
          <button
            key={`${keyPrefix}-${idx}`}
            type="button"
            className={`citation-chip${isSelected ? " active" : ""}${
              isUnverified ? " citation-chip-unverified" : ""
            }`}
            aria-pressed={isSelected}
            title={
              isUnverified
                ? `Unverified citation [${citeNum}]`
                : `Inspect source chunk [${citeNum}]`
            }
            onClick={() => handleCitationClick(msg, citeNum)}
          >
            [{citeNum}]
          </button>
        );
      }

      if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
        return <strong key={`${keyPrefix}-${idx}`}>{token.slice(2, -2)}</strong>;
      }

      if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
        return <code key={`${keyPrefix}-${idx}`}>{token.slice(1, -1)}</code>;
      }

      return <React.Fragment key={`${keyPrefix}-${idx}`}>{token}</React.Fragment>;
    });
  };

  const renderFormattedAnswer = (msg: AskResponse) => {
    const blocks = msg.answer.split(/\n{2,}/);
    return (
      <div className="answer-body">
        {blocks.map((block, bIdx) => {
          const lines = block.split("\n").filter((l) => l.trim() !== "");
          if (lines.length === 0) return null;

          const isBulletList = lines.every((l) => /^[-*]\s+/.test(l.trim()));
          if (isBulletList) {
            return (
              <ul key={bIdx}>
                {lines.map((line, lIdx) => (
                  <li key={lIdx}>
                    {renderInlineContent(
                      line.trim().replace(/^[-*]\s+/, ""),
                      msg,
                      `${bIdx}-${lIdx}`
                    )}
                  </li>
                ))}
              </ul>
            );
          }

          const isNumberedList = lines.every((l) => /^\d+\.\s+/.test(l.trim()));
          if (isNumberedList) {
            return (
              <ol key={bIdx}>
                {lines.map((line, lIdx) => (
                  <li key={lIdx}>
                    {renderInlineContent(
                      line.trim().replace(/^\d+\.\s+/, ""),
                      msg,
                      `${bIdx}-${lIdx}`
                    )}
                  </li>
                ))}
              </ol>
            );
          }

          return (
            <p key={bIdx}>
              {lines.map((line, lIdx) => (
                <React.Fragment key={lIdx}>
                  {lIdx > 0 && <br />}
                  {renderInlineContent(line, msg, `${bIdx}-${lIdx}`)}
                </React.Fragment>
              ))}
            </p>
          );
        })}
      </div>
    );
  };

  return (
    <div className="grid-2">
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

        {documentCount === 0 && (
          <div className="info-banner" role="status">
            <span>
              Your document index is empty. Upload files or load the demo corpus before asking
              questions.
            </span>
            <button type="button" className="btn btn-sm btn-primary" onClick={onGoToDocuments}>
              Go to Documents
            </button>
          </div>
        )}

        <div className="row-between" style={{ marginBottom: 12 }}>
          <div className="row" style={{ gap: 8 }}>
            <History size={15} aria-hidden="true" style={{ color: "var(--muted)" }} />
            <label className="sr-only" htmlFor="conversation-select">
              Conversation history
            </label>
            <select
              id="conversation-select"
              value={conversationId ?? ""}
              onChange={(e) => handleLoadConversation(e.target.value)}
              disabled={busy || loadingThread}
              style={{ maxWidth: 260 }}
            >
              <option value="">
                {conversations.length > 0
                  ? `Current thread (${conversations.length} saved)`
                  : "Current thread"}
              </option>
              {conversations.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title} ({c.message_count})
                </option>
              ))}
            </select>
            {loadingThread && (
              <Loader2 size={14} className="spin" aria-label="Loading thread" />
            )}
          </div>

          <button
            type="button"
            className="btn btn-sm"
            onClick={handleNewConversation}
            disabled={busy || (messages.length === 0 && !conversationId)}
          >
            <Plus size={14} aria-hidden="true" /> New conversation
          </button>
        </div>

        <form className="card" onSubmit={handleAsk}>
          <label className="sr-only" htmlFor="ask-question-input">
            Ask a question about your indexed documents
          </label>
          <textarea
            id="ask-question-input"
            ref={textareaRef}
            className="prompt-textarea"
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submitQuestion(question);
              }
            }}
            placeholder="Ask a question about your indexed documents..."
            disabled={busy}
          />

          <div className="ask-controls-footer">
            <div className="ask-settings-group">
              <div className="field">
                <label className="field-label" htmlFor="ask-retrieval-mode">
                  Retrieval mode
                </label>
                <select
                  id="ask-retrieval-mode"
                  aria-label="Retrieval mode"
                  value={retrievalMode}
                  onChange={(e) => setRetrievalMode(e.target.value as RetrievalMode)}
                  disabled={busy}
                >
                  <option value="hybrid">Hybrid (Keyword + Meaning)</option>
                  <option value="bm25">Keyword only (BM25)</option>
                  <option value="vector">Meaning only (Vector)</option>
                </select>
              </div>

              <div className="field">
                <label className="field-label" htmlFor="ask-model">
                  Model
                </label>
                <select
                  id="ask-model"
                  aria-label="Model"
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
                <label className="field-label" htmlFor="ask-top-k">
                  Passages (Top-K)
                </label>
                <input
                  id="ask-top-k"
                  type="number"
                  min={1}
                  max={15}
                  value={topKStr}
                  onChange={(e) => setTopKStr(e.target.value)}
                  onBlur={() => setTopKStr(String(parseTopK()))}
                  disabled={busy}
                  style={{ width: 84 }}
                />
              </div>
            </div>

            <div className="row">
              {busy && (
                <button type="button" className="btn" onClick={handleCancel}>
                  <Square size={13} aria-hidden="true" /> Cancel
                </button>
              )}
              <button
                type="submit"
                className="btn btn-primary"
                disabled={busy || !question.trim()}
                aria-busy={busy}
              >
                {busy ? (
                  <>
                    <Loader2 size={14} className="spin" aria-hidden="true" /> Asking...
                  </>
                ) : (
                  <>
                    <Send size={14} aria-hidden="true" /> Ask
                  </>
                )}
              </button>
            </div>
          </div>
        </form>

        {busy && (
          <div className="info-banner" role="status" aria-live="polite">
            <span className="row" style={{ gap: 8 }}>
              <Loader2 size={15} className="spin" aria-hidden="true" />
              Retrieving top {parseTopK()} passages ({retrievalMode}) and generating grounded
              answer...
            </span>
          </div>
        )}

        {messages.length === 0 && !busy && documentCount > 0 && (
          <div className="card">
            <h2 className="section-heading" style={{ fontSize: 16 }}>
              Starter questions
            </h2>
            <p className="muted-text" style={{ margin: "0 0 8px" }}>
              Try a sample question against the indexed corpus to inspect citations and hybrid
              ranking:
            </p>
            <div className="starter-list">
              {STARTER_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="btn btn-sm starter-btn"
                  onClick={() => submitQuestion(q)}
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => {
          const isInspected = activeMessage?.message_id === msg.message_id;
          return (
            <article
              key={msg.message_id}
              className={`message-card${isInspected ? " message-card-active" : ""}`}
            >
              <div className="message-question">{msg.question}</div>

              {(msg.abstained || msg.hallucinated_citations.length > 0) && (
                <div className="row" style={{ marginBottom: 10 }}>
                  {msg.abstained && (
                    <>
                      <span className="badge badge-warn">Abstained</span>
                      {msg.abstain_reason && (
                        <span className="muted-text">{msg.abstain_reason}</span>
                      )}
                    </>
                  )}
                  {msg.hallucinated_citations.length > 0 && (
                    <span className="badge badge-warn">
                      Unverified citations: {msg.hallucinated_citations.join(", ")}
                    </span>
                  )}
                </div>
              )}

              {renderFormattedAnswer(msg)}

              <div className="message-footer">
                <span>
                  Mode: <strong>{msg.retrieval_mode}</strong> · Latency:{" "}
                  {typeof msg.latency_ms === "number" ? `${msg.latency_ms}ms` : "n/a"} · Cost: $
                  {fmtNum(msg.cost_usd, 5)}
                </span>

                <button
                  type="button"
                  className="btn btn-sm btn-ghost"
                  onClick={() => {
                    setActiveMessage(msg);
                    setSelectedCiteIndex(msg.citations[0]?.index ?? msg.retrieved_chunks[0]?.rank ?? null);
                  }}
                >
                  <BookOpen size={13} aria-hidden="true" />
                  {isInspected
                    ? `Inspecting sources (${msg.retrieved_chunks.length})`
                    : `Inspect sources (${msg.retrieved_chunks.length})`}
                </button>
              </div>
            </article>
          );
        })}
      </div>

      <aside className="inspector-rail" aria-label="Source Inspector">
        <div className="section-header-row">
          <h2 className="section-heading">Source Inspector</h2>
          {activeMessage && (
            <span className="badge badge-neutral">
              {activeMessage.retrieved_chunks.length} passages
            </span>
          )}
        </div>

        {!activeMessage ? (
          <p className="muted-text" style={{ margin: 0 }}>
            Submit a question and click any citation chip (like <code>[1]</code>) or Inspect sources
            to compare BM25 lexical ranks, Vector semantic ranks, and exact source passages.
          </p>
        ) : activeMessage.retrieved_chunks.length === 0 ? (
          <p className="muted-text" style={{ margin: 0 }}>
            No passages met the retrieval threshold for this question.
          </p>
        ) : (
          <div>
            {activeMessage.retrieved_chunks.map((rc) => {
              const isSelected = selectedCiteIndex === rc.rank;
              return (
                <div
                  key={rc.chunk.id}
                  ref={(el) => {
                    chunkCardRefs.current[rc.rank] = el;
                  }}
                  className={`chunk-card${isSelected ? " chunk-card-selected" : ""}`}
                >
                  <div className="chunk-title">
                    [{rc.rank}] {rc.chunk.filename} (p. {rc.chunk.page_number}
                    {rc.chunk.section_heading ? `, ${rc.chunk.section_heading}` : ""})
                  </div>

                  <div className="score-strip" aria-label="Retrieval ranking scores">
                    <span className="score-pill score-pill-rrf">
                      RRF {fmtNum(rc.rrf_score ?? rc.final_score, 4)}
                    </span>
                    <span className="score-pill badge-bm25">
                      BM25 #{rc.bm25_rank ?? "-"} ({fmtNum(rc.bm25_score, 3)})
                    </span>
                    <span className="score-pill badge-vec">
                      Vec #{rc.vector_rank ?? "-"} ({fmtNum(rc.vector_score, 3)})
                    </span>
                  </div>

                  <div className="chunk-text">{rc.chunk.text}</div>
                </div>
              );
            })}
          </div>
        )}
      </aside>
    </div>
  );
};
