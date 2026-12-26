# Approval package PKG-schema_vendor_column

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:53:17+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **mart_freshness above threshold** (`SIG-schema_vendor_column`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: bq_mart_shipments_daily; metric: freshness_min = 135.0 (threshold 120.0)

## 2. Detection and triage
- **Real incident:** yes (confidence 95%)
- **Failure domain:** `schema_contract`. An upstream schema change occurred where a field name changed from package_weight_kg to weight_kg, causing the BigQuery load job to fail because the provided schema does not match the existing table staging.manifests.
- **Severity:** SEV2. Key pipeline shipments_hourly is broken and mart freshness is impacted, blocking downstream consumers like eta_service, ops_dashboard, and finance_export, though no data loss or corruption has occurred yet.
- **Affected:** bq_mart_shipments_daily, bq_staging_shipments, staging.manifests, composer_shipments_hourly

## 3. Root cause
- **Verdict:** root cause identified
- **Confidence:** 95%. Direct error logs from BigQuery precisely identify the missing and unexpected schema fields, and metrics confirm the exact onset time and downstream impact.
- **What:** An upstream schema change modified the manifest field name from package_weight_kg to weight_kg, causing BigQuery table load jobs to fail due to schema mismatch.
- **Where:** staging.manifests
- **Trigger:** Upstream payload change modifying field name from package_weight_kg to weight_kg
- **Failure domain:** `schema_contract`
- **Blast radius:** bq_mart_shipments_daily, eta_service, ops_dashboard, finance_export

### Causal chain
1. An upstream vendor payload schema change renamed the field package_weight_kg to weight_kg. `E4`
    - `E4`: "Field package_weight_kg is missing in new schema; unexpected field weight_kg"
2. The BigQuery load job load_manifests failed because the incoming schema did not match staging.manifests. `E4`
    - `E4`: "load_manifests: Load job failed: Provided Schema does not match Table acme-shipments-prod:staging.manifests"
3. Downstream tasks in composer_shipments_hourly were skipped due to upstream failure, causing rows published to drop to zero. `E2` `E4`
    - `E2`: "bq_mart_shipments_daily | rows_published | 5973 | 0 | -4.0 | 2026-12-20T04:00:00Z"
    - `E4`: "Task transform_shipments skipped: upstream_failed"
4. The mart freshness exceeded the threshold, triggering the monitoring alert. `E1`
    - `E1`: "firing mart_freshness on bq_mart_shipments_daily: value=135 threshold=120 mart.shipments_daily not updated"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-20T04:00:00Z | Metrics anomaly begins: freshness spikes and published rows drop to zero. | E2 |
| 2026-12-20T04:11:00Z | First occurrence of load_manifests schema mismatch error in composer_shipments_hourly. | E4, E7 |
| 2026-12-20T06:15:00Z | mart_freshness alert fires on bq_mart_shipments_daily. | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| An upstream vendor or producer modified the payload schema, renaming package_weight_kg to weight_kg. | confirmed | Direct error logs from BigQuery explicitly state that package_weight_kg is missing and weight_kg is an unexpected field in the new schema. E4, E7 |
| A recent code deployment or library pin introduced a schema mapping change. | ruled_out | Recent commits show no pipeline logic changes around the incident time, and the pinned python dependency affects tracking event ingestion rather than manifest staging loads. E8, E9 |

### Evidence gaps
- None reported.

### Evidence check: PASSED (5/5 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
An upstream schema change modified the manifest field name from package_weight_kg to weight_kg, causing BigQuery table load jobs to fail. The remediation involves updating the staging table schema or DAG mapping to accommodate the new field name and backfilling the missed hourly partitions.

### Immediate mitigation
1. Contact the upstream vendor to confirm if the schema change to weight_kg is intentional and permanent. _(owner: vendor-integrations)_
2. Update the staging.manifests table schema in BigQuery to rename or alias weight_kg, or update the BigQuery load job configuration in composer_shipments_hourly to map incoming fields. _(owner: data-platform)_
3. Trigger a backfill for composer_shipments_hourly and bq_mart_shipments_daily for all failed partitions since 2026-12-20T04:00:00Z. _(owner: data-platform)_

### Permanent fix
1. Implement schema contract validation at the ingestion boundary (GCS landing / Storage Transfer) to alert immediately on upstream schema drift before BigQuery load jobs fail. _(owner: data-platform)_ **[not easily reversible]**
2. Establish an SLA and communication channel with the upstream vendor to prevent unannounced breaking schema modifications. _(owner: vendor-integrations)_ **[not easily reversible]**

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Downstream queries or analytics models expecting package_weight_kg might break if only weight_kg is exposed. | medium | Maintain both fields as aliases in the staging and transformation views during a transition period. |
| Backfilling overlapping partitions could cause duplicate records if idempotency is not properly handled. | low | Ensure downstream transform tasks use idempotent write/overwrite patterns for hourly partitions. |

### Impact
Applying the change restores data freshness and pipeline execution, unblocking downstream consumers like eta_service, ops_dashboard, and finance_export. Not applying the change leaves key business marts stale and downstream services operating on outdated data.

### Validation approach
- Verify that composer_shipments_hourly DAG runs complete successfully without schema errors.
- Confirm that row counts for bq_staging_shipments and bq_mart_shipments_daily return to normal baseline levels.
- Check that the mart_freshness alert resolves and freshness metrics drop below the 120-minute threshold.

### Rollback plan
- If schema adjustments cause downstream transformation errors, revert the staging table schema change and pause the DAG until ingestion mapping is corrected.

### Alternatives considered
- Instructing the upstream vendor to revert their schema change (rejected as upstream producers often cannot or will not roll back changes quickly).

### Preventive actions
- Implement automated schema validation tests in the CI/CD pipeline for ingestion jobs.
- Set up early warning alerts for upstream payload parsing errors before scheduled table loads fail.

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
| E5 | get_dependencies | component=bq_mart_shipments_daily, direction=both |
| E6 | list_components |  |
| E7 | search_logs | min_severity=ERROR, query=package_weight_kg, component=composer_shipments_hourly |
| E8 | list_commits | since=2026-12-16T00:00:00Z |
| E9 | show_commit | ref=a8b6650 |

## 7. Usage
- Tool calls: 9
- gemini-3.5-flash-lite: 8 calls, 49870 input / 4215 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
