from datetime import date
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field, field_validator

T = TypeVar("T")
ArchitectureType = Literal["solution", "application", "integration", "data", "infrastructure", "cloud", "security", "ai_ml"]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class ArchitectureCreate(BaseModel):
    name: str = Field(min_length=3, max_length=300)
    description: str = Field(default="", max_length=5000)
    domain: str = Field(min_length=2, max_length=100)
    application: str = Field(default="", max_length=200)
    business_owner: str = Field(default="", max_length=200)
    solution_architect: str = Field(default="", max_length=200)
    technology_stack: list[str] = Field(default_factory=list, max_length=30)
    architecture_type: ArchitectureType
    environment: Literal["dev", "test", "uat", "prod"] = "dev"
    template_id: str | None = None
    applicable_standards: list[str] = Field(default_factory=list)
    document_version: str = Field(default="1.0", pattern=r"^\d{1,3}\.\d{1,3}$")


class ArchitectureUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    business_owner: str | None = None
    solution_architect: str | None = None
    technology_stack: list[str] | None = None
    environment: Literal["dev", "test", "uat", "prod"] | None = None
    template_id: str | None = None
    applicable_standards: list[str] | None = None


class EvaluationStart(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=100)


class FindingReview(BaseModel):
    decision: Literal["accepted", "rejected", "modified"]
    comment: str = Field(min_length=3, max_length=4000)
    severity: Literal["critical", "high", "medium", "low", "informational"] | None = None
    evaluation_status: Literal["compliant", "partially_compliant", "non_compliant", "not_applicable", "insufficient_evidence", "requires_review"] | None = None
    assigned_owner: str | None = None
    remediation_status: Literal["open", "in_progress", "resolved", "waived", "n/a"] | None = None


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "approved_with_conditions", "rejected", "changes_requested", "escalated", "deferred"]
    comments: str = Field(min_length=3, max_length=4000)
    conditions: list[str] = Field(default_factory=list)


class WaiverCreate(BaseModel):
    finding_id: str
    reason: str = Field(min_length=10, max_length=4000)
    owner: str = Field(min_length=3, max_length=200)
    expiry_date: date
    compensating_controls: str = Field(default="", max_length=4000)

    @field_validator("expiry_date")
    @classmethod
    def future(cls, v: date) -> date:
        if v <= date.today():
            raise ValueError("expiry_date must be in the future")
        return v


class WaiverDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str = Field(min_length=3, max_length=2000)


class TemplateCreate(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9_]{3,60}$")
    name: str = Field(min_length=3, max_length=200)
    architecture_type: ArchitectureType
    description: str = ""


class TemplateVersionCreate(BaseModel):
    version: str = Field(pattern=r"^\d+\.\d+$")
    effective_from: date
    effective_to: date | None = None
    mandatory_sections: list[str] = Field(default_factory=list)
    mandatory_views: list[dict] = Field(default_factory=list)
    required_metadata: list[str] = Field(default_factory=list)
    required_components: list[dict] = Field(default_factory=list)
    expected_relationships: list[dict] = Field(default_factory=list)
    applicable_standards: list[str] = Field(default_factory=list)
    validation_rules: list[str] = Field(default_factory=list)
    scoring_weights: dict[str, float] = Field(default_factory=dict)


class StandardCreate(BaseModel):
    standard_id: str = Field(pattern=r"^[A-Z]{2,5}-\d{3}$")
    name: str = Field(min_length=3, max_length=300)
    domain: str
    classification: Literal["mandatory", "recommended", "optional"] = "mandatory"
    severity: Literal["critical", "high", "medium", "low", "informational"] = "high"
    content: str = Field(min_length=20)
    effective_date: date
    version: str = Field(default="1.0", pattern=r"^\d+\.\d+$")
    owner: str = ""
    approval_status: Literal["draft", "approved", "retired"] = "draft"
    applicability_conditions: dict = Field(default_factory=dict)
    reference_document: str | None = None


class StandardVersionCreate(BaseModel):
    version: str = Field(pattern=r"^\d+\.\d+$")
    content: str = Field(min_length=20)
    effective_date: date
    approval_status: Literal["draft", "approved", "retired"] = "draft"


class AgentUpdate(BaseModel):
    is_enabled: bool | None = None
    weight: float | None = Field(default=None, ge=0, le=1)


class CommentCreate(BaseModel):
    comment: str = Field(min_length=1, max_length=4000)


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str
    roles: list[str]
    is_demo: bool


class ClarificationAnswer(BaseModel):
    element: str = Field(min_length=1, max_length=300)
    answer: str = Field(default="", max_length=500)
