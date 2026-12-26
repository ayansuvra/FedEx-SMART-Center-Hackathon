"""Human-readable rendering of the approval package (deliverable D2)."""
from __future__ import annotations

from .schemas import ApprovalPackage


def _cites(cs) -> str:
    return " ".join(f"`{c.evidence_id}`" for c in cs)


def package_markdown(p: ApprovalPackage) -> str:
    s, t, r, v = p.signal, p.triage, p.rca, p.validation
    L = [
        f"# Approval package {p.package_id}",
        "",
        f"**Status:** {p.status.upper().replace('_', ' ')}  ",
        f"**Created:** {p.created_at}",
        "",
        f"> {p.statement}",
        "",
        "## 1. Signal",
        f"- **{s.title}** (`{s.signal_id}`) from {s.source} at {s.fired_at}",
        f"- Component: {s.component or 'n/a'}; metric: {s.metric or 'n/a'} = {s.observed_value} (threshold {s.threshold})",
        "",
        "## 2. Detection and triage",
        f"- **Real incident:** {'yes' if t.is_real_incident else 'no (false alarm)'} (confidence {t.confidence:.0%})",
        f"- **Failure domain:** `{t.failure_domain}`. {t.failure_domain_rationale}",
        f"- **Severity:** {t.severity.value}. {t.severity_rationale}",
        f"- **Affected:** {', '.join(t.affected_components) or 'n/a'}",
        "",
        "## 3. Root cause",
        f"- **Verdict:** {r.verdict.replace('_', ' ')}",
        f"- **Confidence:** {r.confidence:.0%}. {r.confidence_rationale}",
        f"- **What:** {r.root_cause}",
        f"- **Where:** {r.component}",
        f"- **Trigger:** {r.trigger}",
        f"- **Failure domain:** `{r.failure_domain}`",
        f"- **Blast radius:** {', '.join(r.blast_radius) or 'n/a'}",
        "",
        "### Causal chain",
    ]
    for i, step in enumerate(r.causal_chain, 1):
        L.append(f"{i}. {step.step} {_cites(step.citations)}")
        for c in step.citations:
            L.append(f"    - `{c.evidence_id}`: \"{c.quote}\"")
    L += ["", "### Timeline", "| Time | Event | Evidence |", "|---|---|---|"]
    for e in r.timeline:
        L.append(f"| {e.timestamp} | {e.event} | {', '.join(e.evidence_ids)} |")
    L += ["", "### Hypotheses considered", "| Hypothesis | Status | Reasoning |", "|---|---|---|"]
    for h in r.hypotheses:
        L.append(f"| {h.statement} | {h.status} | {h.reasoning} {', '.join(h.evidence_ids)} |")
    L += ["", "### Evidence gaps"]
    L += [f"- {g}" for g in r.evidence_gaps] or ["- None reported."]
    L += ["", f"### Evidence check: {'PASSED' if v.ok else 'ISSUES FOUND'} "
              f"({v.valid_citations}/{v.total_citations} citations verified against retrieved evidence)"]
    L += [f"- {x}" for x in v.problems]

    if p.remediation:
        m = p.remediation
        L += ["", "## 4. Recommended remediation (not applied)", m.summary, "", "### Immediate mitigation"]
        L += [f"{x.order}. {x.action}" + (f" _(owner: {x.owner_hint})_" if x.owner_hint else "")
              + ("" if x.reversible else " **[not easily reversible]**") for x in m.immediate_mitigation]
        L += ["", "### Permanent fix"]
        L += [f"{x.order}. {x.action}" + (f" _(owner: {x.owner_hint})_" if x.owner_hint else "")
              + ("" if x.reversible else " **[not easily reversible]**") for x in m.permanent_fix]
        L += ["", "### Risks", "| Risk | Likelihood | Mitigation |", "|---|---|---|"]
        L += [f"| {x.risk} | {x.likelihood} | {x.mitigation} |" for x in m.risks]
        L += ["", "### Impact", m.impact, "", "### Validation approach"] + [f"- {x}" for x in m.validation_approach]
        L += ["", "### Rollback plan"] + [f"- {x}" for x in m.rollback_plan]
        if m.alternatives_considered:
            L += ["", "### Alternatives considered"] + [f"- {x}" for x in m.alternatives_considered]
        if m.preventive_actions:
            L += ["", "### Preventive actions"] + [f"- {x}" for x in m.preventive_actions]

    flagged = [e for e in p.evidence if e.injection_flags]
    L += ["", "## 5. Safety notes",
          f"- Secrets / personal data masked in retrieved evidence: {sum(e.redactions for e in p.evidence)} value(s).",
          f"- Evidence containing instruction-like text (treated as data, not followed): "
          f"{', '.join(e.evidence_id for e in flagged) or 'none'}."]
    L += ["", "## 6. Evidence index", "| ID | Tool | Arguments |", "|---|---|---|"]
    for e in p.evidence:
        args = ", ".join(f"{k}={v}" for k, v in e.args.items())
        L.append(f"| {e.evidence_id} | {e.tool} | {args.replace('|', '/')} |")
    u = p.usage or {}
    L += ["", "## 7. Usage", f"- Tool calls: {u.get('tool_calls', 0)}"]
    for model, vals in (u.get("models") or {}).items():
        L.append(f"- {model}: {vals.get('calls', 0)} calls, {vals.get('input_tokens', 0)} input / "
                 f"{vals.get('output_tokens', 0)} output tokens")
    L += ["", "## 8. Decision"]
    if p.decision:
        d = p.decision
        L.append(f"- **{d.decision.upper()}** by {d.reviewer} at {d.decided_at}. {d.notes}")
    else:
        L.append("- Awaiting a human engineer: **approve**, **reject** or **send back** with notes.")
    return "\n".join(L) + "\n"
