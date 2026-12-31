from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import AuditMixin, Base, SoftDeleteMixin, new_id

user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", String(36), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
)

role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", String(36), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", String(36), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class User(AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(200))
    entra_object_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    roles: Mapped[list["Role"]] = relationship(secondary=user_roles, lazy="selectin")


class Role(AuditMixin, Base):
    __tablename__ = "roles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    permissions: Mapped[list["Permission"]] = relationship(secondary=role_permissions, lazy="selectin")


class Permission(AuditMixin, Base):
    __tablename__ = "permissions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")


class Architecture(AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "architectures"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    reference: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(300), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(100), index=True)
    application: Mapped[str] = mapped_column(String(200), default="")
    business_owner: Mapped[str] = mapped_column(String(200), default="")
    solution_architect: Mapped[str] = mapped_column(String(200), default="")
    technology_stack: Mapped[list] = mapped_column(JSON, default=list)
    architecture_type: Mapped[str] = mapped_column(String(50), index=True)
    environment: Mapped[str] = mapped_column(String(30), default="dev")
    template_id: Mapped[str | None] = mapped_column(ForeignKey("architecture_templates.id"), nullable=True)
    applicable_standards: Mapped[list] = mapped_column(JSON, default=list)
    clarification_answers: Mapped[dict] = mapped_column(JSON, default=dict)
    document_version: Mapped[str] = mapped_column(String(30), default="1.0")
    status: Mapped[str] = mapped_column(String(40), default="submitted", index=True)
    latest_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    documents: Mapped[list["ArchitectureDocument"]] = relationship(back_populates="architecture", lazy="selectin")
    template: Mapped["ArchitectureTemplate | None"] = relationship(lazy="selectin")


class ArchitectureDocument(AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "architecture_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    architecture_id: Mapped[str] = mapped_column(ForeignKey("architectures.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(100))
    file_format: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_uri: Mapped[str] = mapped_column(String(500))
    version: Mapped[str] = mapped_column(String(30), default="1.0")
    malware_scan_status: Mapped[str] = mapped_column(String(30), default="pending")
    extraction_status: Mapped[str] = mapped_column(String(30), default="pending")
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    architecture: Mapped[Architecture] = relationship(back_populates="documents")


class ArchitectureComponent(AuditMixin, Base):
    __tablename__ = "architecture_components"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluations.id", ondelete="CASCADE"), index=True)
    component_key: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(300))
    type: Mapped[str] = mapped_column(String(60), index=True)
    technology: Mapped[str | None] = mapped_column(String(200), nullable=True)
    layer: Mapped[str | None] = mapped_column(String(60), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(100), nullable=True)
    confidence: Mapped[float] = mapped_column(Float)
    source: Mapped[dict] = mapped_column(JSON, default=dict)
    properties: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = (UniqueConstraint("evaluation_id", "component_key"),)


class ArchitectureConnection(AuditMixin, Base):
    __tablename__ = "architecture_connections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluations.id", ondelete="CASCADE"), index=True)
    source_key: Mapped[str] = mapped_column(String(40))
    target_key: Mapped[str] = mapped_column(String(40))
    protocol: Mapped[str | None] = mapped_column(String(60), nullable=True)
    label: Mapped[str | None] = mapped_column(String(300), nullable=True)
    direction: Mapped[str] = mapped_column(String(20), default="outbound")
    confidence: Mapped[float] = mapped_column(Float)


