# Incident INC-1FFD4B: api rate limit dependency

**Verdict:** INCIDENT | **Severity:** P2 | **Confidence:** 0.95 (high)

> INC-1FFD4B: API rate limit or dependency throttling at ingest-payments; severity P2; confidence 0.95 (high). Upstream API throttling: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api (x4, first 20

## 1-2. Incident and initial signals
- `A1` 2026-12-24T05:20:00Z [critical] **High HTTP 429 rate on ingest-payments** (ingest-payments) - ingest-payments is being rate limited by payments-gateway-api.

## 3. Classification and severity
- Failure class: **api_rate_limit_dependency**
- P2 (score 13/20): highest criticality 4/5 at ingest-payments; 1 downstream dependency impacted; SLA breached on raw.payments; disruption ongoing for ~70 min.
  - max_component_criticality: 4/5 (ingest-payments) -> +8
  - affected_downstream_dependencies: 1 (raw.payments) -> +1
  - sla_violations: 1 (raw.payments) -> +3
  - disruption_duration_minutes: 70 -> +1
  - business_impact: ['ingest-payments: Fresh payment data for finance', 'raw.payments: Source of truth for payments']

## 4. Affected components
- ingest-payments, raw.payments

## 5. Investigation activities
- Ingested 1 alert(s) (0 duplicate suppressed); seed components: ingest-payments
- Traced upstream dependencies (2) and downstream consumers (5)
- Failure frontier (earliest/most-upstream abnormal component): ingest-payments
- Verified H2 (unclassified) via get_recent_changes: Generic: look for a change at the origin
- Verified H2 (unclassified) via get_metrics: Generic: correlate with resource/behaviour metrics
- Verified H2 (unclassified) via get_config: Generic: inspect effective configuration
- Verified H1 (api_rate_limit_dependency) via get_recent_changes: Did a config change raise concurrency / request volume?
- Verified H1 (api_rate_limit_dependency) via get_metrics: Check 429 counters and request rate
- Verified H1 (api_rate_limit_dependency) via get_service_health: Rule out a provider outage

## 6. Evidence (29 items; key ones shown, full list in diagnosis.json)
- **E1** `alert` @ingest-payments [alert:A1] ALERT A1 [critical] High HTTP 429 rate on ingest-payments. ingest-payments is being rate limited by payments-gateway-api.
- **E6** `change` @ingest-payments [changes.json] CHG-204 [config] ingest-payments at 2026-12-24T04:40:00Z by d***@shopstream.io: Increase ingest-payments concurrency to speed up backfill (max_concurrency: 4 -> 32).
- **E7** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240520 FAILED at 2026-12-24T05:20:00Z: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api
- **E8** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240530 FAILED at 2026-12-24T05:30:00Z: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api
- **E9** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240540 FAILED at 2026-12-24T05:40:00Z: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api
- **E10** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240550 FAILED at 2026-12-24T05:50:00Z: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api
- **E12** `metric` @ingest-payments [metrics/ingest-payments.json#http_429_count] metric http_429_count on ingest-payments: baseline 0.0count, peak 85.0count, latest 85.0count; anomalous (up) from 2026-12-24T04:50:00Z; STILL ABNORMAL at latest sample
- **E16** `log` @ingest-payments [logs/ingest-payments.log:15] 2026-12-24T04:52:00Z ERROR ingest-payments: Upstream API throttling: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api (x4, first 2026-12-24T04:52:00Z, last 2026-12-24T05:42:00Z)

## 7. Timeline (UTC)
- 2026-12-24T04:40:00Z `ingest-payments` CHG-204 [config] ingest-payments at 2026-12-24T04:40:00Z by d***@shopstream.io: Increase ingest-payments concurrency to speed up backfill (max_concurrency: 4 -> 32). (E6)
- 2026-12-24T04:50:00Z `ingest-payments` metric http_429_count on ingest-payments: baseline 0.0count, peak 85.0count, latest 85.0count; anomalous (up) from 2026-12-24T04:50:00Z; STILL ABNORMAL at latest sample (E12)
- 2026-12-24T04:50:00Z `ingest-payments` metric latency_p95_s on ingest-payments: baseline 1.1s, peak 8.5s, latest 8.5s; anomalous (up) from 2026-12-24T04:50:00Z; STILL ABNORMAL at latest sample (E13)
- 2026-12-24T04:52:00Z `ingest-payments` 2026-12-24T04:52:00Z ERROR ingest-payments: Upstream API throttling: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api (x4, first 2026-12-24T04:52:0 (E16)
- 2026-12-24T05:00:00Z `raw.payments` metric freshness_minutes on raw.payments: baseline 9.9min, peak 93.7min, latest 93.7min; anomalous (up) from 2026-12-24T05:00:00Z; STILL ABNORMAL at latest sample (E21)
- 2026-12-24T05:20:00Z `ingest-payments` ALERT A1 [critical] High HTTP 429 rate on ingest-payments. ingest-payments is being rate limited by payments-gateway-api. (E1)
- 2026-12-24T05:20:00Z `ingest-payments` run ingest-12240520 FAILED at 2026-12-24T05:20:00Z: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api (E7)
- 2026-12-24T05:30:00Z `ingest-payments` run ingest-12240530 FAILED at 2026-12-24T05:30:00Z: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api (E8)
- 2026-12-24T05:40:00Z `ingest-payments` run ingest-12240540 FAILED at 2026-12-24T05:40:00Z: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api (E9)
- 2026-12-24T05:50:00Z `ingest-payments` run ingest-12240550 FAILED at 2026-12-24T05:50:00Z: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api (E10)
- 2026-12-24T06:00:00Z `raw.payments` SLA VIOLATION: freshness_minutes on raw.payments is 93.7 min, SLA is 60 min (E22)

## 8. Hypotheses evaluated
| id | class | status | score | supporting | refuting | source |
|---|---|---|---|---|---|---|
| H1 | api_rate_limit_dependency | **supported** | 1.00 | E1, E6, E7, E8, E9, E10 | - | playbook |
| H2 | unclassified | **rejected** | 0.24 | E6, E12 | - | generic |

## 9. Dependencies
- Upstream: payments-gateway-api, warehouse
- Downstream: raw.payments, transform-daily-revenue, mart.daily_revenue, revenue-dashboard, finance-report

## 10. Root cause and causal chain
- **What:** ingest-payments: Upstream API throttling: HTTP 429 Too Many Requests: rate limit exceeded on payments-gateway-api (x4, first 2026-12-24T04:52:00Z, last 2026-12-24T05:42:00Z)
- **Where:** Failure first observed at ingest-payments (pipeline); originating component: ingest-payments
- **Why:** ingest-payments is throttled (HTTP 429) by its upstream API because its request rate exceeds the allowed quota. Change CHG-204 (Increase ingest-payments concurrency to speed up backfill (max_concurrency: 4 -> 32)) at 2026-12-24T04:40:00Z preceded the first failure.
- **How it propagated:** Propagation path: ingest-payments -> raw.payments. Downstream impact on: raw.payments.
- Root-cause component: `ingest-payments` change: `CHG-204`
  - ingest-payments -> raw.payments (feeds (failure/staleness propagates downstream)) evidence: E21, E22
- Supporting evidence: E1, E6, E7, E8, E9, E10, E12, E16

## 11. Confidence
- top hypothesis H1 (api_rate_limit_dependency) scored 1.00; runner-up 0.24 (margin 0.76)
- supported by 8 evidence item(s) from 5 independent source type(s): alert, change, log, metric, run
- temporal causality: change CHG-204 precedes the first failure signal

## 12. Missing evidence and limitations
- Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.
- Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.
- Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy.

## Security findings
- E3: 1 secret/PII value(s) redacted (email)
- E4: 1 secret/PII value(s) redacted (email)
- E5: 1 secret/PII value(s) redacted (email)
- E6: 1 secret/PII value(s) redacted (email)

## Resource usage
`{"investigation_seconds":0.288,"cpu_seconds":0.141,"peak_memory_mb":0.56,"model_invocations":0,"tool_calls":17,"tool_calls_denied":0,"tokens_input":0,"tokens_output":0,"external_api_calls":0,"rounds":1,"models_used":[]}`

---
# LEVEL 2 - Human approval package
**Status: PENDING_HUMAN_APPROVAL** | **Executed: False** | agent recommends: `approve`

> PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes.

**Recommended action:** Reduce request concurrency back under the quota and add backoff on 429

**Justification:** ingest-payments is throttled (HTTP 429) by its upstream API because its request rate exceeds the allowed quota. Change CHG-204 (Increase ingest-payments concurrency to speed up backfill (max_concurrency: 4 -> 32)) at 2026-12-24T04:40:00Z preceded the first failure. Supported by evidence E1, E6, E7, E8, E9, E10, E12, E16. This is the smallest change that removes the cause rather than the symptom.

### Proposed changes (NOT APPLIED)
- `config_change` **configs/ingest-payments.json** - Restore max_concurrency from '32' back to '4' (reverts change CHG-204: Increase ingest-payments concurrency to speed up backfill)
```diff
--- a/configs/ingest-payments.json
+++ b/configs/ingest-payments.json
@@ -1,5 +1,5 @@
 {
   "runtime": "dataflow",
-  "max_concurrency": 32,
+  "max_concurrency": 4,
   "secret_ref": "payments-gateway-api-key",
   "secret_version": 7,
```
### Risks / impact
- Lower concurrency lengthens ingestion time
- Quota increase requests have lead time
- Reverting CHG-204 also reverts its stated intent: Increase ingest-payments concurrency to speed up backfill
- Impact if applied: Throttling stops; ingestion catches up after backoff window.
### Validation
- Run with the restored setting and confirm 429 count returns to baseline
- Check Retry-After honoured
### Rollback
- Re-apply the higher concurrency after the quota is raised

### Reviewer decision
Allowed: approve, reject, request_further_investigation. Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.
