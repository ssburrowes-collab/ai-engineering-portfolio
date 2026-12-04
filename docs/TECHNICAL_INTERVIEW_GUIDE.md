# AI Engineering Portfolio: Technical Interview Study Guide

This guide explains how all five builds and the shared evaluation harness in `ai-engineering-portfolio/` work end to end, the engineering tradeoffs behind each design, the real bugs caught during testing and code review, the measured live benchmark numbers, and likely technical interview questions with grounded answers.

## 1. Portfolio architecture overview

Every project in this repository is built as a full-stack local-first application (Python 3.14, FastAPI, Pydantic v2, SQLite, OpenRouter, React 18, Vite, TypeScript) wired into a single shared evaluation package: `packages/eval_harness/`.

The five builds follow a progression of production AI engineering skills:

| Build | Project | Ports (API / UI) | Core pattern | Verified live benchmark |
| --- | --- | --- | --- | --- |
| Shared | `packages/eval_harness/` | Library | Reusable eval runner, cost caps, SQLite `EvalStore`, baseline diffing | Used by all 5 builds (161 automated backend tests total) |
| Build 1 | `01-invoice-processor` | `8000` / `5173` | Multimodal extraction, deterministic validation, human review queue | `google/gemini-2.5-flash`: 17/17 passed, 0.9954 mean score, 100.0% routing, $0.01503 |
| Build 2 | `02-document-assistant` | `8002` / `5174` | Hybrid RAG (SQLite FTS5 BM25 + vectors + RRF), citation checks, abstention | `openai/gpt-4o-mini` (`rag-golden-v1`): 20/20 passed, Recall@5 1.000, Citation 1.000, Abstention 1.000, $0.0040-$0.0042 |
| Build 3 | `03-research-assistant` | `8003` / `5175` | Deterministic state-machine agent, SSRF-safe web fetch, trace persistence | `openai/gpt-4o-mini` (`research-golden-v1`): `deep` 12/12 (0.985, $0.0038) vs `shallow` 11/12 (0.917, $0.0027) |
| Build 4 | `04-voice-receptionist` | `8004` / `5176` | Bounded tool-calling voice agent, SQLite double-booking lock, neural TTS | `openai/gpt-4o-mini` (`receptionist-golden-v1`): 12/12 (0.983, 2572 ms, $0.0037) vs `gemini-2.5-flash-lite` 7/12 (0.588, 1166 ms, $0.0016) |
| Build 5 | `05-eval-platform` | `8005` / `5177` | Cross-project eval registry, Prompt A/B lab, LLM-as-Judge, CI regression gates | `openai/gpt-4o-mini` (`prompt-ab-golden-v1`): `v2_structured` 10/10 (1.000, 1260 ms, $0.0006) vs `v1_naive` 0/10 (0.170, 1974 ms, $0.0004); gate PASS |

### Three-minute walkthrough pitch for interviews

When an interviewer asks you to walk through your portfolio, frame it around production reliability rather than model demos:

1. Start with the shared spine (`packages/eval_harness/`): every LLM feature is paired with a golden dataset, deterministic graders, p50/p95 latency tracking, token and USD cost accounting, and a hard `max_cost_usd` budget cap.
2. Walk through the four application archetypes: structured document extraction with deterministic audit rules (Build 1), grounded hybrid retrieval with citation and abstention verification (Build 2), a bounded state-machine research agent with SSRF protection (Build 3), and a real-time tool-calling voice receptionist with database-level booking invariants (Build 4).
3. Close with Build 5: a unified evaluation and CI regression gate platform that reads all five SQLite eval stores read-only, runs Prompt A/B experiments, and blocks regressions with exit code `2`.

### Shared evaluation harness (`packages/eval_harness/`)

Files to read:
- `packages/eval_harness/src/eval_harness/types.py`: `EvalCase`, `PredictionOutput`, `ScorerResult`, `EvalCaseResult`, `EvalRunSummary`, `EvalRunReport`, `EvalComparison`.
- `packages/eval_harness/src/eval_harness/runner.py`: `run_eval_suite` executing predictor + scorer per case, isolating per-case exceptions, computing p50/p95 latency, and stopping early (`aborted_by_budget=True`) once cumulative `cost_usd` exceeds `max_cost_usd`.
- `packages/eval_harness/src/eval_harness/store.py`: `EvalStore` persisting runs and per-case results to SQLite (`eval_runs` and `eval_case_results` tables).
- `packages/eval_harness/src/eval_harness/compare.py`: `compare_runs` computing score delta, p50 latency delta, cost delta, per-case diffs, and a Markdown table.

