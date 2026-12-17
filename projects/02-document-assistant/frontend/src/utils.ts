export function formatApiError(err: unknown, fallback: string): string {
  if (err instanceof DOMException && err.name === "AbortError") {
    return "Request cancelled.";
  }
  const raw = err instanceof Error ? err.message : "";
  if (!raw) return fallback;
  if (/failed to fetch|networkerror|load failed/i.test(raw)) {
    return "Could not reach the local API server. Confirm FastAPI is running on port 8002 and try again.";
  }
  if (/^HTTP 502\b/i.test(raw)) {
    return "The upstream model or embedding provider returned an error (HTTP 502). Check your OpenRouter key or retry.";
  }
  if (/^HTTP 500\b/i.test(raw)) {
    return "The server hit an unexpected error (HTTP 500). Check the FastAPI logs and retry.";
  }
  if (/^HTTP 404\b/i.test(raw)) {
    return "The requested record was not found. Refresh the view to sync with the latest data.";
  }
  return raw;
}

export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function parseModelConfig(modelStr: string): { modelName: string; tags: string[] } {
  const match = modelStr.match(/^(.+?)\s*\[(.+)\]\s*$/);
  if (!match) return { modelName: modelStr, tags: [] };
  const tags = match[2]
    .split("/")
    .map((s) => s.trim())
    .filter(Boolean);
  return { modelName: match[1].trim(), tags };
}
