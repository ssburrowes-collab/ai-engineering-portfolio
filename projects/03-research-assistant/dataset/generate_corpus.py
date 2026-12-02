"""Generate a deterministic 10-article offline research corpus and 12 golden research tasks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def generate_research_corpus(output_dir: Path, seed: int = 42) -> Path:
    _ = seed
    output_dir.mkdir(parents=True, exist_ok=True)
    articles_dir = output_dir / "articles"
    articles_dir.mkdir(parents=True, exist_ok=True)

    articles_spec: list[dict[str, str]] = [
        {
            "source_id": "src_01",
            "filename": "01_lfp_grid_storage.md",
            "title": "Utility-Scale LFP Grid Storage Performance",
            "url": "https://corpus.local/lfp-grid-storage",
            "body": (
                "# Utility-Scale LFP Grid Storage Performance\n\n"
                "Lithium iron phosphate (LFP) batteries reduced midday solar curtailment by 40 percent across California ISO feeders in 2025. "
                "Round-trip efficiency averaged 87 percent over 4-hour discharge cycles, and thermal runaway incidents dropped to zero in UL 9540A certified enclosures."
            ),
        },
        {
            "source_id": "src_02",
            "filename": "02_battery_pack_economics.md",
            "title": "2025 Grid Battery Pack Economics",
            "url": "https://corpus.local/battery-pack-economics",
            "body": (
                "# 2025 Grid Battery Pack Economics\n\n"
                "Turnkey utility LFP battery pack costs fell to $115 per kWh in 2025, down 22 percent year over year. "
                "Levelized cost of storage (LCOS) for 4-hour arbitrage reached $108 per MWh, beating open-cycle gas peaker plants in 14 US states."
            ),
        },
        {
            "source_id": "src_03",
            "filename": "03_hybrid_rag_retrieval.md",
            "title": "Hybrid RAG: BM25 and Dense Vector Fusion",
            "url": "https://corpus.local/hybrid-rag-retrieval",
            "body": (
                "# Hybrid RAG: BM25 and Dense Vector Fusion\n\n"
                "Combining SQLite FTS5 BM25 lexical search with dense vector cosine similarity via Reciprocal Rank Fusion (k=60) improved Recall@5 by 14 percentage points on technical corpora. "
                "BM25 excels on exact error codes and part numbers, while dense embeddings capture paraphrases and conceptual queries."
            ),
        },
        {
            "source_id": "src_04",
            "filename": "04_rag_abstention_citations.md",
            "title": "Citation Verification and Abstention in Enterprise RAG",
            "url": "https://corpus.local/rag-abstention-citations",
            "body": (
                "# Citation Verification and Abstention in Enterprise RAG\n\n"
                "Deterministic citation verification checks every inline [n] marker and chunk_id against retrieved passages, cutting hallucinated references by 92 percent. "
                "Applying a 0.25 cosine similarity pre-abstention floor skips unnecessary LLM calls on out-of-domain queries, reducing wasted token spend by 18 percent."
            ),
        },
        {
            "source_id": "src_05",
            "filename": "05_small_language_models_edge.md",
            "title": "Small Language Models and 4-Bit Quantization",
            "url": "https://corpus.local/small-language-models",
            "body": (
                "# Small Language Models and 4-Bit Quantization\n\n"
                "Models in the 3B to 8B parameter range quantized to 4-bit GGUF format cut VRAM usage by 72 percent while retaining 96 percent of FP16 accuracy on structured extraction benchmarks. "
                "On consumer laptops with 16 GB RAM, 4-bit 7B models sustain 38 tokens per second."
            ),
        },
        {
            "source_id": "src_06",
            "filename": "06_llm_eval_harnesses.md",
            "title": "Automated LLM Evaluation Harnesses and Regression Gates",
            "url": "https://corpus.local/llm-eval-harnesses",
            "body": (
                "# Automated LLM Evaluation Harnesses and Regression Gates\n\n"
                "Production AI teams run golden evaluation suites of 20 to 100 labeled cases before every prompt or model release. "
                "Tracking p50 and p95 latency alongside per-run USD cost caps prevents silent quality regressions and runaway API bills."
            ),
        },
        {
            "source_id": "src_07",
            "filename": "07_postgres_vs_sqlite_local.md",
            "title": "SQLite WAL Mode vs PostgreSQL for Local-First Apps",
            "url": "https://corpus.local/sqlite-wal-vs-postgres",
            "body": (
                "# SQLite WAL Mode vs PostgreSQL for Local-First Apps\n\n"
                "SQLite in Write-Ahead Logging (WAL) mode supports concurrent readers and single-file deployment with sub-millisecond read latency up to 100,000 documents. "
                "PostgreSQL with pgvector is preferred when multi-node write concurrency exceeds 500 writes per second or horizontal sharding is required."
            ),
        },
        {
            "source_id": "src_08",
            "filename": "08_agentic_guardrails_ssrf.md",
            "title": "Security Guardrails for Web-Browsing AI Agents",
            "url": "https://corpus.local/agentic-guardrails-ssrf",
            "body": (
                "# Security Guardrails for Web-Browsing AI Agents\n\n"
                "Web-fetching AI agents must enforce SSRF validation that blocks RFC 1918 private networks, loopback addresses, and cloud metadata IP 169.254.169.254. "
                "Bounding tool loops with max_steps and per-job max_cost_usd caps prevents infinite retry loops and prompt-injection resource exhaustion."
            ),
        },
        {
            "source_id": "src_09",
            "filename": "09_structured_outputs_json_schema.md",
            "title": "Strict JSON Schema Structured Outputs in LLM APIs",
            "url": "https://corpus.local/structured-outputs-json-schema",
            "body": (
                "# Strict JSON Schema Structured Outputs in LLM APIs\n\n"
                "Constrained decoding with strict json_schema eliminates malformed JSON syntax errors in 99.8 percent of production API calls. "
                "Pairing strict schemas with Pydantic v2 validation and a single fallback retry handles provider-specific json_object compatibility gaps."
            ),
        },
        {
            "source_id": "src_10",
            "filename": "10_prompt_caching_latency.md",
            "title": "Prompt Caching and Cost Reduction for Multi-Step Agents",
            "url": "https://corpus.local/prompt-caching-latency",
            "body": (
                "# Prompt Caching and Cost Reduction for Multi-Step Agents\n\n"
                "Placing static system instructions and tool definitions at the front of the prompt enables prefix caching, cutting input token costs by 50 to 75 percent. "
                "Time-to-first-token (TTFT) drops by up to 45 percent on repeated multi-step agent turns."
            ),
        },
    ]

    manifest_articles: list[dict[str, str]] = []
    for art in articles_spec:
        rel_path = Path("articles") / art["filename"]
        (output_dir / rel_path).write_text(art["body"] + "\n", encoding="utf-8")
        manifest_articles.append(
            {
                "source_id": art["source_id"],
                "title": art["title"],
                "url": art["url"],
                "file_path": rel_path.as_posix(),
            }
        )

    golden_topics: list[dict[str, Any]] = [
        {
            "case_id": "res_01",
            "topic": "Utility-scale LFP battery grid storage performance and pack economics",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_01", "src_02"],
            "expected_facts": ["40 percent", "$115"],
        },
        {
            "case_id": "res_02",
            "topic": "Hybrid RAG retrieval with BM25, dense vectors, and citation verification",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_03", "src_04"],
            "expected_facts": ["k=60", "92 percent"],
        },
        {
            "case_id": "res_03",
            "topic": "4-bit GGUF quantization for small language models on consumer laptops",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_05"],
            "expected_facts": ["72 percent", "38 tokens"],
        },
        {
            "case_id": "res_04",
            "topic": "Automated LLM evaluation harnesses, latency tracking, and cost caps",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_06"],
            "expected_facts": ["p95", "cost caps"],
        },
        {
            "case_id": "res_05",
            "topic": "SQLite WAL mode versus PostgreSQL pgvector for local-first applications",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_07"],
            "expected_facts": ["100,000", "500 writes"],
        },
        {
            "case_id": "res_06",
            "topic": "SSRF security guardrails and loop bounds for web-fetching AI agents",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_08"],
            "expected_facts": ["169.254.169.254", "max_cost_usd"],
        },
        {
            "case_id": "res_07",
            "topic": "Strict JSON schema structured outputs and Pydantic validation in LLM APIs",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_09"],
            "expected_facts": ["99.8 percent", "Pydantic"],
        },
        {
            "case_id": "res_08",
            "topic": "Prompt caching for multi-step AI agents: cost and TTFT impact",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_10"],
            "expected_facts": ["75 percent", "45 percent"],
        },
        {
            "case_id": "res_09",
            "topic": "Reducing RAG hallucination and token waste with abstention floors and evaluation harnesses",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_04", "src_06"],
            "expected_facts": ["0.25", "18 percent"],
        },
        {
            "case_id": "res_10",
            "topic": "Controlling multi-step agent costs with guardrails and prompt caching",
            "expect_insufficient_evidence": False,
            "expected_source_ids": ["src_08", "src_10"],
            "expected_facts": ["max_cost_usd", "prefix caching"],
        },
        {
            "case_id": "res_11",
            "topic": "Medieval European cathedral flying buttress masonry techniques",
            "expect_insufficient_evidence": True,
            "expected_source_ids": [],
            "expected_facts": [],
        },
        {
            "case_id": "res_12",
            "topic": "Deep-sea hydrothermal vent tubeworm reproductive biology",
            "expect_insufficient_evidence": True,
            "expected_source_ids": [],
            "expected_facts": [],
        },
    ]

    (output_dir / "golden_topics.json").write_text(
        json.dumps(golden_topics, indent=2), encoding="utf-8"
    )
    manifest = {
        "corpus_name": "research-golden-corpus-v1",
        "seed": seed,
        "articles": manifest_articles,
        "golden_topics_path": "golden_topics.json",
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


if __name__ == "__main__":
    out = Path(__file__).resolve().parent
    manifest = generate_research_corpus(out, seed=42)
    print(f"Generated research corpus manifest at {manifest}")