---

## 2. Build 1: AI Invoice Processor (`projects/01-invoice-processor/`)

### End-to-end flow

1. Ingestion (`ingest.py`): accepts PDFs (1 to 5 pages rendered at 150 DPI via `pymupdf`) and PNG/JPG/WEBP images up to 10 MB, fixes EXIF orientation, and caps rendered pages at 1600 px on the longest edge.
2. Extraction (`extractor.py`, `prompts/v1.txt`): sends rendered page images to OpenRouter (`google/gemini-2.5-flash`, `openai/gpt-4o-mini`, or `google/gemini-2.5-flash-lite`) with strict JSON schema output, markdown fence stripping, and one corrective retry on malformed JSON. Separates monetary `tax` from percentage `tax_rate`. Includes `MockExtractor` for zero-cost offline tests.
3. Deterministic validation (`validator.py`): checks required fields (`vendor_name`, `invoice_number`, `invoice_date`, `total`), `YYYY-MM-DD` date validity, `due_date >= invoice_date`, line-item/subtotal/tax/total arithmetic within `0.02`, and a `0.85` confidence floor. Any error or low-confidence field routes the invoice to `needs_review`; clean invoices route to `auto_approved`.
4. Human review queue (`db.py`, `api.py`, `frontend/`): split-pane React UI showing page zoom beside editable fields and line items. Re-runs deterministic checks live as the reviewer edits, promotes edited fields to human-verified confidence `1.0`, rejects `Approve` with HTTP 422 while error-level issues remain, and logs original extraction plus human overrides in `review_events`.
5. Evaluation (`eval_suite.py`, `dataset/`): 17 synthetic invoices (single-page, 2-page, rotated/noisy scans, zero-tax, EUR, missing due date, percentage tax-rate only, math mismatch, obscured invoice number). Scored via normalized field accuracy (70% weight), greedy line-item F1 (30% weight), and routing accuracy.

### Architectural tradeoffs

- Vision-first PDF rendering vs OCR pipeline: rendering PDF pages to PNGs and passing them directly to multimodal LLMs preserves table geometry (columns, line items, headers) that plain OCR scrambles. Tradeoff: higher prompt token cost on vision models (seen in the benchmark: `openai/gpt-4o-mini` used 472,533 prompt tokens vs 15,297 for `google/gemini-2.5-flash` on the same 16-case suite).
- Deterministic validation vs LLM self-checking: LLMs are unreliable at arithmetic and date comparisons. Moving math, date, and confidence checks into pure Python makes routing auditable and 100% repeatable.
- Preserving original extraction alongside corrections: storing both raw extracted JSON and `review_events` lets you measure field-level correction rates over time and feed hard cases back into the golden dataset.

### Real bugs caught and solved

- Printed percentage tax rate vs monetary tax amount: an invoice showing `Tax Rate: 5.00%` without a dollar tax line caused arithmetic validation failures until the schema separated `tax` (currency amount) from `tax_rate` (percentage) and `validator.py` supported monetary tax, percentage tax rate, or both (`inv_17_tax_rate_only`).
- Approving invalid invoices from the UI: enforced HTTP 422 on the backend `/approve` endpoint whenever deterministic error-level issues still exist, rather than trusting client-side button state alone.

### Measured live benchmarks

- `google/gemini-2.5-flash` (17-case suite): 17/17 passed, 0.9954 mean score, 100.0% routing accuracy, p50/p95 2311/3062 ms, $0.01503 total cost.
- `openai/gpt-4o-mini` (16-case baseline): 16/16 passed, 0.9945 mean score, 100.0% routing accuracy, p50/p95 4794/7274 ms, $0.07068 total cost (4.7x more expensive and 2x slower on image tokens).

### Code reading order

1. `backend/src/invoice_processor/models.py`
2. `backend/src/invoice_processor/ingest.py`
3. `backend/src/invoice_processor/extractor.py`
4. `backend/src/invoice_processor/validator.py`
5. `backend/src/invoice_processor/eval_suite.py`
6. `backend/src/invoice_processor/api.py`

---

## 3. Build 2: Hybrid RAG Document Assistant (`projects/02-document-assistant/`)

### End-to-end flow

