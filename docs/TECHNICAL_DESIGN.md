# k8s-copilot — Technical Design Document

*SHAASTRA 2027 Self-Healing Platform Hackathon | Target length: ≤ 4 pages*

---

## 1. Overall System Architecture

k8s-copilot is a **read-only, evidence-driven incident investigation framework** separated strictly from the failure-generation simulator (`simlab`). All platform access flows through a single guarded `ToolRegistry`, and every Level 2 workflow terminates at a human approval gate with `executed: false`.

```mermaid
flowchart LR
    S["Signals (JSON / Alertmanager / Free-text / Scan / Webhook)"] --> C["Correlator & Deduplicator"]
    C --> G["LangGraph Supervisor (triage -> investigate* -> diagnose -> recommend -> approval_package)"]
    G --> TR["Read-Only ToolRegistry (Allow-list + SQL RO + Path Jail)"]
    TR --> SEC["Security Layer (Secret/PII Redact + Injection Neutralise)"]
    SEC --> E["EvidenceStore (Logs, Metrics, Runs, Changes, Configs, Schemas, Repo, Health, SQLite)"]
    PB["JSON Playbooks (k8s_copilot/playbooks + --playbooks)"] --> G
    LLM["Optional LLM Assist (Gemini / Groq, JSON + ID check)"] -.-> G
    G --> OUT["Outputs: diagnosis.json, approval_package.json, report.md, trace.jsonl, usage.json"]
    OUT --> H["Human Approval Gate (approve / reject / request_further_investigation)"]
```

**Design principle:** Separate *what* happened (read-only observations from `EvidenceStore`), *why* it might have happened (data-driven `Playbook` hypotheses + optional LLM), and *what to do* (in-memory diff proposals in `remediation.py`). No incident-specific answers or ground-truth identifiers exist inside `k8s_copilot/`.

---

## 2. Agentic Workflow & Orchestration

Orchestration is implemented as a LangGraph `StateGraph` (`k8s_copilot/agent.py`):

1. **`triage` (Observe & Detect):** Ingests correlated alerts, maps seed components via the topology graph, collects baseline symptoms (logs, runs, metrics) for seed components, upstream dependencies, and downstream consumers, and pulls 24h platform changes. Runs median/MAD anomaly detection and SLA checks to determine the **failure frontier** (earliest, most-upstream abnormal component). If no hard failure signal (ERROR log, failed run, SLA breach, unrecovered anomaly) exists, routes directly to `diagnose` as `false_alarm`.
2. **`investigate` (Adaptive Loop, up to `max_rounds=4`):** Generates hypotheses from playbook signatures (plus the always-on `generic` fallback), runs targeted read-only verification calls, applies support/refute rules, links temporally preceding changes, re-scores **all** hypotheses every round, and updates statuses (`open`, `supported`, `rejected`, `inconclusive`). If confidence stays below `0.75` after targeted verification, the agent **broadens** scope (72h change look-back, origin config, provider health) and optionally invokes the LLM assistant to propose extra testable hypotheses.
3. **`diagnose` (Level 1 Output):** Builds a strictly typed Pydantic `Diagnosis` containing all 12 FAQ Q59 fields: summary, initial signals (with suppressed duplicates), classification, transparent additive severity (`P1`–`P4`/`NONE`), affected components, activities, evidence list, UTC timeline, evaluated hypotheses, upstream/downstream dependencies, root cause + causal chain, evidence-grounded confidence + rationale, missing evidence, limitations, security findings, and resource usage.
4. **`recommend` & `approval_package` (Level 2 Output):** Maps the winning strategy (`schema_adapt`, `revert_change`, `rotate_credential`, `data_quality_guard`, `provider_wait`, `observe`, or `request_more_evidence` when confidence `< 0.50`) into proposed changes/unified diffs computed in memory via `difflib`. Wraps them in `ApprovalPackage` with `status: PENDING_HUMAN_APPROVAL` and `executed: false`.
5. **Human Approval Gate (`END`):** The graph ends here. `python -m k8s_copilot review` or `POST /review` records `approve`, `reject`, or `request_further_investigation` with reviewer identity and timestamp. **There is no execution path anywhere in the codebase.**

---

## 3. Investigation Framework & Playbooks

Built-in playbooks (`k8s_copilot/playbooks/*.json`) cover 8 failure classes plus 1 fallback:
- `schema_change`, `sql_error`, `auth_credential`, `resource_exhaustion`, `api_rate_limit`, `data_quality`, `code_defect`, `cloud_degradation`, and `generic`.

Each playbook is pure JSON containing:
- `signatures`: regexes (with optional named capture groups like `col` or `file`) matching symptom evidence.
- `verify`: read-only tool calls (with optional `foreach` expansion over `upstream_tables`, `upstream_components`, or `related_tables`) and weighted `supports`/`refutes` regex rules evaluated over sanitized tool outputs.
- `remediation`: strategy identifier plus generic risk, validation, and rollback guidance.