class ArchitectureTemplate(AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "architecture_templates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    architecture_type: Mapped[str] = mapped_column(String(50), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    current_version: Mapped[str] = mapped_column(String(20), default="1.0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    versions: Mapped[list["TemplateVersion"]] = relationship(back_populates="template", lazy="selectin", order_by="TemplateVersion.effective_from")


class TemplateVersion(AuditMixin, Base):
    __tablename__ = "template_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    template_id: Mapped[str] = mapped_column(ForeignKey("architecture_templates.id", ondelete="CASCADE"), index=True)
    version: Mapped[str] = mapped_column(String(20))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    mandatory_sections: Mapped[list] = mapped_column(JSON, default=list)
    mandatory_views: Mapped[list] = mapped_column(JSON, default=list)
    required_metadata: Mapped[list] = mapped_column(JSON, default=list)
    required_components: Mapped[list] = mapped_column(JSON, default=list)
    expected_relationships: Mapped[list] = mapped_column(JSON, default=list)
    applicable_standards: Mapped[list] = mapped_column(JSON, default=list)
    validation_rules: Mapped[list] = mapped_column(JSON, default=list)
    scoring_weights: Mapped[dict] = mapped_column(JSON, default=dict)
    template: Mapped[ArchitectureTemplate] = relationship(back_populates="versions")
    __table_args__ = (UniqueConstraint("template_id", "version"),)


class Standard(AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "standards"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    standard_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    domain: Mapped[str] = mapped_column(String(60), index=True)
    classification: Mapped[str] = mapped_column(String(20), default="mandatory")
    severity: Mapped[str] = mapped_column(String(20), default="high")
    applicability_conditions: Mapped[dict] = mapped_column(JSON, default=dict)
    validation_logic: Mapped[str] = mapped_column(Text, default="")
    effective_date: Mapped[date] = mapped_column(Date)
    version: Mapped[str] = mapped_column(String(20), default="1.0")
    owner: Mapped[str] = mapped_column(String(200), default="")
    approval_status: Mapped[str] = mapped_column(String(20), default="approved", index=True)
    reference_document: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    versions: Mapped[list["StandardVersion"]] = relationship(back_populates="standard", lazy="selectin")


class StandardVersion(AuditMixin, Base):
    __tablename__ = "standard_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    standard_pk: Mapped[str] = mapped_column(ForeignKey("standards.id", ondelete="CASCADE"), index=True)
    version: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text, deferred=True, sort_order=1)
    source_file_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    source_format: Mapped[str | None] = mapped_column(String(20), nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    effective_date: Mapped[date] = mapped_column(Date)
    approval_status: Mapped[str] = mapped_column(String(20), default="approved")
    standard: Mapped[Standard] = relationship(back_populates="versions")
    __table_args__ = (UniqueConstraint("standard_pk", "version"),)


class EvaluationRule(AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "evaluation_rules"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    rule_id: Mapped[str] = mapped_column(String(40), index=True)
    version: Mapped[str] = mapped_column(String(20), default="1.0")
    name: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(60), index=True)
    severity: Mapped[str] = mapped_column(String(20))
    standard_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    rule_type: Mapped[str] = mapped_column(String(30), default="python")
    definition: Mapped[dict] = mapped_column(JSON, default=dict)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("rule_id", "version"),)


class Evaluation(AuditMixin, Base):
    __tablename__ = "evaluations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    reference: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    architecture_id: Mapped[str] = mapped_column(ForeignKey("architectures.id", ondelete="CASCADE"), index=True)
    template_version_id: Mapped[str | None] = mapped_column(ForeignKey("template_versions.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    stage: Mapped[str] = mapped_column(String(60), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    canonical_model: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    auto_approval_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    scoring_explanation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    supervisor_plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    report_uri: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    architecture: Mapped[Architecture] = relationship(lazy="selectin")


class EvaluationAgent(AuditMixin, Base):
    __tablename__ = "evaluation_agents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text, default="")
    weight: Mapped[float] = mapped_column(Float, default=0.0)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[str] = mapped_column(String(20), default="1.0")


class AgentExecution(AuditMixin, Base):
    __tablename__ = "agent_executions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluations.id", ondelete="CASCADE"), index=True)
    agent_code: Mapped[str] = mapped_column(String(60), index=True)
    agent_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    llm_provider: Mapped[str] = mapped_column(String(30), default="mock")
    __table_args__ = (UniqueConstraint("evaluation_id", "agent_code"),)


class Finding(AuditMixin, Base):
    __tablename__ = "findings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_ref: Mapped[str] = mapped_column(String(40), index=True)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluations.id", ondelete="CASCADE"), index=True)
    standard_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    rule_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    agent_code: Mapped[str] = mapped_column(String(60), index=True)
    agent_name: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(String(400))
    description: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(20), index=True)
    evaluation_status: Mapped[str] = mapped_column(String(30), index=True)
    evaluation_method: Mapped[str] = mapped_column(String(30))
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    diagram_reference: Mapped[dict] = mapped_column(JSON, default=dict)
    component_keys: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    assigned_owner: Mapped[str | None] = mapped_column(String(200), nullable=True)
    remediation_status: Mapped[str] = mapped_column(String(30), default="open", index=True)
    architect_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_decision: Mapped[str | None] = mapped_column(String(30), nullable=True)
    __table_args__ = (Index("ix_findings_eval_severity", "evaluation_id", "severity"),)


class Recommendation(AuditMixin, Base):
    __tablename__ = "recommendations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(20), default="medium")
    effort: Mapped[str] = mapped_column(String(20), default="medium")


class EvidenceReference(AuditMixin, Base):
    __tablename__ = "evidence_references"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    evidence_type: Mapped[str] = mapped_column(String(30))
    reference: Mapped[str] = mapped_column(String(300))
    excerpt: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[dict] = mapped_column(JSON, default=dict)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)


class EvaluationScore(AuditMixin, Base):
    __tablename__ = "evaluation_scores"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluations.id", ondelete="CASCADE"), index=True)
    domain: Mapped[str] = mapped_column(String(60))
    weight: Mapped[float] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)
    weighted_score: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30))
    controls_evaluated: Mapped[int] = mapped_column(Integer, default=0)
    controls_passed: Mapped[int] = mapped_column(Integer, default=0)
    evidence_coverage: Mapped[float] = mapped_column(Float, default=0.0)
    agent_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    explanation: Mapped[str] = mapped_column(Text, default="")
    __table_args__ = (UniqueConstraint("evaluation_id", "domain"),)


class Approval(AuditMixin, Base):
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluations.id", ondelete="CASCADE"), index=True)
    architecture_id: Mapped[str] = mapped_column(ForeignKey("architectures.id", ondelete="CASCADE"), index=True)
    decision: Mapped[str] = mapped_column(String(40))
    comments: Mapped[str] = mapped_column(Text, default="")
    conditions: Mapped[list] = mapped_column(JSON, default=list)
    decided_by: Mapped[str] = mapped_column(String(200))
    decided_by_role: Mapped[str] = mapped_column(String(60))


class Waiver(AuditMixin, Base):
    __tablename__ = "waivers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluations.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    owner: Mapped[str] = mapped_column(String(200))
    expiry_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="requested", index=True)
    approved_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    compensating_controls: Mapped[str] = mapped_column(Text, default="")
    decision_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    finding: Mapped["Finding"] = relationship(lazy="selectin")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    actor: Mapped[str] = mapped_column(String(200), index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(60), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Notification(AuditMixin, Base):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    recipient: Mapped[str] = mapped_column(String(320), index=True)
    title: Mapped[str] = mapped_column(String(300))
    message: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
