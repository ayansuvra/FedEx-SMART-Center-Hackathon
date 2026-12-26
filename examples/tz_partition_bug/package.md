# Approval package PKG-tz_partition_bug

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:57:14+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **mart_rows_low: rows published below threshold** (`SIG-tz_partition_bug`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: bq_mart_shipments_daily; metric: rows_published = 0.0 (threshold 4000.0)

## 2. Detection and triage
- **Real incident:** yes (confidence 95%)
- **Failure domain:** `code_defect`. A recent commit and deployment modifying partition computation logic (refactor: compute partitions in business timezone) directly precedes the drop in rows published to the daily mart.
- **Severity:** SEV2. Key reporting and analytical pipelines are broken resulting in zero rows published to bq_mart_shipments_daily, impacting downstream dashboards and services like eta_service and finance_export without outright data loss.
- **Affected:** bq_mart_shipments_daily, composer_shipments_hourly

## 3. Root cause
- **Verdict:** root cause identified
- **Confidence:** 95%. Direct evidence from the commit diff, composer deployment logs, and Airflow execution logs fully establish the exact mechanism and timing of the failure.
- **What:** A code refactor changed the BigQuery partition calculation logic from UTC to Pacific Time, causing hourly pipeline transform queries to select partition strings mismatching the UTC-based timestamps of incoming shipment records.
- **Where:** composer_shipments_hourly
- **Trigger:** Commit d772af8 modifying lib/timeutils.py
- **Failure domain:** `code_defect`
- **Blast radius:** eta_service, ops_dashboard, finance_export

### Causal chain
1. Commit d772af8 refactored partition calculation to use Pacific Time instead of UTC. `E6`
    - `E6`: "return ts.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%Y%m%d")"
2. Composer shipments hourly DAG ran with the new code and computed a mismatched partition identifier. `E3`
    - `E3`: "DEPLOY composer_shipments_hourly version=v1.42.0 commit=d772af8 by=ci-deployer"
3. The transform query filtered staging rows using the incorrect partition value, resulting in zero rows written. `E16`
    - `E16`: "WHERE DATE(m.created_at) = PARSE_DATE('%Y%m%d', '{{ params.partition }}');"
4. Zero rows published to the daily mart, triggering the low row count alert. `E1`
    - `E1`: "firing mart_rows_low on bq_mart_shipments_daily: value=0 threshold=4000"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-20T03:15:00Z | Commit d772af8 authored to change partition calculation timezone. | E3 |
| 2026-12-20T03:20:00Z | composer_shipments_hourly deployed with version v1.42.0 containing commit d772af8. | E3 |
| 2026-12-20T04:00:00Z | Anomaly onset detected for rows_published on bq_mart_shipments_daily dropping to 0. | E2 |
| 2026-12-20T06:15:00Z | Alert mart_rows_low fires as observed value is 0 against a threshold of 4000. | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| A timezone partition calculation bug introduced in commit d772af8 causes the hourly/daily load queries to miss matching time windows, resulting in 0 rows inserted. | confirmed | Directly supported by the commit diff in lib/timeutils.py and deployment logs preceding the zero-row drop. E3, E6 |
| Upstream table bq_staging_shipments failed to populate due to upstream task dependency failures or scheduler delays. | ruled_out | Logs indicate that manifests successfully arrived and loaded into staging tables, but the transform query filtered against the wrong partition. E13 |
| Connection pooling exhaustion or external carrier API rate limiting caused missing staging data during the ingestion window. | ruled_out | Connection pool warnings occurred earlier and did not prevent successful manifest ingestion and row staging. E4 |

### Evidence gaps
- None reported.

### Evidence check: PASSED (4/4 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
Revert commit d772af8 which incorrectly changed BigQuery partition calculation logic in lib/timeutils.py from UTC to Pacific Time. This mismatch caused hourly pipeline transforms to filter on incorrect partition dates, resulting in zero rows published to the daily mart.

### Immediate mitigation
1. Revert commit d772af8 in lib/timeutils.py to restore UTC partition calculation logic. _(owner: engineering)_
2. Trigger a CI/CD deployment of the reverted version (v1.43.0) to Composer. _(owner: ci-deployer)_
3. Backfill affected DAG runs for the period where zero rows were published (2026-12-20T04:00:00Z onwards). _(owner: data-platform)_

### Permanent fix
1. Update lib/timeutils.py unit tests to explicitly validate that partition_for_run returns UTC-based date strings regardless of execution server timezone. _(owner: engineering)_
2. Implement a schema or integration test verifying that partition string formats match upstream table timestamp partitions before running heavy BigQuery transforms. _(owner: analytics-engineering)_

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Backfilling overlapping partitions could cause duplicate key inserts or row duplication in staging/mart tables if not properly cleared. | medium | Ensure partition truncation or idempotent MERGE operations are utilized during backfill runs. |

### Impact
Applying the change restores normal data pipeline flow, ensuring bq_mart_shipments_daily receives its hourly row increments (approx 6,000 rows/hour) and downstream services like eta_service and finance_export receive fresh data. Not applying the change results in continuous zero-row inserts, stale dashboards, and broken dependent services.

### Validation approach
- Verify that partition_for_run unit tests pass successfully in CI.
- Monitor row count metrics on bq_mart_shipments_daily to confirm values return to the baseline mean (~6016 rows/hour).
- Check that alerts such as mart_rows_low automatically resolve.

### Rollback plan
- If the revert introduces unexpected compile or runtime errors, redeploy the previous tagged version v1.42.0 and investigate timeutils logic locally.

### Alternatives considered
- Modify BigQuery tables to use Pacific Time partitioning instead of UTC. This was rejected because all upstream raw event ingestion and timestamp standards rely strictly on UTC.

### Preventive actions
- Add unit tests for all time utility helpers covering timezone edge cases.
- Introduce integration tests in CI that spin up dry-run BigQuery queries against mock partition parameters.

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
| E5 | get_dependencies | component=bq_mart_shipments_daily, direction=both |
| E6 | show_commit | ref=d772af8 |
| E7 | get_dependencies | component=bq_mart_shipments_daily, direction=upstream |
| E8 | search_logs | end=2026-12-20T06:15:00Z, component=composer_shipments_hourly, start=2026-12-20T02:00:00Z, min_severity=WARNING |
| E9 | search_knowledge_base | query=timezone partition America/Los_Angeles BigQuery UTC |
| E10 | search_logs | start=2026-12-20T03:00:00Z, min_severity=ERROR, end=2026-12-20T06:15:00Z |
| E11 | list_components |  |
| E12 | list_commits | since=2026-12-19T00:00:00Z |
| E13 | search_logs | start=2026-12-20T02:00:00Z, component=composer_shipments_hourly, end=2026-12-20T06:15:00Z |
| E14 | list_repo_files |  |
| E15 | read_repo_file | path=dags/shipments_hourly.py, ref=HEAD |
| E16 | read_repo_file | ref=HEAD, path=sql/transform_shipments.sql |
| E17 | read_repo_file | path=tests/test_transform.py, ref=HEAD |

## 7. Usage
- Tool calls: 17
- gemini-3.5-flash-lite: 9 calls, 54405 input / 4213 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
