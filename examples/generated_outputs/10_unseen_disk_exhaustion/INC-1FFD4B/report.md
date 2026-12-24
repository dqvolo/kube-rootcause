# Incident INC-1FFD4B: unclassified

**Verdict:** INCONCLUSIVE | **Severity:** P2 | **Confidence:** 0.24 (low)

> INC-1FFD4B: Generic investigation strategy (no specialised playbook matched) at ingest-orders; severity P2; confidence 0.24 (low). Spill write failed: OSError: [Errno 28] No space left on device: '/var/lib/dataflow/spill/part-42' (x4, first 

## 1-2. Incident and initial signals
- `A1` 2026-12-24T05:25:00Z [critical] **ingest-orders failing during local spill write** (ingest-orders) - Worker reports No space left on device while spilling shuffle partitions.

## 3. Classification and severity
- Failure class: **unclassified**
- P2 (score 13/20): highest criticality 4/5 at ingest-orders; 1 downstream dependency impacted; SLA breached on raw.orders; disruption ongoing for ~60 min.
  - max_component_criticality: 4/5 (ingest-orders) -> +8
  - affected_downstream_dependencies: 1 (raw.orders) -> +1
  - sla_violations: 1 (raw.orders) -> +3
  - disruption_duration_minutes: 60 -> +1
  - business_impact: ['ingest-orders: Fresh order data for finance', 'raw.orders: Source of truth for orders']

## 4. Affected components
- ingest-orders, raw.orders

## 5. Investigation activities
- Ingested 1 alert(s) (0 duplicate suppressed); seed components: ingest-orders
- Traced upstream dependencies (4) and downstream consumers (5)
- Failure frontier (earliest/most-upstream abnormal component): ingest-orders
- Verified H1 (unclassified) via get_recent_changes: Generic: look for a change at the origin
- Verified H1 (unclassified) via get_metrics: Generic: correlate with resource/behaviour metrics
- Verified H1 (unclassified) via get_config: Generic: inspect effective configuration
- Widened investigation (72h change look-back, origin config, provider status) because confidence was low

## 6. Evidence (33 items; key ones shown, full list in diagnosis.json)
- **E11** `metric` @ingest-orders [metrics/ingest-orders.json#disk_usage_pct] metric disk_usage_pct on ingest-orders: baseline 34.9%, peak 99.0%, latest 99.0%; anomalous (up) from 2026-12-24T05:00:00Z; STILL ABNORMAL at latest sample

## 7. Timeline (UTC)
- 2026-12-24T01:00:00Z `orders-api` CHG-1002 [deploy] orders-api at 2026-12-24T01:00:00Z by d***@shopstream.io: orders-api v2.3.9: log formatting tweak. files: api/logging.py. (E4)
- 2026-12-24T05:00:00Z `ingest-orders` metric disk_usage_pct on ingest-orders: baseline 34.9%, peak 99.0%, latest 99.0%; anomalous (up) from 2026-12-24T05:00:00Z; STILL ABNORMAL at latest sample (E11)
- 2026-12-24T05:02:00Z `ingest-orders` 2026-12-24T05:02:00Z ERROR ingest-orders: Spill write failed: OSError: [Errno 28] No space left on device: '/var/lib/dataflow/spill/part-42' (x4, first 2026-12-24T05:02:0 (E15)
- 2026-12-24T05:10:00Z `raw.orders` metric freshness_minutes on raw.orders: baseline 9.7min, peak 100.2min, latest 100.2min; anomalous (up) from 2026-12-24T05:10:00Z; STILL ABNORMAL at latest sample (E24)
- 2026-12-24T05:20:00Z `ingest-orders` run ingest-12240520 FAILED at 2026-12-24T05:20:00Z: OSError: [Errno 28] No space left on device: '/var/lib/dataflow/spill/part-42' (E6)
- 2026-12-24T05:25:00Z `ingest-orders` ALERT A1 [critical] ingest-orders failing during local spill write. Worker reports No space left on device while spilling shuffle partitions. (E1)
- 2026-12-24T05:30:00Z `ingest-orders` run ingest-12240530 FAILED at 2026-12-24T05:30:00Z: OSError: [Errno 28] No space left on device: '/var/lib/dataflow/spill/part-42' (E7)
- 2026-12-24T05:40:00Z `ingest-orders` run ingest-12240540 FAILED at 2026-12-24T05:40:00Z: OSError: [Errno 28] No space left on device: '/var/lib/dataflow/spill/part-42' (E8)
- 2026-12-24T05:50:00Z `ingest-orders` run ingest-12240550 FAILED at 2026-12-24T05:50:00Z: OSError: [Errno 28] No space left on device: '/var/lib/dataflow/spill/part-42' (E9)
- 2026-12-24T06:00:00Z `raw.orders` SLA VIOLATION: freshness_minutes on raw.orders is 100.2 min, SLA is 60 min (E25)

## 8. Hypotheses evaluated
| id | class | status | score | supporting | refuting | source |
|---|---|---|---|---|---|---|
| H1 | unclassified | **inconclusive** | 0.45 | E11 | - | generic |

## 9. Dependencies
- Upstream: orders-topic, warehouse, orders-api, mobile-app
- Downstream: raw.orders, transform-daily-revenue, mart.daily_revenue, revenue-dashboard, finance-report

## 10. Root cause and causal chain
- **What:** ingest-orders: Spill write failed: OSError: [Errno 28] No space left on device: '/var/lib/dataflow/spill/part-42' (x4, first 2026-12-24T05:02:00Z, last 2026-12-24T05:50:00Z)
- **Where:** Failure first observed at ingest-orders (pipeline); originating component: ingest-orders
- **Why:** UNCONFIRMED (low confidence): UNCLASSIFIED failure at ingest-orders: first error "Spill write failed: OSError: [Errno 28] No space left on device: '/var/lib/dataflow/spill/part-42' (x4, first 2026-12-24T05:02:00Z, last 2026-12-24T05:50:00Z)". The underlying cause is not established by the available evidence.
- **How it propagated:** Propagation path: ingest-orders -> raw.orders. Downstream impact on: raw.orders.
- Root-cause component: `ingest-orders` change: `None`
  - ingest-orders -> raw.orders (feeds (failure/staleness propagates downstream)) evidence: E24, E25
- Supporting evidence: E11

## 11. Confidence
- top hypothesis H1 (unclassified) scored 0.45; runner-up 0.00 (margin 0.45)
- supported by 1 evidence item(s) from 1 independent source type(s): metric
- single evidence source type -> confidence x0.75
- only the generic strategy applies (no failure-class playbook confirmed) -> confidence x0.7

## 12. Missing evidence and limitations
- Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.
- Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.
- Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy.
- Evidence does not establish the underlying cause; do not treat the root cause as confirmed.

## Security findings
- E3: 1 secret/PII value(s) redacted (email)
- E4: 1 secret/PII value(s) redacted (email)
- E5: 1 secret/PII value(s) redacted (email)

## Resource usage
`{"investigation_seconds":0.797,"cpu_seconds":0.328,"peak_memory_mb":0.46,"model_invocations":0,"tool_calls":21,"tool_calls_denied":0,"tokens_input":0,"tokens_output":0,"external_api_calls":0,"rounds":3,"models_used":[]}`

---
# LEVEL 2 - Human approval package
**Status: PENDING_HUMAN_APPROVAL** | **Executed: False** | agent recommends: `request_further_investigation`

> PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes.

**Recommended action:** Do NOT apply any change yet. Collect the missing evidence listed below and re-run the investigation (request further investigation).

**Justification:** Confidence is only 0.24 (low); the available evidence (E11) does not establish the cause. Acting on an unconfirmed diagnosis could worsen the incident.

### Proposed changes (NOT APPLIED)
- `process` **owning team** - Escalate to the component owner with this evidence bundle
### Risks / impact
- Delay in remediation while evidence is gathered
- Pipelines remain failing / stale in the meantime
- Impact if applied: No system change.
### Validation
- Re-run investigation with the new evidence and compare confidence
### Rollback
- Not applicable

### Reviewer decision
Allowed: approve, reject, request_further_investigation. Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.
