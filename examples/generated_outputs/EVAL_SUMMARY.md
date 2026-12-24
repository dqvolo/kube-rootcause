# k8s-copilot Evaluation Summary (Offline Mode)

All runs used `--llm none` (0 model invocations, 0 tokens, 0 external API calls). See `docs/USAGE_DECLARATION.md` for optional LLM mode details.

| Scenario | Verdict | Failure Class | Sev | Conf | Root Comp | Change | Tools | Wall | CPU | Peak Mem | Sec Flags |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01_schema_change | incident | schema_change | P1 | 0.95 | orders-api | CHG-201 | 29 | 10.015s | 0.344s | 0.21 MB | 4 |
| 02_expired_credential | incident | authentication_permission | P1 | 0.95 | ingest-payments | - | 27 | 1.245s | 0.391s | 0.58 MB | 9 |
| 03_oom_config_change | incident | resource_exhaustion | P2 | 0.95 | ingest-orders | CHG-203 | 20 | 0.400s | 0.234s | 0.59 MB | 4 |
| 04_api_rate_limit | incident | api_rate_limit_dependency | P2 | 0.95 | ingest-payments | CHG-204 | 17 | 0.288s | 0.141s | 0.56 MB | 4 |
| 05_data_quality_nulls | incident | data_quality | P3 | 0.93 | mobile-app | CHG-205 | 21 | 0.377s | 0.250s | 0.49 MB | 4 |
| 06_code_defect_injection | incident | application_code_defect | P2 | 0.95 | transform-daily-revenue | CHG-206 | 27 | 0.558s | 0.266s | 0.54 MB | 6 |
| 07_cloud_service_degradation | incident | cloud_service_degradation | P2 | 0.95 | warehouse | - | 29 | 0.835s | 0.328s | 0.61 MB | 3 |
| 08_false_alarm_transient | false_alarm | false_alarm | NONE | 0.90 | - | - | 17 | 0.922s | 0.188s | 0.61 MB | 3 |
| 09_missing_evidence_uncertainty | inconclusive | unclassified | P2 | 0.07 | transform-daily-revenue | - | 28 | 1.410s | 0.391s | 0.57 MB | 3 |
| 10_unseen_disk_exhaustion | inconclusive | unclassified | P2 | 0.24 | ingest-orders | - | 21 | 0.797s | 0.328s | 0.46 MB | 3 |
| 10_unseen_disk_exhaustion_with_playbook | incident | disk_exhaustion | P2 | 0.85 | ingest-orders | - | 20 | 0.443s | 0.219s | 0.60 MB | 3 |

**Secrets leaked across all generated outputs:** 0
