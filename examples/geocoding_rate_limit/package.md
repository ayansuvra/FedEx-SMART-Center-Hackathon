# Approval package PKG-geocoding_rate_limit

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:56:03+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **shipments_hourly DAG failing** (`SIG-geocoding_rate_limit`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: composer_shipments_hourly; metric: task_failures = 1.0 (threshold 0.0)

## 2. Detection and triage
- **Real incident:** yes (confidence 95%)
- **Failure domain:** `api_dependency`. The upstream geocoding vendor API is returning 429 Too Many Requests (HTTP 429 Client Error: Too Many Requests for url https://api.geo-vendor.example/v2/geocode with X-RateLimit-Remaining: 0 and X-Plan: free), which causes the enrich_geocode task to fail repeatedly and blocks downstream pipeline tasks.
- **Severity:** SEV2. Key pipeline shipments_hourly is broken and downstream tables/dashboards (bq_mart_shipments_daily, ops_dashboard, finance_export) are impacted or experiencing degraded freshness, but no data loss has occurred.
- **Affected:** composer_shipments_hourly, geocoding_api, bq_mart_shipments_daily

## 3. Root cause
- **Verdict:** root cause identified
- **Confidence:** 95%. Direct evidence links the invoice payment failure, the vendor's Free plan enforcement (X-Plan: free, X-RateLimit-Limit: 50), and the exact 429 Too Many Requests errors causing task failures in the shipments_hourly DAG.
- **What:** An unpaid geocoding vendor invoice due to an expired credit card caused the vendor to automatically downgrade the account from the Business plan to the Free plan (capped at 50 requests), leading to HTTP 429 rate limit errors in the shipments pipeline.
- **Where:** geocoding_api
- **Trigger:** Invoice #88213 payment failure resulting in account plan downgrade
- **Failure domain:** `api_dependency`
- **Blast radius:** bq_staging_shipments, bq_mart_shipments_daily, eta_service, ops_dashboard, finance_export

### Causal chain
1. Invoice #88213 failed payment due to an expired credit card on file `E6`
    - `E6`: "Invoice #88213 payment failed: card on file expired"
2. The vendor downgraded the account plan from Business to Free with a strict limit of 50 requests `E6` `E4`
    - `E6`: "The vendor states the account moves to the Free plan within"
    - `E4`: "(X-RateLimit-Limit: 50; X-RateLimit-Remaining: 0; X-Plan: free)"
3. The shipments_hourly DAG's enrich_geocode task exceeded the new strict rate limit `E4`
    - `E4`: "enrich_geocode: HTTPError: 429 Client Error: Too Many Requests for url"
4. Downstream tasks were skipped, causing data freshness degradation and alerting the on-call team `E4` `E1`
    - `E4`: "Task dq_checks skipped: upstream_failed"
    - `E1`: "firing composer_task_failures on composer_shipments_hourly: value=1 threshold=0"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-19T00:00:00Z | Invoice #88213 payment failed due to expired credit card | E6 |
| 2026-12-20T00:15:00Z | Commit 113e4a7 landed adding logging on failure | E3, E8 |
| 2026-12-20T03:00:00Z | Geocoding API HTTP 429 error rate surged | E2 |
| 2026-12-20T03:13:00Z | First enrich_geocode task failure recorded with 429 Too Many Requests | E4, E7 |
| 2026-12-20T06:15:00Z | Alert composer_task_failures fired for composer_shipments_hourly | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| The external geocoding API tier was downgraded due to a failed invoice payment, causing rate limit exceedance. | confirmed | Direct log evidence shows X-Plan: free and X-RateLimit-Limit: 50 along with knowledge base records indicating invoice #88213 failed payment. E4, E6, E7 |
| A recent code change or traffic surge increased request volume beyond limits. | ruled_out | Commit 113e4a7 only added a print statement for logging failed postcodes and did not alter request volume or batch sizes. E3, E8 |
| Network or credential misconfiguration caused anonymous strict rate limiting. | ruled_out | API responses explicitly show the account is mapped to the free tier plan with standard vendor headers, ruling out a credential or routing misconfiguration. E4, E7 |

### Evidence gaps
- None reported.

### Evidence check: PASSED (6/6 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
Resolve the geocoding vendor account downgrade by updating the payment method for invoice #88213 and restoring the Business plan tier, then resume and backfill the failed composer_shipments_hourly DAG runs.

### Immediate mitigation
1. Update the credit card on file with the geocoding vendor to pay invoice #88213 and restore the Business plan quota. _(owner: finance-ops / procurement)_
2. Trigger manual clearance or verify account plan status via API response headers (X-Plan: business) once payment is processed. _(owner: data-platform)_
3. Clear or rerun the failed enrich_geocode and downstream tasks in composer_shipments_hourly DAG. _(owner: data-platform)_

### Permanent fix
1. Set up automated billing notifications and a secondary/backup payment method for the geocoding vendor account to prevent expiration-based downgrades. _(owner: finance-ops)_
2. Implement circuit breakers or graceful degradation in lib/geocode.py to alert early when plan downgrades or unexpected strict rate-limiting headers (X-Plan: free) are detected before complete pipeline failure. _(owner: data-platform)_

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Payment processing delay from the vendor side keeping the account on the Free plan longer than expected. | medium | Contact vendor support directly to manually force-refresh the account tier after updating payment information. |

### Impact
Applying the fix restores data freshness across downstream datasets (bq_mart_shipments_daily, eta_service, ops_dashboard, finance_export) and resolves the 429 rate limit errors. Not applying the fix leaves the shipments pipeline blocked, causing ongoing data staleness in downstream reporting and operational tools.

### Validation approach
- Verify that geocoding API responses return X-Plan: business and normal rate limits.
- Confirm that http_429_rate metric returns to baseline mean (~0.001).
- Ensure composer_shipments_hourly runs successfully and downstream table bq_mart_shipments_daily updates row counts and freshness metrics.

### Rollback plan
- Since the remediation involves billing and vendor account tier restoration, rollback is not applicable unless a billing error occurs, in which case finance must coordinate with vendor support.

### Alternatives considered
- Temporarily throttling batch sizes in lib/geocode.py to fit within the 50 request free tier limit. Considered impractical because it would severely degrade pipeline throughput and processing time.

### Preventive actions
- Add automated alerts for unexpected plan changes or vendor header modifications (e.g., detecting X-Plan: free in production logs).
- Establish a calendar reminder for corporate credit card expirations associated with critical external data vendors.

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
| E5 | get_dependencies | component=composer_shipments_hourly, direction=both |
| E6 | search_knowledge_base | query=geocoding API rate limit free tier 50 shipments_hourly |
| E7 | search_logs | query=429, component=composer_shipments_hourly |
| E8 | show_commit | ref=113e4a7 |

## 7. Usage
- Tool calls: 8
- gemini-3.5-flash-lite: 7 calls, 46068 input / 5238 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