1. Ingestion and chunking (`chunker.py`): parses PDF (via PyMuPDF), Markdown, and TXT files with file-size and page caps. Supports `paragraph` (heading-aware) and `fixed` chunking.
2. Embeddings and storage (`embedder.py`, `store.py`): embeds chunks with OpenRouter `openai/text-embedding-3-small` (or deterministic `MockEmbedder` offline) and stores `documents`, `chunks` (with `float32` BLOB vectors), `chunks_fts` (SQLite FTS5 virtual table), `conversations`, and `messages` in one SQLite file.
3. Retrieval (`retriever.py`): supports three modes: `bm25` (FTS5), `vector` (cosine similarity filtered by `embedding_model` so vectors from different models never mix), and `hybrid` (Reciprocal Rank Fusion with `k=60`). Applies a pre-abstention cosine floor (`0.25`) to avoid feeding irrelevant context to the generator.
4. Grounded generation (`generator.py`): calls OpenRouter (`openai/gpt-4o-mini`) with strict `json_schema` output (falling back to `json_object` with 1 retry), then deterministically verifies every inline `[n]` citation and `cited_chunk_ids` entry against the actually retrieved chunks. Flags any hallucinated citation.
5. Evaluation (`eval_suite.py`): indexes a 6-document company corpus into an ephemeral SQLite DB and runs `rag-golden-v1` (20 questions: 16 answerable, 4 unanswerable), measuring Recall@5, MRR, citation validity, abstention accuracy, and answer term coverage.

### Architectural tradeoffs

- SQLite FTS5 + `float32` BLOB vectors vs dedicated vector DB (Pinecone/Qdrant/Chroma): for local-first corpora up to tens of thousands of chunks, exact cosine scan over `float32` BLOBs in SQLite takes single-digit milliseconds, requires zero external services, and keeps documents, FTS indexes, vectors, and chat history in one transactional file. Tradeoff: at millions of chunks you would migrate to an ANN index (HNSW/IVF) via pgvector or Qdrant.
- Reciprocal Rank Fusion (`1 / (k + rank)`, `k=60`) vs weighted score blending: BM25 scores are unbounded and vary by query length, while cosine similarity is bounded in `[-1, 1]`. RRF merges rankings without fragile score normalization and combines exact-keyword hits (error codes, policy IDs) with semantic matches.
- Pre-abstention floor + explicit unanswerable eval cases: testing only answerable questions hides hallucination. Including 4 out-of-scope questions in `rag-golden-v1` directly measures whether the system refuses cleanly when evidence is missing.

### Real bugs caught and solved

- Citation format ambiguity (70% -> 100% pass rate): the first version of `rag_v1.txt` asked for inline citations and `cited_chunk_ids`, and the model put chunk IDs inconsistently or omitted `[1]` markers. Adding a concrete JSON example showing `[1]` inline mapped to the exact `chunk_id` string raised pass rate from 70% to 100% across all three retrieval modes.
- OpenRouter model deprecation: `google/gemini-2.5-flash` started returning HTTP 404 on OpenRouter mid-portfolio. All subsequent builds validate `OPENROUTER_DEFAULT_MODEL` against an explicit `ALLOWED_MODELS` allowlist and default safely to `openai/gpt-4o-mini`.

### Measured live benchmarks (`rag-golden-v1`, 20 QA, `openai/gpt-4o-mini`)

- `bm25`: 20/20 (100.0%), mean score 0.981, Recall@5 1.000, MRR 1.000, Citation validity 1.000, Abstention 1.000, p50 1532 ms, $0.0040.
- `vector`: 20/20 (100.0%), mean score 0.988, Recall@5 1.000, MRR 1.000, Citation validity 1.000, Abstention 1.000, p50 1370 ms, $0.0041.
- `hybrid`: 20/20 (100.0%), mean score 0.981, Recall@5 1.000, MRR 1.000, Citation validity 1.000, Abstention 1.000, p50 1534 ms, $0.0042.

### Code reading order

1. `backend/src/document_assistant/chunker.py`
2. `backend/src/document_assistant/store.py`
3. `backend/src/document_assistant/retriever.py`
4. `backend/src/document_assistant/generator.py`
5. `backend/src/document_assistant/eval_suite.py`
6. `backend/src/document_assistant/api.py`

---

## 4. Build 3: State-Machine Research Assistant (`projects/03-research-assistant/`)

### End-to-end flow

