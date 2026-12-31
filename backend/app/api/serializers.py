from datetime import date

from app.core.versioning import current_standard_version, effective_template_version, version_key
from app.models.entities import (
    AgentExecution,
    Approval,
    Architecture,
    ArchitectureDocument,
    ArchitectureTemplate,
    AuditLog,
    Evaluation,
    EvaluationScore,
    Finding,
    Standard,
    TemplateVersion,
    Waiver,
)


def _dt(v):
    return v.isoformat() if v else None


def document(d: ArchitectureDocument) -> dict:
    return {
        "id": d.id,
        "file_name": d.file_name,
        "file_format": d.file_format,
        "content_type": d.content_type,
        "size_bytes": d.size_bytes,
        "sha256": d.sha256,
        "version": d.version,
        "malware_scan_status": d.malware_scan_status,
        "extraction_status": d.extraction_status,
        "page_count": d.page_count,
        "uploaded_by": d.created_by,
        "uploaded_at": _dt(d.created_date),
    }


def architecture(a: Architecture) -> dict:
    return {
        "id": a.id,
        "reference": a.reference,
        "clarification_answers": a.clarification_answers or {},
        "name": a.name,
        "description": a.description,
        "domain": a.domain,
        "application": a.application,
        "business_owner": a.business_owner,
        "solution_architect": a.solution_architect,
        "technology_stack": a.technology_stack,
        "architecture_type": a.architecture_type,
        "environment": a.environment,
        "template_id": a.template_id,
        "template_name": a.template.name if a.template else None,
        "applicable_standards": a.applicable_standards,
        "document_version": a.document_version,
        "status": a.status,
        "latest_score": a.latest_score,
        "is_demo": a.is_demo,
        "created_by": a.created_by,
        "created_date": _dt(a.created_date),
        "modified_date": _dt(a.modified_date),
        "documents": [document(d) for d in a.documents if not d.is_deleted and d.malware_scan_status != "infected"],
    }


def evaluation(e: Evaluation, include_model: bool = False) -> dict:
    out = {
        "id": e.id,
        "reference": e.reference,
        "architecture_id": e.architecture_id,
        "architecture_name": e.architecture.name if e.architecture else None,
        "architecture_type": e.architecture.architecture_type if e.architecture else None,
        "status": e.status,
        "stage": e.stage,
        "progress": e.progress,
        "attempt": e.attempt,
        "started_at": _dt(e.started_at),
        "completed_at": _dt(e.completed_at),
        "duration_seconds": e.duration_seconds,
        "overall_score": e.overall_score,
        "outcome": e.outcome,
        "auto_approval_blocked": e.auto_approval_blocked,
        "scoring_explanation": e.scoring_explanation,
        "supervisor_plan": e.supervisor_plan,
        "error_message": e.error_message,
        "total_input_tokens": e.total_input_tokens,
        "total_output_tokens": e.total_output_tokens,
        "estimated_cost_usd": e.estimated_cost_usd,
        "is_demo": e.is_demo,
        "created_by": e.created_by,
        "created_date": _dt(e.created_date),
    }
    if include_model:
        out["canonical_model"] = e.canonical_model
    return out


def score(s: EvaluationScore) -> dict:
    return {
        "domain": s.domain,
        "weight": s.weight,
        "score": s.score,
        "weighted_score": s.weighted_score,
        "status": s.status,
        "controls_evaluated": s.controls_evaluated,
        "controls_passed": s.controls_passed,
        "evidence_coverage": None if s.status == "not_assessed" else s.evidence_coverage,
        "agent_confidence": None if s.status == "not_assessed" else s.agent_confidence,
        "explanation": s.explanation,
    }


def execution(x: AgentExecution) -> dict:
    return {
        "id": x.id,
        "agent_code": x.agent_code,
        "agent_name": x.agent_name,
        "status": x.status,
        "attempt": x.attempt,
        "started_at": _dt(x.started_at),
        "completed_at": _dt(x.completed_at),
        "duration_ms": x.duration_ms,
        "confidence": x.confidence,
        "summary": x.summary,
        "output": x.output,
        "error_message": x.error_message,
        "input_tokens": x.input_tokens,
        "output_tokens": x.output_tokens,
        "llm_provider": x.llm_provider,
    }


