# Incident INC-1FFD4B: data quality

**Verdict:** INCIDENT | **Severity:** P3 | **Confidence:** 0.93 (high)

> INC-1FFD4B: Data-quality or unexpected source-data condition at raw.orders (root: mobile-app); severity P3; confidence 0.93 (high). no explicit error message

## 1-2. Incident and initial signals
- `A1` 2026-12-24T05:15:00Z [warning] **Data quality violation: null currency spike in raw.orders** (raw.orders) - DQ check detected 25.0% null values in raw.orders.currency.

## 3. Classification and severity
- Failure class: **data_quality**
- P3 (score 9/20): highest criticality 4/5 at raw.orders; 0 downstream dependencies impacted; no SLA breach observed; disruption ongoing for ~100 min.
  - max_component_criticality: 4/5 (raw.orders) -> +8
  - affected_downstream_dependencies: 0 (none) -> +0
  - sla_violations: 0 -> +0
  - disruption_duration_minutes: 100 -> +1
  - business_impact: ['raw.orders: Source of truth for orders']

## 4. Affected components
- raw.orders

## 5. Investigation activities
- Ingested 1 alert(s) (0 duplicate suppressed); seed components: raw.orders
- Traced upstream dependencies (5) and downstream consumers (4)
- Failure frontier (earliest/most-upstream abnormal component): raw.orders
- Verified H2 (unclassified) via get_recent_changes: Generic: look for a change at the origin
- Verified H2 (unclassified) via get_metrics: Generic: correlate with resource/behaviour metrics
- Verified H2 (unclassified) via get_config: Generic: inspect effective configuration
- Verified H1 (data_quality) via profile_table: Profile null ratios and find where invalid values concentrate
- Verified H1 (data_quality) via get_recent_changes: Look for producer releases at the time the data degraded