1. Deterministic state machine (`agent.py`): executes five explicit stages: `plan -> search -> fetch -> synthesize -> verify`. Every stage is logged as a `TraceStep` in SQLite (`research_runs`, `research_sources`, `research_trace_steps`).
2. Planner (`planner.py`): decomposes a user topic into 1 to 5 focused sub-questions via OpenRouter (`json_schema` with `json_object` fallback and 1 retry).
3. Searcher and fetcher (`searcher.py`, `fetcher.py`): in `web` mode, queries DuckDuckGo HTML search with Wikipedia REST search (`action=query&list=search`) fallback. Fetches pages through `validate_safe_url` (blocks loopback, private RFC1918, CGNAT `100.64.0.0/10`, link-local, multicast, reserved IPs, and trailing-dot hostnames; disables automatic redirects and validates every redirect hop; enforces 8s timeout and 500 KB max body). In `corpus` mode, searches 10 committed articles in `dataset/articles/` for deterministic evals.
4. Synthesizer and verifier (`synthesizer.py`): produces a structured research brief (`executive_summary`, `sections`, `findings`, `evidence_gaps`, `cited_source_ids`, `insufficient_evidence`). If zero sources match, skips synthesis ($0.00 cost) and returns `insufficient_evidence=True`. Deterministically verifies every `[n]` marker and `source_id` against fetched sources.
5. Evaluation (`eval_suite.py`): 12-topic `research-golden-v1` suite (10 multi-source synthesis topics, 2 out-of-scope topics) comparing `shallow` (1 query, 2 sources) vs `deep` (3 sub-questions, 6 sources).

### Architectural tradeoffs

- Explicit state machine vs unconstrained ReAct loop: open-ended agent loops burn tokens, repeat searches, and fail unpredictably. A fixed state machine with hard caps (`max_subquestions`, `max_sources`, per-job `max_cost_usd` default $0.10) makes latency, cost, and failure modes predictable while still giving the LLM autonomy in planning and synthesis.
- Zero-paid-API search (DuckDuckGo + Wikipedia + offline corpus): keeps the project runnable by any reviewer with only an OpenRouter key, while `corpus` mode guarantees reproducible evals unaffected by live web drift.

### Real bugs caught and solved

- SSRF redirect bypass and exception hierarchy: `httpx` with `follow_redirects=True` allowed a public URL to redirect to `http://169.254.169.254/` (cloud metadata). Fixed by setting `follow_redirects=False` and manually validating every redirect hop through `validate_safe_url`. Also separated `ipaddress.ip_address(host)` from `raise SSRFError` because `SSRFError` subclassed `ValueError` and was accidentally caught by the IP-parsing `except ValueError` block.
- Live web returning 0 results: DuckDuckGo HTML blocked the default `Bot` User-Agent, and Wikipedia `opensearch` failed on full-sentence queries. Fixed with a standard browser User-Agent and Wikipedia `action=query&list=search`.

### Measured live benchmarks (`research-golden-v1`, 12 topics, `openai/gpt-4o-mini`)

- `shallow` (1 query, 2 sources): 11/12 (91.7%), mean score 0.917, Source recall 1.000, Citation validity 0.917, Gap detection 0.917, p50 4074 ms, $0.0027.
- `deep` (3 sub-questions, 6 sources): 12/12 (100.0%), mean score 0.985, Source recall 1.000, Citation validity 1.000, Gap detection 1.000, p50 5313 ms, $0.0038.
- Takeaway: `deep` gained `+0.069` mean score and reached 100% pass rate for an extra `$0.0011` per 12-topic run.

### Code reading order

1. `backend/src/research_assistant/fetcher.py`
2. `backend/src/research_assistant/searcher.py`
3. `backend/src/research_assistant/planner.py`
4. `backend/src/research_assistant/synthesizer.py`
5. `backend/src/research_assistant/agent.py`
6. `backend/src/research_assistant/eval_suite.py`

---

## 5. Build 4: Voice Receptionist (`projects/04-voice-receptionist/`)

### End-to-end flow

