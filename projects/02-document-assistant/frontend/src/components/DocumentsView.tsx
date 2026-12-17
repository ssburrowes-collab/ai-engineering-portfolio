import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  FileText,
  FolderOpen,
  Loader2,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  deleteDocument,
  fetchDocumentChunks,
  loadDemoCorpus,
  uploadDocument,
} from "../api";
import type { ChunkRecord, ChunkStrategy, DocumentRecord } from "../types";
import { formatApiError, formatTimestamp } from "../utils";

interface Props {
  documents: DocumentRecord[];
  isLoading?: boolean;
  onRefresh: () => Promise<void>;
}

type SortKey = "newest" | "filename" | "chunks";

export const DocumentsView: React.FC<Props> = ({
  documents,
  isLoading = false,
  onRefresh,
}) => {
  const [strategy, setStrategy] = useState<ChunkStrategy>("paragraph");
  const [busyAction, setBusyAction] = useState<
    null | "upload" | "demo" | "delete" | "bulk-delete"
  >(null);
  const [inspectingId, setInspectingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [selectedDoc, setSelectedDoc] = useState<DocumentRecord | null>(null);
  const [chunks, setChunks] = useState<ChunkRecord[]>([]);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [confirmBulkDelete, setConfirmBulkDelete] = useState(false);
  const [filterQuery, setFilterQuery] = useState("");
  const [sortBy, setSortBy] = useState<SortKey>("newest");
  const [isDragging, setIsDragging] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const chunkInspectorRef = useRef<HTMLDivElement | null>(null);
  const inspectSeqRef = useRef(0);

  const busy = busyAction !== null;

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (confirmDeleteId) setConfirmDeleteId(null);
        else if (confirmBulkDelete) setConfirmBulkDelete(false);
        else if (selectedDoc) {
          setSelectedDoc(null);
          setChunks([]);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [confirmDeleteId, confirmBulkDelete, selectedDoc]);

  const filteredDocuments = useMemo(() => {
    const q = filterQuery.trim().toLowerCase();
    const list = q
      ? documents.filter(
          (d) =>
            d.filename.toLowerCase().includes(q) ||
            d.embedding_model.toLowerCase().includes(q) ||
            d.chunk_strategy.toLowerCase().includes(q)
        )
      : [...documents];
    list.sort((a, b) => {
      if (sortBy === "filename") return a.filename.localeCompare(b.filename);
      if (sortBy === "chunks") return b.chunk_count - a.chunk_count;
      return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    });
    return list;
  }, [documents, filterQuery, sortBy]);

  const ingestFiles = async (files: File[]) => {
    if (files.length === 0) return;
    setBusyAction("upload");
    setError(null);
    setStatusMessage(null);
    try {
      const uploaded: DocumentRecord[] = [];
      for (const file of files) {
        const rec = await uploadDocument(file, strategy);
        uploaded.push(rec);
      }
      await onRefresh();
      if (uploaded.length === 1) {
        setStatusMessage(
          `Uploaded ${uploaded[0].filename} (${uploaded[0].chunk_count} chunks).`
        );
      } else {
        const totalChunks = uploaded.reduce((sum, d) => sum + d.chunk_count, 0);
        setStatusMessage(
          `Uploaded ${uploaded.length} documents (${totalChunks} chunks total).`
        );
      }
    } catch (err) {
      setError(formatApiError(err, "Upload failed."));
    } finally {
      setBusyAction(null);
    }
  };

  const handleUploadChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files ? Array.from(e.target.files) : [];
    e.target.value = "";
    await ingestFiles(files);
  };

  const handleDrop = async (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (busy) return;
    const files = Array.from(e.dataTransfer.files).filter((f) =>
      /\.(pdf|md|markdown|txt)$/i.test(f.name)
    );
    if (files.length === 0) {
      setError("Only PDF, Markdown (.md), and plain text (.txt) files are supported.");
      return;
    }
    await ingestFiles(files);
  };

  const handleLoadDemo = async () => {
    setBusyAction("demo");
    setError(null);
    setStatusMessage(null);
    try {
      const res = await loadDemoCorpus(strategy);
      await onRefresh();
      setStatusMessage(
        `Loaded ${res.loaded_count} demo ${res.loaded_count === 1 ? "document" : "documents"} (${strategy} chunking).`
      );
    } catch (err) {
      setError(formatApiError(err, "Failed to load demo corpus."));
    } finally {
      setBusyAction(null);
    }
  };

  const handleConfirmDelete = async (doc: DocumentRecord) => {
    setBusyAction("delete");
    setError(null);
    setStatusMessage(null);
    try {
      await deleteDocument(doc.id);
      if (selectedDoc?.id === doc.id) {
        setSelectedDoc(null);
        setChunks([]);
      }
      setSelectedIds((prev) => prev.filter((id) => id !== doc.id));
      setConfirmDeleteId(null);
      await onRefresh();
      setStatusMessage(`Deleted ${doc.filename}.`);
    } catch (err) {
      setError(formatApiError(err, "Delete failed."));
    } finally {
      setBusyAction(null);
    }
  };

  const handleBulkDelete = async () => {
    if (selectedIds.length === 0) return;
    setBusyAction("bulk-delete");
    setError(null);
    setStatusMessage(null);
    try {
      const targets = [...selectedIds];
      for (const docId of targets) {
        await deleteDocument(docId);
        if (selectedDoc?.id === docId) {
          setSelectedDoc(null);
          setChunks([]);
        }
      }
      setSelectedIds([]);
      setConfirmBulkDelete(false);
      await onRefresh();
      setStatusMessage(
        `Deleted ${targets.length} ${targets.length === 1 ? "document" : "documents"}.`
      );
    } catch (err) {
      setError(formatApiError(err, "Bulk delete failed."));
    } finally {
      setBusyAction(null);
    }
  };

  const handleInspect = async (doc: DocumentRecord) => {
    const seq = ++inspectSeqRef.current;
    setInspectingId(doc.id);
    setError(null);
    try {
      const data = await fetchDocumentChunks(doc.id);
      if (seq !== inspectSeqRef.current) return;
      setSelectedDoc(data.document);
      setChunks(data.chunks);
      requestAnimationFrame(() => {
        const el = chunkInspectorRef.current;
        if (el && typeof el.scrollIntoView === "function") {
          el.scrollIntoView({
            behavior: "smooth",
            block: "nearest",
          });
        }
      });
    } catch (err) {
      if (seq !== inspectSeqRef.current) return;
      setError(formatApiError(err, "Failed to load document chunks."));
    } finally {
      if (seq === inspectSeqRef.current) {
        setInspectingId(null);
      }
    }
  };

  const toggleRowSelection = (docId: string) => {
    setSelectedIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const allVisibleSelected =
    filteredDocuments.length > 0 &&
    filteredDocuments.every((d) => selectedIds.includes(d.id));

  const toggleAllVisible = () => {
    if (allVisibleSelected) {
      const visibleSet = new Set(filteredDocuments.map((d) => d.id));
      setSelectedIds((prev) => prev.filter((id) => !visibleSet.has(id)));
    } else {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        for (const d of filteredDocuments) next.add(d.id);
        return Array.from(next);
      });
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

      <div
        className={`dropzone${isDragging ? " dropzone-active" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          if (!isDragging) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
      >
          <div className="row-between">
            <div className="toolbar-grid">
              <div className="field">
                <label className="field-label" htmlFor="chunk-strategy">
                  Chunking strategy
                </label>
                <select
                  id="chunk-strategy"
                  value={strategy}
                  onChange={(e) => setStrategy(e.target.value as ChunkStrategy)}
                  disabled={busy}
                >
                  <option value="paragraph">Paragraph-aware (by heading)</option>
                  <option value="fixed">Fixed window (800 chars)</option>
                </select>
              </div>

              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept=".pdf,.md,.markdown,.txt"
                onChange={handleUploadChange}
                disabled={busy}
                aria-hidden="true"
                tabIndex={-1}
                className="sr-only"
              />

              <button
                type="button"
                className="btn btn-primary"
                onClick={() => fileInputRef.current?.click()}
                disabled={busy}
                aria-busy={busyAction === "upload"}
              >
                {busyAction === "upload" ? (
                  <>
                    <Loader2 size={15} className="spin" aria-hidden="true" /> Uploading...
                  </>
                ) : (
                  <>
                    <Upload size={15} aria-hidden="true" /> Upload PDF / MD / TXT
                  </>
                )}
              </button>
            </div>

            <button
              type="button"
              className="btn"
              onClick={handleLoadDemo}
              disabled={busy}
              aria-busy={busyAction === "demo"}
            >
              {busyAction === "demo" ? (
                <>
                  <Loader2 size={15} className="spin" aria-hidden="true" /> Loading demo...
                </>
              ) : (
                <>
                  <FolderOpen size={15} aria-hidden="true" /> Load Demo Corpus
                </>
              )}
            </button>
          </div>
        <div className="dropzone-hint">
          Drag and drop one or more PDF, Markdown, or TXT files here. The selected chunking strategy
          applies to both uploads and the 6-document demo corpus.
        </div>
      </div>

      <div className="card">
        <div className="section-header-row">
          <h2 className="section-heading">Indexed documents ({documents.length})</h2>

          {documents.length > 0 && (
            <div className="row">
              {selectedIds.length > 0 && (
                confirmBulkDelete ? (
                  <div className="row" role="group" aria-label="Confirm bulk delete">
                    <button
                      type="button"
                      className="btn btn-sm btn-danger-solid"
                      onClick={handleBulkDelete}
                      disabled={busy}
                      aria-busy={busyAction === "bulk-delete"}
                    >
                      {busyAction === "bulk-delete"
                        ? "Deleting..."
                        : `Confirm delete (${selectedIds.length})`}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setConfirmBulkDelete(false)}
                      disabled={busy}
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="btn btn-sm btn-danger"
                    onClick={() => setConfirmBulkDelete(true)}
                    disabled={busy}
                  >
                    <Trash2 size={13} aria-hidden="true" /> Delete selected ({selectedIds.length})
                  </button>
                )
              )}

              <div className="row" style={{ gap: 8 }}>
                <label className="sr-only" htmlFor="doc-filter">
                  Filter documents
                </label>
                <div style={{ position: "relative" }}>
                  <input
                    id="doc-filter"
                    type="search"
                    value={filterQuery}
                    onChange={(e) => setFilterQuery(e.target.value)}
                    placeholder="Filter documents..."
                    style={{ paddingLeft: 32, minWidth: 180 }}
                  />
                  <Search
                    size={14}
                    aria-hidden="true"
                    style={{
                      position: "absolute",
                      left: 10,
                      top: "50%",
                      transform: "translateY(-50%)",
                      color: "var(--muted)",
                      pointerEvents: "none",
                    }}
                  />
                </div>

                <label className="sr-only" htmlFor="doc-sort">
                  Sort documents
                </label>
                <select
                  id="doc-sort"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as SortKey)}
                >
                  <option value="newest">Sort: Newest</option>
                  <option value="filename">Sort: Filename</option>
                  <option value="chunks">Sort: Most chunks</option>
                </select>
              </div>
            </div>
          )}
        </div>

        {isLoading ? (
          <div aria-busy="true" aria-label="Loading documents">
            <div className="skeleton-line" style={{ width: "100%" }} />
            <div className="skeleton-line" style={{ width: "92%" }} />
            <div className="skeleton-line" style={{ width: "86%" }} />
          </div>
        ) : documents.length === 0 ? (
          <p className="muted-text" style={{ margin: 0 }}>
            No documents indexed yet. Upload a PDF, Markdown, or TXT file above, or click Load Demo
            Corpus to index the 6 sample company policies.
          </p>
        ) : filteredDocuments.length === 0 ? (
          <p className="muted-text" style={{ margin: 0 }}>
            No documents match "{filterQuery}".
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th style={{ width: 32 }}>
                    <input
                      type="checkbox"
                      aria-label="Select all visible documents"
                      checked={allVisibleSelected}
                      onChange={toggleAllVisible}
                    />
                  </th>
                  <th>Filename</th>
                  <th className="num">Pages</th>
                  <th className="num">Chunks</th>
                  <th>Strategy</th>
                  <th>Embeddings</th>
                  <th>Indexed</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredDocuments.map((doc) => {
                  const isActive = selectedDoc?.id === doc.id;
                  const isConfirming = confirmDeleteId === doc.id;
                  return (
                    <tr key={doc.id} className={isActive ? "row-active" : undefined}>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`Select ${doc.filename}`}
                          checked={selectedIds.includes(doc.id)}
                          onChange={() => toggleRowSelection(doc.id)}
                        />
                      </td>
                      <td>
                        <span className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                          <FileText size={14} aria-hidden="true" style={{ flexShrink: 0 }} />
                          <span>{doc.filename}</span>
                        </span>
                      </td>
                      <td className="num">{doc.page_count}</td>
                      <td className="num">{doc.chunk_count}</td>
                      <td>
                        <span className="badge badge-neutral">{doc.chunk_strategy}</span>
                      </td>
                      <td className="mono">{doc.embedding_model}</td>
                      <td className="muted-text" style={{ whiteSpace: "nowrap" }}>
                        {formatTimestamp(doc.created_at)}
                      </td>
                      <td>
                        <div className="row" style={{ flexWrap: "nowrap" }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => handleInspect(doc)}
                            disabled={inspectingId === doc.id}
                            aria-busy={inspectingId === doc.id}
                          >
                            {inspectingId === doc.id ? (
                              <>
                                <Loader2 size={13} className="spin" aria-hidden="true" /> Loading...
                              </>
                            ) : isActive ? (
                              "Viewing Chunks"
                            ) : (
                              "Inspect Chunks"
                            )}
                          </button>

                          {isConfirming ? (
                            <>
                              <button
                                type="button"
                                className="btn btn-sm btn-danger-solid"
                                onClick={() => handleConfirmDelete(doc)}
                                disabled={busy}
                                aria-busy={busyAction === "delete"}
                                aria-label={`Confirm delete ${doc.filename}`}
                              >
                                {busyAction === "delete" ? "Deleting..." : "Confirm delete"}
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm"
                                onClick={() => setConfirmDeleteId(null)}
                                disabled={busy}
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="btn btn-sm btn-danger"
                              onClick={() => setConfirmDeleteId(doc.id)}
                              disabled={busy}
                              aria-label={`Delete ${doc.filename}`}
                            >
                              <Trash2 size={13} aria-hidden="true" /> Delete
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedDoc && (
        <div ref={chunkInspectorRef} className="inspector-rail">
          <div className="section-header-row">
            <div>
              <h2 className="section-heading">
                Chunks for {selectedDoc.filename} ({chunks.length})
              </h2>
              <div className="muted-text">
                {selectedDoc.chunk_strategy} strategy · {selectedDoc.chunk_size} char window ·{" "}
                <span className="mono">{selectedDoc.embedding_model}</span>
              </div>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setSelectedDoc(null);
                setChunks([]);
              }}
              aria-label="Close chunk inspector"
            >
              <X size={14} aria-hidden="true" /> Close
            </button>
          </div>

          {chunks.map((c) => (
            <div key={c.id} className="chunk-card">
              <div className="chunk-title">
                Chunk #{c.chunk_index} (p. {c.page_number}
                {c.section_heading ? `, ${c.section_heading}` : ""})
              </div>
              <div className="chunk-text">{c.text}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
