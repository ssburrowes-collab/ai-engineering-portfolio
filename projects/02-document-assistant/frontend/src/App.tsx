import { useCallback, useEffect, useRef, useState } from "react";
import { HelpCircle, RefreshCw, X } from "lucide-react";
import {
  fetchDocuments,
  fetchEvalRuns,
  fetchHealth,
  fetchModels,
} from "./api";
import { AskView } from "./components/AskView";
import { DocumentsView } from "./components/DocumentsView";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { EvalDashboardView } from "./components/EvalDashboardView";
import type {
  DocumentRecord,
  EvalRunSummary,
  HealthResponse,
  ModelInfo,
} from "./types";
import { formatApiError } from "./utils";

type Tab = "documents" | "ask" | "evals";

function readHashTab(): Tab | null {
  const hash = window.location.hash.replace(/^#/, "");
  if (hash === "documents" || hash === "ask" || hash === "evals") {
    return hash;
  }
  return null;
}

export default function App() {
  const initialHashTab = readHashTab();
  const [tab, setTab] = useState<Tab>(initialHashTab ?? "documents");
  const userSwitchedTabRef = useRef(initialHashTab !== null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [defaultModel, setDefaultModel] = useState("openai/gpt-4o-mini");
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [evalRuns, setEvalRuns] = useState<EvalRunSummary[]>([]);
  const [isInitialLoading, setIsInitialLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [showHelp, setShowHelp] = useState(false);
  const loadSeqRef = useRef(0);

  const selectTab = useCallback((next: Tab) => {
    userSwitchedTabRef.current = true;
    setTab(next);
    try {
      window.history.replaceState(null, "", `#${next}`);
    } catch {
      // ignore history errors in restricted environments
    }
  }, []);

  const loadAll = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    try {
      const [h, m, docs, runs] = await Promise.all([
        fetchHealth(),
        fetchModels(),
        fetchDocuments(),
        fetchEvalRuns(),
      ]);
      if (seq !== loadSeqRef.current) return;
      setHealth(h);
      setModels(m.models);
      setDefaultModel(m.default_model);
      setDocuments(docs);
      setEvalRuns(runs);
      setLoadError(null);
      if (!userSwitchedTabRef.current && h.document_count > 0) {
        setTab("ask");
      }
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setLoadError(formatApiError(err, "Failed to load application data."));
    } finally {
      if (seq === loadSeqRef.current) {
        setIsInitialLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        if (e.key === "1") {
          e.preventDefault();
          selectTab("documents");
        } else if (e.key === "2") {
          e.preventDefault();
          selectTab("ask");
        } else if (e.key === "3") {
          e.preventDefault();
          selectTab("evals");
        }
      } else if (e.key === "Escape" && showHelp) {
        setShowHelp(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectTab, showHelp]);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand-block">
          <h1 className="app-title">Document Assistant (Hybrid RAG)</h1>
          <div className="health-meta">
            {health ? (
              <>
                <span className="health-counts">
                  {health.document_count} {health.document_count === 1 ? "doc" : "docs"} ·{" "}
                  {health.chunk_count} {health.chunk_count === 1 ? "chunk" : "chunks"}
                </span>
                {health.openrouter_configured ? (
                  <span className="badge badge-ok">
                    <span className="status-dot status-dot-ok" aria-hidden="true" />
                    OpenRouter connected
                  </span>
                ) : (
                  <span className="badge badge-warn">
                    <span className="status-dot status-dot-warn" aria-hidden="true" />
                    Mock fallback
                  </span>
                )}
              </>
            ) : (
              <span>Connecting to local API...</span>
            )}
          </div>
        </div>

        <div className="header-actions">
          <nav className="nav-tabs" aria-label="Primary navigation">
            <button
              type="button"
              className={tab === "documents" ? "active" : ""}
              aria-current={tab === "documents" ? "page" : undefined}
              onClick={() => selectTab("documents")}
              title="Documents (Alt+1)"
            >
              Documents
            </button>
            <button
              type="button"
              className={tab === "ask" ? "active" : ""}
              aria-current={tab === "ask" ? "page" : undefined}
              onClick={() => selectTab("ask")}
              title="Ask & Inspect (Alt+2)"
            >
              Ask &amp; Inspect
            </button>
            <button
              type="button"
              className={tab === "evals" ? "active" : ""}
              aria-current={tab === "evals" ? "page" : undefined}
              onClick={() => selectTab("evals")}
              title="Eval Dashboard (Alt+3)"
            >
              Eval Dashboard
            </button>
          </nav>

          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShowHelp((prev) => !prev)}
            aria-expanded={showHelp}
            aria-controls="workbench-help-panel"
            title="Quick reference guide"
          >
            <HelpCircle size={15} aria-hidden="true" />
            Guide
          </button>
        </div>
      </header>

      {showHelp && (
        <section
          id="workbench-help-panel"
          className="help-panel"
          aria-label="Hybrid RAG quick reference"
        >
          <div className="help-panel-header">
            <h2 className="section-heading" style={{ margin: 0, fontSize: 17 }}>
              Quick Reference Guide
            </h2>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => setShowHelp(false)}
              aria-label="Close guide"
            >
              <X size={15} aria-hidden="true" /> Close
            </button>
          </div>
          <div className="help-grid">
            <div>
              <h3>Chunking strategies</h3>
              <p>
                <strong>Paragraph-aware</strong> splits documents along section headings and
                paragraph breaks so retrieved passages stay coherent.
              </p>
              <p>
                <strong>Fixed window</strong> slices text into uniform 800-character blocks with
                150-character overlap.
              </p>
            </div>
            <div>
              <h3>Retrieval modes</h3>
              <p>
                <strong>Hybrid (RRF)</strong> merges keyword search (<strong>BM25</strong>) and
                semantic similarity (<strong>Vector</strong>) using Reciprocal Rank Fusion.
              </p>
              <p>
                <strong>Top-K</strong> sets how many ranked passages are sent to the model as
                grounded evidence.
              </p>
            </div>
            <div>
              <h3>Evaluation metrics &amp; shortcuts</h3>
              <p>
                <strong>Recall@K</strong> measures whether the expected source appeared in the top K
                chunks. <strong>MRR</strong> rewards ranking it first. <strong>P50</strong> is
                median latency.
              </p>
              <p>
                Shortcuts: <code>Alt+1/2/3</code> switch tabs, <code>/</code> focuses the question
                box, <code>Esc</code> closes inspectors.
              </p>
            </div>
          </div>
        </section>
      )}

      {loadError && (
        <div className="error-banner" role="alert">
          <span>{loadError}</span>
          <div className="row">
            <button type="button" className="btn btn-sm" onClick={loadAll}>
              <RefreshCw size={14} aria-hidden="true" /> Retry
            </button>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => setLoadError(null)}
              aria-label="Dismiss error"
            >
              <X size={14} aria-hidden="true" /> Dismiss
            </button>
          </div>
        </div>
      )}

      <main>
        <ErrorBoundary>
          <div hidden={tab !== "documents"}>
            <DocumentsView
              documents={documents}
              isLoading={isInitialLoading}
              onRefresh={loadAll}
            />
          </div>
          <div hidden={tab !== "ask"}>
            <AskView
              models={models}
              defaultModel={defaultModel}
              documentCount={health?.document_count ?? documents.length}
              isActive={tab === "ask"}
              onGoToDocuments={() => selectTab("documents")}
            />
          </div>
          <div hidden={tab !== "evals"}>
            <EvalDashboardView
              runs={evalRuns}
              models={models}
              defaultModel={defaultModel}
              openrouterConfigured={Boolean(health?.openrouter_configured)}
              isLoading={isInitialLoading}
              onRefresh={loadAll}
            />
          </div>
        </ErrorBoundary>
      </main>
    </div>
  );
}
