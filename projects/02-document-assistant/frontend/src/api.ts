import type {
  AskResponse,
  ChunkRecord,
  ChunkStrategy,
  ConversationSummary,
  DocumentRecord,
  EvalRunReport,
  EvalRunSummary,
  HealthResponse,
  ModelsResponse,
  RetrievalMode,
} from "./types";

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  return jsonFetch<HealthResponse>("/api/health");
}

export async function fetchModels(): Promise<ModelsResponse> {
  return jsonFetch<ModelsResponse>("/api/models");
}

export async function fetchDocuments(): Promise<DocumentRecord[]> {
  const data = await jsonFetch<{ documents: DocumentRecord[] }>("/api/documents");
  return data.documents;
}

export async function uploadDocument(
  file: File,
  chunkStrategy: ChunkStrategy
): Promise<DocumentRecord> {
  const form = new FormData();
  form.append("file", file);
  form.append("chunk_strategy", chunkStrategy);
  return jsonFetch<DocumentRecord>("/api/documents/upload", {
    method: "POST",
    body: form,
  });
}

export async function loadDemoCorpus(
  chunkStrategy: ChunkStrategy = "paragraph"
): Promise<{ loaded_count: number; documents: DocumentRecord[] }> {
  return jsonFetch<{ loaded_count: number; documents: DocumentRecord[] }>(
    `/api/documents/load-demo?chunk_strategy=${encodeURIComponent(chunkStrategy)}`,
    { method: "POST" }
  );
}

export async function deleteDocument(docId: string): Promise<{ deleted: boolean; id: string }> {
  return jsonFetch<{ deleted: boolean; id: string }>(`/api/documents/${encodeURIComponent(docId)}`, {
    method: "DELETE",
  });
}

export async function fetchDocumentChunks(
  docId: string
): Promise<{ document: DocumentRecord; chunks: ChunkRecord[] }> {
  return jsonFetch<{ document: DocumentRecord; chunks: ChunkRecord[] }>(
    `/api/documents/${encodeURIComponent(docId)}/chunks`
  );
}

export async function askQuestion(
  payload: {
    question: string;
    retrieval_mode: RetrievalMode;
    top_k: number;
    model?: string;
    conversation_id?: string;
  },
  signal?: AbortSignal
): Promise<AskResponse> {
  return jsonFetch<AskResponse>("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}

export async function fetchConversations(): Promise<ConversationSummary[]> {
  const data = await jsonFetch<{ conversations: ConversationSummary[] }>("/api/conversations");
  return data.conversations;
}

export async function fetchConversation(
  conversationId: string
): Promise<{ conversation: ConversationSummary; messages: AskResponse[] }> {
  return jsonFetch<{ conversation: ConversationSummary; messages: AskResponse[] }>(
    `/api/conversations/${encodeURIComponent(conversationId)}`
  );
}

export async function fetchEvalRuns(): Promise<EvalRunSummary[]> {
  const data = await jsonFetch<{ runs: EvalRunSummary[] }>("/api/evals/runs");
  return data.runs;
}

export async function fetchEvalRun(runId: string): Promise<EvalRunReport> {
  return jsonFetch<EvalRunReport>(`/api/evals/runs/${encodeURIComponent(runId)}`);
}

export async function triggerEvalRun(
  payload: {
    mode: "mock" | "live";
    retrieval_mode: RetrievalMode;
    chunk_strategy: ChunkStrategy;
    model?: string;
    max_cost_usd?: number;
  },
  signal?: AbortSignal
): Promise<EvalRunReport> {
  return jsonFetch<EvalRunReport>("/api/evals/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}