1. Voice I/O (`frontend/` + `api.py` `POST /api/tts`): browser `SpeechRecognition` runs continuously with a 1.8s silence debounce (so callers can pause mid-phone-number without premature submission) and barge-in (`stopPlayback()` stops audio immediately when the user clicks Speak). Replies are synthesized with Microsoft Neural TTS (`edge-tts`, $0.00 cost, zero extra keys) with `window.speechSynthesis` fallback and full text-chat fallback.
2. Bounded tool-calling agent (`agent.py`): injects a live 7-day calendar into the system prompt so relative dates ("tomorrow", "Monday") resolve accurately. Runs OpenRouter function calling (`max_tool_calls=4` per turn, per-call `max_cost_usd` cap). Includes an automatic anti-stalling tool-call nudge: if the model replies "one moment while I check availability" without emitting a tool call, the backend nudges it in the same turn so the caller gets real slot data immediately. Sanitizes output with `sanitize_voice_text` to strip markdown before TTS.
3. Deterministic calendar and escalation engine (`store.py`, `tools.py`): SQLite database storing `calls`, `turns`, `appointments`, and `escalations`. Enforces a partial unique index `UNIQUE(date, time_slot) WHERE status = 'booked'` so double-booking is impossible even under concurrent requests, while cancelled slots become re-bookable. Exposes 6 tools: `check_availability`, `book_appointment`, `reschedule_appointment`, `cancel_appointment`, `lookup_clinic_faq`, and `escalate_to_human`. Validates phone numbers deterministically (`>= 7` digits) and requires explicit confirmation before booking.
4. Evaluation (`eval_suite.py`, `dataset/generate_scenarios.py`): 12 multi-turn caller scenarios (`receptionist-golden-v1`) executed against isolated ephemeral SQLite DBs, grading tool accuracy, final database state accuracy, escalation accuracy, and voice conciseness.

### Architectural tradeoffs

- Database partial unique index vs application-level slot check: checking "is slot free?" in Python and then inserting has a TOCTOU race condition. A SQLite partial unique index enforces the invariant at the storage layer while still letting cancelled appointments remain in the table for audit history.
- Local-first `SpeechRecognition` + `edge-tts` vs Twilio/Deepgram/ElevenLabs: eliminates paid telephony/TTS accounts for portfolio demos while still solving real voice UX problems (barge-in, echo prevention, silence debouncing, markdown stripping, anti-stalling).
- Evaluating post-call DB state instead of just text similarity: a voice receptionist that sounds polite while failing to write the appointment or escalating an emergency is broken. Grading actual SQLite rows catches silent tool failures.

### Real bugs caught and solved

- Robotic browser TTS: replaced default `window.speechSynthesis` with a FastAPI `POST /api/tts` endpoint backed by `edge-tts` neural voices (keeping browser TTS as fallback).
- Mic echo mangling phone numbers (e.g., `89658`) and premature auto-send: added barge-in `stopPlayback()` on mic start and switched to continuous recognition with a 1.8s silence debounce plus deterministic phone digit validation (`>= 7` digits).
- Stalling replies ("One moment, please" with no tool call): added a deterministic anti-stalling nudge loop in `agent.py` that detects filler holding phrases when no tool was called and re-prompts the model to execute the tool before responding to the user.
- IEEE-754 floating-point eval bug: `0.7999999999999999 < 0.80` caused a valid case to fail until `round(score, 4)` was applied before threshold comparison.
- Whitespace `call_id` bug caught by TDD edge-case suite: `TurnRequest(call_id="   ")` slipped past default Pydantic string validation; fixed with a `normalize_call_id` validator in `models.py` alongside 25 new edge-case tests (`test_edge_cases.py`).

### Measured live benchmarks (`receptionist-golden-v1`, 12 scenarios)

- `openai/gpt-4o-mini`: 12/12 (100.0%), mean score 0.983, tool accuracy 1.000, state accuracy 1.000, escalation accuracy 1.000, voice conciseness 1.000, p50 2572 ms, $0.0037.
- `google/gemini-2.5-flash-lite`: 7/12 (58.3%), mean score 0.588, tool accuracy 0.875, state accuracy 1.000, escalation accuracy 1.000, p50 1166 ms, $0.0016.
- Takeaway: a clear speed/cost vs tool-calling reliability tradeoff (`gemini-2.5-flash-lite` was 2.2x faster and under half the cost, but dropped 5 of 12 multi-turn scenarios).

### Code reading order

1. `backend/src/voice_receptionist/models.py`
2. `backend/src/voice_receptionist/store.py`
3. `backend/src/voice_receptionist/tools.py`
4. `backend/src/voice_receptionist/agent.py`
5. `backend/src/voice_receptionist/api.py`
6. `backend/src/voice_receptionist/eval_suite.py`

---

## 6. Build 5: Unified Evaluation & Regression Gate Platform (`projects/05-eval-platform/`)

### End-to-end flow