**Confidence calculation** (`Investigator._confidence`): starts from the top hypothesis score, scales by margin over the runner-up (`min(1.0, 0.55 + margin)`), penalises single-source-type evidence (`×0.75`), missing relevant evidence sources (`×0.93^n`, capped), and generic-only matches (`×0.70`), and caps at `0.95`. This guarantees honest uncertainty — e.g. missing logs/metrics in Scenario 9 yields `0.07` confidence and triggers `request_further_investigation`.

---

## 4. Data Sources & Read-Only Tool Integrations

`ToolRegistry` (`k8s_copilot/tools.py`) exposes 12 allow-listed read-only tools over `EvidenceStore` (`k8s_copilot/sources.py`):
`get_topology`, `search_logs` (deduplicated), `get_metrics` (median/MAD anomaly + recovery + SLA breach), `get_run_history`, `get_recent_changes`, `get_config` (with expiry evaluation), `get_schema` (version diff), `find_in_source`, `read_source`, `get_service_health`, `profile_table` (null ratios & segment concentration), and `query_warehouse` (read-only SQL).

**Correlation & blast radius:**
- `correlator.py` suppresses duplicate alerts (same component + normalised title within 1h) and clusters alerts on ancestor/descendant components within 4h into a single incident.
- `severity.py` scores impact transparently from 4 operational factors: max component criticality (`2 × 1..5`), affected downstream dependencies (up to `+5`), SLA breaches (`+3`), and disruption duration (`+0/+1/+2`).

---

## 5. Mechanism for Adding New Failure Classes (Zero Code Changes)

To support a new failure class:
1. Create `<name>.json` declaring `id`, `failure_class`, `signatures`, `statement`, `root_cause_template`, `verify`, and `remediation`.
2. Drop it into `k8s_copilot/playbooks/` **or** pass `--playbooks <dir>` (or `K8S_COPILOT_PLAYBOOKS`).
3. No Python edits, redeploys, or orchestrator changes are required.

*Verified example:* Scenario `10_unseen_disk_exhaustion` (`Errno 28: No space left on device`) runs as `unclassified` (`0.24` confidence, `inconclusive`) under the built-in playbooks, and immediately upgrades to `disk_exhaustion` (`0.85` confidence, `incident`) when `--playbooks examples/extra_playbooks` is passed.

---

## 6. Security Controls & Operational Guardrails

- **Strict read-only enforcement:** `ToolRegistry` uses an explicit allow-list (unknown tools like `delete_pod` are denied and logged as `policy_denied` in the trace). Files open with mode `"r"`, paths are jailed inside `store.root`, and SQLite opens with `?mode=ro` plus `PRAGMA query_only = ON`.
- **SQL guard:** `validate_readonly_sql()` rejects multiple statements, anything not starting with `SELECT`/`WITH`, and mutating/admin keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `PRAGMA`, etc.).
- **Secret & PII redaction:** Every tool result passes through `security.sanitize()` before entering state, traces, LLM prompts, or output files — masking private keys, Stripe/AWS/Google keys, JWTs, bearer tokens, key-value secrets, and email addresses. `write_outputs()` runs a final defence-in-depth `redact()` pass before writing disk files. Across all 10 scenarios (including Scenarios 2 and 6 containing synthetic API keys and JWTs), **0 secrets leaked**.
- **Prompt-injection defence:** `sanitize()` detects instruction overrides, role hijacks, AI-directed notes, shell/SQL exec attempts, destructive requests, exfiltration attempts, and chat-template tokens. Matched lines are truncated at the injection marker (`[INSTRUCTION-LIKE TEXT REMOVED]`), flagged in `diagnosis.security_findings` and `trace.jsonl`, and quoted separately as data. When the LLM is enabled, evidence is wrapped in `<untrusted_evidence>` tags and passed through `neutralize_for_llm()`.
- **Anti-hallucination check:** `llm_assist.py` validates every evidence ID returned by the LLM against the tool results retrieved in that step; fabricated IDs (e.g., `E999`) are dropped.

---

## 7. Technical Limitations & Assumptions

- **Simulated backend:** `simlab` emulates an enterprise GCP-like analytics stack (`ShopStream`) locally for deterministic evaluation. Live deployments replace `EvidenceStore` readers with read-only cloud/API connectors (a legacy Kubernetes read-only prototype remains in `src/`).
- **Heuristic confidence:** Reflects structural evidence completeness and consistency, not calibrated posterior probability.
- **Pattern-based redaction/injection detection:** Mitigates common leaks and attacks; obfuscated/encoded payloads require layered gateway controls in production.
- **Clock & log assumptions:** UTC timestamps are assumed synchronised across components, and change records are assumed present within the look-back window (default 24h, widened to 72h).
- **No auto-remediation:** Human approval records intent only; operators apply changes via standard CI/CD and change management.
