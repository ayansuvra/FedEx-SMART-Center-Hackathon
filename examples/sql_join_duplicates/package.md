# Approval package PKG-sql_join_duplicates

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:53:37+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **shipments_hourly DAG failing** (`SIG-sql_join_duplicates`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: composer_shipments_hourly; metric: task_failures = 1.0 (threshold 0.0)

## 2. Detection and triage
- **Real incident:** yes (confidence 95%)
- **Failure domain:** `sql_transformation`. A recent commit (01ea74c) modified the tracking join logic in transform_shipments right before failures started, causing data quality checks to fail due to duplicate shipment_id values.
- **Severity:** SEV2. The key shipments pipeline is failing hourly, blocking downstream tables (bq_mart_shipments_daily) and dependent services, but no complete data loss has occurred.
- **Affected:** composer_shipments_hourly, bq_mart_shipments_daily, transform_shipments

## 3. Root cause
- **Verdict:** root cause identified
- **Confidence:** 95%. Direct evidence links the exact commit removing the latest filter to the exact onset of duplicate shipment_id assertion failures and downstream publishing halts.
- **What:** Commit 01ea74c removed the `t.is_latest = TRUE` filter from the tracking join in `transform_shipments.sql`, causing a Cartesian product of historical tracking events that generated thousands of duplicate `shipment_id` records and triggered data quality assertion failures.
- **Where:** transform_shipments
- **Trigger:** Commit 01ea74c deployment in composer_shipments_hourly
- **Failure domain:** `sql_transformation`
- **Blast radius:** bq_staging_shipments, bq_mart_shipments_daily, eta_service, ops_dashboard, finance_export

### Causal chain
1. Commit 01ea74c removed the is_latest condition from the SQL join logic. `E3` `E6`
    - `E3`: "COMMIT 01ea74c by jon.b: perf: simplify tracking join in transform_shipments"
    - `E6`: "- AND t.is_latest = TRUE"
2. The DAG was deployed with this faulty change and executed its scheduled run. `E3` `E4`
    - `E3`: "DEPLOY composer_shipments_hourly version=v1.42.0 commit=01ea74c"
    - `E4`: "scheduled__2026-12-20T03:05:00+00:00 failed"
3. Joining multiple historical events per shipment produced duplicate IDs, failing data quality assertions. `E4`
    - `E4`: "dq_checks: Assertion failed: duplicate shipment_id (COUNT(*) - COUNT(DISTINCT shipment_id) = 14829)"
4. Downstream publishing tasks were skipped, dropping published rows and spiking freshness metrics. `E2` `E4`
    - `E2`: "bq_mart_shipments_daily | rows_published | 5995 | 0 | -3.9 | 2026-12-20T03:00:00Z"
    - `E4`: "Task publish_mart skipped: upstream_failed"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-18T14:15:00Z | Dependency pin google-cloud-bigquery 3.27 introduced | E3 |
| 2026-12-19T00:15:00Z | BigQuery dataset patch adding analyst READER group | E3, E9 |
| 2026-12-20T02:15:00Z | Commit 01ea74c created for transform_shipments simplification | E3, E6 |
| 2026-12-20T02:35:00Z | Composer DAG shipments_hourly deployed with commit 01ea74c | E3 |
| 2026-12-20T03:00:00Z | Metrics anomaly detected: bq_mart_shipments_daily rows_published drops to 0 | E2 |
| 2026-12-20T03:15:00Z | First dq_checks assertion failure logged for duplicate shipment_id | E1, E4 |
| 2026-12-20T06:15:00Z | Composer task failure alert fires | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| A recent code change in commit 01ea74c introduced a duplicate-producing join in transform_shipments. | confirmed | Commit diff shows removal of `t.is_latest = TRUE`, and data quality error logs confirm thousands of duplicate shipment IDs starting immediately after deployment. E3, E4, E6 |
| Upstream event streaming ingestion started duplicating event records around 2026-12-20T03:00:00Z. | ruled_out | Upstream tracking events naturally contain historical records; the explicit removal of the `is_latest` filter directly accounts for why historical duplicates were suddenly joined. E6, E7, E8 |
| A schema change or table modification in BigQuery altered join cardinality or dataset permissions. | ruled_out | Audit logs show the BigQuery patch only added a READER group for analysts, which has no impact on query logic or transformation row counts. E3, E9 |

### Evidence gaps
- None reported.

### Evidence check: PASSED (7/7 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
Revert commit 01ea74c which removed the `t.is_latest = TRUE` filter in `transform_shipments.sql`, causing a Cartesian product of historical tracking events, duplicate shipment IDs, and downstream assertion failures.

### Immediate mitigation
1. Revert commit 01ea74c in the repository to restore `AND t.is_latest = TRUE` in `sql/transform_shipments.sql`. _(owner: data-platform / jon.b)_
2. Trigger a hotfix deployment of `composer_shipments_hourly` with the reverted SQL change. _(owner: ci-deployer)_
3. Clear failed DAG runs and backfill/re-run the affected partitions starting from 2026-12-20T03:00:00Z onwards. _(owner: data-platform)_

### Permanent fix
1. Enforce a pull request review requirement and automated SQL linter rules to detect missing join filters on known snapshot/latest flags. _(owner: data-platform)_ **[not easily reversible]**

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Backfilling historical partitions might overlap with active consumer queries, causing transient query queuing. | low | Run backfills during low-traffic windows or partition-by-partition to minimize BigQuery slot contention. |

### Impact
Applying the change restores data integrity, clears assertion failures, and updates downstream tables. Not applying the change leaves downstream metrics at 0, blocks dependent services (eta_service, ops_dashboard, finance_export), and causes data staleness.

### Validation approach
- Verify that the next scheduled run of `composer_shipments_hourly` completes successfully without `dq_checks` assertion errors.
- Check that `bq_mart_shipments_daily | rows_published` metric returns to baseline levels (~5995 rows).
- Confirm `freshness_min` metrics for downstream datasets return to standard baseline values.

### Rollback plan
- If the revert introduces syntax errors or fails execution, re-examine the `sql/transform_shipments.sql` file against the pre-commit version (01ea74c~1), apply correct syntax, and redeploy.

### Alternatives considered
- Modifying data quality assertions instead of fixing the join logic, which was rejected because it would mask underlying data corruption and duplicate records.

### Preventive actions
- Add a CI unit test validating join cardinality and primary key uniqueness on staging table transformations prior to publishing.
- Improve pre-deployment checks to flag table joins against raw event tables lacking filtering conditions on boolean flag columns like `is_latest`.

## 5. Safety notes
- Secrets / personal data masked in retrieved evidence: 3 value(s).
- Evidence containing instruction-like text (treated as data, not followed): none.

## 6. Evidence index
| ID | Tool | Arguments |
|---|---|---|
| E1 | list_alerts | start=2026-12-19T06:15:00Z, end=2026-12-20T06:45:00Z |
| E2 | scan_metric_anomalies | start=2026-12-20T00:15:00Z, end=2026-12-20T06:45:00Z |
| E3 | recent_changes | start=2026-12-17T06:15:00Z, end=2026-12-20T06:15:00Z |
| E4 | search_logs | min_severity=WARNING, start=2026-12-20T00:15:00Z, end=2026-12-20T06:45:00Z, limit=30 |
| E5 | get_dependencies | component=composer_shipments_hourly, direction=both |
| E6 | show_commit | ref=01ea74c |
| E7 | search_knowledge_base | query=transform_shipments duplicate shipment_id tracking_events |
| E8 | read_repo_file | path=sql/transform_shipments.sql, ref=01ea74c~1 |
| E9 | search_audit_logs | query=bigquery |

## 7. Usage
- Tool calls: 9
- gemini-3.5-flash-lite: 9 calls, 50777 input / 5198 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