1. Cross-project read-only registry (`registry.py`): aggregates Builds 1 through 5 SQLite `EvalStore` files using read-only SQLite URI connections (`file:<path>?mode=ro`) so inspecting historical runs never mutates or locks project databases.
2. Pluggable graders (`graders.py`): deterministic `grade_contains_terms` and `grade_json_schema` (rejecting `null`, empty strings, and empty lists/dicts) plus `OpenRouterJudge` (with 3-step `json_schema` -> `json_object` -> plain fallback, empty-choice guard, and `math.isfinite` guard against `NaN`) and `MockJudge`.
3. Prompt A/B experiment lab (`experiments.py`, `prompts/v1_naive.txt`, `prompts/v2_structured.txt`, `dataset/golden_cases.json`): runs 10 support-triage cases (`prompt-ab-golden-v1`) scoring schema validity (35%), priority/owner routing accuracy (35%), required term coverage (20%), and rubric score (10%). When `use_llm_judge=True` in live mode, the judge runs inside `predictor` so judge tokens and USD cost are included in `PredictionOutput` and enforced by `max_cost_usd`.
4. CI/CD regression gate (`gates.py`, `cli.py`): compares baseline and candidate `EvalRunReport`s against `GatePolicy` (`min_pass_rate`, `max_score_drop`, `max_p50_latency_increase_ms`, `max_cost_usd`) plus `suite_match` and `run_complete` checks (rejecting budget-aborted partial runs or missing baseline cases). Outputs a Markdown CI report and exits with `0` (PASS) or `2` (FAIL).
5. Full-stack dashboard (`api.py` on port `8005`, `frontend/` on port `5177`): three views (Portfolio Overview, Compare & Gate, Prompt A/B Lab) with per-project run loading, async request sequence guards, and `Budget Cap Reached` badges.

### Architectural tradeoffs

- Deterministic graders (90%) + optional LLM-as-Judge (10%) vs pure LLM-as-Judge: deterministic graders are free, fast, and reproducible for structural and routing invariants; LLM-as-Judge is reserved for rubric nuance and is opt-in so CI cost stays bounded.
- Read-only SQLite URI aggregation vs migrating all projects to one central DB: keeps Builds 1 through 4 independently runnable while still giving Build 5 a single portfolio-wide view.
- Separate exit codes in CLI (`0` pass, `1` config/input error, `2` gate failure): lets CI workflows distinguish between a broken pipeline command and a legitimate quality regression.

### Real bugs caught during whole-branch code review and fixed

- Frontend-backend JSON contract mismatch: the initial frontend `types.ts` declared `total_cases`, `passed_cases`, `pass_rate`, `stopped_early_budget`, and a flat `EvalRunReport`, while `eval_harness` actually serializes `case_count`, `passed_count`, `aborted_by_budget`, and `{ summary, results }`. Unit tests initially passed because mocked fixtures mirrored the wrong types. Fixed across all frontend types, components, and tests.
- Uncounted LLM-as-Judge spend bypassing `max_cost_usd`: `OpenRouterJudge.judge()` returned `cost_usd`, but `score_ab_prediction` discarded it. Moved live judge invocation into `predictor` so total spend and tokens flow through `PredictionOutput` into `run_eval_suite`'s budget check.
- Regression gate passing on budget-aborted partial runs: a run aborted after 2 of 10 cases with 2/2 passing previously scored `100%` pass rate and skipped the 8 missing cases. Added `suite_match` and `run_complete` checks plus missing-case regression tracking.
- `NaN` score turning into `1.0` in Python: `max(0.0, min(1.0, float("nan")))` evaluates to `1.0` in Python. Added `math.isfinite()` validation before clamping.

### Measured live benchmarks (`prompt-ab-golden-v1`, 10 cases, `openai/gpt-4o-mini`)

- `v1_naive` (`d256f1248e70`): 0/10 (0.0%), mean score 0.170, schema validity 0.000, routing accuracy 0.000, p50 1974 ms, $0.0004.
- `v2_structured` (`9690c1210796`): 10/10 (100.0%), mean score 1.000, schema validity 1.000, routing accuracy 1.000, p50 1260 ms, $0.0006.
- Regression gate (`v1_naive` -> `v2_structured`): PASS (`score_delta=+0.830`, `p50_delta=-714 ms`, `cost_delta=+$0.0002`, 10/10 improved).

### Code reading order

1. `backend/src/eval_platform/models.py`
2. `backend/src/eval_platform/graders.py`
3. `backend/src/eval_platform/gates.py`
4. `backend/src/eval_platform/registry.py`
5. `backend/src/eval_platform/experiments.py`
6. `backend/src/eval_platform/cli.py` and `api.py`

---

## 7. Cross-cutting engineering patterns

