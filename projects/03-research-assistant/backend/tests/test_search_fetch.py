import json
from pathlib import Path
import httpx
import pytest

from research_assistant.fetcher import SSRFError, fetch_url_text, html_to_text, validate_safe_url
from research_assistant.searcher import CorpusSearcher, parse_duckduckgo_html


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file.txt",
        "http://127.0.0.1/admin",
        "http://localhost:8000/api",
        "http://localhost./api",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/cgnat",
        "http://10.0.0.1/internal",
        "http://192.168.1.1/router",
        "http://[::1]/secret",
    ],
)
def test_validate_safe_url_blocks_unsafe_targets(bad_url: str) -> None:
    with pytest.raises(SSRFError):
        validate_safe_url(bad_url)


def test_fetch_url_text_blocks_redirect_ssrf() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://example.com/start":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="should never be reached")

    transport = httpx.MockTransport(handler)
    with pytest.raises(SSRFError):
        fetch_url_text("https://example.com/start", resolve_dns=False, transport=transport)


def test_validate_safe_url_allows_public_https() -> None:
    assert validate_safe_url("https://example.com/article", resolve_dns=False) == "https://example.com/article"


def test_html_to_text_strips_scripts_styles_and_tags() -> None:
    html = """
    <html><head><style>body{color:red;}</style><script>alert(1)</script></head>
    <body><h1>Title</h1><p>Hello   <b>world</b>!</p></body></html>
    """
    text = html_to_text(html)
    assert "alert(1)" not in text
    assert "color:red" not in text
    assert "Title" in text
    assert "Hello world!" in text


def test_corpus_searcher_ranks_by_keyword_overlap(tmp_path: Path) -> None:
    articles_dir = tmp_path / "articles"
    articles_dir.mkdir()
    (articles_dir / "a1.md").write_text(
        "# Solar Grid Storage\n\nLithium iron phosphate batteries reduce curtailment by 40 percent.",
        encoding="utf-8",
    )
    (articles_dir / "a2.md").write_text(
        "# Medieval Castles\n\nStone walls and moats protected feudal fortresses.",
        encoding="utf-8",
    )
    manifest = {
        "articles": [
            {
                "source_id": "src_01",
                "title": "Solar Grid Storage",
                "url": "https://corpus.local/solar-grid-storage",
                "file_path": "articles/a1.md",
            },
            {
                "source_id": "src_02",
                "title": "Medieval Castles",
                "url": "https://corpus.local/medieval-castles",
                "file_path": "articles/a2.md",
            },
        ]
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    searcher = CorpusSearcher(tmp_path)
    hits = searcher.search("How do lithium batteries reduce solar grid curtailment?", max_results=3)
    assert len(hits) == 1
    assert hits[0].url == "https://corpus.local/solar-grid-storage"
    fetched = searcher.fetch(hits[0], index=1)
    assert fetched.source_id == "src_01"
    assert "40 percent" in fetched.content


def test_parse_duckduckgo_html_extracts_results() -> None:
    sample_html = """
    <div class="result results_links">
      <a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Frag-guide">Hybrid RAG Guide</a>
      <a class="result__snippet">Combining BM25 with dense vectors improves recall.</a>
    </div>
    """
    hits = parse_duckduckgo_html(sample_html, subquestion="What is hybrid RAG?", max_results=5)
    assert len(hits) == 1
    assert hits[0].title == "Hybrid RAG Guide"
    assert hits[0].url == "https://example.org/rag-guide"
    assert "BM25" in hits[0].snippet
