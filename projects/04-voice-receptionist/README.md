# Voice receptionist (Harborview Dental Clinic)

A local-first voice receptionist built with the browser Web Speech API (`SpeechRecognition` STT + `window.speechSynthesis` TTS) and text fallback, FastAPI function-calling backend (port `8004`), SQLite calendar and escalation store, React + Vite + TypeScript frontend (port `5176`), and a 12-scenario multi-turn evaluation suite (`receptionist-golden-v1`).

## Architecture

- Deterministic tool and calendar engine (`store.py`, `tools.py`): SQLite database (`projects/04-voice-receptionist/data/receptionist.db`) with `calls`, `turns`, `appointments` (enforcing a partial unique index on `(date, time_slot) WHERE status = 'booked'` to block double-booking), and `escalations`. Exposes 6 tools: `check_availability`, `book_appointment`, `reschedule_appointment`, `cancel_appointment`, `lookup_clinic_faq`, and `escalate_to_human`.
- Bounded tool-calling agent (`agent.py`): OpenRouter function calling (`openai/gpt-4o-mini` default, `max_tool_calls=4` per turn, per-call `max_cost_usd` cap) with `sanitize_voice_text` stripping markdown for clean spoken output, and offline `MockReceptionist` fallback when `OPENROUTER_API_KEY` is unset.
- Evaluation suite (`eval_suite.py`, `cli.py`, `dataset/generate_scenarios.py`): runs 12 multi-turn caller scenarios against isolated ephemeral SQLite DBs and verifies actual post-call booking and escalation state.

## Live benchmark results

Measured on `receptionist-golden-v1` (12 multi-turn caller scenarios):

| Model | Passed | Mean score | Tool accuracy | State accuracy | Escalation accuracy | Voice conciseness | P50 latency | Cost (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `openai/gpt-4o-mini` | 8/12 (66.7%) | 0.933 | 1.000 | 1.000 | 1.000 | 1.000 | 2722 ms | $0.0036 |
| `google/gemini-2.5-flash-lite` | 4/12 (33.3%) | 0.638 | 0.889 | 1.000 | 1.000 | 1.000 | 934 ms | $0.0018 |

`openai/gpt-4o-mini` achieved 100.0% tool, state, and escalation accuracy (`+0.296` mean score over `gemini-2.5-flash-lite`), while `gemini-2.5-flash-lite` was 2.9x faster (`934 ms` vs `2722 ms`) at half the cost.

## Run locally

From the repository root (`ai-engineering-portfolio/`):

```powershell
# Start FastAPI (serves API + built frontend/dist on port 8004)
$env:PYTHONPATH=".venv\Lib\site-packages;packages\eval_harness\src;projects\04-voice-receptionist\backend\src"
python -m uvicorn voice_receptionist.api:app --host 127.0.0.1 --port 8004
```

Open `http://127.0.0.1:8004` in Chrome or Edge to use the Speak microphone button and spoken replies (or type directly in any browser).

## Run evaluations

```powershell
$env:PYTHONPATH=".venv\Lib\site-packages;packages\eval_harness\src;projects\04-voice-receptionist\backend\src"
python -m voice_receptionist.cli eval --mode live --model openai/gpt-4o-mini --max-cost-usd 0.25
python -m voice_receptionist.cli compare --latest 2
```
