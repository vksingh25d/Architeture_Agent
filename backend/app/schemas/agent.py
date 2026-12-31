"""Structured output contract shared by every specialist agent."""

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["critical", "high", "medium", "low", "informational"]
FindingStatus = Literal["compliant", "partially_compliant", "non_compliant", "not_applicable", "insufficient_evidence", "requires_review"]
Method = Literal["rule", "rag", "graph", "llm", "template"]


class Evidence(BaseModel):
    type: Literal["diagram", "standard", "rule", "graph", "document"]
    reference: str
    excerpt: str = ""
    location: dict = Field(default_factory=dict)
    score: float | None = None


class AgentFinding(BaseModel):
    finding_id: str
    standard_id: str | None = None
    rule_id: str | None = None
    domain: str
    title: str
    description: str
    severity: Severity
    status: FindingStatus
    method: Method
    is_mandatory: bool = False
    component_ids: list[str] = Field(default_factory=list)
    diagram_reference: dict = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    recommendation: str = ""
    confidence: float = Field(ge=0.0, le=1.0)


class AgentResult(BaseModel):
    agent_code: str
    agent_name: str
    domain: str
    summary: str
    findings: list[AgentFinding] = Field(default_factory=list)
    controls_evaluated: int = 0
    controls_passed: int = 0
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_coverage: float = Field(default=0.0, ge=0.0, le=1.0)
    input_tokens: int = 0
    output_tokens: int = 0
    llm_provider: str = "mock"


class SupervisorPlan(BaseModel):
    architecture_type: str
    agents: list[str]
    skipped_agents: dict[str, str] = Field(default_factory=dict)
    standards_in_scope: list[str] = Field(default_factory=list)
    rationale: str
