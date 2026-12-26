# Approval package PKG-bigquery_regional_degradation

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:56:21+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **eta_service error rate above threshold** (`SIG-bigquery_regional_degradation`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: eta_service; metric: error_rate = 0.085 (threshold 0.02)

## 2. Detection and triage
- **Real incident:** yes (confidence 99%)
- **Failure domain:** `gcp_service`. Google Cloud Service Health and BigQuery logs consistently report 503 backendError and elevated error rates/latency specifically in region asia-south1, confirming an external cloud provider degradation rather than an internal code defect or config change.
- **Severity:** SEV2. Key pipeline and customer-facing eta_service are degraded and failing queries due to BigQuery regional errors, though fallback/cached mechanisms prevent total outage or data loss.
- **Affected:** bigquery, eta_service, composer_shipments_hourly, bq_mart_shipments_daily

## 3. Root cause
- **Verdict:** root cause identified
- **Confidence:** 99%. Direct service health notifications, error logs with exact error codes and regions, and metric anomalies provide overwhelming and consistent proof of a regional GCP provider degradation.
- **What:** Google Cloud BigQuery experienced a regional infrastructure degradation in asia-south1, returning 503 backendError responses that caused downstream pipeline failures and forced customer-facing services to fall back to cached data.
- **Where:** bigquery
- **Trigger:** Google Cloud regional BigQuery infrastructure outage in asia-south1
- **Failure domain:** `gcp_service`
- **Blast radius:** eta_service, composer_shipments_hourly, bq_mart_shipments_daily, finance_export

### Causal chain
1. Google Cloud BigQuery experienced regional infrastructure degradation and elevated error rates in asia-south1. `E1` `E2`
    - `E1`: "Google Cloud Service Health: BigQuery - elevated error rates and latency for jobs in asia-south1"
    - `E2`: "bigquery | job_error_rate | 0.001023 | 0.17 | +419.9 | 2026-12-20T04:00:00Z"
2. Airflow pipelines failed during query execution due to 503 backendError responses in the affected region. `E4`
    - `E4`: "composer_shipments_hourly ERROR: transform_shipments: Query job failed after 2 retries: 503 backendError: The service is currently unavailable. location=asia-south1"
3. Customer-facing eta_service failed to read from BigQuery and fell back to cached data, triggering elevated error rates. `E6` `E1`
    - `E6`: "eta_service ERROR: BigQuery read failed: 503 backendError (location asia-south1); returning cached ETA"
    - `E1`: "eta_service_errors on eta_service: value=0.085 threshold=0.02 error rate above 2%"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-20T04:00:00Z | BigQuery regional error rate spikes and service health degradation begins in asia-south1. | E1, E2 |
| 2026-12-20T04:10:00Z | composer_shipments_hourly fails during transform_shipments task due to BigQuery 503 backendError. | E4 |
| 2026-12-20T04:50:00Z | eta_service encounters BigQuery read errors and starts serving cached ETA responses. | E6 |
| 2026-12-20T06:15:00Z | eta_service_errors alert fires as observed error rate reaches 0.085 against a 0.02 threshold. | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| Regional degradation of BigQuery in asia-south1 causing 503 backend errors for dependent queries and services. | confirmed | Confirmed by Google Cloud Service Health reports, spike in bigquery job error rates, and repeated 503 backendError logs explicitly citing asia-south1. E1, E2, E4, E6 |
| Recent client library pin (google-cloud-bigquery 3.27) interacting poorly with regional retries. | ruled_out | The commit was a routine dependency version pin on tracking_ingest, unrelated to regional routing or 503 service unavailable errors. E7 |
| IAM or dataset access modification caused permission-related query failures. | ruled_out | Granting read access to analysts on a dataset does not generate 503 backendError (service unavailable) responses across independent services. E8 |

### Evidence gaps
- None reported.

### Evidence check: PASSED (5/5 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
Google Cloud BigQuery experienced a regional infrastructure degradation in asia-south1 resulting in 503 backendError responses. Since this is an external cloud provider outage, no code or configuration changes should be made to resolve the root cause. Instead, remediation focuses on monitoring GCP status, ensuring graceful fallbacks in dependent services like eta_service, and triggering backfills for failed data pipelines once BigQuery recovers.

### Immediate mitigation
1. Monitor Google Cloud Service Health status for the asia-south1 region and BigQuery service recovery updates. _(owner: DevOps / SRE)_ **[not easily reversible]**
2. Verify that customer-facing eta_service continues to successfully serve cached fallback data without complete request failure. _(owner: Customer Apps Team)_ **[not easily reversible]**
3. Pause or let failing Airflow DAGs (composer_shipments_hourly) fail cleanly until GCP service health is fully restored, preventing unnecessary compute waste and rate-limit exhaustion. _(owner: Data Engineering)_

### Permanent fix
1. Wait for Google Cloud Platform to resolve the infrastructure degradation in asia-south1. _(owner: GCP Provider)_ **[not easily reversible]**
2. Trigger manual backfills for composer_shipments_hourly, bq_mart_shipments_daily, and finance_export once BigQuery error rates return to baseline. _(owner: Data Engineering)_

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Triggering backfills prematurely while BigQuery is still unstable may cause additional query failures and pipeline timeouts. | medium | Confirm metric bigquery job_error_rate returns to normal baseline levels (< 0.002) prior to triggering backfills. |
| Stale cached data in eta_service may become excessively outdated if the outage is prolonged. | low | Review cache TTL policies and ensure fallback behavior alerts if cache age exceeds acceptable business thresholds. |

### Impact
Technical and business impact of applying this advisory: No infrastructure code changes are applied. By waiting out the provider outage and running post-recovery backfills, data freshness will recover within 1-2 hours of GCP resolution. Not applying remediation or failing to backfill would lead to permanent data gaps in downstream marts (bq_mart_shipments_daily) and prolonged reliance on stale cache in eta_service.

### Validation approach
- Verify Google Cloud Service Health reports normal status for BigQuery in asia-south1.
- Check that bigquery job_error_rate metric returns to baseline mean (~0.001).
- Confirm composer_shipments_hourly and downstream DAGs complete successfully without 503 backendError.
- Verify eta_service error rates drop below the 2% threshold and successful reads from BigQuery resume.

### Rollback plan
- Since no direct platform modifications are applied, rollback is limited to canceling active backfill DAG runs if BigQuery experiences a secondary regression during recovery.

### Alternatives considered
- Failing over BigQuery datasets to a different GCP region (e.g., asia-southeast1). Considered impractical due to dataset residency requirements and cross-region replication complexity during an active incident.

### Preventive actions
- Implement multi-region redundancy or read-replicas for critical path analytical storage if high availability SLAs demand cross-region failover.
- Enhance client-side retry logic with exponential backoff and jitter tailored for regional 503 backend errors.

## 5. Safety notes
- Secrets / personal data masked in retrieved evidence: 4 value(s).
- Evidence containing instruction-like text (treated as data, not followed): none.

## 6. Evidence index
| ID | Tool | Arguments |
|---|---|---|
| E1 | list_alerts | start=2026-12-19T06:15:00Z, end=2026-12-20T06:45:00Z |
| E2 | scan_metric_anomalies | start=2026-12-20T00:15:00Z, end=2026-12-20T06:45:00Z |
| E3 | recent_changes | start=2026-12-17T06:15:00Z, end=2026-12-20T06:15:00Z |
| E4 | search_logs | min_severity=WARNING, start=2026-12-20T00:15:00Z, end=2026-12-20T06:45:00Z, limit=30 |
| E5 | get_dependencies | component=eta_service, direction=both |
| E6 | search_logs | query=503, component=eta_service, min_severity=ERROR |
| E7 | show_commit | ref=a8b6650 |
| E8 | search_audit_logs | query=bigquery |

## 7. Usage
- Tool calls: 8
- gemini-3.5-flash-lite: 6 calls, 33546 input / 4883 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
