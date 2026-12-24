# Incident INC-DAB945: schema change

**Verdict:** INCIDENT | **Severity:** P1 | **Confidence:** 0.95 (high)

> INC-DAB945: Schema or data-contract change at transform-daily-revenue (root: orders-api); severity P1; confidence 0.95 (high). BadRequest: 400 Unrecognized name: order_total at [5:9]

## 1-2. Incident and initial signals
- `A3` 2026-12-24T04:55:00Z [critical] **Daily revenue DAG failing** (transform-daily-revenue) - Airflow DAG transform-daily-revenue failed on consecutive runs.
- `A1` 2026-12-24T05:10:00Z [critical] **Revenue dashboard data is stale** (revenue-dashboard) - revenue-dashboard freshness exceeded the 60-minute SLA.
- Duplicate alerts suppressed: A2

## 3. Classification and severity
- Failure class: **schema_change**
- P1 (score 17/20): highest criticality 5/5 at transform-daily-revenue; 3 downstream dependencies impacted; SLA breached on finance-report, mart.daily_revenue, revenue-dashboard; disruption ongoing for ~110 min.
  - max_component_criticality: 5/5 (transform-daily-revenue) -> +10
  - affected_downstream_dependencies: 3 (revenue-dashboard, mart.daily_revenue, finance-report) -> +3
  - sla_violations: 3 (finance-report, mart.daily_revenue, revenue-dashboard) -> +3
  - disruption_duration_minutes: 110 -> +1
  - business_impact: ['transform-daily-revenue: Builds the revenue mart used for finance close', 'revenue-dashboard: Executives monitor daily revenue', 'mart.daily_revenue: Revenue KPIs']

## 4. Affected components
- transform-daily-revenue, revenue-dashboard, mart.daily_revenue, finance-report

## 5. Investigation activities
- Ingested 3 alert(s) (1 duplicate suppressed); seed components: transform-daily-revenue, revenue-dashboard
- Traced upstream dependencies (10) and downstream consumers (2)
- Failure frontier (earliest/most-upstream abnormal component): transform-daily-revenue
- Verified H1 (schema_change) via get_schema: Check whether the missing column was removed/renamed in the schema registry
- Verified H1 (schema_change) via get_recent_changes: Look for deploys/releases of upstream producers around the failure time
- Verified H2 (sql_transformation_error) via get_schema: If the column was removed upstream this is a schema change, not a SQL defect
- Verified H2 (sql_transformation_error) via get_recent_changes: Was the transformation itself edited recently?
- Verified H3 (unclassified) via get_recent_changes: Generic: look for a change at the origin
- Verified H3 (unclassified) via get_metrics: Generic: correlate with resource/behaviour metrics
- Verified H3 (unclassified) via get_config: Generic: inspect effective configuration

## 6. Evidence (48 items; key ones shown, full list in diagnosis.json)
- **E9** `change` @orders-api [changes.json] CHG-201 [release] orders-api at 2026-12-24T04:00:00Z by c***@shopstream.io: orders-api v2.4.0: renamed order_total to gross_amount in raw.orders export. files: api/export.py.
- **E10** `run` @transform-daily-revenue [runs/transform-daily-revenue.json] run transf-12240410 FAILED at 2026-12-24T04:10:00Z: BadRequest: 400 Unrecognized name: order_total at [5:9]
- **E11** `run` @transform-daily-revenue [runs/transform-daily-revenue.json] run transf-12240440 FAILED at 2026-12-24T04:40:00Z: BadRequest: 400 Unrecognized name: order_total at [5:9]
- **E12** `run` @transform-daily-revenue [runs/transform-daily-revenue.json] run transf-12240510 FAILED at 2026-12-24T05:10:00Z: BadRequest: 400 Unrecognized name: order_total at [5:9]
- **E13** `run` @transform-daily-revenue [runs/transform-daily-revenue.json] run transf-12240540 FAILED at 2026-12-24T05:40:00Z: BadRequest: 400 Unrecognized name: order_total at [5:9]
- **E18** `log` @transform-daily-revenue [logs/transform-daily-revenue.log:15] 2026-12-24T04:15:00Z ERROR transform-daily-revenue: Query failed on raw.orders: BadRequest: 400 Unrecognized name: order_total at [5:9] (x4, first 2026-12-24T04:15:00Z, last 2026-12-24T05:45:00Z)
- **E45** `schema` @raw.orders [schemas/raw.orders.json] schema raw.orders v2 (2026-12-24T04:00:00Z, change CHG-201): removed columns: order_total; added columns: gross_amount; type changes: none

