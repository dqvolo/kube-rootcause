# k8s-copilot — Read-Only Autonomous Incident Investigation Framework

**SHAASTRA 2027 Self-Healing Platform Hackathon (Level 1 + Level 2)**

k8s-copilot is an evidence-driven, read-only incident-intelligence agent built with Python and LangGraph. It autonomously investigates abnormal signals across an interconnected data platform, evaluates competing failure hypotheses, traces upstream/downstream blast radius, assesses severity and confidence from evidence quality, and produces a machine-readable **Level 1 Diagnosis** plus a **Level 2 Human Approval Package** with proposed diffs, risks, validation, and rollback steps.

**Safety boundary:** k8s-copilot **never** modifies operational data, code, configs, or infrastructure — not even after human approval (`executed: false` is enforced in the schema and code).

---

## Overview

Workflow implemented in `k8s_copilot/agent.py` (LangGraph `StateGraph`):

```
Observe -> Detect (incident vs false alarm) -> Investigate (adaptive hypothesis loop)
        -> Diagnose (Level 1 JSON + MD) -> Recommend -> Human Approval Gate (Level 2 JSON + MD) -> END
```

Key capabilities:
- **Multi-source read-only investigation:** topology, logs, metrics (median/MAD anomaly detection + SLA checks), run histories, change records, configs, schema registry, source repo, provider status, and read-only SQL warehouse profiling (`mode=ro` + query allow-list).
- **Alert correlation & deduplication:** suppresses duplicate alerts within a window and groups causally related upstream/downstream alerts into one incident (`k8s_copilot/correlator.py`).
- **Competing hypotheses & adaptive loop:** generates hypotheses from declarative JSON playbooks (`k8s_copilot/playbooks/*.json`) plus an always-on `generic` fallback (and optional Gemini/Groq LLM augmentation), tests each with targeted tools, re-scores all hypotheses each round, and widens look-back when confidence is low.
- **False-alarm & uncertainty handling:** classifies recovered transient spikes as `false_alarm` (`NONE` severity) and drops confidence honestly when evidence is missing or unclassified, recommending `request_further_investigation`.
- **Zero-code extensibility:** add a new failure class by dropping a JSON playbook into `k8s_copilot/playbooks/` or passing `--playbooks <dir>` (demonstrated with `examples/extra_playbooks/disk_exhaustion.json`).
- **Security guardrails:** regex-based secret & PII redaction on every tool result and before writing files; prompt-injection detection, neutralisation, and flagging in the trace; allow-listed read-only tools; path confinement; SQLite `mode=ro` + read-only SQL validation.
- **Auditable trace & resource accounting:** emits `trace.jsonl`, `trace.md`, and `usage.json` (wall time, CPU time, peak memory, tool calls, denied calls, model invocations, tokens).

> **Note on repository layout:** The `src/` directory holds an earlier Kubernetes-specific prototype (`kube-rootcause` with minikube/Helm). The complete hackathon submission framework is **`k8s_copilot/`** (the agent), **`simlab/`** (the separate ShopStream failure simulator), **`k8s_copilot_tests/`**, **`scripts/run_eval.py`**, **`examples/`**, and **`docs/`**.

---

## System Requirements

- **OS:** Windows 10/11, Linux, or macOS
- **Python:** 3.11+ (tested on Python 3.12.10)
- **RAM / Disk:** < 200 MB RAM, < 50 MB disk (no Docker or cloud account required)
- **Network:** Not required for default offline mode; required only if enabling optional Gemini (`GOOGLE_API_KEY`) or Groq (`GROQ_API_KEY`) LLM augmentation

## Software Dependencies

Core runtime dependencies (in `requirements.txt`):
- `langgraph` — orchestration state machine
- `langchain-core` — message types for optional LLM calls
- `pydantic` — strict input/output schemas
- `fastapi` & `uvicorn` — optional webhook API server
- `rich` — terminal report formatting
- `python-dotenv` — loads optional `.env` variables
- `langchain-google-genai` / `langchain-groq` — optional LLM providers
- `pytest` — test suite

