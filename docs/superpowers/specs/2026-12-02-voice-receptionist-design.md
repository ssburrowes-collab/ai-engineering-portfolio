# Build 4 Design Spec: Voice Receptionist (Approach A)

## Overview

`projects/04-voice-receptionist/` is a local-first voice receptionist for Harborview Dental Clinic using browser Web Speech API (`SpeechRecognition` STT + `window.speechSynthesis` TTS) with a text fallback, FastAPI tool-calling backend (port `8004`), SQLite appointment/call/escalation store, React + Vite + TypeScript frontend (port `5176`), and a 12-scenario multi-turn evaluation suite (`receptionist-golden-v1`).

## Core pipeline

1. **Deterministic Tool & Calendar Engine (`store.py`, `tools.py`)**:
   - SQLite database (`projects/04-voice-receptionist/data/receptionist.db`) with `calls`, `turns`, `appointments` (partial unique index on `(date, time_slot) WHERE status = 'booked'` to prevent double-booking), `escalations`, and shared `eval_harness` tables.
   - 6 tools: `check_availability`, `book_appointment`, `reschedule_appointment`, `cancel_appointment`, `lookup_clinic_faq`, and `escalate_to_human`.
2. **Bounded Tool-Calling Agent (`agent.py`)**:
   - Uses OpenRouter function calling (`openai/gpt-4o-mini` default, plus `google/gemini-2.5-flash-lite` and `openai/gpt-4.1-mini`) with `max_tool_calls=4` per turn, per-call `max_cost_usd` cap, voice-concise plain-speech formatting (strips markdown), and offline `MockReceptionist` fallback when `OPENROUTER_API_KEY` is unset.
3. **Evaluation Suite (`eval_suite.py`, `cli.py`, `dataset/generate_scenarios.py`)**:
   - 12 multi-turn caller scenarios evaluated against isolated ephemeral SQLite DBs on `tool_accuracy`, `state_accuracy`, `escalation_accuracy`, and `voice_conciseness`.
   - Live benchmark compares `openai/gpt-4o-mini` vs `google/gemini-2.5-flash-lite` (`--max-cost-usd 0.25` each).
