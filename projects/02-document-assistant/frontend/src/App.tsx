import { useCallback, useEffect, useRef, useState } from "react";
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

type Tab = "documents" | "ask" | "evals";

export default function App() {
  const [tab, setTab] = useState<Tab>("documents");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [defaultModel, setDefaultModel] = useState("openai/gpt-4o-mini");
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [evalRuns, setEvalRuns] = useState<EvalRunSummary[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const loadSeqRef = useRef(0);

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
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load application data");
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1 style={{ margin: 0, fontSize: 20 }}>Document Assistant (Hybrid RAG)</h1>
          <div style={{ fontSize: 12, color: "var(--muted)" }}>
            {health
              ? `${health.document_count} docs, ${health.chunk_count} chunks | OpenRouter: ${
                  health.openrouter_configured ? "connected" : "mock fallback"
                }`
              : "Connecting..."}
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={tab === "documents" ? "active" : ""}
            onClick={() => setTab("documents")}
          >
            Documents
          </button>
          <button
            type="button"
            className={tab === "ask" ? "active" : ""}
            onClick={() => setTab("ask")}
          >
            Ask &amp; Inspect
          </button>
          <button
            type="button"
            className={tab === "evals" ? "active" : ""}
            onClick={() => setTab("evals")}
          >
            Eval Dashboard
          </button>
        </nav>
      </header>

      {loadError && (
        <div className="error-banner" role="alert">
          {loadError}
        </div>
      )}

      <main>
        <ErrorBoundary>
          {tab === "documents" && (
            <DocumentsView documents={documents} onRefresh={loadAll} />
          )}
          {tab === "ask" && (
            <AskView models={models} defaultModel={defaultModel} />
          )}
          {tab === "evals" && (
            <EvalDashboardView
              runs={evalRuns}
              models={models}
              defaultModel={defaultModel}
              openrouterConfigured={Boolean(health?.openrouter_configured)}
              onRefresh={loadAll}
            />
          )}
        </ErrorBoundary>
      </main>
    </div>
  );
}