- Structured output reliability: every live LLM call requesting JSON uses `json_schema` first, falls back to `json_object` on provider `BadRequestError` (and plain text where needed), strips markdown code fences, validates with Pydantic v2, and retries once with a corrective prompt on parse failure.
- Offline determinism and cost safety: every project has a `Mock*` implementation so the entire 161-test workspace suite runs in ~22 seconds at $0.00 cost. Every live eval enforces `max_cost_usd` and surfaces `aborted_by_budget` explicitly.
- Security defaults: SSRF protection with manual redirect-hop checks in Build 3, SPA path-traversal checks (`dist_dir.resolve() in candidate.parents`) across all FastAPI apps, parameterized SQLite queries everywhere, explicit model allowlists (`ALLOWED_MODELS`), and `.env` / `data/` gitignored.
- Frontend stability: every React app wraps `<main>` in an `ErrorBoundary`, guards numeric formatting with `fmtNum`/`fmtPct` (`Number.isFinite`), formats FastAPI 422 validation error arrays into readable text, uses sequence counter refs (`loadSeqRef` / `evalSeqRef`) to drop stale out-of-order responses, and preserves `0` in numeric inputs (`trimmed === "" ? undefined : Number(trimmed)`).

---

## 8. Likely technical interview questions and strong answers

### Q1. Why did you build a shared `eval_harness` instead of writing ad-hoc test scripts per project?
Ad-hoc scripts drift quickly: one project tracks latency, another forgets cost, and none can be compared consistently. By standardizing `EvalCase`, `PredictionOutput`, `ScorerResult`, `EvalRunReport`, and `EvalStore` in `packages/eval_harness/`, every project automatically gets p50/p95 latency, token and USD accounting, `max_cost_usd` budget caps, SQLite run persistence, and compatibility with Build 5's cross-project dashboard and CI regression gates.

### Q2. How do you prevent an LLM from breaking downstream systems with malformed JSON or hallucinated fields?
Defense in depth across three layers: first, constrain generation with `response_format` (`json_schema` with `json_object` fallback); second, strip markdown fences, parse into strict Pydantic v2 models, and allow one corrective retry; third, run deterministic domain validation outside the LLM (math/date/confidence checks in Build 1, citation verification in Builds 2 and 3, phone length and DB unique-index constraints in Build 4).

### Q3. Why use Hybrid RAG with Reciprocal Rank Fusion instead of pure vector search?
Vector search captures semantic paraphrases ("time off" matching "PTO policy"), while BM25 excels on exact identifiers (invoice numbers, error codes, specific policy names). RRF (`1 / (60 + rank)`) combines both ranked lists without needing to calibrate incompatible score scales. On our 20-question `rag-golden-v1` suite, `bm25`, `vector`, and `hybrid` all hit 20/20 and 1.000 Recall@5, with `hybrid` giving resilience across both lexical and semantic queries.

### Q4. How do you detect and prevent RAG hallucinations?
Two mechanisms: first, a pre-abstention cosine similarity floor (`0.25`) so low-relevance chunks do not force the model to guess; second, deterministic post-generation verification that parses every inline `[n]` citation and `cited_chunk_ids` value and checks that it maps to an actually retrieved chunk. We explicitly test this in `rag-golden-v1` with 4 unanswerable out-of-scope questions, where we achieved 1.000 abstention accuracy and 1.000 citation validity.

### Q5. Why build the Research Assistant as a fixed state machine instead of an open-ended ReAct agent?
In production, unconstrained ReAct loops can spin on bad queries, exceed latency budgets, or hallucinate tool calls. A deterministic `plan -> search -> fetch -> synthesize -> verify` state machine bounds the number of sub-questions, sources, and USD spend (`max_cost_usd`), logs every stage as a `TraceStep` for debugging, and lets us short-circuit synthesis at $0.00 cost when zero sources match.

### Q6. Walk me through a security vulnerability you caught and fixed in your agent.
In Build 3's web fetcher, validating only the initial URL against private IP ranges is insufficient because a public URL can HTTP-302 redirect to `http://169.254.169.254/` (cloud metadata) or `127.0.0.1`. We disabled automatic redirects (`follow_redirects=False`), validated every redirect hop through `validate_safe_url` (blocking loopback, private, link-local, multicast, reserved, CGNAT `100.64.0.0/10`, and trailing-dot DNS), and caught a subtle Python bug where `SSRFError` subclassed `ValueError` and was being swallowed by the IP-parsing `except ValueError` block.

### Q7. How did you prevent double-booking in the Voice Receptionist?
Not with an LLM prompt and not with an application-level `SELECT` before `INSERT`, which is vulnerable to race conditions. We added a SQLite partial unique index on `appointments(date, time_slot) WHERE status = 'booked'`. That guarantees at the database level that two active bookings can never occupy the same slot, while cancelled appointments stay in the table for audit history and immediately free the slot.

