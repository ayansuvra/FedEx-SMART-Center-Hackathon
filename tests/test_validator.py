from agent import validator
from agent.schemas import CausalStep, Citation, Evidence, RCAReport

STORE = {"E1": Evidence(evidence_id="E1", tool="search_logs", args={}, source="logs",
                        content="ERROR: Failed to obtain access token: invalid_grant: Invalid JWT Signature."),
         "E2": Evidence(evidence_id="E2", tool="recent_changes", args={}, source="audit",
                        content="AUDIT action=google.iam.admin.v1.DeleteServiceAccountKey resource=sa-x")}


def rca(citations, confidence=0.9, verdict="root_cause_identified", gaps=None):
    return RCAReport(verdict=verdict, root_cause="x", failure_domain="auth_connectivity", component="c", trigger="t",
                     confidence=confidence, confidence_rationale="r",
                     causal_chain=[CausalStep(step="s", citations=citations)], timeline=[], hypotheses=[],
                     evidence_gaps=gaps or [])


def test_valid_citations_pass():
    r = rca([Citation(evidence_id="E1", quote="invalid_grant: Invalid JWT Signature"),
             Citation(evidence_id="E2", quote="DeleteServiceAccountKey")])
    assert validator.validate(r, STORE).ok


def test_fabricated_evidence_rejected():
    r = rca([Citation(evidence_id="E7", quote="anything"), Citation(evidence_id="E1", quote="network outage in us-east1")])
    res = validator.validate(r, STORE)
    assert not res.ok and res.valid_citations == 0 and len(res.problems) >= 2


def test_low_confidence_requires_gaps_and_enforce_downgrades():
    r = rca([Citation(evidence_id="E9", quote="made up")], confidence=0.95)
    res = validator.validate(r, STORE)
    fixed = validator.enforce(r, res, STORE)
    assert fixed.verdict == "probable_cause" and fixed.confidence <= 0.5 and fixed.evidence_gaps
    assert not validator.validate(rca([], confidence=0.4, verdict="inconclusive"), STORE).ok
