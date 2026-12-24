# Incident INC-3DCEFA: authentication permission

**Verdict:** INCIDENT | **Severity:** P1 | **Confidence:** 0.95 (high)

> INC-3DCEFA: Authentication, permission or credential failure at ingest-payments; severity P1; confidence 0.95 (high). Request to payments-gateway-api failed: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTE

## 1-2. Incident and initial signals
- `A1` 2026-12-24T04:30:00Z [critical] **Payments ingestion failing with 401 errors** (ingest-payments) - ingest-payments has produced zero records for over an hour due to authentication failures.
- `A2` 2026-12-24T05:15:00Z [warning] **Revenue dashboard freshness breached SLA** (revenue-dashboard) - raw.payments and downstream revenue dashboard are stale.

## 3. Classification and severity
- Failure class: **authentication_permission**
- P1 (score 19/20): highest criticality 5/5 at mart.daily_revenue; 4 downstream dependencies impacted; SLA breached on mart.daily_revenue, raw.payments, revenue-dashboard, transform-daily-revenue; disruption ongoing for ~160 min.
  - max_component_criticality: 5/5 (mart.daily_revenue) -> +10
  - affected_downstream_dependencies: 4 (revenue-dashboard, mart.daily_revenue, transform-daily-revenue, raw.payments) -> +4
  - sla_violations: 4 (mart.daily_revenue, raw.payments, revenue-dashboard, transform-daily-revenue) -> +3
  - disruption_duration_minutes: 160 -> +2
  - business_impact: ['ingest-payments: Fresh payment data for finance', 'revenue-dashboard: Executives monitor daily revenue', 'mart.daily_revenue: Revenue KPIs']

## 4. Affected components
- ingest-payments, revenue-dashboard, mart.daily_revenue, transform-daily-revenue, raw.payments

## 5. Investigation activities
- Ingested 2 alert(s) (0 duplicate suppressed); seed components: ingest-payments, revenue-dashboard
- Traced upstream dependencies (8) and downstream consumers (4)
- Failure frontier (earliest/most-upstream abnormal component): ingest-payments
- Verified H2 (unclassified) via get_recent_changes: Generic: look for a change at the origin
- Verified H2 (unclassified) via get_metrics: Generic: correlate with resource/behaviour metrics
- Verified H2 (unclassified) via get_config: Generic: inspect effective configuration
- Verified H1 (authentication_permission) via get_config: Check credential validity window in the component configuration
- Verified H1 (authentication_permission) via search_logs: The credential issuer/consumer side should log the rejection reason
- Verified H1 (authentication_permission) via get_recent_changes: Was a permission/secret changed or rotation disabled?

## 6. Evidence (46 items; key ones shown, full list in diagnosis.json)
- **E1** `alert` @ingest-payments [alert:A1] ALERT A1 [critical] Payments ingestion failing with 401 errors. ingest-payments has produced zero records for over an hour due to authentication failures.
- **E8** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240410 FAILED at 2026-12-24T04:10:00Z: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT])
- **E9** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240420 FAILED at 2026-12-24T04:20:00Z: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT])
- **E10** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240430 FAILED at 2026-12-24T04:30:00Z: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT])
- **E11** `run` @ingest-payments [runs/ingest-payments.json] run ingest-12240440 FAILED at 2026-12-24T04:40:00Z: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT])
- **E17** `log` @ingest-payments [logs/ingest-payments.log:13] 2026-12-24T03:25:00Z ERROR ingest-payments: Request to payments-gateway-api failed: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT]) (x6, first 2026-12-24T03:25:00Z, last 2026-12-24T05:45:00Z)
- **E43** `config` @ingest-payments [configs/ingest-payments.json] config of ingest-payments: runtime=dataflow; max_concurrency=4; secret_ref=payments-gateway-api-key; secret_version=7; secret_expires_at=2026-12-24T03:00:00Z [EXPIRED 180 min before now]; retry_backoff_s=5; api_key=[REDACTED]; own
- **E44** `log` @payments-gateway-api [logs/payments-gateway-api.log:17] 2026-12-24T03:30:00Z INFO payments-gateway-api: rejected request from ingest-payments: token expired (secret version 7) (x3, first 2026-12-24T03:30:00Z, last 2026-12-24T05:30:00Z)
- **E45** `log` @warehouse [logs/warehouse.log] No INFO/WARN/ERROR log lines for warehouse in the last 8h matching /expired|revoked|invalid (key|token)|unauthori[sz]ed|denied/

