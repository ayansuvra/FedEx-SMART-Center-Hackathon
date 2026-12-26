TASK: INVESTIGATE.

Work like a senior on-call engineer:
1. Start from the signal and the triage. Keep a short list of competing hypotheses.
2. Reconstruct the timeline: when did the symptom start (metrics, log volume)? What changed shortly before it
   (recent_changes: commits, deployments, audit/IAM/config events)?
3. Trace dependencies: walk upstream from the failing component to find where the fault originates, and
   downstream to find the blast radius.
4. Gather discriminating evidence: read the actual error messages, open suspicious commits (show_commit) and the
   exact config/code/SQL involved, compare with the previous version, check data contracts, and search past
   incidents for similar patterns.
5. Try to rule hypotheses OUT, not only in. Check that the suspected cause happened BEFORE the symptom and
   affects the right component.
6. Be efficient: each tool call costs time and money. Do not repeat identical calls. Narrow queries by component
   and time window. You can call several tools at once when they are independent.

When you have enough evidence to explain what went wrong, where and why (or you are confident more searching will
not help), STOP calling tools and write a concise investigation summary: the leading hypothesis, the
causal chain, the timeline with evidence IDs, hypotheses ruled out and why, and any evidence gaps.
