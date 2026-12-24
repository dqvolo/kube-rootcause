# Incident INC-1FFD4B: false alarm

**Verdict:** FALSE_ALARM | **Severity:** NONE | **Confidence:** 0.90 (high)

> FALSE ALARM / transient anomaly: ingest-orders: 0 of last 12 runs not successful; last success: 2026-12-24T06:00:00Z; metric latency_p95_s on ingest-orders: baseline 0.81s, peak 6.5s, latest 0.82s; anomalous (up) from 2026-12-24; no anomalies in metrics of ingest-orders: memory_usage_mb, restart_count, records_ingested, disk_usage_pct

## 1-2. Incident and initial signals
- `A1` 2026-12-24T05:12:00Z [warning] **High p95 latency on ingest-orders** (ingest-orders) - p95 latency briefly crossed the 4s threshold on ingest-orders.

## 3. Classification and severity
- Failure class: **false_alarm**
- No genuine failure observed; nothing is impaired.

## 4. Affected components
- none

## 5. Investigation activities
- Ingested 1 alert(s) (0 duplicate suppressed); seed components: ingest-orders
- Traced upstream dependencies (4) and downstream consumers (5)
- No hard failure signal (errors, failed runs, SLA breach, unrecovered anomaly) found

## 6. Evidence (22 items; key ones shown, full list in diagnosis.json)
- **E6** `run` @ingest-orders [runs/ingest-orders.json] ingest-orders: 0 of last 12 runs not successful; last success: 2026-12-24T06:00:00Z
- **E7** `metric` @ingest-orders [metrics/ingest-orders.json#latency_p95_s] metric latency_p95_s on ingest-orders: baseline 0.81s, peak 6.5s, latest 0.82s; anomalous (up) from 2026-12-24T05:05:00Z; recovered by now
- **E8** `metric` @ingest-orders [metrics/ingest-orders.json] no anomalies in metrics of ingest-orders: memory_usage_mb, restart_count, records_ingested, disk_usage_pct
- **E10** `metric` @orders-topic [metrics/orders-topic.json] no anomalies in metrics of orders-topic: backlog_messages
- **E12** `metric` @warehouse [metrics/warehouse.json] no anomalies in metrics of warehouse: error_rate_pct, query_latency_p95_s
- **E14** `metric` @orders-api [metrics/orders-api.json] no anomalies in metrics of orders-api: request_rate, error_rate_pct
- **E17** `metric` @mobile-app [metrics/mobile-app.json] no anomalies in metrics of mobile-app: crash_free_pct
- **E18** `metric` @raw.orders [metrics/raw.orders.json] no anomalies in metrics of raw.orders: freshness_minutes, null_ratio_currency
- **E19** `metric` @transform-daily-revenue [metrics/transform-daily-revenue.json] no anomalies in metrics of transform-daily-revenue: duration_s
- **E20** `metric` @mart.daily_revenue [metrics/mart.daily_revenue.json] no anomalies in metrics of mart.daily_revenue: freshness_minutes
- **E21** `metric` @revenue-dashboard [metrics/revenue-dashboard.json] no anomalies in metrics of revenue-dashboard: freshness_minutes, daily_revenue_usd
- **E22** `metric` @finance-report [metrics/finance-report.json] no anomalies in metrics of finance-report: freshness_minutes

## 7. Timeline (UTC)
- 2026-12-24T05:12:00Z `ingest-orders` ALERT A1 [warning] High p95 latency on ingest-orders. p95 latency briefly crossed the 4s threshold on ingest-orders. (E1)

## 8. Hypotheses evaluated
| id | class | status | score | supporting | refuting | source |
|---|---|---|---|---|---|---|
| H1 | false_alarm | **supported** | 1.00 | E6, E7, E8, E10, E12, E14 | - | generic |
| H2 | genuine_failure | **rejected** | 0.00 | - | E6, E7, E8, E10, E12, E14 | generic |

## 9. Dependencies
- Upstream: none
- Downstream: none

## 10. Root cause and causal chain
- **What:** An alert fired on a short-lived metric deviation.
- **Where:** ingest-orders
- **Why:** No genuine incident: the anomaly was transient and has already recovered; no errors, failed runs or SLA breaches were found.
- **How it propagated:** No propagation observed to downstream components.
- Root-cause component: `None` change: `None`
- Supporting evidence: E6, E7, E8, E10, E12, E14, E17, E18, E19, E20, E21, E22

## 11. Confidence
- 12 independent observations show normal behaviour now (recovered metrics, successful runs, no error logs)

## 12. Missing evidence and limitations
- Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.
- Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.
- Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy.
- A transient anomaly may recur; consider alert-threshold tuning.

## Security findings
- E3: 1 secret/PII value(s) redacted (email)
- E4: 1 secret/PII value(s) redacted (email)
- E5: 1 secret/PII value(s) redacted (email)

## Resource usage
`{"investigation_seconds":0.922,"cpu_seconds":0.188,"peak_memory_mb":0.61,"model_invocations":0,"tool_calls":17,"tool_calls_denied":0,"tokens_input":0,"tokens_output":0,"external_api_calls":0,"rounds":0,"models_used":[]}`

---
# LEVEL 2 - Human approval package
**Status: PENDING_HUMAN_APPROVAL** | **Executed: False** | agent recommends: `approve`

> PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes.

**Recommended action:** No remediation required. Keep the alert open for one observation window, then close it; consider raising the alert threshold or requiring a longer sustained duration.

**Justification:** Evidence E6, E7, E8, E10, E12, E14, E17, E18 shows the metric recovered, runs succeed, no errors and SLAs met.

### Proposed changes (NOT APPLIED)
- `none` **-** - No change proposed
### Risks / impact
- The anomaly may recur; monitoring remains in place
- Impact if applied: None.
### Validation
- Confirm the alert does not re-fire in the next 2 observation windows
### Rollback
- Not applicable

### Reviewer decision
Allowed: approve, reject, request_further_investigation. Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.
