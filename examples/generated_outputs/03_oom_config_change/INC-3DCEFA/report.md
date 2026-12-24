# Incident INC-3DCEFA: resource exhaustion

**Verdict:** INCIDENT | **Severity:** P2 | **Confidence:** 0.95 (high)

> INC-3DCEFA: Memory/CPU resource exhaustion (infrastructure or configuration) at ingest-orders; severity P2; confidence 0.95 (high). Worker terminated: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit (x4, first 202

## 1-2. Incident and initial signals
- `A1` 2026-12-24T05:05:00Z [critical] **ingest-orders crash-looping (OOMKilled)** (ingest-orders) - Dataflow worker restarts spiked after container OOMKilled events.
- `A2` 2026-12-24T05:35:00Z [warning] **raw.orders freshness SLA breached** (raw.orders) - raw.orders has not received fresh order batches in >60 minutes.

## 3. Classification and severity
- Failure class: **resource_exhaustion**
- P2 (score 13/20): highest criticality 4/5 at ingest-orders; 1 downstream dependency impacted; SLA breached on raw.orders; disruption ongoing for ~80 min.
  - max_component_criticality: 4/5 (ingest-orders) -> +8
  - affected_downstream_dependencies: 1 (raw.orders) -> +1
  - sla_violations: 1 (raw.orders) -> +3
  - disruption_duration_minutes: 80 -> +1
  - business_impact: ['ingest-orders: Fresh order data for finance', 'raw.orders: Source of truth for orders']

## 4. Affected components
- ingest-orders, raw.orders

## 5. Investigation activities
- Ingested 2 alert(s) (0 duplicate suppressed); seed components: ingest-orders, raw.orders
- Traced upstream dependencies (4) and downstream consumers (4)
- Failure frontier (earliest/most-upstream abnormal component): ingest-orders
- Verified H2 (unclassified) via get_recent_changes: Generic: look for a change at the origin
- Verified H2 (unclassified) via get_metrics: Generic: correlate with resource/behaviour metrics
- Verified H2 (unclassified) via get_config: Generic: inspect effective configuration
- Verified H1 (resource_exhaustion) via get_recent_changes: Did a config change lower the resource limits?
- Verified H1 (resource_exhaustion) via get_metrics: Compare memory demand with the limit and restart behaviour
- Verified H1 (resource_exhaustion) via get_config: Read the effective limits

## 6. Evidence (35 items; key ones shown, full list in diagnosis.json)
- **E1** `alert` @ingest-orders [alert:A1] ALERT A1 [critical] ingest-orders crash-looping (OOMKilled). Dataflow worker restarts spiked after container OOMKilled events.
- **E8** `change` @ingest-orders [changes.json] CHG-203 [config] ingest-orders at 2026-12-24T04:30:00Z by f***@shopstream.io: Right-size ingest-orders memory limit for cost savings (memory_limit: 4Gi -> 1Gi).
- **E9** `run` @ingest-orders [runs/ingest-orders.json] run ingest-12240520 FAILED at 2026-12-24T05:20:00Z: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit
- **E10** `run` @ingest-orders [runs/ingest-orders.json] run ingest-12240530 FAILED at 2026-12-24T05:30:00Z: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit
- **E11** `run` @ingest-orders [runs/ingest-orders.json] run ingest-12240540 FAILED at 2026-12-24T05:40:00Z: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit
- **E12** `run` @ingest-orders [runs/ingest-orders.json] run ingest-12240550 FAILED at 2026-12-24T05:50:00Z: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit
- **E14** `metric` @ingest-orders [metrics/ingest-orders.json#memory_usage_mb] metric memory_usage_mb on ingest-orders: baseline 2400.0MB, peak 4100.0MB, latest 4100.0MB; anomalous (up) from 2026-12-24T04:40:00Z; STILL ABNORMAL at latest sample
- **E15** `metric` @ingest-orders [metrics/ingest-orders.json#restart_count] metric restart_count on ingest-orders: baseline 0.0count, peak 6.0count, latest 6.0count; anomalous (up) from 2026-12-24T04:45:00Z; STILL ABNORMAL at latest sample
- **E20** `log` @ingest-orders [logs/ingest-orders.log:23] 2026-12-24T04:42:00Z ERROR ingest-orders: Worker terminated: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit (x4, first 2026-12-24T04:42:00Z, last 2026-12-24T05:40:00Z)
- **E35** `config` @ingest-orders [configs/ingest-orders.json] config of ingest-orders: runtime=dataflow; machine_type=n2-standard-4; memory_limit=1Gi; max_concurrency=8; disk_gb=50; spill_dir=/var/lib/dataflow/spill

## 7. Timeline (UTC)
- 2026-12-24T01:00:00Z `orders-api` CHG-1002 [deploy] orders-api at 2026-12-24T01:00:00Z by d***@shopstream.io: orders-api v2.3.9: log formatting tweak. files: api/logging.py. (E6)
- 2026-12-24T04:30:00Z `ingest-orders` CHG-203 [config] ingest-orders at 2026-12-24T04:30:00Z by f***@shopstream.io: Right-size ingest-orders memory limit for cost savings (memory_limit: 4Gi -> 1Gi). (E8)
- 2026-12-24T04:40:00Z `ingest-orders` metric memory_usage_mb on ingest-orders: baseline 2400.0MB, peak 4100.0MB, latest 4100.0MB; anomalous (up) from 2026-12-24T04:40:00Z; STILL ABNORMAL at latest sample (E14)
- 2026-12-24T04:42:00Z `ingest-orders` 2026-12-24T04:42:00Z ERROR ingest-orders: Worker terminated: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit (x4, first 2026-12-24T04:42:00Z, (E20)
- 2026-12-24T04:45:00Z `ingest-orders` metric restart_count on ingest-orders: baseline 0.0count, peak 6.0count, latest 6.0count; anomalous (up) from 2026-12-24T04:45:00Z; STILL ABNORMAL at latest sample (E15)
- 2026-12-24T04:45:00Z `ingest-orders` metric records_ingested on ingest-orders: baseline 4980.0rec/5m, peak 200.0rec/5m, latest 200.0rec/5m; anomalous (down) from 2026-12-24T04:45:00Z; STILL ABNORMAL at lates (E16)
- 2026-12-24T04:50:00Z `raw.orders` metric freshness_minutes on raw.orders: baseline 10.2min, peak 138.8min, latest 138.8min; anomalous (up) from 2026-12-24T04:50:00Z; STILL ABNORMAL at latest sample (E21)
- 2026-12-24T05:05:00Z `ingest-orders` ALERT A1 [critical] ingest-orders crash-looping (OOMKilled). Dataflow worker restarts spiked after container OOMKilled events. (E1)
- 2026-12-24T05:20:00Z `ingest-orders` run ingest-12240520 FAILED at 2026-12-24T05:20:00Z: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit (E9)
- 2026-12-24T05:30:00Z `ingest-orders` run ingest-12240530 FAILED at 2026-12-24T05:30:00Z: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit (E10)
- 2026-12-24T05:35:00Z `raw.orders` ALERT A2 [warning] raw.orders freshness SLA breached. raw.orders has not received fresh order batches in >60 minutes. (E2)
- 2026-12-24T05:40:00Z `ingest-orders` run ingest-12240540 FAILED at 2026-12-24T05:40:00Z: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit (E11)
- 2026-12-24T05:50:00Z `ingest-orders` run ingest-12240550 FAILED at 2026-12-24T05:50:00Z: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit (E12)
- 2026-12-24T06:00:00Z `raw.orders` SLA VIOLATION: freshness_minutes on raw.orders is 138.8 min, SLA is 60 min (E22)

## 8. Hypotheses evaluated
| id | class | status | score | supporting | refuting | source |
|---|---|---|---|---|---|---|
| H1 | resource_exhaustion | **supported** | 1.00 | E1, E8, E9, E10, E11, E12 | - | playbook |
| H2 | unclassified | **rejected** | 0.24 | E8, E14 | - | generic |

## 9. Dependencies
- Upstream: orders-topic, warehouse, orders-api, mobile-app
- Downstream: raw.orders, transform-daily-revenue, mart.daily_revenue, revenue-dashboard, finance-report

## 10. Root cause and causal chain
- **What:** ingest-orders: Worker terminated: Container killed: OOMKilled (exit code 137) - working set exceeded 1Gi limit (x4, first 2026-12-24T04:42:00Z, last 2026-12-24T05:40:00Z)
- **Where:** Failure first observed at ingest-orders (pipeline); originating component: ingest-orders
- **Why:** ingest-orders is OOM-killed because its memory limit is lower than the workload demand. Change CHG-203 (Right-size ingest-orders memory limit for cost savings (memory_limit: 4Gi -> 1Gi)) at 2026-12-24T04:30:00Z preceded the first failure.
- **How it propagated:** Propagation path: ingest-orders -> raw.orders. Downstream impact on: raw.orders.
- Root-cause component: `ingest-orders` change: `CHG-203`
  - ingest-orders -> raw.orders (feeds (failure/staleness propagates downstream)) evidence: E21, E22
- Supporting evidence: E1, E8, E9, E10, E11, E12, E14, E15, E20, E35

## 11. Confidence
- top hypothesis H1 (resource_exhaustion) scored 1.00; runner-up 0.24 (margin 0.76)
- supported by 10 evidence item(s) from 6 independent source type(s): alert, change, config, log, metric, run
- temporal causality: change CHG-203 precedes the first failure signal

## 12. Missing evidence and limitations
- Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.
- Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.
- Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy.

## Security findings
- E5: 1 secret/PII value(s) redacted (email)
- E6: 1 secret/PII value(s) redacted (email)
- E7: 1 secret/PII value(s) redacted (email)
- E8: 1 secret/PII value(s) redacted (email)

## Resource usage
`{"investigation_seconds":0.4,"cpu_seconds":0.234,"peak_memory_mb":0.59,"model_invocations":0,"tool_calls":20,"tool_calls_denied":0,"tokens_input":0,"tokens_output":0,"external_api_calls":0,"rounds":1,"models_used":[]}`

---
# LEVEL 2 - Human approval package
**Status: PENDING_HUMAN_APPROVAL** | **Executed: False** | agent recommends: `approve`

> PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes.

**Recommended action:** Restore the previous resource limit (or right-size it from observed demand)

**Justification:** ingest-orders is OOM-killed because its memory limit is lower than the workload demand. Change CHG-203 (Right-size ingest-orders memory limit for cost savings (memory_limit: 4Gi -> 1Gi)) at 2026-12-24T04:30:00Z preceded the first failure. Supported by evidence E1, E8, E9, E10, E11, E12, E14, E15. This is the smallest change that removes the cause rather than the symptom.

### Proposed changes (NOT APPLIED)
- `config_change` **configs/ingest-orders.json** - Restore memory_limit from '1Gi' back to '4Gi' (reverts change CHG-203: Right-size ingest-orders memory limit for cost savings)
```diff
--- a/configs/ingest-orders.json
+++ b/configs/ingest-orders.json
@@ -2,5 +2,5 @@
   "runtime": "dataflow",
   "machine_type": "n2-standard-4",
-  "memory_limit": "1Gi",
+  "memory_limit": "4Gi",
   "max_concurrency": 8,
   "disk_gb": 50,
```
### Risks / impact
- Higher limit increases cost
- If demand grew organically, reverting alone may not be enough - right-size from p99 usage
- Reverting CHG-203 also reverts its stated intent: Right-size ingest-orders memory limit for cost savings
- Impact if applied: Workload stops crash-looping; backlog drains once running.
### Validation
- Apply in staging and confirm no OOMKilled for a full run
- Watch memory_usage vs limit and restart_count after rollout
### Rollback
- Re-apply the lower limit

### Reviewer decision
Allowed: approve, reject, request_further_investigation. Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.
