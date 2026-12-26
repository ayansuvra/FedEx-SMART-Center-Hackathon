# Approval package PKG-upstream_files_missing

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:57:32+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **mart_freshness above threshold** (`SIG-upstream_files_missing`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: bq_mart_shipments_daily; metric: freshness_min = 140.0 (threshold 120.0)

## 2. Detection and triage
- **Real incident:** yes (confidence 95%)
- **Failure domain:** `data_pipeline`. The root cause is an upstream delivery failure where the vendor SFTP server returned 0 objects for inbound manifests, causing the storage transfer and downstream Airflow pipeline to fail due to missing source files.
- **Severity:** SEV2. Key pipeline shipments_hourly is broken and mart freshness is impacted, blocking downstream consumers like eta_service, ops_dashboard, and finance_export, though no data loss or customer-facing outage has occurred yet.
- **Affected:** bq_mart_shipments_daily, gcs_landing, composer_shipments_hourly, storage_transfer_manifests

## 3. Root cause
- **Verdict:** root cause identified
- **Confidence:** 95%. The logs explicitly show the storage transfer job failing because it found 0 objects at the expected source path, and the recent infrastructure change was verified to be unrelated to the data ingestion logic.
- **What:** The external vendor failed to deliver hourly manifest files to their SFTP server, causing the storage transfer job to fail with a NOT_FOUND error.
- **Where:** storage_transfer_manifests
- **Trigger:** External vendor SFTP server stopped providing manifest files.
- **Failure domain:** `data_pipeline`
- **Blast radius:** eta_service, ops_dashboard, finance_export

### Causal chain
1. External vendor SFTP server stops providing manifest files at the expected path. `E4`
    - `E4`: "0 objects found at source sftp://sftp.vendor.example/outbound/2026-12-20/04/ (NOT_FOUND)"
2. Storage transfer job fails to pull files, resulting in an empty landing zone. `E2`
    - `E2`: "gcs_landing | files_arrived | 1 | 0 | -20.0 | 2026-12-20T04:00:00Z"
3. Airflow pipeline tasks time out waiting for missing manifest files. `E4`
    - `E4`: "wait_for_manifest: Sensor timed out after 3600s waiting for gs://acme-landing/manifests/manifest_20261220T04.csv"
4. Downstream BigQuery mart freshness alert triggers due to lack of updated data. `E1`
    - `E1`: "firing mart_freshness on bq_mart_shipments_daily: value=140 threshold=120"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-20T01:15:00Z | Commit 72235b1 adds notification channel (verified benign). | E3, E7 |
| 2026-12-20T04:00:00Z | Onset of data ingestion failure; gcs_landing files_arrived drops to 0. | E2 |
| 2026-12-20T04:06:00Z | Airflow sensor timeout for manifest_20261220T04.csv. | E4 |
| 2026-12-20T04:31:00Z | Storage transfer job logs NOT_FOUND error for vendor SFTP path. | E4, E6 |
| 2026-12-20T06:15:00Z | Mart freshness alert fires. | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| External vendor SFTP server stopped delivering files. | confirmed | Logs confirm the storage transfer job consistently finds 0 objects at the source path. E4, E6 |
| Recent infrastructure change (commit 72235b1) caused the failure. | ruled_out | Code review shows the change only added a notification channel and did not modify transfer logic or paths. E7 |

### Evidence gaps
- Direct visibility into the vendor's internal systems to confirm why file generation stopped.

### Evidence check: PASSED (4/4 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
The data pipeline failure is caused by an upstream delivery issue where the external vendor stopped providing hourly manifest files to their SFTP server. This resulted in the storage transfer job failing with a NOT_FOUND error (E6), causing downstream Airflow tasks to time out (E4) and triggering a freshness alert for the shipments mart (E1).

### Immediate mitigation
1. Contact the external vendor support team to report the missing manifest files at sftp://sftp.vendor.example/outbound/. _(owner: Data Engineering / Vendor Management)_ **[not easily reversible]**
2. Pause the Airflow DAG 'composer_shipments_hourly' to prevent unnecessary retries and alert noise while the vendor resolves the issue. _(owner: Data Engineering)_

### Permanent fix
1. Establish a formal SLA with the vendor for manifest delivery and implement an automated monitoring alert that triggers when the storage transfer job fails to find files, rather than waiting for downstream mart freshness alerts. _(owner: Data Engineering / Vendor Management)_ **[not easily reversible]**

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Data backfill may be required once the vendor resumes delivery, which could cause temporary load spikes on BigQuery. | medium | Schedule the backfill during off-peak hours and monitor BigQuery slot utilization. |

### Impact
Applying the fix will restore data flow to the shipments mart, enabling downstream services (eta_service, ops_dashboard, finance_export) to receive updated data. Not applying the fix will result in continued data staleness, impacting business operations that rely on the shipments mart for reporting and logistics planning.

### Validation approach
- Verify that the storage transfer job 'vendor-manifest-pull' successfully completes and transfers files from the vendor SFTP server.
- Confirm that the Airflow DAG 'composer_shipments_hourly' completes successfully for the missed intervals.
- Check that the 'bq_mart_shipments_daily' freshness metric returns to the baseline of ~18 minutes.

### Rollback plan
- If the fix involves configuration changes to the transfer job, revert the Terraform changes to the previous known-good state.

### Alternatives considered
- Manually uploading missing files if the vendor provides them via an alternative channel (e.g., email or secure bucket).
- Implementing a retry-with-backoff strategy in the Airflow sensor to handle intermittent vendor delays.

### Preventive actions
- Implement a proactive 'missing_data' alert that triggers if the storage transfer job fails to find files for two consecutive hours.
- Add a data quality check at the landing zone to validate the presence and schema of manifest files before triggering downstream processing.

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
| E6 | search_logs | component=storage_transfer_manifests, query=transferJobs/vendor-manifest-pull, min_severity=ERROR |
| E7 | show_commit | ref=72235b1 |

## 7. Usage
- Tool calls: 7
- gemini-3.5-flash-lite: 4 calls, 24941 input / 2708 output tokens
- gemini-3.1-flash-lite: 2 calls, 10893 input / 2000 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