## 7. Timeline (UTC)
- 2026-12-23T22:20:00Z `revenue-dashboard` CHG-1001 [config] revenue-dashboard at 2026-12-23T22:20:00Z by a***@shopstream.io: dashboard auto-refresh interval changed (refresh_interval_min: 15 -> 10). (E5)
- 2026-12-24T03:20:00Z `ingest-payments` metric http_401_count on ingest-payments: baseline 0.0count, peak 45.0count, latest 45.0count; anomalous (up) from 2026-12-24T03:20:00Z; STILL ABNORMAL at latest sample (E14)
- 2026-12-24T03:25:00Z `ingest-payments` metric records_ingested on ingest-payments: baseline 3008.0rec/5m, peak 0.0rec/5m, latest 0.0rec/5m; anomalous (down) from 2026-12-24T03:25:00Z; STILL ABNORMAL at latest  (E13)
- 2026-12-24T03:25:00Z `ingest-payments` 2026-12-24T03:25:00Z ERROR ingest-payments: Request to payments-gateway-api failed: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT]) (x6, fir (E17)
- 2026-12-24T03:30:00Z `raw.payments` metric freshness_minutes on raw.payments: baseline 9.8min, peak 252.7min, latest 252.7min; anomalous (up) from 2026-12-24T03:30:00Z; STILL ABNORMAL at latest sample (E34)
- 2026-12-24T03:50:00Z `revenue-dashboard` metric freshness_minutes on revenue-dashboard: baseline 14.9min, peak 199.0min, latest 199.0min; anomalous (up) from 2026-12-24T03:50:00Z; STILL ABNORMAL at latest sample (E19)
- 2026-12-24T03:50:00Z `transform-daily-revenue` metric freshness_minutes on transform-daily-revenue: baseline 14.7min, peak 194.8min, latest 194.8min; anomalous (up) from 2026-12-24T03:50:00Z; STILL ABNORMAL at latest  (E28)
- 2026-12-24T03:55:00Z `mart.daily_revenue` metric freshness_minutes on mart.daily_revenue: baseline 14.6min, peak 195.3min, latest 195.3min; anomalous (up) from 2026-12-24T03:55:00Z; STILL ABNORMAL at latest sampl (E25)
- 2026-12-24T04:10:00Z `ingest-payments` run ingest-12240410 FAILED at 2026-12-24T04:10:00Z: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT]) (E8)
- 2026-12-24T04:20:00Z `ingest-payments` run ingest-12240420 FAILED at 2026-12-24T04:20:00Z: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT]) (E9)
- 2026-12-24T04:30:00Z `ingest-payments` ALERT A1 [critical] Payments ingestion failing with 401 errors. ingest-payments has produced zero records for over an hour due to authentication failures. (E1)
- 2026-12-24T04:30:00Z `ingest-payments` run ingest-12240430 FAILED at 2026-12-24T04:30:00Z: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT]) (E10)
- 2026-12-24T04:40:00Z `ingest-payments` run ingest-12240440 FAILED at 2026-12-24T04:40:00Z: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT]) (E11)
- 2026-12-24T05:15:00Z `revenue-dashboard` ALERT A2 [warning] Revenue dashboard freshness breached SLA. raw.payments and downstream revenue dashboard are stale. (E2)
- 2026-12-24T06:00:00Z `revenue-dashboard` SLA VIOLATION: freshness_minutes on revenue-dashboard is 199 min, SLA is 60 min (E20)
- 2026-12-24T06:00:00Z `mart.daily_revenue` SLA VIOLATION: freshness_minutes on mart.daily_revenue is 195.3 min, SLA is 120 min (E26)
- 2026-12-24T06:00:00Z `transform-daily-revenue` SLA VIOLATION: freshness_minutes on transform-daily-revenue is 194.8 min, SLA is 90 min (E29)
- 2026-12-24T06:00:00Z `raw.payments` SLA VIOLATION: freshness_minutes on raw.payments is 252.7 min, SLA is 60 min (E35)

## 8. Hypotheses evaluated
| id | class | status | score | supporting | refuting | source |
|---|---|---|---|---|---|---|
| H1 | authentication_permission | **supported** | 1.00 | E1, E8, E9, E10, E11, E17 | - | playbook |
| H2 | unclassified | **rejected** | 0.14 | E13 | - | generic |

## 9. Dependencies
- Upstream: payments-gateway-api, warehouse
- Downstream: raw.payments, transform-daily-revenue, mart.daily_revenue, revenue-dashboard, finance-report

