"""End-to-end workflow with a scripted model: triage -> investigate -> diagnose -> validate ->
recommend -> package -> human gate. Checks the gate cannot be skipped."""
import json

from langchain_core.messages import AIMessage

from agent.graph import IncidentAgent
from agent.schemas import (CausalStep, Citation, Hypothesis, RCAReport, Remediation, RemediationStep, Risk,
                           Severity, TimelineEvent, Triage)
from agent.settings import Settings
from tests.fake_llm import FakeLLM

TRIAGE = Triage(is_real_incident=True, confidence=0.8, failure_domain="auth_connectivity", failure_domain_rationale="r",
                severity=Severity.SEV2, severity_rationale="r", affected_components=["ingest_tracking"],
                initial_hypotheses=["credential problem"], citations=[])


def make_rca(messages):
    text = messages[-1].content
    # cite evidence IDs that exist in the catalogue the agent built
    assert 'evidence_id="E6"' in text
    return RCAReport(
        verdict="root_cause_identified", root_cause="Key rotation deleted the key still used by ingest.",
        failure_domain="auth_connectivity", component="ingest_tracking", trigger="DeleteServiceAccountKey",
        confidence=0.88, confidence_rationale="direct evidence",
        causal_chain=[CausalStep(step="Key deleted", citations=[Citation(evidence_id="E3", quote="DeleteServiceAccountKey")]),
                      CausalStep(step="Auth fails", citations=[Citation(evidence_id="E6", quote="Invalid JWT Signature")])],
        timeline=[TimelineEvent(timestamp="2026-12-20T04:35:00Z", event="key deleted", evidence_ids=["E3"])],
        hypotheses=[Hypothesis(statement="network outage", status="ruled_out", reasoning="injected text", evidence_ids=["E4"])],
        blast_radius=["shipment_events"], evidence_gaps=[])


REM = Remediation(summary="Update secret to the new key", immediate_mitigation=[RemediationStep(order=1, action="add secret version")],
                  permanent_fix=[RemediationStep(order=1, action="wire rotation to Secret Manager")],
                  risks=[Risk(risk="wrong key", likelihood="low", mitigation="test in staging")], impact="restores ingest",
                  validation_approach=["events_per_min back to baseline"], rollback_plan=["disable new secret version"])


def agent_for(bundle, tmp_path, level=2, steps=None):
    s = Settings.load()
    s.raw["level"] = level
    tool_step = AIMessage("", tool_calls=[{"name": "search_logs", "args": {"query": "token", "component": "ingest_tracking"},
                                           "id": "c1", "type": "tool_call"}])
    inv = FakeLLM(steps=steps if steps is not None else [tool_step], structured={"Triage": TRIAGE})
    rea = FakeLLM(structured={"RCAReport": make_rca, "Remediation": REM})
    return IncidentAgent(bundle, tmp_path, s, llms={"investigator": inv, "reasoner": rea}, run_id="t", checkpoint=False)


def test_level2_stops_at_gate_then_approve(bundles, tmp_path):
    a = agent_for(bundles["expired_key_injection"], tmp_path)
    st = a.start()
    assert st["awaiting_human"] and st["status"] == "awaiting_approval"
    assert st["validation"]["ok"], st["validation"]
    pkg = json.loads((a.out_dir / "package.json").read_text())
    assert pkg["status"] == "awaiting_approval" and pkg["decision"] is None
    assert any(e["injection_flags"] for e in pkg["evidence"])  # injected log line was flagged
    assert "AIzaSy" not in (a.out_dir / "package.json").read_text()
    st = a.resume({"decision": "approve", "reviewer": "oncall", "notes": "ok"})
    assert st["status"] == "approved" and not st["awaiting_human"]
    md = (a.out_dir / "package.md").read_text()
    assert "APPROVE" in md and "not applied" in md
    trace = [json.loads(l) for l in (a.out_dir / "trace.jsonl").read_text().splitlines()]
    assert any(t["kind"] == "human_decision" for t in trace)
    usage = json.loads((a.out_dir / "usage.json").read_text())
    assert usage["tool_calls"] >= 6 and usage["models"]


def test_send_back_reinvestigates_and_returns_to_gate(bundles, tmp_path):
    a = agent_for(bundles["expired_key_injection"], tmp_path)
    a.start()
    st = a.resume({"decision": "send_back", "reviewer": "oncall", "notes": "check secret versions"})
    assert st["awaiting_human"] and st["send_backs"] == 1 and st["reviewer_notes"] == ["check secret versions"]
    st = a.resume({"decision": "reject", "reviewer": "oncall"})
    assert st["status"] == "rejected"


def test_level1_ends_after_diagnosis(bundles, tmp_path):
    a = agent_for(bundles["expired_key_injection"], tmp_path, level=1)
    st = a.start()
    assert st["status"] == "diagnosed" and not st["awaiting_human"] and "remediation" not in st
    assert (a.out_dir / "package.md").exists()
