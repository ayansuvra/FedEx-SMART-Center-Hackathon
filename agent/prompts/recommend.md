TASK: RECOMMEND A REMEDIATION (advisory only; a human engineer decides and applies it).

Given the validated root-cause report, propose:
- summary of the recommended change;
- immediate_mitigation: steps to restore service quickly (e.g. revert, rerun, backfill, pause a consumer);
- permanent_fix: steps that remove the root cause;
- risks: what could go wrong if the change is applied, with likelihood and mitigation;
- impact: business and technical impact of applying the change AND of not applying it (data freshness, consumers,
  cost, downtime);
- validation_approach: concrete checks that prove the fix worked (metrics returning to baseline, row counts,
  data-quality checks, a dry run in a non-production environment);
- rollback_plan: exactly how to undo the change if validation fails;
- alternatives_considered and preventive_actions (tests, alerts, contracts, guards).
Cite evidence for the facts the recommendation depends on. Never state or imply the agent has applied anything.
If the verdict is inconclusive, recommend the safest next diagnostic steps and containment only.
If it is a false alarm, recommend no change to the platform; suggest how to tune the alert instead.
