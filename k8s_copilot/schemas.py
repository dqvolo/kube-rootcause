"""Pydantic schemas: the documented input and output contract of k8s-copilot.

Input : Alert / IncidentInput          (see docs/INPUT_OUTPUT_SCHEMA.md)
Output: Diagnosis (Level 1) and ApprovalPackage (Level 2)
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0"


class Alert(BaseModel):
    id: str
    ts: str = Field(description="ISO-8601 UTC timestamp when the alert fired")
    title: str
    description: str = ""
    component: Optional[str] = Field(None, description="Platform component id, if known")
    severity_hint: str = "warning"
    source: str = "monitoring"
    labels: dict[str, Any] = Field(default_factory=dict)


class Incident(BaseModel):
    id: str
    alerts: list[Alert]
    duplicate_alert_ids: list[str] = Field(default_factory=list)
    seed_components: list[str] = Field(default_factory=list)
    human_guidance: str = ""


class Evidence(BaseModel):
    id: str                       # E1, E2 ...
    tool: str
    args: dict[str, Any]
    kind: str                     # log | metric | run | change | config | schema | source | health | profile | topology | alert
    component: Optional[str] = None
    ts: Optional[str] = None
    text: str                     # sanitized (redacted) text, safe for output
    source_ref: str = ""          # file path / URI inside the evidence store
    facts: dict[str, Any] = Field(default_factory=dict)
    suspicious: bool = False      # contained instruction-like text (prompt injection)


class HypothesisUpdate(BaseModel):
    round: int
    score: float
    status: str
    note: str = ""


class Hypothesis(BaseModel):
    id: str
    failure_class: str
    statement: str
    component: Optional[str] = None            # where the failure is believed to originate
    source: Literal["playbook", "generic", "llm"] = "playbook"
    status: Literal["open", "supported", "rejected", "inconclusive"] = "open"
    score: float = 0.0
    supporting: list[str] = Field(default_factory=list)
    refuting: list[str] = Field(default_factory=list)
    linked_change: Optional[str] = None
    captures: dict[str, str] = Field(default_factory=dict)
    history: list[HypothesisUpdate] = Field(default_factory=list)


class Severity(BaseModel):
    level: Literal["P1", "P2", "P3", "P4", "NONE"]
    score: int
    factors: dict[str, Any]
    justification: str


class CausalLink(BaseModel):
    from_component: str
    to_component: str
    relation: str
    evidence: list[str] = Field(default_factory=list)


class TimelineEvent(BaseModel):
    ts: str
    component: Optional[str]
    event: str
    evidence: list[str] = Field(default_factory=list)


class ProposedChange(BaseModel):
    kind: Literal["code_patch", "config_change", "infrastructure", "process", "none"]
    target: str
    description: str
    diff: str = ""
    applied: Literal[False] = False           # always False: the agent never applies changes


class Remediation(BaseModel):
    action: str
    strategy: str
    target_components: list[str]
    justification: str
    proposed_changes: list[ProposedChange]
    risks: list[str]
    impact_if_applied: str
    validation: list[str]
    rollback: list[str]
    executed: Literal[False] = False
    notice: str = "PROPOSED ONLY - NOT EXECUTED. k8s-copilot is read-only and never applies changes."


class Usage(BaseModel):
    investigation_seconds: float = 0.0
    cpu_seconds: float = 0.0
    peak_memory_mb: float = 0.0
    model_invocations: int = 0
    tool_calls: int = 0
    tool_calls_denied: int = 0
    tokens_input: int = 0
    tokens_output: int = 0
    external_api_calls: int = 0
    rounds: int = 0
    models_used: list[str] = Field(default_factory=list)


class Diagnosis(BaseModel):
    """Level 1 output. Numbers in comments map to FAQ Q59."""
    schema_version: str = SCHEMA_VERSION
    incident_id: str                                           # 1
    summary: str                                               # 1
    initial_signals: list[Alert]                               # 2
    duplicate_alerts_suppressed: list[str] = Field(default_factory=list)
    verdict: Literal["incident", "false_alarm", "inconclusive"]  # 3 (detection)
    failure_class: str                                         # 3
    severity: Severity                                         # 3
    affected_components: list[str]                             # 4
    investigation_activities: list[str]                        # 5
    evidence: list[Evidence]                                   # 6
    timeline: list[TimelineEvent]                              # 7
    hypotheses: list[Hypothesis]                               # 8
    upstream_dependencies: list[str]                           # 9
    downstream_dependencies: list[str]                         # 9
    root_cause: str                                            # 10 (what/why)
    root_cause_component: Optional[str]                        # 10 (where)
    root_cause_change: Optional[str] = None
    what_went_wrong: str                                       # Q42
    where_it_failed: str
    why_it_failed: str
    how_it_propagated: str
    causal_chain: list[CausalLink]                             # 10
    supporting_evidence_ids: list[str]
    confidence: float                                          # 11
    confidence_label: Literal["high", "medium", "low"]
    confidence_rationale: list[str]
    missing_evidence: list[str]                                # 12
    limitations: list[str]                                     # 12
    assumptions: list[str] = Field(default_factory=list)
    security_findings: list[str] = Field(default_factory=list)
    executive_summary: str = ""
    usage: Usage = Field(default_factory=Usage)


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject", "request_further_investigation"]
    reviewer: str
    note: str = ""
    decided_at: str


class ApprovalPackage(BaseModel):
    """Level 2 output (Q60 / Q62)."""
    schema_version: str = SCHEMA_VERSION
    package_id: str
    incident_id: str
    status: Literal["PENDING_HUMAN_APPROVAL", "APPROVED", "REJECTED", "FURTHER_INVESTIGATION_REQUESTED"] = \
        "PENDING_HUMAN_APPROVAL"
    executed: Literal[False] = False
    execution_notice: str = (
        "No change has been executed. Even after approval, k8s-copilot does not apply remediation; "
        "a human operator applies it through the normal change process."
    )
    diagnosis_summary: dict[str, Any]
    remediation: Remediation
    allowed_decisions: list[str] = ["approve", "reject", "request_further_investigation"]
    decision: Optional[ApprovalDecision] = None
