"""Rule R4: every root-cause claim must cite evidence the agent actually retrieved.

The validator checks every citation in the report against the evidence store:
the ID must exist, and the quote must really appear in that evidence's content
(after whitespace/case normalisation). It also enforces the weak-evidence rule (R8).
"""
from __future__ import annotations

import re

from .schemas import Citation, Evidence, RCAReport, ValidationResult


def _norm(s: str) -> str:
    s = s.lower().replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[`*]", "", s)
    return re.sub(r"\s+", " ", s).strip(" .\"'")


def citation_ok(c: Citation, store: dict[str, Evidence]) -> tuple[bool, str]:
    ev = store.get(c.evidence_id.strip())
    if ev is None:
        return False, f"{c.evidence_id}: no such evidence was retrieved"
    q = _norm(c.quote)
    if len(q) < 4:
        return False, f"{c.evidence_id}: quote too short to verify"
    body = _norm(ev.content)
    if q in body:
        return True, ""
    # allow a quote stitched from a couple of fragments with "..."
    parts = [p for p in (_norm(x) for x in re.split(r"\.\.\.|…", c.quote)) if len(p) >= 4]
    if len(parts) > 1 and all(p in body for p in parts):
        return True, ""
    return False, f"{c.evidence_id}: quote not found in that evidence: {c.quote[:80]!r}"


def validate(rca: RCAReport, store: dict[str, Evidence]) -> ValidationResult:
    problems: list[str] = []
    total = valid = 0
    for i, step in enumerate(rca.causal_chain, 1):
        if not step.citations and rca.verdict != "inconclusive":
            problems.append(f"causal step {i} has no citation: {step.step[:80]!r}")
        for c in step.citations:
            total += 1
            ok, why = citation_ok(c, store)
            valid += ok
            if not ok:
                problems.append(f"causal step {i}: {why}")
    for ev in rca.timeline:
        for eid in ev.evidence_ids:
            if eid not in store:
                problems.append(f"timeline event cites unknown evidence {eid}")
    for h in rca.hypotheses:
        for eid in h.evidence_ids:
            if eid not in store:
                problems.append(f"hypothesis cites unknown evidence {eid}")
    if rca.confidence < 0.7 and not rca.evidence_gaps:
        problems.append("confidence is below 0.7 but no evidence_gaps are listed")
    if rca.verdict == "root_cause_identified" and rca.confidence < 0.7:
        problems.append("verdict root_cause_identified with confidence below 0.7")
    if rca.verdict in ("root_cause_identified", "probable_cause") and valid < 2:
        problems.append("fewer than two verifiable citations support the root cause")
    return ValidationResult(ok=not problems, total_citations=total, valid_citations=valid, problems=problems)


def enforce(rca: RCAReport, result: ValidationResult, store: dict[str, Evidence]) -> RCAReport:
    """After retries run out: drop unverifiable citations and downgrade the claim honestly."""
    data = rca.model_copy(deep=True)
    for step in data.causal_chain:
        step.citations = [c for c in step.citations if citation_ok(c, store)[0]]
    for ev in data.timeline:
        ev.evidence_ids = [e for e in ev.evidence_ids if e in store]
    for h in data.hypotheses:
        h.evidence_ids = [e for e in h.evidence_ids if e in store]
    unsupported = [s.step for s in data.causal_chain if not s.citations]
    if unsupported:
        data.confidence = min(data.confidence, 0.5)
        data.evidence_gaps += [f"Unverified link in causal chain (no retrieved evidence): {s}" for s in unsupported]
        if data.verdict == "root_cause_identified":
            data.verdict = "probable_cause"
    if data.verdict == "root_cause_identified" and data.confidence < 0.7:
        data.verdict = "probable_cause"
    if data.confidence < 0.7 and not data.evidence_gaps:
        data.evidence_gaps.append("Confidence is limited; the validator could not confirm all supporting evidence.")
    data.confidence_rationale += f" [Validator: {len(result.problems)} problem(s) remained after retries; claims downgraded.]"
    return data
