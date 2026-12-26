"""Typed contracts for every artefact the agent produces.

Everything the agent hands to a human is one of these models, so it can be
validated, serialised to JSON and rendered as Markdown the same way every time.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- #
# Input
# --------------------------------------------------------------------------- #
class Signal(BaseModel):
    """The single abnormal signal that starts an investigation."""

    signal_id: str
    source: str = Field(description="Where the signal came from, e.g. alert manager, metric monitor")
    title: str
    description: str = ""
    component: str | None = Field(default=None, description="Component the signal points at, if known")
    metric: str | None = None
    observed_value: float | None = None
    threshold: float | None = None
    fired_at: str = Field(description="ISO-8601 timestamp the signal fired")
    labels: dict[str, str] = Field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Evidence
# --------------------------------------------------------------------------- #
class Evidence(BaseModel):
    """One piece of data the agent actually retrieved through a read-only tool."""

    evidence_id: str
    tool: str
    args: dict
    source: str
    retrieved_at: str = Field(default_factory=utcnow)
    content: str = Field(description="Redacted tool output, exactly as the model saw it")
    redactions: int = 0
    injection_flags: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    evidence_id: str = Field(description="ID such as E3 of evidence retrieved by a tool")
    quote: str = Field(description="Short verbatim excerpt from that evidence that supports the claim")


# --------------------------------------------------------------------------- #
# Triage
# --------------------------------------------------------------------------- #
class Severity(str, Enum):
    SEV1 = "SEV1"
    SEV2 = "SEV2"
    SEV3 = "SEV3"
    SEV4 = "SEV4"


class Triage(BaseModel):
    is_real_incident: bool
    confidence: float = Field(ge=0, le=1)
    failure_domain: str = Field(description="One of the taxonomy domain ids, or 'other'")
    failure_domain_rationale: str
    severity: Severity
    severity_rationale: str
    affected_components: list[str] = Field(default_factory=list)
    initial_hypotheses: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Diagnosis
# --------------------------------------------------------------------------- #
class TimelineEvent(BaseModel):
    timestamp: str
    event: str
    evidence_ids: list[str] = Field(default_factory=list)


class CausalStep(BaseModel):
    step: str = Field(description="One link of the causal chain, cause -> effect")
    citations: list[Citation] = Field(default_factory=list)


class Hypothesis(BaseModel):
    statement: str
    status: Literal["confirmed", "ruled_out", "open"]
    reasoning: str
    evidence_ids: list[str] = Field(default_factory=list)


class RCAReport(BaseModel):
    verdict: Literal["root_cause_identified", "probable_cause", "inconclusive", "false_alarm"]
    root_cause: str = Field(description="One or two sentences: what went wrong and why")
    failure_domain: str
    component: str = Field(description="Where: the component or asset at fault")
    trigger: str = Field(description="The change or condition that started it")
    confidence: float = Field(ge=0, le=1)
    confidence_rationale: str
    causal_chain: list[CausalStep]
    timeline: list[TimelineEvent]
    hypotheses: list[Hypothesis]
    blast_radius: list[str] = Field(default_factory=list, description="Downstream components affected")
    evidence_gaps: list[str] = Field(
        default_factory=list, description="What evidence is missing or weak; required when confidence < 0.7"
    )


class ValidationResult(BaseModel):
    ok: bool
    total_citations: int
    valid_citations: int
    problems: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Level 2: recommendation and approval package
# --------------------------------------------------------------------------- #
class RemediationStep(BaseModel):
    order: int
    action: str = Field(description="What an engineer would do. The agent never does it.")
    owner_hint: str = ""
    reversible: bool = True


class Risk(BaseModel):
    risk: str
    likelihood: Literal["low", "medium", "high"]
    mitigation: str


class Remediation(BaseModel):
    summary: str
    immediate_mitigation: list[RemediationStep]
    permanent_fix: list[RemediationStep]
    risks: list[Risk]
    impact: str = Field(description="Business and technical impact of applying the change, and of not applying it")
    validation_approach: list[str] = Field(description="How to verify the fix worked")
    rollback_plan: list[str] = Field(description="How to undo the change if it goes wrong")
    alternatives_considered: list[str] = Field(default_factory=list)
    preventive_actions: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


class Decision(BaseModel):
    decision: Literal["approve", "reject", "send_back"]
    reviewer: str
    notes: str = ""
    decided_at: str = Field(default_factory=utcnow)


class ApprovalPackage(BaseModel):
    package_id: str
    created_at: str = Field(default_factory=utcnow)
    status: Literal["awaiting_approval", "approved", "rejected", "sent_back"] = "awaiting_approval"
    statement: str = (
        "This package is advisory. The agent has not changed any code, configuration "
        "or infrastructure. Nothing will be applied without a human engineer's decision."
    )
    signal: Signal
    triage: Triage
    rca: RCAReport
    validation: ValidationResult
    remediation: Remediation | None
    evidence: list[Evidence]
    usage: dict = Field(default_factory=dict)
    run_config: dict = Field(default_factory=dict)
    decision: Decision | None = None