---

## Installation Instructions

### Windows (PowerShell)
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Linux / macOS (bash)
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

---

## Environment & Model Configuration

No API keys or cloud credentials are required to run k8s-copilot. By default (`--llm auto`), k8s-copilot runs fully offline when no API key is set, using its deterministic playbook + statistical reasoning engine (`0` model calls, `0` tokens).

To enable optional LLM augmentation (used only when playbooks are inconclusive, for proposing extra hypotheses, judging tool-verified evidence, and writing an executive summary):

1. Copy `.env.example` to `.env` (never commit `.env` — it is in `.gitignore`).
2. Set **one** provider key:
   ```env
   GOOGLE_API_KEY=<your-key>
   # optional:
   K8S_COPILOT_MODEL=gemini-2.5-flash
   K8S_COPILOT_TEMPERATURE=0
   ```
   or:
   ```env
   GROQ_API_KEY=<your-key>
   K8S_COPILOT_MODEL=llama-3.3-70b-versatile
   ```
3. Optionally set `K8S_COPILOT_PLAYBOOKS=<path>` to load additional JSON failure-class playbooks globally.

**Security notice:** No API keys, passwords, or real credentials are committed in this repository. Demo secrets inside `simlab/scenarios.py` (such as `sk_live_demo...`) are synthetic strings specifically used to verify redaction.

---

## Incident Input Format

k8s-copilot accepts four ingestion mechanisms (full spec in [`docs/INPUT_OUTPUT_SCHEMA.md`](docs/INPUT_OUTPUT_SCHEMA.md)):
1. **Structured JSON alert file** (`<env>/alerts.json` or `--alerts path.json`) — supports k8s-copilot's schema and Alertmanager-style `labels`/`annotations`.
2. **Free-text incident description** (`--text "Why is the revenue dashboard stale?"`).
3. **Scheduled monitoring scan** (`python -m k8s_copilot scan --env <env>`).
4. **HTTP Webhook API** (`uvicorn k8s_copilot.api:app --port 8000` -> `POST /investigate`).

---

## Execution Instructions

### 1. List available failure-class playbooks
```powershell
python -m k8s_copilot playbooks
python -m k8s_copilot playbooks --playbooks examples/extra_playbooks
```

### 2. Generate the 10 ShopStream sample scenarios
`simlab` is deliberately separate from `k8s_copilot` (no ground-truth answers are written into the evidence store):
```powershell
python -m simlab list
python -m simlab generate --out examples/scenarios
```

### 3. Investigate an incident (CLI)
```powershell
# Structured alerts (offline)
python -m k8s_copilot investigate --env examples/scenarios/01_schema_change --llm none -v

# Free-text signal
python -m k8s_copilot investigate --env examples/scenarios/01_schema_change --text "Why is the revenue dashboard stale?" --llm none

# Unseen failure class: default generic fallback vs zero-code extension playbook
python -m k8s_copilot investigate --env examples/scenarios/10_unseen_disk_exhaustion --llm none
python -m k8s_copilot investigate --env examples/scenarios/10_unseen_disk_exhaustion --playbooks examples/extra_playbooks --llm none

# Scheduled monitoring scan
python -m k8s_copilot scan --env examples/scenarios/01_schema_change
```

### 4. Record a human approval decision (Level 2 gate)
```powershell
python -m k8s_copilot review outputs/INC-DAB945/approval_package.json `
  --decision approve `
  --reviewer "alice" `
  --note "Verified proposed diff against staging schema"
