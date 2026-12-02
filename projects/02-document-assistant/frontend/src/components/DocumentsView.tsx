import React, { useRef, useState } from "react";
import { FileText, Trash2, Upload, FolderOpen } from "lucide-react";
import {
  deleteDocument,
  fetchDocumentChunks,
  loadDemoCorpus,
  uploadDocument,
} from "../api";
import type { ChunkRecord, ChunkStrategy, DocumentRecord } from "../types";

interface Props {
  documents: DocumentRecord[];
  onRefresh: () => Promise<void>;
}

export const DocumentsView: React.FC<Props> = ({ documents, onRefresh }) => {
  const [strategy, setStrategy] = useState<ChunkStrategy>("paragraph");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedDoc, setSelectedDoc] = useState<DocumentRecord | null>(null);
  const [chunks, setChunks] = useState<ChunkRecord[]>([]);
  const inspectSeqRef = useRef(0);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      await uploadDocument(file, strategy);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };

  const handleLoadDemo = async () => {
    setBusy(true);
    setError(null);
    try {
      await loadDemoCorpus(strategy);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load demo corpus");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (docId: string) => {
    setBusy(true);
    setError(null);
    try {
      await deleteDocument(docId);
      if (selectedDoc?.id === docId) {
        setSelectedDoc(null);
        setChunks([]);
      }
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(false);
    }
  };

  const handleInspect = async (doc: DocumentRecord) => {
    const seq = ++inspectSeqRef.current;
    setError(null);
    try {
      const data = await fetchDocumentChunks(doc.id);
      if (seq !== inspectSeqRef.current) return;
      setSelectedDoc(data.document);
      setChunks(data.chunks);
    } catch (err) {
      if (seq !== inspectSeqRef.current) return;
      setError(err instanceof Error ? err.message : "Failed to load chunks");
    }
  };

  return (
    <div>
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div className="row">
            <label htmlFor="chunk-strategy">Chunking:</label>
            <select
              id="chunk-strategy"
              value={strategy}
              onChange={(e) => setStrategy(e.target.value as ChunkStrategy)}
              disabled={busy}
            >
              <option value="paragraph">Paragraph-aware</option>
              <option value="fixed">Fixed window</option>
            </select>

            <label className="btn btn-primary" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <Upload size={14} />
              Upload PDF / MD / TXT
              <input
                type="file"
                accept=".pdf,.md,.markdown,.txt"
                onChange={handleUpload}
                disabled={busy}
                style={{ display: "none" }}
              />
            </label>
          </div>

          <button
            type="button"
            className="btn"
            onClick={handleLoadDemo}
            disabled={busy}
            style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
          >
            <FolderOpen size={14} />
            Load Demo Corpus
          </button>
        </div>
      </div>

      <div className="card">
        <h3>Indexed documents ({documents.length})</h3>
        {documents.length === 0 ? (
          <p style={{ color: "var(--muted)" }}>
            No documents indexed yet. Upload a file or click Load Demo Corpus.
          </p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Filename</th>
                <th>Pages</th>
                <th>Chunks</th>
                <th>Strategy</th>
                <th>Embeddings</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <FileText size={14} />
                      {doc.filename}
                    </span>
                  </td>
                  <td>{doc.page_count}</td>
                  <td>{doc.chunk_count}</td>
                  <td>{doc.chunk_strategy}</td>
                  <td>{doc.embedding_model}</td>
                  <td>
                    <div className="row">
                      <button type="button" className="btn" onClick={() => handleInspect(doc)}>
                        Inspect Chunks
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger"
                        onClick={() => handleDelete(doc.id)}
                        disabled={busy}
                        aria-label={`Delete ${doc.filename}`}
                      >
                        <Trash2 size={13} /> Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {selectedDoc && (
        <div className="card">
          <h3>Chunks for {selectedDoc.filename}</h3>
          {chunks.map((c) => (
            <div
              key={c.id}
              style={{
                borderBottom: "1px solid var(--border)",
                padding: "8px 0",
                fontSize: 13,
              }}
            >
              <div>
                <strong>Chunk #{c.chunk_index}</strong> (p. {c.page_number}
                {c.section_heading ? `, ${c.section_heading}` : ""})
              </div>
              <p style={{ margin: "4px 0 0", whiteSpace: "pre-wrap" }}>{c.text}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