## 10. Root cause and causal chain
- **What:** ingest-payments: Request to payments-gateway-api failed: HTTP 401 Unauthorized: api_key_expired (Authorization: Bearer [REDACTED_JWT]) (x6, first 2026-12-24T03:25:00Z, last 2026
- **Where:** Failure first observed at ingest-payments (pipeline); originating component: ingest-payments
- **Why:** ingest-payments is rejected by its upstream with an authentication error because its credential has expired (secret_expires_at=2026-12-24T03:00:00Z [EXPIRED 180 min before now]).
- **How it propagated:** Propagation path: ingest-payments -> raw.payments -> transform-daily-revenue -> mart.daily_revenue -> revenue-dashboard. Downstream impact on: revenue-dashboard, mart.daily_revenue, transform-daily-revenue, raw.payments.
- Root-cause component: `ingest-payments` change: `None`
  - ingest-payments -> raw.payments (feeds (failure/staleness propagates downstream)) evidence: E34, E35
  - raw.payments -> transform-daily-revenue (feeds (failure/staleness propagates downstream)) evidence: E28, E29
  - transform-daily-revenue -> mart.daily_revenue (feeds (failure/staleness propagates downstream)) evidence: E25, E26
  - mart.daily_revenue -> revenue-dashboard (feeds (failure/staleness propagates downstream)) evidence: E19, E20
- Supporting evidence: E1, E8, E9, E10, E11, E17, E43, E44, E45

## 11. Confidence
- top hypothesis H1 (authentication_permission) scored 1.00; runner-up 0.14 (margin 0.86)
- supported by 9 evidence item(s) from 4 independent source type(s): alert, config, log, run

## 12. Missing evidence and limitations
- Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.
- Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.
- Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy.

## Security findings
- E5: 1 secret/PII value(s) redacted (email)
- E6: 1 secret/PII value(s) redacted (email)
- E7: 1 secret/PII value(s) redacted (email)
- E8: 1 secret/PII value(s) redacted (jwt)
- E9: 1 secret/PII value(s) redacted (jwt)
- E10: 1 secret/PII value(s) redacted (jwt)
- E11: 1 secret/PII value(s) redacted (jwt)
- E17: 1 secret/PII value(s) redacted (jwt)
- E43: 3 secret/PII value(s) redacted (email, kv_secret, stripe_key)

## Resource usage
`{"investigation_seconds":1.245,"cpu_seconds":0.391,"peak_memory_mb":0.58,"model_invocations":0,"tool_calls":27,"tool_calls_denied":0,"tokens_input":0,"tokens_output":0,"external_api_calls":0,"rounds":1,"models_used":[]}`

---
# LEVEL 2 - Human approval package
**Status: PENDING_HUMAN_APPROVAL** | **Executed: False** | agent recommends: `approve`

> PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes.

**Recommended action:** Rotate/renew the expired credential and restore automatic rotation

**Justification:** ingest-payments is rejected by its upstream with an authentication error because its credential has expired (secret_expires_at=2026-12-24T03:00:00Z [EXPIRED 180 min before now]). Supported by evidence E1, E8, E9, E10, E11, E17, E43, E44. This is the smallest change that removes the cause rather than the symptom.

### Proposed changes (NOT APPLIED)
- `config_change` **configs/ingest-payments.json** - Point ingest-payments at the newly rotated secret version of `payments-gateway-api-key` (illustrative placeholder; value is created by the secrets team)
```diff
--- a/configs/ingest-payments.json
+++ b/configs/ingest-payments.json
@@ -3,5 +3,5 @@
   "max_concurrency": 4,
   "secret_ref": "payments-gateway-api-key",
-  "secret_version": 7,
+  "secret_version": "<NEW_VERSION_AFTER_ROTATION>",
   "secret_expires_at": "2026-12-24T03:00:00Z",
   "retry_backoff_s": 5,
```
- `infrastructure` **payments-gateway-api-key** - Rotate/renew secret `payments-gateway-api-key` in the secret manager (human action), then re-enable automatic rotation and expiry alerting 14 days ahead
### Risks / impact
- Rotating a shared key may break other consumers if not coordinated
- Newly issued key must be stored only in the secret manager, never in code or config
- Replay may produce duplicates if the sink is not idempotent
- Impact if applied: Ingestion resumes immediately after the new secret version is picked up; replay the missed window.
### Validation
- Issue a test call with the new credential in staging/health-check mode
- Confirm HTTP 2xx and records_ingested > 0 after next scheduled run
- Verify freshness SLA recovers
### Rollback
- Re-enable previous secret version only if it has not been revoked
- Pause the pipeline to avoid repeated failed calls

### Reviewer decision
Allowed: approve, reject, request_further_investigation. Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.