def finding(f: Finding, recs=None, evidence=None) -> dict:
    out = {
        "id": f.id,
        "finding_ref": f.finding_ref,
        "evaluation_id": f.evaluation_id,
        "standard_id": f.standard_id,
        "rule_id": f.rule_id,
        "agent_code": f.agent_code,
        "agent_name": f.agent_name,
        "domain": f.domain,
        "title": f.title,
        "description": f.description,
        "severity": f.severity,
        "evaluation_status": f.evaluation_status,
        "evaluation_method": f.evaluation_method,
        "is_mandatory": f.is_mandatory,
        "diagram_reference": f.diagram_reference,
        "component_keys": f.component_keys,
        "confidence": f.confidence,
        "assigned_owner": f.assigned_owner,
        "remediation_status": f.remediation_status,
        "architect_comment": f.architect_comment,
        "review_decision": f.review_decision,
        "created_by": f.created_by,
        "modified_by": f.modified_by,
        "modified_date": _dt(f.modified_date),
    }
    if recs is not None:
        out["recommendations"] = [{"text": r.text, "priority": r.priority, "effort": r.effort} for r in recs]
    if evidence is not None:
        out["evidence"] = [
            {"type": e.evidence_type, "reference": e.reference, "excerpt": e.excerpt, "location": e.location, "score": e.score} for e in evidence
        ]
    return out


def approval(a: Approval) -> dict:
    return {
        "id": a.id,
        "evaluation_id": a.evaluation_id,
        "architecture_id": a.architecture_id,
        "decision": a.decision,
        "comments": a.comments,
        "conditions": a.conditions,
        "decided_by": a.decided_by,
        "decided_by_role": a.decided_by_role,
        "created_date": _dt(a.created_date),
    }


def waiver(w: Waiver) -> dict:
    return {
        "id": w.id,
        "finding_id": w.finding_id,
        "finding_ref": w.finding.finding_ref if w.finding else None,
        "finding_title": w.finding.title if w.finding else None,
        "finding_severity": w.finding.severity if w.finding else None,
        "standard_id": w.finding.standard_id if w.finding else None,
        "decision_comment": w.decision_comment,
        "created_by": w.created_by,
        "evaluation_id": w.evaluation_id,
        "reason": w.reason,
        "owner": w.owner,
        "expiry_date": w.expiry_date.isoformat(),
        "status": w.status,
        "approved_by": w.approved_by,
        "compensating_controls": w.compensating_controls,
        "requested_by": w.created_by,
        "created_date": _dt(w.created_date),
    }


def template_version(v: TemplateVersion, current_id: str | None = None) -> dict:
    today = date.today()
    state = "scheduled" if v.effective_from > today else "expired" if v.effective_to and v.effective_to < today else "effective"
    return {
        "id": v.id,
        "version": v.version,
        "state": "current" if v.id == current_id else state,
        "effective_from": v.effective_from.isoformat(),
        "effective_to": v.effective_to.isoformat() if v.effective_to else None,
        "mandatory_sections": v.mandatory_sections,
        "mandatory_views": v.mandatory_views,
        "required_metadata": v.required_metadata,
        "required_components": v.required_components,
        "expected_relationships": v.expected_relationships,
        "applicable_standards": v.applicable_standards,
        "validation_rules": v.validation_rules,
        "scoring_weights": v.scoring_weights,
    }


def template(t: ArchitectureTemplate) -> dict:
    eff = effective_template_version(t.versions)
    return {
        "id": t.id,
        "code": t.code,
        "name": t.name,
        "architecture_type": t.architecture_type,
        "description": t.description,
        "current_version": eff.version if eff else None,
        "current_version_id": eff.id if eff else None,
        "is_active": t.is_active,
        "versions": [template_version(v, eff.id if eff else None) for v in t.versions],
    }


def standard(s: Standard, with_content: bool = False) -> dict:
    cur = current_standard_version(s.versions)
    today = date.today()
    out = {
        "id": s.id,
        "standard_id": s.standard_id,
        "name": s.name,
        "description": s.description,
        "domain": s.domain,
        "classification": s.classification,
        "severity": s.severity,
        "applicability_conditions": s.applicability_conditions,
        "validation_logic": s.validation_logic,
        "effective_date": s.effective_date.isoformat(),
        "version": s.version,
        "owner": s.owner,
        "approval_status": s.approval_status,
        "reference_document": s.reference_document,
        "is_demo": s.is_demo,
        "versions": [
            {
                "id": v.id,
                "version": v.version,
                "effective_date": v.effective_date.isoformat(),
                "approval_status": v.approval_status,
                "created_by": v.created_by,
                "chunk_count": v.chunk_count,
                "source_file_name": v.source_file_name,
                "state": "current"
                if cur is not None and v.id == cur.id
                else "scheduled"
                if v.approval_status == "approved" and v.effective_date > today
                else v.approval_status,
                **({"content": v.content} if with_content else {}),
            }
            for v in sorted(s.versions, key=lambda v: version_key(v.version))
        ],
        **({"current_content": cur.content if cur else (s.versions[-1].content if s.versions else "")} if with_content else {}),
    }
    return out


def audit(a: AuditLog) -> dict:
    return {
        "id": a.id,
        "timestamp": _dt(a.timestamp),
        "actor": a.actor,
        "action": a.action,
        "entity_type": a.entity_type,
        "entity_id": a.entity_id,
        "correlation_id": a.correlation_id,
        "details": a.details,
    }
