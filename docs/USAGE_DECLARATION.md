# Usage Declaration & Attribution

*(SHAASTRA 2027 Hackathon Deliverable #8 — FAQ Q32, Q68, Q73, Q78)*

---

## 1. AI Models & External Services

| Mode | Model / Provider | Version | External Service Used | When Invoked |
|---|---|---|---|---|
| **Default / Offline (`--llm none`, or `--llm auto` without keys)** | None (deterministic playbook + statistical engine) | k8s-copilot `1.0.0` | **None** | Always runs first; handles all 10 benchmark scenarios completely offline. |
| **Optional LLM — Gemini (`--llm gemini`)** | Google Gemini via `langchain-google-genai` | `gemini-2.5-flash` (configurable via `K8S_COPILOT_MODEL`) | Google Generative AI API | Only when playbooks are inconclusive (extra testable hypotheses), for tool-verified evidence judging, and for executive summary text. |
| **Optional LLM — Groq (`--llm groq`)** | Llama via `langchain-groq` | `llama-3.3-70b-versatile` (configurable via `K8S_COPILOT_MODEL`) | Groq API | Same optional hook as Gemini. |

**Data protection:** Logs, configs, and source code are passed through `k8s_copilot/security.py` (secret/PII redaction + prompt-injection neutralisation) *before* entering any prompt or output file. In offline mode, **zero** data leaves the local machine.

---

## 2. Measured Resource Usage (Offline Evaluation Benchmark)

Measured on Windows 11, Python 3.12.10 via `python scripts/run_eval.py` (full table in [`examples/generated_outputs/EVAL_SUMMARY.md`](../examples/generated_outputs/EVAL_SUMMARY.md)):

| Metric | Range across 11 runs (10 scenarios + extension) |
|---|---|
| Model invocations | `0` (offline mode) |
| External API calls | `0` (offline mode) |
| Token consumption | `0` input / `0` output (offline mode) |
| Tool calls per incident | `17` – `29` read-only calls (`0` denied in valid scenarios) |
| Wall-clock time | `0.441s` – `2.689s` |
| CPU time | `0.172s` – `0.453s` |
| Peak traced memory | `0.21 MB` – `0.64 MB` |
| Secrets leaked in outputs | `0` |

When optional LLM mode is enabled, `usage.json` records exact `model_invocations`, `external_api_calls`, `tokens_input`, `tokens_output`, and `models_used` per incident (verified via mocked LangChain chat model test in `k8s_copilot_tests/test_k8s_copilot.py`).

---

## 3. Tools Used by the Agent

All 12 tools in `k8s_copilot/tools.py` are strictly read-only:
`get_topology`, `search_logs`, `get_metrics`, `get_run_history`, `get_recent_changes`, `get_config`, `get_schema`, `find_in_source`, `read_source`, `get_service_health`, `profile_table`, `query_warehouse`.

---

## 4. Open-Source Attribution vs Original Contributions (FAQ Q73)

**Existing open-source libraries & frameworks:**
- `langgraph` (MIT) — state-graph orchestration
- `langchain-core`, `langchain-google-genai`, `langchain-groq` (MIT) — optional LLM wrapper interfaces
- `pydantic` (MIT) — schema validation
- `fastapi` & `uvicorn` (MIT / BSD) — webhook HTTP API
- `rich` (MIT) — terminal formatting
- `pytest` (MIT) — automated testing
- Python standard library (`sqlite3`, `difflib`, `re`, `statistics`, `tracemalloc`, `json`)

**Original contributions by the team:**
- Complete `k8s_copilot/` investigation framework: declarative JSON playbook engine, competing-hypothesis scoring & temporal change correlation, failure-frontier detection, median/MAD metric anomaly detection, additive severity model, evidence-quality confidence scoring, security redaction & prompt-injection neutralisation layer, read-only SQL/path/tool-allow-list guards, traceable JSONL/Markdown audit logging, resource accounting, and Level 2 in-memory diff / approval package generation.
- Complete `simlab/` ShopStream platform simulator and 10 distinct failure scenarios (kept cleanly isolated from `k8s_copilot/`).
- Example zero-code extension playbook (`examples/extra_playbooks/disk_exhaustion.json`), evaluation runner (`scripts/run_eval.py`), and end-to-end test suite (`k8s_copilot_tests/test_k8s_copilot.py`).