## 7. Timeline (UTC)
- 2026-11-14T06:00:00Z `raw.payments` schema raw.payments v1: payment_id, order_id, amount, status (E46)
- 2026-12-23T22:20:00Z `revenue-dashboard` CHG-1001 [config] revenue-dashboard at 2026-12-23T22:20:00Z by a***@shopstream.io: dashboard auto-refresh interval changed (refresh_interval_min: 15 -> 10). (E6)
- 2026-12-24T01:00:00Z `orders-api` CHG-1002 [deploy] orders-api at 2026-12-24T01:00:00Z by d***@shopstream.io: orders-api v2.3.9: log formatting tweak. files: api/logging.py. (E7)
- 2026-12-24T02:40:00Z `finance-report` CHG-1003 [config] finance-report at 2026-12-24T02:40:00Z by f***@shopstream.io: added a recipient to the finance report mailing list (recipients_group: finance-leadership (E8)
- 2026-12-24T04:00:00Z `orders-api` CHG-201 [release] orders-api at 2026-12-24T04:00:00Z by c***@shopstream.io: orders-api v2.4.0: renamed order_total to gross_amount in raw.orders export. files: api/export (E9)
- 2026-12-24T04:00:00Z `raw.orders` schema raw.orders v2 (2026-12-24T04:00:00Z, change CHG-201): removed columns: order_total; added columns: gross_amount; type changes: none (E45)
- 2026-12-24T04:10:00Z `transform-daily-revenue` run transf-12240410 FAILED at 2026-12-24T04:10:00Z: BadRequest: 400 Unrecognized name: order_total at [5:9] (E10)
- 2026-12-24T04:15:00Z `transform-daily-revenue` 2026-12-24T04:15:00Z ERROR transform-daily-revenue: Query failed on raw.orders: BadRequest: 400 Unrecognized name: order_total at [5:9] (x4, first 2026-12-24T04:15:00Z, l (E18)
- 2026-12-24T04:15:00Z `finance-report` metric freshness_minutes on finance-report: baseline 20.2min, peak 215.4min, latest 215.4min; anomalous (up) from 2026-12-24T04:15:00Z; STILL ABNORMAL at latest sample (E43)
- 2026-12-24T04:20:00Z `revenue-dashboard` metric freshness_minutes on revenue-dashboard: baseline 14.7min, peak 215.4min, latest 215.4min; anomalous (up) from 2026-12-24T04:20:00Z; STILL ABNORMAL at latest sample (E19)
- 2026-12-24T04:20:00Z `mart.daily_revenue` metric freshness_minutes on mart.daily_revenue: baseline 15.0min, peak 213.7min, latest 213.7min; anomalous (up) from 2026-12-24T04:20:00Z; STILL ABNORMAL at latest sampl (E41)
- 2026-12-24T04:40:00Z `transform-daily-revenue` run transf-12240440 FAILED at 2026-12-24T04:40:00Z: BadRequest: 400 Unrecognized name: order_total at [5:9] (E11)
- 2026-12-24T04:55:00Z `transform-daily-revenue` ALERT A3 [critical] Daily revenue DAG failing. Airflow DAG transform-daily-revenue failed on consecutive runs. (E1)
- 2026-12-24T05:10:00Z `revenue-dashboard` ALERT A1 [critical] Revenue dashboard data is stale. revenue-dashboard freshness exceeded the 60-minute SLA. (E2)
- 2026-12-24T05:10:00Z `transform-daily-revenue` run transf-12240510 FAILED at 2026-12-24T05:10:00Z: BadRequest: 400 Unrecognized name: order_total at [5:9] (E12)
- 2026-12-24T05:20:00Z `revenue-dashboard` ALERT A2 [critical] Revenue dashboard data is stale. revenue-dashboard freshness exceeded the 60-minute SLA. (E3)
- 2026-12-24T05:40:00Z `transform-daily-revenue` run transf-12240540 FAILED at 2026-12-24T05:40:00Z: BadRequest: 400 Unrecognized name: order_total at [5:9] (E13)
- 2026-12-24T06:00:00Z `revenue-dashboard` SLA VIOLATION: freshness_minutes on revenue-dashboard is 215.4 min, SLA is 60 min (E20)
- 2026-12-24T06:00:00Z `mart.daily_revenue` SLA VIOLATION: freshness_minutes on mart.daily_revenue is 213.7 min, SLA is 120 min (E42)
- 2026-12-24T06:00:00Z `finance-report` SLA VIOLATION: freshness_minutes on finance-report is 215.4 min, SLA is 120 min (E44)

## 8. Hypotheses evaluated
| id | class | status | score | supporting | refuting | source |
|---|---|---|---|---|---|---|
| H1 | schema_change | **supported** | 1.00 | E9, E10, E11, E12, E13, E18 | - | playbook |
| H3 | unclassified | **rejected** | 0.09 | - | - | generic |
| H2 | sql_transformation_error | **rejected** | 0.00 | E10, E11, E12, E13, E18 | E45 | playbook |

## 9. Dependencies
- Upstream: raw.orders, raw.payments, warehouse, ingest-orders, ingest-payments, orders-topic, payments-gateway-api, orders-api, mobile-app
- Downstream: mart.daily_revenue, revenue-dashboard, finance-report

## 10. Root cause and causal chain
- **What:** transform-daily-revenue: BadRequest: 400 Unrecognized name: order_total at [5:9]
- **Where:** Failure first observed at transform-daily-revenue (pipeline); originating component: orders-api
- **Why:** A change to an upstream data contract (orders-api v2.4.0: renamed order_total to gross_amount in raw.orders export) removed or renamed "order_total"; transform-daily-revenue still references "order_total" and fails. Registry diff: schema raw.orders v2 (2026-12-24T04:00:00Z, change CHG-201): removed columns: order_total; added columns: gross_amount; type changes: none.
- **How it propagated:** Propagation path: orders-api -> orders-topic -> ingest-orders -> raw.orders -> transform-daily-revenue -> mart.daily_revenue -> revenue-dashboard. Downstream impact on: revenue-dashboard, mart.daily_revenue, finance-report.
- Root-cause component: `orders-api` change: `CHG-201`
  - orders-api -> orders-topic (feeds (failure/staleness propagates downstream)) evidence: -
  - orders-topic -> ingest-orders (feeds (failure/staleness propagates downstream)) evidence: -
  - ingest-orders -> raw.orders (feeds (failure/staleness propagates downstream)) evidence: -
  - raw.orders -> transform-daily-revenue (feeds (failure/staleness propagates downstream)) evidence: E10, E11
  - transform-daily-revenue -> mart.daily_revenue (feeds (failure/staleness propagates downstream)) evidence: E41, E42
  - mart.daily_revenue -> revenue-dashboard (feeds (failure/staleness propagates downstream)) evidence: E19, E20
- Supporting evidence: E9, E10, E11, E12, E13, E18, E45

## 11. Confidence
- top hypothesis H1 (schema_change) scored 1.00; runner-up 0.09 (margin 0.91)
- supported by 7 evidence item(s) from 4 independent source type(s): change, log, run, schema
- temporal causality: change CHG-201 precedes the first failure signal

## 12. Missing evidence and limitations
- Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.
- Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.
- Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy.

## Security findings
- E6: 1 secret/PII value(s) redacted (email)
- E7: 1 secret/PII value(s) redacted (email)
- E8: 1 secret/PII value(s) redacted (email)
- E9: 1 secret/PII value(s) redacted (email)

## Resource usage
`{"investigation_seconds":10.015,"cpu_seconds":0.344,"peak_memory_mb":0.21,"model_invocations":0,"tool_calls":29,"tool_calls_denied":0,"tokens_input":0,"tokens_output":0,"external_api_calls":0,"rounds":1,"models_used":[]}`

---
# LEVEL 2 - Human approval package
**Status: PENDING_HUMAN_APPROVAL** | **Executed: False** | agent recommends: `approve`

> PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes.

**Recommended action:** Update the consumer to the new upstream contract (and agree a versioned contract with the producer)

**Justification:** A change to an upstream data contract (orders-api v2.4.0: renamed order_total to gross_amount in raw.orders export) removed or renamed "order_total"; transform-daily-revenue still references "order_total" and fails. Registry diff: schema raw.orders v2 (2026-12-24T04:00:00Z, change CHG-201): removed columns: order_total; added columns: gross_amount; type changes: none. Supported by evidence E9, E10, E11, E12, E13, E18, E45. This is the smallest change that removes the cause rather than the symptom.

### Proposed changes (NOT APPLIED)
- `code_patch` **transform/daily_revenue.sql** - Replace column `order_total` with `gross_amount` (same type FLOAT64) to match the new upstream contract
```diff
--- a/transform/daily_revenue.sql
+++ b/transform/daily_revenue.sql
@@ -3,5 +3,5 @@
 SELECT
   DATE(o.created_at) AS day,
-  SUM(o.order_total) AS gross_revenue,
+  SUM(o.gross_amount) AS gross_revenue,
   SUM(IF(p.status = 'CAPTURED', p.amount, 0)) AS paid_revenue
 FROM raw.orders AS o
```
- `process` **data contract** - Ask the owning team of the producer to publish versioned schema changes (deprecation window) so consumers can migrate
### Risks / impact
- Renaming alone assumes the new column has identical semantics/units - confirm with the producer team
- Other consumers of the same table may have the same latent break
- Backfill of the failed window will consume warehouse slots
- Impact if applied: Restores the transformation and downstream freshness once re-run; no data loss expected, backfill needed for the missed window.
### Validation
- Run the corrected SQL in dry-run/preview mode against the current table schema
- Re-run the failed pipeline for the missed window and compare row counts to the previous day
- Confirm freshness SLA metrics recover and alerts auto-resolve
### Rollback
- Revert the SQL change (single commit) - the previous version fails only while the upstream contract is renamed
- If the producer rolls back its release, revert both together

### Reviewer decision
Allowed: approve, reject, request_further_investigation. Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.