## 6. Evidence (26 items; key ones shown, full list in diagnosis.json)
- **E1** `alert` @raw.orders [alert:A1] ALERT A1 [warning] Data quality violation: null currency spike in raw.orders. DQ check detected 25.0% null values in raw.orders.currency.
- **E4** `change` @orders-api [changes.json] CHG-1002 [deploy] orders-api at 2026-12-24T01:00:00Z by d***@shopstream.io: orders-api v2.3.9: log formatting tweak. files: api/logging.py.
- **E6** `change` @mobile-app [changes.json] CHG-205 [release] mobile-app at 2026-12-24T04:10:00Z by m***@shopstream.io: mobile-app v5.2.0 checkout telemetry update. files: ios/CheckoutEvents.swift.
- **E7** `metric` @raw.orders [metrics/raw.orders.json#null_ratio_currency] metric null_ratio_currency on raw.orders: baseline 0.001ratio, peak 0.25ratio, latest 0.25ratio; anomalous (up) from 2026-12-24T04:20:00Z; STILL ABNORMAL at latest sample
- **E26** `profile` @raw.orders [warehouse.db] data profile of raw.orders: column currency has 25.0% nulls over 800 rows; nulls concentrate where app_version=5.2.0 (100% of 200 rows null, other groups <= 0%)

## 7. Timeline (UTC)
- 2026-12-24T01:00:00Z `orders-api` CHG-1002 [deploy] orders-api at 2026-12-24T01:00:00Z by d***@shopstream.io: orders-api v2.3.9: log formatting tweak. files: api/logging.py. (E4)
- 2026-12-24T04:10:00Z `mobile-app` CHG-205 [release] mobile-app at 2026-12-24T04:10:00Z by m***@shopstream.io: mobile-app v5.2.0 checkout telemetry update. files: ios/CheckoutEvents.swift. (E6)
- 2026-12-24T04:20:00Z `raw.orders` metric null_ratio_currency on raw.orders: baseline 0.001ratio, peak 0.25ratio, latest 0.25ratio; anomalous (up) from 2026-12-24T04:20:00Z; STILL ABNORMAL at latest sample (E7)
- 2026-12-24T05:15:00Z `raw.orders` ALERT A1 [warning] Data quality violation: null currency spike in raw.orders. DQ check detected 25.0% null values in raw.orders.currency. (E1)

## 8. Hypotheses evaluated
| id | class | status | score | supporting | refuting | source |
|---|---|---|---|---|---|---|
| H1 | data_quality | **supported** | 1.00 | E1, E4, E6, E7, E26 | - | playbook |
| H2 | unclassified | **rejected** | 0.10 | E7 | - | generic |

## 9. Dependencies
- Upstream: ingest-orders, orders-topic, warehouse, orders-api, mobile-app
- Downstream: transform-daily-revenue, mart.daily_revenue, revenue-dashboard, finance-report

## 10. Root cause and causal chain
- **What:** raw.orders: no explicit error message
- **Where:** Failure first observed at raw.orders (table); originating component: mobile-app
- **Why:** Invalid data enters at raw.orders: column currency has 25.0% nulls over 800 rows; nulls concentrate where app_version=5.2.0 (100% of 200 rows null, other groups <= 0%). Change CHG-205 (mobile-app v5.2.0 checkout telemetry update) at 2026-12-24T04:10:00Z preceded the first failure.
- **How it propagated:** Propagation path: mobile-app -> orders-api -> orders-topic -> ingest-orders -> raw.orders. Downstream impact on: none observed.
- Root-cause component: `mobile-app` change: `CHG-205`
  - mobile-app -> orders-api (feeds (failure/staleness propagates downstream)) evidence: -
  - orders-api -> orders-topic (feeds (failure/staleness propagates downstream)) evidence: -
  - orders-topic -> ingest-orders (feeds (failure/staleness propagates downstream)) evidence: -
  - ingest-orders -> raw.orders (feeds (failure/staleness propagates downstream)) evidence: E7
- Supporting evidence: E1, E4, E6, E7, E26

## 11. Confidence
- top hypothesis H1 (data_quality) scored 1.00; runner-up 0.10 (margin 0.90)
- supported by 5 evidence item(s) from 4 independent source type(s): alert, change, metric, profile
- 1 relevant evidence source(s) unavailable -> confidence x0.93
- temporal causality: change CHG-205 precedes the first failure signal

## 12. Missing evidence and limitations
- MISSING: warehouse table mart.daily_revenue: not availablewarehouse table mart.daily_revenue
- Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.
- Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.
- Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy.
- 1 evidence source(s) could not be retrieved; conclusions that depend on them are unverified.

## Security findings
- E3: 1 secret/PII value(s) redacted (email)
- E4: 1 secret/PII value(s) redacted (email)
- E5: 1 secret/PII value(s) redacted (email)
- E6: 1 secret/PII value(s) redacted (email)

## Resource usage
`{"investigation_seconds":0.377,"cpu_seconds":0.25,"peak_memory_mb":0.49,"model_invocations":0,"tool_calls":21,"tool_calls_denied":0,"tokens_input":0,"tokens_output":0,"external_api_calls":0,"rounds":1,"models_used":[]}`

---
# LEVEL 2 - Human approval package
**Status: PENDING_HUMAN_APPROVAL** | **Executed: False** | agent recommends: `approve`

> PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes.

**Recommended action:** Quarantine invalid records, add a contract/not-null check, and have the producing team fix or roll back the release

**Justification:** Invalid data enters at raw.orders: column currency has 25.0% nulls over 800 rows; nulls concentrate where app_version=5.2.0 (100% of 200 rows null, other groups <= 0%). Change CHG-205 (mobile-app v5.2.0 checkout telemetry update) at 2026-12-24T04:10:00Z preceded the first failure. Supported by evidence E1, E4, E6, E7, E26. This is the smallest change that removes the cause rather than the symptom.

### Proposed changes (NOT APPLIED)
- `code_patch` **checks/raw_orders_currency_not_null.sql** - Add a not-null contract check on raw.orders.currency and quarantine failing rows
```diff
--- a/checks/raw_orders_currency_not_null.sql
+++ b/checks/raw_orders_currency_not_null.sql
@@ -0,0 +1,5 @@
+-- proposed data-quality check (NOT applied)
+SELECT COUNT(*) AS violations
+FROM raw.orders
+WHERE currency IS NULL;
+-- fail the load if violations / total_rows > 0.01
```
- `process` **app_version** - Source segment app_version=5.2.0 produces 100% null `currency`: ask the producer team to fix or roll back that release
- `process` **mobile-app** - Roll back or hot-fix CHG-205 (mobile-app v5.2.0 checkout telemetry update) at the producer
### Risks / impact
- Quarantining drops rows from reports until fixed - communicate to business users
- A new check may page frequently if thresholds are too tight
- Impact if applied: Prevents bad rows reaching marts; corrected data can be backfilled.
### Validation
- Run the new check against the last 24h and confirm it flags the affected segment only
- Backfill corrected rows and compare KPI to 7-day average
### Rollback
- Disable the new check/quarantine rule

### Reviewer decision
Allowed: approve, reject, request_further_investigation. Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.
