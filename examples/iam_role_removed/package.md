# Approval package PKG-iam_role_removed

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:53:55+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **mart_freshness above threshold** (`SIG-iam_role_removed`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: bq_mart_shipments_daily; metric: freshness_min = 128.0 (threshold 120.0)

## 2. Detection and triage
- **Real incident:** yes (confidence 95%)
- **Failure domain:** `auth_connectivity`. An IAM policy change removed the roles/bigquery.dataEditor role from the Composer service account, leading to 403 Access Denied errors when loading manifests in BigQuery and breaking the downstream data pipeline.
- **Severity:** SEV2. Key shipment data pipeline is broken causing freshness alerts and blocking downstream consumers like eta_service, ops_dashboard, and finance_export, though no data loss has occurred.
- **Affected:** bq_mart_shipments_daily, bq_staging_shipments, composer_shipments_hourly

## 3. Root cause
- **Verdict:** root cause identified
- **Confidence:** 95%. Direct audit log evidence showing the precise IAM role removal time coupled with explicit 403 Access Denied permission errors from the exact service account immediately afterward.
- **What:** An IAM policy change under SEC-118 removed the roles/bigquery.dataEditor role from the Composer service account, causing 403 Access Denied errors when loading manifests and breaking the shipments pipeline.
- **Where:** sa-composer@acme-shipments-prod.iam.gserviceaccount.com
- **Trigger:** IAM policy update removing roles/bigquery.dataEditor role
- **Failure domain:** `auth_connectivity`
- **Blast radius:** bq_mart_shipments_daily, eta_service, ops_dashboard, finance_export

### Causal chain
1. An IAM policy change removed the data editor role from the Composer service account. `E7`
    - `E7`: "action=SetIamPolicy resource=projects/acme-shipments-prod details={"bindingDeltas": [{"action": "REMOVE", "role": "roles/bigquery.dataEditor", "member": "serviceAccount:sa-composer@acme-shipments-prod.iam.gserviceaccount.com"}], "justification": "SEC-118 least-privilege cleanup of unused editor roles"}"
2. The pipeline task failed with a 403 Access Denied error trying to update staging manifests. `E6`
    - `E6`: "composer_shipments_hourly ERROR: load_manifests: 403 Access Denied: Table acme-shipments-prod:staging.manifests: Permission bigquery.tables.updateData denied"
3. Downstream pipeline tasks were skipped due to upstream failure, halting data publication. `E4`
    - `E4`: "composer_shipments_hourly WARNING: Task transform_shipments skipped: upstream_failed"
4. The mart freshness metric exceeded the threshold because no new data was published. `E1`
    - `E1`: "firing mart_freshness on bq_mart_shipments_daily: value=128 threshold=120 mart.shipments_daily not updated"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-20T03:55:00Z | IAM policy change removes roles/bigquery.dataEditor from sa-composer service account. | E7 |
| 2026-12-20T04:00:00Z | Onset of metric anomalies for freshness and row publication drops. | E2 |
| 2026-12-20T04:10:00Z | First logged 403 Access Denied error for load_manifests on staging.manifests. | E6 |
| 2026-12-20T06:15:00Z | mart_freshness alert fires as freshness reaches 128 minutes. | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| The IAM policy removal of roles/bigquery.dataEditor from sa-composer service account caused 403 permission errors on staging tables. | confirmed | Audit logs confirm the role removal at 03:55:00Z, followed immediately by 403 errors referencing the exact service account starting at 04:10:00Z. E6, E7 |
| A recent provider pin update on python packages broke BigQuery client authentication or write calls. | ruled_out | The error is an explicit server-side authorization denial (403 Permission bigquery.tables.updateData denied) rather than a client library or compatibility failure. E3, E6 |
| Upstream GCS landing or ingestion API connectivity issues are preventing raw data delivery. | ruled_out | Pipeline logs confirm that DAG failures stem exclusively from explicit BigQuery authorization failures rather than transport issues or upstream payload drops. E4, E6 |

### Evidence gaps
- None reported.

### Evidence check: PASSED (4/4 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
An IAM policy change under SEC-118 incorrectly removed the roles/bigquery.dataEditor role from the Composer service account (sa-composer@acme-shipments-prod.iam.gserviceaccount.com). This triggered 403 Access Denied errors when attempting to load manifests and broke the shipments pipeline, causing downstream consumers to fail and firing freshness alerts.

### Immediate mitigation
1. Restore the roles/bigquery.dataEditor role (or a custom role granting equivalent table update/data editor permissions) to the Composer service account sa-composer@acme-shipments-prod.iam.gserviceaccount.com on project acme-shipments-prod. _(owner: Security/IAM Administrator or Cloud Platform Team)_
2. Trigger a backfill or manual unpause/rerun of the failed composer_shipments_hourly DAG runs starting from 2026-12-20T04:05:00Z. _(owner: Data Engineering / Analytics Engineering)_

### Permanent fix
1. Update the least-privilege automation scripts or review process associated with SEC-118 to exclude service accounts tied to active data ingestion/orchestration pipelines (such as Composer SAs) from automatic editor role removal. _(owner: Security Engineering / IAM Team)_
2. Implement Infrastructure-as-Code (Terraform) definitions for service account permissions to ensure desired IAM bindings are enforced and immune to manual or overly aggressive script-based pruning. _(owner: Platform Engineering)_

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Granting broad editor permissions could temporarily violate strict least-privilege principles until a more granular custom role is scoped. | low | Limit the scope of the role assignment specifically to the staging dataset or project as required, and follow up with a scoped custom role if necessary. |
| Rerunning historical DAGs could cause duplicate or overlapping writes if idempotent safety checks are missing. | low | Ensure downstream load tasks use partition overwrites or idempotent table updates before kicking off the backfill. |

### Impact
Applying the change restores pipeline operations, clears the 403 authorization errors, and recovers data freshness for downstream services like eta_service, ops_dashboard, and finance_export. Not applying the change leaves key reporting and operational dependencies starved of data, maintaining SEV2 severity.

### Validation approach
- Verify that subsequent runs of composer_shipments_hourly complete with 0 errors in logs.
- Check that table updates and manifest loadings succeed without 403 Access Denied messages.
- Monitor metrics to confirm bq_mart_shipments_daily freshness returns below the 120-minute threshold and row publication resumes to normal baseline values (~5,973 rows).
- Confirm downstream alerts (e.g., mart_freshness) auto-resolve.

### Rollback plan
- If the fix causes unexpected security violations or regressions, remove the specific role binding added during mitigation and re-apply a strictly scoped custom dataset-level editor role.

### Alternatives considered
- Migrating the Composer service account to execute queries via impersonation (rejected as too complex for an immediate incident response).
- Granting dataset-level permissions instead of project-level roles (viable alternative, but project-level re-granting is the fastest direct path to restore functionality).

### Preventive actions
- Add automated integration tests verifying pipeline service account permissions against staging and mart datasets during CI/CD deployments.
- Configure alerts for IAM policy modifications affecting production service accounts associated with active data pipelines.
- Establish a service account tagging standard to protect active pipeline service accounts from automated least-privilege sweep scripts.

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
| E6 | search_logs | component=composer_shipments_hourly, min_severity=ERROR |
| E7 | search_audit_logs | query=roles/bigquery.dataEditor |

## 7. Usage
- Tool calls: 7
- gemini-3.5-flash-lite: 6 calls, 35805 input / 5355 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