### Q8. What real-world UX failures did you hit when testing the Voice Receptionist live?
Four concrete issues: (1) browser `window.speechSynthesis` sounded robotic, so we added Microsoft Neural TTS via `edge-tts` on `POST /api/tts`; (2) the mic picked up speaker echo and mangled spoken phone numbers, fixed with barge-in `stopPlayback()` and deterministic `>= 7` digit phone validation; (3) pausing mid-phone-number triggered premature auto-send, fixed with continuous recognition and a 1.8s silence debounce; (4) the model sometimes said "One moment while I check availability" without calling a tool, fixed with an anti-stalling nudge loop in `agent.py` that forces the tool call in the same turn.

### Q9. How do you evaluate a multi-turn tool-calling agent?
Grading final prose misses silent failures. In `receptionist-golden-v1`, each of the 12 scenarios runs against a fresh ephemeral SQLite database, replays a multi-turn caller script, and scores four things: whether the right tools were called, whether the actual post-call SQLite database state matches expectations (appointment booked/rescheduled/cancelled), whether emergencies triggered an escalation ticket, and whether the reply is concise for voice.

### Q10. When should you use deterministic graders vs LLM-as-a-Judge?
Always start with deterministic graders for anything verifiable: JSON schema validity, exact routing labels, math, citation IDs, and database state. They cost $0.00, run in milliseconds, and have zero variance. Use LLM-as-a-Judge only for subjective rubric quality (like tone or completeness), weight it conservatively (10% in Build 5), guard it against malformed JSON and `NaN` scores, and include judge tokens and USD cost inside the run's `max_cost_usd` budget cap.

### Q11. How do you prevent a CI regression gate from being gamed or giving false passes?
In Build 5, we learned that checking only `pass_rate` and `mean_score` is not enough: if a candidate run hits `max_cost_usd` after 2 of 10 cases and both pass, `pass_rate` looks like 100%. Our `evaluate_regression_gate` explicitly enforces `suite_match` (same `suite_name`), `run_complete` (`not aborted_by_budget`, `case_count > 0`, and zero missing baseline cases), plus `min_pass_rate`, `max_score_drop`, `max_p50_latency_increase_ms`, and `max_cost_usd`, returning exit code `2` on any failure.

### Q12. Give an example of a bug caught by code review that unit tests missed.
In Build 5, the frontend Vitest suite passed on the first try, yet a whole-branch code review caught that `types.ts` expected `total_cases`, `passed_cases`, `pass_rate`, and a flat `EvalRunReport`, whereas `eval_harness` actually serializes `case_count`, `passed_count`, `aborted_by_budget`, and `{ summary, results }`. The test passed only because its mock payloads copied the wrong frontend schema. Lesson: contract tests or OpenAPI-generated types are essential at frontend-backend boundaries.

### Q13. How do you manage LLM cost and latency tradeoffs in production?
Measure before choosing a model. In Build 1, `google/gemini-2.5-flash` matched `openai/gpt-4o-mini`'s 100% pass rate at 2x lower latency and 4.7x lower cost ($0.015 vs $0.071) because of image tokenization differences. In Build 4, `google/gemini-2.5-flash-lite` was 2.2x faster and half the cost of `openai/gpt-4o-mini`, but dropped from 12/12 to 7/12 on multi-turn tool calling. Having a benchmark harness lets you pick the cheapest model that clears your quality gate rather than guessing.

### Q14. How do you keep tests fast and free when building LLM applications?
Every LLM dependency (extractor, embedder, generator, planner, synthesizer, receptionist, judge) sits behind a clean protocol with an offline deterministic `Mock*` implementation. All 161 backend tests and all frontend Vitest suites run offline at $0.00 cost in seconds, while live OpenRouter runs are triggered explicitly via CLI (`--mode live --max-cost-usd 0.25`) to record real benchmark baselines.

### Q15. If you had to scale this portfolio from local SQLite to multi-tenant production, what would change first?
Three things: (1) replace SQLite with Postgres (`pgvector` + `tsvector` for Build 2 hybrid RAG, row-level tenant isolation and connection pooling for Builds 1, 3, 4, and 5); (2) move long-running ingestion, research jobs, and eval suites off FastAPI request threads onto an async job queue (Celery/Temporal/Cloud Tasks) with WebSocket/SSE progress streaming; (3) add OpenTelemetry tracing and prompt/model version registries backed by object storage rather than local files.
