# Input & Output Schema Reference

Schema version: `1.0` (defined as Pydantic models in [`k8s_copilot/schemas.py`](../k8s_copilot/schemas.py)).

---

## 1. Supported Input Formats

### A. Structured Alert JSON (`alerts.json` or `--alerts <file>`)
Accepts either `{"alerts": [...]}` or a JSON array `[...]`. Supports both k8s-copilot's native format and Alertmanager-style objects (`labels` / `annotations` / `startsAt` / `fingerprint`).

```json
{
  "alerts": [
    {
      "id": "A1",
      "ts": "2026-12-24T05:10:00Z",
      "component": "revenue-dashboard",
      "title": "Revenue dashboard data is stale",
      "description": "revenue-dashboard freshness exceeded the 60-minute SLA.",
      "severity_hint": "critical",
      "source": "cloud-monitoring",
      "labels": {}
    }
  ]
}
```
If `component` is omitted, k8s-copilot infers it from `title`/`description` using topology names and aliases.

### B. Free-Text Incident Description (`--text "..."` or API `text`)
Converted into an `Alert` (`id="TXT-1"`, `source="free-text"`). k8s-copilot never diagnoses from the text alone; it triggers the full read-only evidence collection workflow.

### C. Scheduled Monitoring Scan (`python -m k8s_copilot scan --env <env>`)
Scans every component's runs, metrics, and logs and emits `Alert` objects for detected anomalies.

### D. FastAPI Webhook (`POST /investigate`)
```json
{
  "env_dir": "examples/scenarios/01_schema_change",
  "alerts": null,
  "text": "",
  "guidance": "",
  "llm_mode": "none",
  "playbook_dirs": [],
  "max_rounds": 4,
  "out_dir": "outputs"
}
```

---

## 2. Level 1 Output: `Diagnosis` (`diagnosis.json`)

Maps directly to FAQ Q59 (items 1–12):

| Field | Type | Description |
|---|---|---|
| `schema_version` | `str` | `"1.0"` |
| `incident_id` | `str` | Stable hash ID (`INC-XXXXXX`) |
| `summary` | `str` | One-line incident summary |
| `initial_signals` | `list[Alert]` | Deduplicated triggering alerts |
| `duplicate_alerts_suppressed` | `list[str]` | IDs of suppressed duplicate alerts |
| `verdict` | `"incident" \| "false_alarm" \| "inconclusive"` | Detection decision |
| `failure_class` | `str` | e.g., `schema_change`, `authentication_permission`, `false_alarm`, `unclassified` |
| `severity` | `Severity` | `level` (`P1`–`P4`/`NONE`), `score`, `factors`, `justification` |
| `affected_components` | `list[str]` | Impacted components |
| `investigation_activities` | `list[str]` | Ordered summary of actions taken |
| `evidence` | `list[Evidence]` | Sanitized evidence items (`E1`, `E2`, ...) with `tool`, `args`, `kind`, `component`, `ts`, `text`, `source_ref`, `facts`, `suspicious` |
| `timeline` | `list[TimelineEvent]` | Chronological UTC events linked to evidence IDs |
| `hypotheses` | `list[Hypothesis]` | All evaluated hypotheses with `status`, `score`, `supporting`, `refuting`, `linked_change`, `source`, `history` |
| `upstream_dependencies` | `list[str]` | Upstream components of the failure origin |
| `downstream_dependencies` | `list[str]` | Downstream blast-radius components |
| `root_cause`, `root_cause_component`, `root_cause_change` | `str \| null` | Primary root cause, origin component, and linked change ID |
| `what_went_wrong`, `where_it_failed`, `why_it_failed`, `how_it_propagated` | `str` | Explicit Q42 causal explanation fields |
| `causal_chain` | `list[CausalLink]` | Directed propagation links with supporting evidence IDs |
| `supporting_evidence_ids` | `list[str]` | Evidence IDs supporting the conclusion |
| `confidence` | `float` | `0.0` to `0.95` |
| `confidence_label` | `"high" \| "medium" \| "low"` | Qualitative bucket (`>=0.75`, `>=0.50`, `<0.50`) |
| `confidence_rationale` | `list[str]` | Step-by-step explanation of how confidence was computed |
| `missing_evidence` | `list[str]` | Unavailable sources encountered during investigation |
| `limitations`, `assumptions` | `list[str]` | Honest scope boundaries |
| `security_findings` | `list[str]` | Redactions and prompt-injection detections |
| `executive_summary` | `str` | Optional LLM summary (empty in offline mode) |
| `usage` | `Usage` | `investigation_seconds`, `cpu_seconds`, `peak_memory_mb`, `model_invocations`, `tool_calls`, `tool_calls_denied`, `tokens_input`, `tokens_output`, `external_api_calls`, `rounds`, `models_used` |

---

## 3. Level 2 Output: `ApprovalPackage` (`approval_package.json`)

Maps directly to FAQ Q60 / Q62:

| Field | Type | Description |
|---|---|---|
| `schema_version` | `str` | `"1.0"` |
| `package_id` | `str` | `PKG-<incident_id>` |
| `incident_id` | `str` | Matching Level 1 incident ID |
| `status` | `enum` | `PENDING_HUMAN_APPROVAL` \| `APPROVED` \| `REJECTED` \| `FURTHER_INVESTIGATION_REQUESTED` |
| `executed` | `false` | Literal `false` enforced by Pydantic — never executed |
| `execution_notice` | `str` | Explicit notice that no change has been applied |
| `diagnosis_summary` | `object` | Key Level 1 fields + `agent_recommended_decision` |
| `remediation` | `Remediation` | `action`, `strategy`, `target_components`, `justification`, `proposed_changes` (each with `applied: false` and optional unified `diff`), `risks`, `impact_if_applied`, `validation`, `rollback`, `executed: false`, `notice` |
| `allowed_decisions` | `list[str]` | `["approve", "reject", "request_further_investigation"]` |
| `decision` | `ApprovalDecision \| null` | Populated only after human review (`decision`, `reviewer`, `note`, `decided_at`) |