```
Allowed decisions: `approve`, `reject`, `request_further_investigation`. Recording a decision updates `status` and `decision` **without executing any change**.

### 5. Run the FastAPI webhook server
```powershell
uvicorn k8s_copilot.api:app --port 8000
```
- `GET /health`
- `POST /investigate` (`{"env_dir": "examples/scenarios/01_schema_change", "text": "...", "llm_mode": "none"}`)
- `POST /review` (`{"package_path": "...", "decision": "approve", "reviewer": "alice"}`)

### 6. Run the full evaluation & tests
```powershell
python -m pytest k8s_copilot_tests -v
python scripts/run_eval.py
```

---

## Expected Output Format

Each investigated incident creates `outputs/<incident_id>/` (pre-generated samples live in [`examples/generated_outputs/`](examples/generated_outputs/)):

| File | Contents |
|---|---|
| `diagnosis.json` | Machine-readable Level 1 `Diagnosis` (all 12 FAQ Q59 fields, evidence list, timeline, hypotheses, causal chain, confidence rationale, missing evidence, security findings, usage). |
| `approval_package.json` | Machine-readable Level 2 `ApprovalPackage` (proposed changes/diffs, risks, validation, rollback, `executed: false`, `status`, human decision record). |
| `report.md` | Human-readable markdown report covering both Level 1 and Level 2. |
| `trace.jsonl` / `trace.md` | Append-only auditable investigation trace (tool calls, policy denials, security flags, hypothesis updates, round summaries, conclusion, approval gate). |
| `usage.json` | Wall time, CPU time, peak memory, tool calls, denied calls, model invocations, token counts. |

---

## Sample Incident Execution Procedure

To reproduce our headline demo run in under 30 seconds:
```powershell
python -m simlab generate --out examples/scenarios
python -m k8s_copilot investigate --env examples/scenarios/01_schema_change --llm none --out demo_out -v
python -m k8s_copilot investigate --env examples/scenarios/06_code_defect_injection --llm none --out demo_out
python -m k8s_copilot investigate --env examples/scenarios/08_false_alarm_transient --llm none --out demo_out
python -m k8s_copilot investigate --env examples/scenarios/09_missing_evidence_uncertainty --llm none --out demo_out
python -m k8s_copilot investigate --env examples/scenarios/10_unseen_disk_exhaustion --playbooks examples/extra_playbooks --llm none --out demo_out
```
Full benchmark results across all 10 scenarios are recorded in [`examples/generated_outputs/EVAL_SUMMARY.md`](examples/generated_outputs/EVAL_SUMMARY.md).

---

## Documentation Index

- [`docs/TECHNICAL_DESIGN.md`](docs/TECHNICAL_DESIGN.md) — Architecture, workflow, playbooks, extension mechanism, security, limitations (<= 4 pages)
- [`docs/INPUT_OUTPUT_SCHEMA.md`](docs/INPUT_OUTPUT_SCHEMA.md) — Input and Level 1/2 output JSON schemas
- [`docs/USAGE_DECLARATION.md`](docs/USAGE_DECLARATION.md) — AI models, versions, tools, measured usage metrics, open-source attribution
- [`docs/PRESENTATION_OUTLINE.md`](docs/PRESENTATION_OUTLINE.md) — 12-slide presentation structure mapped to FAQ Q66

---

## Known Limitations

- **Simulated data platform:** `simlab` models an interconnected GCP-like analytics platform (`ShopStream`) locally using files and SQLite so evaluation is fully reproducible. Production deployments would swap `EvidenceStore` adapters for real Cloud Logging, Monitoring, BigQuery, Airflow, and GitHub read-only APIs.
- **Heuristic confidence score:** Confidence reflects evidence quality (rule weights, runner-up margin, source diversity, missing sources, temporal causality), not a statistically calibrated probability.
- **Regex-based security layer:** Secret redaction and prompt-injection detection cover common patterns (API keys, JWTs, bearer tokens, private keys, emails, instruction overrides, destructive commands) and may miss obfuscated or novel payloads.
- **LLM optional & non-authoritative:** When enabled, LLM outputs are JSON-parsed and evidence-ID-validated; fabricated IDs are dropped, and LLM failures gracefully degrade to the playbook engine.
- **No automated execution:** By design (and per hackathon rules), k8s-copilot never executes fixes, pushes commits, or alters infrastructure.
