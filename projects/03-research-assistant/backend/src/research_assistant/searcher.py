"""Search backends: deterministic offline corpus searcher and free web searcher."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Protocol
from urllib.parse import parse_qs, quote, unquote, urlparse

import httpx

from research_assistant.fetcher import MAX_CONTENT_CHARS, FetchError, SSRFError, fetch_url_text
from research_assistant.models import FetchedSource, SearchHit

_TOKEN_RE = re.compile(r"[a-zA-Z0-9]{3,}")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "how", "what", "why", "when", "where", "which", "who", "does", "into", "about",
    "between", "compare", "over", "under", "their", "there", "have", "has", "can",
}

_DDG_LINK_RE = re.compile(
    r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_DDG_SNIPPET_RE = re.compile(
    r'class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</(?:a|div|span)>',
    re.IGNORECASE | re.DOTALL,
)
_TAG_RE = re.compile(r"<[^>]+>")


def _tokenize(text: str) -> set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(text) if t.lower() not in _STOPWORDS}


def _clean_inline(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub(" ", raw))).strip()


def _unwrap_ddg_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if (not parsed.netloc or "duckduckgo.com" in parsed.netloc) and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
    return href


def parse_duckduckgo_html(raw_html: str, *, subquestion: str, max_results: int = 5) -> list[SearchHit]:
    blocks = re.split(r'(?=<div[^>]*class="[^"]*\bresult\b)', raw_html, flags=re.IGNORECASE)
    hits: list[SearchHit] = []
    for block in blocks:
        if len(hits) >= max_results:
            break
        m_link = _DDG_LINK_RE.search(block)
        if not m_link:
            continue
        href, raw_title = m_link.group(1), m_link.group(2)
        url = _unwrap_ddg_url(html.unescape(href))
        if not url.startswith(("http://", "https://")):
            continue
        title = _clean_inline(raw_title) or url
        m_snip = _DDG_SNIPPET_RE.search(block)
        snippet = _clean_inline(m_snip.group(1)) if m_snip else ""
        hits.append(SearchHit(title=title, url=url, snippet=snippet, subquestion=subquestion))
    return hits


class SearcherProtocol(Protocol):
    def search(self, query: str, max_results: int = 4) -> list[SearchHit]: ...
    def fetch(self, hit: SearchHit, index: int) -> FetchedSource: ...


class CorpusSearcher:
    """Deterministic keyword-overlap searcher over the committed offline article corpus."""

    def __init__(self, dataset_dir: Path) -> None:
        self.dataset_dir = dataset_dir
        manifest_path = dataset_dir / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Corpus manifest not found: {manifest_path}")
        self._manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self._articles: list[dict[str, str]] = []
        self._by_url: dict[str, dict[str, str]] = {}
        for item in self._manifest.get("articles", []):
            text = (dataset_dir / item["file_path"]).read_text(encoding="utf-8")
            entry = {
                "source_id": str(item["source_id"]),
                "title": str(item["title"]),
                "url": str(item["url"]),
                "content": text,
            }
            self._articles.append(entry)
            self._by_url[entry["url"]] = entry

    def search(self, query: str, max_results: int = 4) -> list[SearchHit]:
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []
        scored: list[tuple[int, dict[str, str]]] = []
        for art in self._articles:
            title_tokens = _tokenize(art["title"])
            body_tokens = _tokenize(art["content"])
            score = 2 * len(q_tokens & title_tokens) + len(q_tokens & body_tokens)
            if score >= 2:
                scored.append((score, art))
        scored.sort(key=lambda item: (-item[0], item[1]["source_id"]))
        hits: list[SearchHit] = []
        for _, art in scored[:max_results]:
            snippet = re.sub(r"\s+", " ", art["content"]).strip()[:240]
            hits.append(
                SearchHit(
                    title=art["title"],
                    url=art["url"],
                    snippet=snippet,
                    subquestion=query,
                )
            )
        return hits

    def fetch(self, hit: SearchHit, index: int) -> FetchedSource:
        art = self._by_url.get(hit.url)
        if art is None:
            return FetchedSource(
                source_id=f"src_{index:02d}",
                index=index,
                title=hit.title,
                url=hit.url,
                snippet=hit.snippet,
                content=hit.snippet,
                subquestion=hit.subquestion,
                status="fallback",
            )
        return FetchedSource(
            source_id=art["source_id"],
            index=index,
            title=art["title"],
            url=art["url"],
            snippet=hit.snippet,
            content=art["content"][:MAX_CONTENT_CHARS],
            subquestion=hit.subquestion,
            status="ok",
        )


class WebSearcher:
    """Zero-key web searcher using DuckDuckGo HTML with Wikipedia REST fallback."""

    def __init__(self, timeout_s: float = 8.0) -> None:
        self.timeout_s = timeout_s

    def search(self, query: str, max_results: int = 4) -> list[SearchHit]:
        browser_headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        }
        try:
            with httpx.Client(timeout=self.timeout_s, follow_redirects=True) as client:
                resp = client.post(
                    "https://html.duckduckgo.com/html/",
                    data={"q": query},
                    headers=browser_headers,
                )
                resp.raise_for_status()
                hits = parse_duckduckgo_html(resp.text, subquestion=query, max_results=max_results)
                if hits:
                    return hits
        except Exception:
            pass

        # Fallback: Wikipedia full-text search API (free, no key)
        wiki_headers = {"User-Agent": "ResearchAssistant/0.1 (https://github.com/portfolio)"}
        try:
            with httpx.Client(timeout=self.timeout_s) as client:
                resp = client.get(
                    "https://en.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": query,
                        "srlimit": max_results,
                        "format": "json",
                    },
                    headers=wiki_headers,
                )
                resp.raise_for_status()
                items = resp.json().get("query", {}).get("search", [])
                return [
                    SearchHit(
                        title=str(item.get("title", "")),
                        url=f"https://en.wikipedia.org/wiki/{quote(str(item.get('title', '')).replace(' ', '_'))}",
                        snippet=_clean_inline(str(item.get("snippet", ""))),
                        subquestion=query,
                    )
                    for item in items
                    if item.get("title")
                ]
        except Exception:
            return []

    def fetch(self, hit: SearchHit, index: int) -> FetchedSource:
        source_id = f"src_{index:02d}"
        try:
            content = fetch_url_text(hit.url, timeout_s=self.timeout_s)
            if not content:
                content = hit.snippet
            return FetchedSource(
                source_id=source_id,
                index=index,
                title=hit.title,
                url=hit.url,
                snippet=hit.snippet,
                content=content,
                subquestion=hit.subquestion,
                status="ok",
            )
        except (SSRFError, FetchError):
            return FetchedSource(
                source_id=source_id,
                index=index,
                title=hit.title,
                url=hit.url,
                snippet=hit.snippet,
                content=hit.snippet,
                subquestion=hit.subquestion,
                status="fallback",
            )
