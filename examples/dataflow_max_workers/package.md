# Approval package PKG-dataflow_max_workers

**Status:** AWAITING APPROVAL  
**Created:** 2026-12-26T19:55:44+00:00

> This package is advisory. The agent has not changed any code, configuration or infrastructure. Nothing will be applied without a human engineer's decision.

## 1. Signal
- **events_backlog_age above threshold** (`SIG-dataflow_max_workers`) from cloud-monitoring at 2026-12-20T06:15:00Z
- Component: shipment_events; metric: oldest_unacked_age_s = 2050.0 (threshold 900.0)

## 2. Detection and triage
- **Real incident:** yes (confidence 95%)
- **Failure domain:** `infra_config`. A recent configuration/infrastructure change capped Dataflow workers for year-end budget right before the incident onset, directly limiting pipeline throughput and causing an increasing Pub/Sub backlog and system lag.
- **Severity:** SEV2. Key event-streaming pipeline SLA is broken with significant system lag and backlog buildup affecting downstream processing, but no data loss is reported.
- **Affected:** shipment_events, dataflow_events_stream

## 3. Root cause
- **Verdict:** root cause identified
- **Confidence:** 95%. Direct commit evidence shows the max workers reduction, and matching logs show immediate throughput drop below the input rate starting right after deployment.
- **What:** A cost-saving configuration change capped the Dataflow pipeline max_workers at 2 instead of 20, restricting processing capacity and causing a massive message backlog and system lag.
- **Where:** dataflow_events_stream
- **Trigger:** Commit c91ba9e capping Dataflow workers for year-end budget
- **Failure domain:** `infra_config`
- **Blast radius:** shipment_events, dataflow_events_stream, bq_raw_tracking_events, composer_shipments_hourly

### Causal chain
1. Commit c91ba9e updated config/pipeline.yaml to reduce Dataflow max_workers from 20 to 2 `E6`
    - `E6`: "-  max_workers: 20
+  max_workers: 2"
2. Deployment updated the Dataflow job with the new pipeline options `E3`
    - `E3`: "[2026-12-20T01:45:00Z] DEPLOY dataflow_events_stream version=v2.8.1 commit=c91ba9e by=ci-deployer update job with new pipeline options"
3. Pipeline throughput fell below the incoming message rate, causing system lag and backlog buildup `E4`
    - `E4`: "[2026-12-20T02:07:00Z] dataflow_events_stream WARNING: Throughput 1427/s below input rate 3258/s; system lag 40s"
4. Pub/Sub subscription backlog age crossed the alert threshold `E1`
    - `E1`: "[2026-12-20T06:15:00Z] firing events_backlog_age on shipment_events: value=2050 threshold=900 oldest unacked message age above 15 min"

### Timeline
| Time | Event | Evidence |
|---|---|---|
| 2026-12-20T01:15:00Z | Commit c91ba9e created to cap Dataflow workers | E3 |
| 2026-12-20T01:45:00Z | Dataflow stream deployed with updated pipeline options | E3 |
| 2026-12-20T02:00:00Z | System lag and message backlog onset begins | E2 |
| 2026-12-20T02:07:00Z | Dataflow logs first throughput warning | E4 |
| 2026-12-20T06:15:00Z | Events backlog age alert fires | E1 |

### Hypotheses considered
| Hypothesis | Status | Reasoning |
|---|---|---|
| Dataflow worker capping introduced by recent cost-saving commit c91ba9e restricted processing capacity below the incoming message rate. | confirmed | Direct diff of commit c91ba9e shows max_workers changed from 20 to 2, directly explaining the throughput bottleneck. E3, E6, E8 |
| External dependency connection pool exhaustion or rate-limiting on carrier API is slowing down processing. | ruled_out | Sporadic connection pool warnings occurred well after the backlog started building and did not cause a systemic slowdown. E2, E4, E9 |

### Evidence gaps
- None reported.

### Evidence check: PASSED (4/4 citations verified against retrieved evidence)

## 4. Recommended remediation (not applied)
A cost-saving commit c91ba9e capped the Dataflow pipeline max_workers at 2 instead of 20, restricting processing capacity and causing a massive message backlog and system lag. The recommended change is to revert max_workers back to 20.

### Immediate mitigation
1. Revert the max_workers setting in config/pipeline.yaml from 2 to 20 or reapply the previous pipeline configuration. _(owner: Data Platform / FinOps Team)_
2. Trigger a deployment/update of the Dataflow job to pick up the restored max_workers value. _(owner: CI/CD Pipeline / DevOps)_

### Permanent fix
1. Establish a resource review policy requiring data platform approval before modifying streaming pipeline infrastructure limits like max_workers. _(owner: Data Platform Architecture)_
2. Implement automated load testing for configuration changes affecting pipeline resource limits. _(owner: QA / Testing Team)_

### Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Increasing max_workers back to 20 will increase cloud compute costs, contradicting the initial cost-saving objective. | high | Coordinate with FinOps to identify alternative cost reduction strategies that do not breach pipeline service level agreements (SLAs). |

### Impact
Applying the change restores pipeline throughput, clears the Pub/Sub backlog, and returns system lag to baseline levels. Not applying the change will result in continued growth of the message backlog, potential data freshness SLA breaches, and downstream reporting delays.

### Validation approach
- Verify via monitoring that Dataflow max_workers scales up beyond 2 under load.
- Confirm that pipeline throughput exceeds the incoming message rate (throughput > 3200/s).
- Monitor metric anomalies to ensure backlog_messages and system_lag_s return to baseline levels.
- Check that the firing alert events_backlog_age resolves.

### Rollback plan
- If unexpected resource scaling issues occur post-revert, adjust max_workers to an intermediate value (e.g., 10) rather than dropping immediately back to 2.

### Alternatives considered
- Optimizing pipeline code to run efficiently on 2 workers (ruled out because processing overhead and incoming message rate of ~3258/s vastly exceed single-worker capacity).

### Preventive actions
- Add unit or configuration validation tests that check minimum required worker allocations for streaming pipelines.
- Configure alerting on pipeline throughput dropping below input message rates before backlog age critical thresholds are breached.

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
| E5 | get_dependencies | component=shipment_events, direction=both |
| E6 | show_commit | ref=c91ba9e |
| E7 | search_logs | component=dataflow_events_stream, start=2026-12-20T01:00:00Z, min_severity=WARNING |
| E8 | read_repo_file | ref=c91ba9e, path=config/pipeline.yaml |
| E9 | search_logs | start=2026-12-20T01:00:00Z, min_severity=WARNING, component=ingest_tracking |
| E10 | show_commit | ref=c91ba9e |
| E11 | show_commit | ref=c91ba9e |

## 7. Usage
- Tool calls: 11
- gemini-3.5-flash-lite: 9 calls, 44728 input / 5659 output tokens
- gemini-3.1-flash-lite: 5 calls, 36165 input / 2141 output tokens

## 8. Decision
- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.
