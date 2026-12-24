# Incident INC-3DCEFA: cloud service degradation

**Verdict:** INCIDENT | **Severity:** P2 | **Confidence:** 0.95 (high)

> INC-3DCEFA: Cloud / managed service degradation at warehouse; severity P2; confidence 0.95 (high). 503 Service Unavailable: backendError in us-central1 (x4, first 2026-12-24T04:52:00Z, last 2026-12-24T05:48:00

## 1-2. Incident and initial signals
- `A1` 2026-12-24T05:25:00Z [critical] **ingest-orders failing with 503 errors** (ingest-orders) - Multiple load jobs to warehouse are failing with 503 Service Unavailable.
- `A2` 2026-12-24T05:30:00Z [critical] **transform-daily-revenue failing with 503 errors** (transform-daily-revenue) - Airflow DAG queries against warehouse returned 503 UNAVAILABLE.

## 3. Classification and severity
- Failure class: **cloud_service_degradation**
- P2 (score 15/20): highest criticality 5/5 at warehouse; 4 downstream dependencies impacted; no SLA breach observed; disruption ongoing for ~68 min.
  - max_component_criticality: 5/5 (warehouse) -> +10
  - affected_downstream_dependencies: 4 (ingest-orders, transform-daily-revenue, ingest-payments, mart.daily_revenue) -> +4
  - sla_violations: 0 -> +0
  - disruption_duration_minutes: 68 -> +1
  - business_impact: ['warehouse: All analytics and reporting', 'ingest-orders: Fresh order data for finance', 'transform-daily-revenue: Builds the revenue mart used for finance close']

## 4. Affected components
- ingest-orders, transform-daily-revenue, warehouse, ingest-payments, mart.daily_revenue

## 5. Investigation activities
- Ingested 2 alert(s) (0 duplicate suppressed); seed components: ingest-orders, transform-daily-revenue
- Traced upstream dependencies (8) and downstream consumers (4)
- Failure frontier (earliest/most-upstream abnormal component): warehouse
- Verified H2 (unclassified) via get_recent_changes: Generic: look for a change at the origin
- Verified H2 (unclassified) via get_metrics: Generic: correlate with resource/behaviour metrics
- Verified H2 (unclassified) via get_config: Generic: inspect effective configuration
- Verified H1 (cloud_service_degradation) via get_service_health: Does the provider report an incident for this service?
- Verified H1 (cloud_service_degradation) via get_recent_changes: A local change would be an alternative explanation

## 6. Evidence (50 items; key ones shown, full list in diagnosis.json)
- **E1** `alert` @ingest-orders [alert:A1] ALERT A1 [critical] ingest-orders failing with 503 errors. Multiple load jobs to warehouse are failing with 503 Service Unavailable.
- **E2** `alert` @transform-daily-revenue [alert:A2] ALERT A2 [critical] transform-daily-revenue failing with 503 errors. Airflow DAG queries against warehouse returned 503 UNAVAILABLE.
- **E8** `run` @ingest-orders [runs/ingest-orders.json] run ingest-12240525 FAILED at 2026-12-24T05:25:00Z: 503 Service Unavailable: backendError in us-central1
- **E9** `run` @ingest-orders [runs/ingest-orders.json] run ingest-12240535 FAILED at 2026-12-24T05:35:00Z: 503 Service Unavailable: backendError in us-central1
- **E10** `run` @ingest-orders [runs/ingest-orders.json] run ingest-12240545 FAILED at 2026-12-24T05:45:00Z: 503 Service Unavailable: backendError in us-central1
- **E11** `run` @ingest-orders [runs/ingest-orders.json] run ingest-12240555 FAILED at 2026-12-24T05:55:00Z: 503 Service Unavailable: backendError in us-central1
- **E14** `log` @ingest-orders [logs/ingest-orders.log:15] 2026-12-24T05:05:00Z ERROR ingest-orders: Warehouse write/query failed: 503 Service Unavailable: backendError in us-central1
- **E15** `run` @transform-daily-revenue [runs/transform-daily-revenue.json] run transf-12240500 FAILED at 2026-12-24T05:00:00Z: 503 Service Unavailable: backendError in us-central1
- **E16** `run` @transform-daily-revenue [runs/transform-daily-revenue.json] run transf-12240530 FAILED at 2026-12-24T05:30:00Z: 503 Service Unavailable: backendError in us-central1
- **E21** `log` @transform-daily-revenue [logs/transform-daily-revenue.log:20] 2026-12-24T05:05:00Z ERROR transform-daily-revenue: Warehouse write/query failed: 503 Service Unavailable: backendError in us-central1
- **E27** `log` @warehouse [logs/warehouse.log:23] 2026-12-24T04:52:00Z ERROR warehouse: 503 Service Unavailable: backendError in us-central1 (x4, first 2026-12-24T04:52:00Z, last 2026-12-24T05:48:00Z)
- **E34** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240525 FAILED at 2026-12-24T05:25:00Z: 503 Service Unavailable: backendError in us-central1
- **E35** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240535 FAILED at 2026-12-24T05:35:00Z: 503 Service Unavailable: backendError in us-central1
- **E36** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240545 FAILED at 2026-12-24T05:45:00Z: 503 Service Unavailable: backendError in us-central1

## 7. Timeline (UTC)
- 2026-12-24T04:50:00Z `warehouse` provider status: warehouse degraded since 2026-12-24T04:50:00Z - Elevated 503 UNAVAILABLE errors in us-central1 (ongoing) (E49)
- 2026-12-24T04:52:00Z `warehouse` 2026-12-24T04:52:00Z ERROR warehouse: 503 Service Unavailable: backendError in us-central1 (x4, first 2026-12-24T04:52:00Z, last 2026-12-24T05:48:00Z) (E27)
- 2026-12-24T04:55:00Z `warehouse` metric error_rate_pct on warehouse: baseline 0.2%, peak 45.0%, latest 45.0%; anomalous (up) from 2026-12-24T04:55:00Z; STILL ABNORMAL at latest sample (E24)
- 2026-12-24T04:55:00Z `warehouse` metric query_latency_p95_s on warehouse: baseline 1.5s, peak 18.0s, latest 18.0s; anomalous (up) from 2026-12-24T04:55:00Z; STILL ABNORMAL at latest sample (E25)
- 2026-12-24T05:00:00Z `transform-daily-revenue` run transf-12240500 FAILED at 2026-12-24T05:00:00Z: 503 Service Unavailable: backendError in us-central1 (E15)
- 2026-12-24T05:05:00Z `ingest-orders` 2026-12-24T05:05:00Z ERROR ingest-orders: Warehouse write/query failed: 503 Service Unavailable: backendError in us-central1 (E14)
- 2026-12-24T05:05:00Z `transform-daily-revenue` 2026-12-24T05:05:00Z ERROR transform-daily-revenue: Warehouse write/query failed: 503 Service Unavailable: backendError in us-central1 (E21)
- 2026-12-24T05:05:00Z `ingest-payments` 2026-12-24T05:05:00Z ERROR ingest-payments: Warehouse write/query failed: 503 Service Unavailable: backendError in us-central1 (E42)
- 2026-12-24T05:10:00Z `mart.daily_revenue` metric freshness_minutes on mart.daily_revenue: baseline 14.8min, peak 105.6min, latest 105.6min; anomalous (up) from 2026-12-24T05:10:00Z; STILL ABNORMAL at latest sampl (E44)
- 2026-12-24T05:25:00Z `ingest-orders` ALERT A1 [critical] ingest-orders failing with 503 errors. Multiple load jobs to warehouse are failing with 503 Service Unavailable. (E1)
- 2026-12-24T05:25:00Z `ingest-orders` run ingest-12240525 FAILED at 2026-12-24T05:25:00Z: 503 Service Unavailable: backendError in us-central1 (E8)
- 2026-12-24T05:30:00Z `transform-daily-revenue` ALERT A2 [critical] transform-daily-revenue failing with 503 errors. Airflow DAG queries against warehouse returned 503 UNAVAILABLE. (E2)
- 2026-12-24T05:30:00Z `transform-daily-revenue` run transf-12240530 FAILED at 2026-12-24T05:30:00Z: 503 Service Unavailable: backendError in us-central1 (E16)
- 2026-12-24T05:35:00Z `ingest-orders` run ingest-12240535 FAILED at 2026-12-24T05:35:00Z: 503 Service Unavailable: backendError in us-central1 (E9)
- 2026-12-24T05:45:00Z `ingest-orders` run ingest-12240545 FAILED at 2026-12-24T05:45:00Z: 503 Service Unavailable: backendError in us-central1 (E10)
- 2026-12-24T05:55:00Z `ingest-orders` run ingest-12240555 FAILED at 2026-12-24T05:55:00Z: 503 Service Unavailable: backendError in us-central1 (E11)

## 8. Hypotheses evaluated
| id | class | status | score | supporting | refuting | source |
|---|---|---|---|---|---|---|
| H1 | cloud_service_degradation | **supported** | 1.00 | E1, E2, E8, E9, E10, E11 | - | playbook |
| H2 | unclassified | **rejected** | 0.14 | E24 | - | generic |

## 9. Dependencies
- Upstream: none
- Downstream: ingest-orders, ingest-payments, transform-daily-revenue, raw.orders, raw.payments, mart.daily_revenue, revenue-dashboard, finance-report

## 10. Root cause and causal chain
- **What:** warehouse: 503 Service Unavailable: backendError in us-central1 (x4, first 2026-12-24T04:52:00Z, last 2026-12-24T05:48:00Z)
- **Where:** Failure first observed at warehouse (platform); originating component: warehouse
- **Why:** The managed service warehouse is degraded (provider status: warehouse degraded since 2026-12-24T04:50:00Z - Elevated 503 UNAVAILABLE errors in us-central1 (ongoing)); dependants fail with 503/UNAVAILABLE and no local change correlates.
- **How it propagated:** Propagation path: warehouse -> ingest-orders -> transform-daily-revenue. Downstream impact on: ingest-orders, transform-daily-revenue, ingest-payments, mart.daily_revenue.
- Root-cause component: `warehouse` change: `None`
  - warehouse -> ingest-orders (feeds (failure/staleness propagates downstream)) evidence: E8, E9
  - warehouse -> transform-daily-revenue (feeds (failure/staleness propagates downstream)) evidence: E15, E16
- Supporting evidence: E1, E2, E8, E9, E10, E11, E14, E15, E16, E21, E27, E34, E35, E36, E37, E42, E49, E50

## 11. Confidence
- top hypothesis H1 (cloud_service_degradation) scored 1.00; runner-up 0.14 (margin 0.86)
- supported by 18 evidence item(s) from 5 independent source type(s): alert, change, health, log, run

## 12. Missing evidence and limitations
- Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.
- Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.
- Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy.

## Security findings
- E5: 1 secret/PII value(s) redacted (email)
- E6: 1 secret/PII value(s) redacted (email)
- E7: 1 secret/PII value(s) redacted (email)

## Resource usage
`{"investigation_seconds":0.835,"cpu_seconds":0.328,"peak_memory_mb":0.61,"model_invocations":0,"tool_calls":29,"tool_calls_denied":0,"tokens_input":0,"tokens_output":0,"external_api_calls":0,"rounds":1,"models_used":[]}`

---
# LEVEL 2 - Human approval package
**Status: PENDING_HUMAN_APPROVAL** | **Executed: False** | agent recommends: `approve`

> PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes.

**Recommended action:** Monitor the provider incident; do not change platform code. Pause/retry pipelines and backfill after recovery

**Justification:** The managed service warehouse is degraded (provider status: warehouse degraded since 2026-12-24T04:50:00Z - Elevated 503 UNAVAILABLE errors in us-central1 (ongoing)); dependants fail with 503/UNAVAILABLE and no local change correlates. Supported by evidence E1, E2, E8, E9, E10, E11, E14, E15. This is the smallest change that removes the cause rather than the symptom.

### Proposed changes (NOT APPLIED)
- `process` **warehouse** - No platform change. Track the provider incident, pause non-critical backfills, re-run failed jobs after recovery
### Risks / impact
- Prolonged outage may breach reporting SLAs - notify finance stakeholders
- Backfill load right after recovery can re-trigger throttling
- Impact if applied: No platform change required; ingestion and transforms catch up automatically after recovery.
### Validation
- Provider status shows resolved
- Re-run failed runs and confirm success
- Verify freshness metrics recover
### Rollback
- Not applicable - no change is applied

### Reviewer decision
Allowed: approve, reject, request_further_investigation. Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.
