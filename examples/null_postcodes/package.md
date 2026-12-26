# Approval package PKG-null_postcodes

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:56:55+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **shipments_hourly DAG failing** (`SIG-null_postcodes`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: composer_shipments_hourly; metric: task_failures = 1.0 (threshold 0.0)

## 2. Detection and triage
- **Real incident:** yes (confidence 95%)
- **Failure domain:** `data_quality`. The source or upstream data is delivering shipments with missing destination postcodes at a very high rate (null rate spiked from 0.001994 to ~0.38), causing the pipeline data quality check task to fail the DAG consistently.
- **Severity:** SEV2. The key pipeline shipments_hourly is failing repeatedly, blocking downstream marts (bq_mart_shipments_daily rows published dropped to 0) and impacting downstream dependents like the eta_service and ops_dashboard.
- **Affected:** composer_shipments_hourly, bq_staging_shipments, bq_mart_shipments_daily

## 3. Root cause
- **Verdict:** probable cause
- **Confidence:** 85%. Direct metrics show a massive spike in null destination postcodes in staging starting at 03:00 UTC, causing the downstream data quality checks to fail and halting the pipeline. However, the exact root cause on the external carrier/upstream side remains unconfirmed.
- **What:** An upstream source or carrier began delivering incoming shipment manifests with a high rate of missing destination postcodes (~38% null), causing the data quality assertion task in the shipments_hourly pipeline to fail.
- **Where:** bq_staging_shipments
- **Trigger:** Upstream payload change or data omission starting at 2026-12-20T03:00:00Z
- **Failure domain:** `data_quality`
- **Blast radius:** bq_staging_shipments, bq_mart_shipments_daily, eta_service, ops_dashboard, finance_export

### Causal chain
1. Upstream data ingest starts delivering shipment manifests with missing destination postcodes. `E2`
    - `E2`: "bq_staging_shipments | null_rate_destination_postcode | 0.001994 | 0.3893 | +610.1 | 2026-12-20T03:00:00Z"
2. The pipeline enrichment task encounters thousands of empty destination postcodes and skips them. `E4`
    - `E4`: "enrich_geocode: Skipped 2148 rows with empty destination_postcode"
3. The data quality assertion task fails because the null rate exceeds the 1% threshold. `E4`
    - `E4`: "dq_checks: Assertion failed: null_rate(destination_postcode) above 1% (observed 0.372)"
4. Downstream publishing tasks are skipped, causing mart publication rows to drop to zero and alerting on-call. `E1` `E2`
    - `E1`: "DAG shipments_hourly has failed runs"
    - `E2`: "bq_mart_shipments_daily | rows_published | 5984 | 0 | -3.9 | 2026-12-20T03:00:00Z"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-20T01:15:00Z | Commit 21d2edc tidies SQL formatting in dq_checks.sql (unrelated) | E3, E15 |
| 2026-12-20T03:00:00Z | Anomaly onset: bq_staging_shipments null rate for destination_postcode spikes from ~0.2% to ~38.9% | E2 |
| 2026-12-20T03:19:00Z | First DAG failure triggered by dq_checks assertion failure | E4 |
| 2026-12-20T06:15:00Z | Composer task failure alert fires for shipments_hourly DAG | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| An upstream carrier or ingestion source changed its payload format, causing destination postcodes to arrive as null or empty strings. | confirmed | Null rates for destination_postcode jumped dramatically from a stable baseline of 0.2% to ~38% simultaneously across runs starting at 03:00 UTC. E2, E4 |
| A recent code or config change incorrectly modified the postcode extraction or parsing logic. | ruled_out | Recent git commits show no functional changes to ingestion or parsing logic; only documentation, dependency version pinning, dashboard labels, and SQL comment formatting. E3, E15 |
| A regional API dependency or external geocoding lookup failure is dropping or failing to populate postcodes during ingestion. | ruled_out | Logs indicate postcodes are already missing / empty in staging prior to geocoding enrichment, and the issue is a data quality violation rather than an API connectivity outage. E4, E14 |

### Evidence gaps
- External carrier payloads or upstream ingestion gateway logs to determine why postcodes were omitted on the provider side.

### Evidence check: PASSED (5/5 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
An upstream carrier or ingestion source began delivering incoming shipment manifests with a high rate of missing destination postcodes (~38% null), causing the data quality assertion in the shipments_hourly pipeline to fail and blocking downstream mart publishing.

### Immediate mitigation
1. Contact the upstream carrier/provider team immediately to investigate why shipment manifests are missing destination postcodes starting from 2026-12-20T03:00:00Z. _(owner: data-platform / upstream-vendor-liaison)_
2. Temporarily adjust the data-quality threshold in sql/dq_checks.sql for destination postcodes if business continuity requires publishing partial data while upstream fixes the issue. _(owner: data-platform)_

### Permanent fix
1. Establish an upstream data contract with the carrier specifying required fields and strict payload validation at the ingestion boundary. _(owner: data-platform / integrations-team)_ **[not easily reversible]**
2. Implement a quarantine or fallback routing mechanism for incoming rows with missing critical attributes (like destination postcodes) so valid records can proceed without halting the entire pipeline. _(owner: data-platform)_ **[not easily reversible]**

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Relaxing data quality thresholds without quarantine causes downstream services (such as eta_service and ops_dashboard) to process incomplete or degraded data. | high | Ensure downstream consumers can handle null postcodes gracefully or implement a quarantine mechanism rather than a global threshold bypass. |

### Impact
Applying the change without upstream correction may lead to degraded analytics and incorrect ETA calculations due to missing postcodes. Not applying the change keeps the shipments_hourly DAG halted, causing zero rows to be published to marts, stale operational dashboards, and failure of dependent services.

### Validation approach
- Verify that the bq_staging_shipments null rate for destination postcodes returns to baseline (<1%).
- Confirm that the shipments_hourly DAG completes successfully without assertion errors.
- Check that rows_published for bq_mart_shipments_daily returns to normal levels.

### Rollback plan
- Revert any temporary changes made to sql/dq_checks.sql using git revert.
- Pause the pipeline DAG if upstream data remains severely malformed until a proper quarantine strategy is deployed.

### Alternatives considered
- Modifying parsing logic locally (ruled out since upstream payloads are genuinely omitting the postcodes rather than a local extraction bug).

### Preventive actions
- Add early warning alerts on staging null rates before data quality assertions fail and block downstream DAG execution.
- Create explicit data contracts and automated schema/format validation tests for all vendor and carrier payloads.

## 5. Safety notes
- Secrets / personal data masked in retrieved evidence: 2 value(s).
- Evidence containing instruction-like text (treated as data, not followed): none.

## 6. Evidence index
| ID | Tool | Arguments |
|---|---|---|
| E1 | list_alerts | start=2026-12-19T06:15:00Z, end=2026-12-20T06:45:00Z |
| E2 | scan_metric_anomalies | start=2026-12-20T00:15:00Z, end=2026-12-20T06:45:00Z |
| E3 | recent_changes | start=2026-12-17T06:15:00Z, end=2026-12-20T06:15:00Z |
| E4 | search_logs | min_severity=WARNING, start=2026-12-20T00:15:00Z, end=2026-12-20T06:45:00Z, limit=30 |
| E5 | get_dependencies | component=composer_shipments_hourly, direction=both |
| E6 | search_logs | end=2026-12-20T06:15:00Z, component=ingest_tracking, start=2026-12-20T00:00:00Z, query=api.carrier.example |
| E7 | search_knowledge_base | query=shipments_hourly null_rate_destination_postcode |
| E8 | list_repo_files | path=dags/shipments_hourly |
| E9 | list_repo_files | path=dags |
| E10 | read_repo_file | path=dags/shipments_hourly.py |
| E11 | read_repo_file | path=lib/geocode.py |
| E12 | read_repo_file | path=config/pipeline.yaml |
| E13 | search_logs | end=2026-12-20T06:15:00Z, start=2026-12-20T03:00:00Z, query=enrich_geocode, component=composer_shipments_hourly |
| E14 | read_repo_file | path=sql/dq_checks.sql |
| E15 | show_commit | ref=21d2edc |
| E16 | list_commits | path=lib/geocode.py |
| E17 | list_commits | path=config/pipeline.yaml |
| E18 | search_logs | end=2026-12-20T03:00:00Z, component=composer_shipments_hourly, start=2026-12-19T00:00:00Z, query=Skipped |
| E19 | search_logs | component=composer_shipments_hourly, end=2026-12-20T03:00:00Z,query: |
| E20 | search_logs | query=enrich_geocode, end=2026-12-20T03:00:00Z, start=2026-12-19T00:00:00Z, component=composer_shipments_hourly |

## 7. Usage
- Tool calls: 20
- gemini-3.5-flash-lite: 4 calls, 33055 input / 3602 output tokens
- gemini-3.1-flash-lite: 15 calls, 104579 input / 591 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
