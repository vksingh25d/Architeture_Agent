"""Evaluation lifecycle: create (idempotent), extract, orchestrate agents, persist findings/scores, retry and cancel."""

import asyncio
import re
import secrets
from datetime import date

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.specialists import SPECIALISTS
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.errors import ConflictError, NotFoundError
from app.core.logging import get_logger, log_event
from app.core.versioning import current_standard_version, effective_template_version
from app.document_processing.extractor import apply_answers, extract_raw, flag_missing_connections, merge, normalize
from app.evaluation.scoring import DEFAULT_WEIGHTS
from app.integrations.storage import get_storage
from app.models.base import utcnow
from app.models.entities import (
    AgentExecution,
    Architecture,
    ArchitectureComponent,
    ArchitectureConnection,
    ArchitectureTemplate,
    Evaluation,
    EvaluationAgent,
    EvaluationScore,
    EvidenceReference,
    Finding,
    Recommendation,
    Standard,
    TemplateVersion,
)
from app.orchestration.workflow import run_evaluation
from app.schemas.agent import AgentResult
from app.schemas.canonical import CanonicalArchitecture
from app.services.audit import audit, notify

logger = get_logger(__name__)
TERMINAL = {"completed", "failed", "cancelled"}


class EvaluationCancelled(Exception):
    pass


def new_reference(prefix: str) -> str:
    return f"{prefix}-{utcnow():%Y%m%d}-{secrets.token_hex(3).upper()}"


async def create_evaluation(db: AsyncSession, architecture: Architecture, actor: str, idempotency_key: str | None = None) -> Evaluation:
    if idempotency_key:
        existing = (await db.execute(select(Evaluation).where(Evaluation.idempotency_key == idempotency_key))).scalar_one_or_none()
        if existing:
            return existing
    running = (
        (await db.execute(select(Evaluation).where(Evaluation.architecture_id == architecture.id, Evaluation.status.in_(["queued", "running"]))))
        .scalars()
        .first()
    )
    if running:
        raise ConflictError("An evaluation is already in progress for this architecture", details={"evaluation_id": running.id})
    if not [d for d in architecture.documents if not d.is_deleted and d.malware_scan_status == "clean"]:
        raise ConflictError("Upload at least one clean architecture document before evaluating")
    tv_id = None
    template = architecture.template
    if template is None:
        candidates = (
            await db.execute(
                select(ArchitectureTemplate).where(
                    ArchitectureTemplate.architecture_type == architecture.architecture_type, ArchitectureTemplate.is_deleted.is_(False)
                )
            )
        ).scalars()
        template = next((t for t in candidates if _effective_version(t.versions)), None)
        if template is not None:
            architecture.template_id = template.id
    if template is not None:
        tv = _effective_version(template.versions)
        tv_id = tv.id if tv else None
    ev = Evaluation(
        reference=new_reference("EVAL"),
        architecture_id=architecture.id,
        template_version_id=tv_id,
        idempotency_key=idempotency_key,
        created_by=actor,
        modified_by=actor,
        is_demo=architecture.is_demo,
    )
    db.add(ev)
    architecture.status = "evaluating"
    await db.flush()
    await audit(db, actor, "evaluation.started", "evaluation", ev.id, {"architecture": architecture.reference})
    return ev


def _effective_version(versions: list[TemplateVersion], on: date | None = None) -> TemplateVersion | None:
    on = on or date.today()
    return effective_template_version(versions, on)


async def extract_model(db: AsyncSession, architecture: Architecture) -> CanonicalArchitecture:
    storage = get_storage()
    models = []
    for doc in [d for d in architecture.documents if not d.is_deleted and d.malware_scan_status == "clean"]:
        try:
            raw = await extract_raw(doc.file_format, await storage.get(doc.storage_uri), doc.file_name)
            doc.extraction_status = "completed"
            doc.extracted_text = "\n".join([s.label for s in raw.shapes] + raw.text)[:20000]
            doc.page_count = raw.pages
            models.append(normalize(raw, architecture.reference, doc.id))
        except Exception as exc:  # noqa: BLE001
            doc.extraction_status = f"failed: {type(exc).__name__}"
    if not models:
        return CanonicalArchitecture(architecture_id=architecture.reference)
    return apply_answers(merge(models, architecture.reference), architecture.clarification_answers or {})


async def process_evaluation(evaluation_id: str) -> None:
    """Worker entry point. Safe to call again for the same id (idempotent: previous partial output is replaced)."""
    async with SessionLocal() as db:
        ev = await db.get(Evaluation, evaluation_id)
        if ev is None or ev.status in TERMINAL:
            return
        arch = ev.architecture
        ev.status, ev.stage, ev.progress, ev.started_at = "running", "extracting", 5, utcnow()
        for table in (ArchitectureComponent, ArchitectureConnection, AgentExecution, EvaluationScore):
            await db.execute(delete(table).where(table.evaluation_id == ev.id))
        await db.execute(delete(Finding).where(Finding.evaluation_id == ev.id))
        await db.commit()
        try:
            model = await extract_model(db, arch)
            flag_missing_connections(model, arch.clarification_answers or {})
            if not model.components:
                raise ValueError(
                    "No architecture components could be extracted from the uploaded documents, so the architecture cannot be scored. "
                    "Upload a draw.io, Visio, SVG or PDF diagram with labelled shapes (image OCR is a mock in local mode)."
                )
            ev.canonical_model = model.model_dump(mode="json")
            ev.stage, ev.progress = "extracted", 25
            for c in model.components:
                db.add(
                    ArchitectureComponent(
                        evaluation_id=ev.id,
                        component_key=c.id,
                        name=c.name,
                        type=c.type,
                        technology=c.technology,
                        layer=c.layer,
                        zone=c.zone,
                        confidence=c.confidence,
                        source=c.source.model_dump(),
                        properties=c.properties,
                    )
                )
            for c in model.connections:
                db.add(
                    ArchitectureConnection(
                        evaluation_id=ev.id,
                        source_key=c.source,
                        target_key=c.target,
                        protocol=c.protocol,
                        label=c.label,
                        direction=c.direction,
                        confidence=c.confidence,
                    )
                )
            agents = (await db.execute(select(EvaluationAgent))).scalars().all()
            enabled = {a.code for a in agents if a.is_enabled} or {a.code for a in SPECIALISTS}
            weights = {a.domain: a.weight for a in agents if a.is_enabled and a.domain in DEFAULT_WEIGHTS} or None
            for a in SPECIALISTS:
                db.add(AgentExecution(evaluation_id=ev.id, agent_code=a.code, agent_name=a.name, status="pending"))
            db.add(AgentExecution(evaluation_id=ev.id, agent_code="consolidator", agent_name="Consolidator Agent", status="pending"))
            await db.commit()

            tv = await db.get(TemplateVersion, ev.template_version_id) if ev.template_version_id else None
            if tv and tv.scoring_weights:
                weights = {k.lower(): float(v) for k, v in tv.scoring_weights.items() if k.lower() in DEFAULT_WEIGHTS} or weights
            context = {
                "template_version": {
                    "version": tv.version,
                    "required_components": tv.required_components,
                    "mandatory_views": tv.mandatory_views,
                    "expected_relationships": tv.expected_relationships,
                    "required_metadata": tv.required_metadata,
                }
                if tv
                else {},
                "architecture_metadata": {
                    "name": arch.name,
                    "domain": arch.domain,
                    "business_owner": arch.business_owner,
                    "solution_architect": arch.solution_architect,
                    "technology_stack": arch.technology_stack,
                    "environment": arch.environment,
                    "description": arch.description,
                    "application": arch.application,
                },
            }

            lock = asyncio.Lock()  # agents report concurrently; one AsyncSession must not be used concurrently

            async def progress(stage: str, pct: int | None, agent_update: dict | None) -> None:
                async with lock:
                    ev.stage = stage
                    if pct is not None:
                        ev.progress = max(ev.progress, pct)
                    if agent_update:
                        await _record_agent(db, ev.id, agent_update)
                    await db.commit()
                    await db.refresh(ev, attribute_names=["status"])
                    if ev.status == "cancelled":
                        raise EvaluationCancelled

            tmpl_v = await db.get(TemplateVersion, ev.template_version_id) if ev.template_version_id else None
            scope = list(dict.fromkeys([*(arch.applicable_standards or []), *(tmpl_v.applicable_standards if tmpl_v else [])]))
            std_settings = {s.standard_id: (s.severity, s.classification) for s in (await db.execute(select(Standard))).scalars()}
            state = await run_evaluation(model, arch.architecture_type, enabled, scope, weights, context, progress, std_settings)
            await db.refresh(ev, attribute_names=["status"])
            if ev.status == "cancelled":
                raise EvaluationCancelled
            await _persist_results(db, ev, state)
            done = await db.execute(
                update(Evaluation)
                .where(Evaluation.id == ev.id, Evaluation.status != "cancelled")
                .values(status="completed")
                .execution_options(synchronize_session=False)
            )
            if done.rowcount == 0:
                raise EvaluationCancelled
            ev.status, ev.stage, ev.progress, ev.completed_at = "completed", "completed", 100, utcnow()
            ev.duration_seconds = round((ev.completed_at - _aware(ev.started_at)).total_seconds(), 2)
            arch.status = "pending_review"
            arch.latest_score = ev.overall_score
            await audit(db, "agent:supervisor", "evaluation.completed", "evaluation", ev.id, {"score": ev.overall_score, "outcome": ev.outcome})
            await notify(
                db,
                arch.solution_architect or arch.created_by,
                f"Evaluation {ev.reference} completed",
                f"{arch.name} scored {ev.overall_score} ({ev.outcome}).",
                f"/evaluations/{ev.id}",
            )
            await db.commit()
            log_event(logger, "evaluation_completed", evaluation_id=ev.id, score=ev.overall_score, duration_s=ev.duration_seconds)
        except EvaluationCancelled:
            await db.rollback()
            log_event(logger, "evaluation_cancelled", evaluation_id=evaluation_id)
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            ev = await db.get(Evaluation, evaluation_id)
            ev.status, ev.stage, ev.error_message = "failed", "failed", f"{type(exc).__name__}: {exc}"[:2000]
            ev.architecture.status = "evaluation_failed"
            await audit(db, "system", "evaluation.failed", "evaluation", ev.id, {"error": ev.error_message})
            await db.commit()
            logger.exception("Evaluation failed")


def _aware(dt):
    from datetime import UTC

    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def _record_agent(db: AsyncSession, evaluation_id: str, update: dict) -> None:
    ex = (
        await db.execute(select(AgentExecution).where(AgentExecution.evaluation_id == evaluation_id, AgentExecution.agent_code == update["agent_code"]))
    ).scalar_one_or_none()
    if ex is None:
        return
    ex.status = update["status"]
    ex.attempt = update.get("attempt", ex.attempt)
    if update["status"] == "running" and ex.started_at is None:
        ex.started_at = utcnow()
    if update["status"] in ("completed", "failed", "skipped"):
        ex.completed_at = utcnow()
        if ex.started_at:
            ex.duration_ms = update.get("duration_ms") or int((ex.completed_at - _aware(ex.started_at)).total_seconds() * 1000)
    if "summary" in update:
        ex.summary = update["summary"]
    if "error" in update:
        ex.error_message = update["error"]
    result: AgentResult | None = update.get("result")
    if result:
        ex.summary, ex.confidence = result.summary, (result.confidence if result.findings else None)
        ex.input_tokens, ex.output_tokens, ex.llm_provider = result.input_tokens, result.output_tokens, result.llm_provider
        ex.output = {
            "controls_evaluated": result.controls_evaluated,
            "controls_passed": result.controls_passed,
            "evidence_coverage": result.evidence_coverage,
            "findings": len(result.findings),
        }


_STD_REF = re.compile(r"^([A-Z]{2,6}-\d{2,4})\b")


async def _manifest(db: AsyncSession, ev: Evaluation, state: dict) -> dict:
    """Exact template and standard versions this evaluation applied, for traceability."""
    tv = await db.get(TemplateVersion, ev.template_version_id) if ev.template_version_id else None
    tmpl = await db.get(ArchitectureTemplate, tv.template_id) if tv else None
    in_scope = list(state["plan"].standards_in_scope)
    cited: dict[str, int] = {}
    mentioned: set[str] = set()
    for r in state["results"]:
        for f in r.findings:
            if f.standard_id:
                cited[f.standard_id] = cited.get(f.standard_id, 0) + 1
            for e in getattr(f, "evidence", None) or []:
                ref = e.get("reference") if isinstance(e, dict) else getattr(e, "reference", None)
                if (m := _STD_REF.match(str(ref or ""))) and m.group(1) != f.standard_id:
                    mentioned.add(m.group(1))
    ids = list(dict.fromkeys(in_scope + sorted(cited) + sorted(mentioned)))
    stds = {s.standard_id: s for s in (await db.execute(select(Standard).where(Standard.standard_id.in_(ids)))).scalars()}
    ids = [i for i in ids if i in stds or i in cited or i in in_scope]
    rows = []
    for sid in ids:
        s = stds.get(sid)
        cur = current_standard_version(s.versions) if s else None
        latest = cur or (max(s.versions, key=lambda v: (v.effective_date or date.min, v.version)) if s and s.versions else None)
        rows.append(
            {
                "standard_id": sid,
                "name": s.name if s else None,
                "domain": s.domain if s else None,
                "version": latest.version if latest else None,
                "effective_date": latest.effective_date.isoformat() if latest and latest.effective_date else None,
                "version_state": "current" if cur else (latest.approval_status if latest else None),
                "in_scope": sid in in_scope,
                "findings": cited.get(sid, 0),
                "status": (
                    ("assessed" if sid in in_scope else "cited (outside configured scope)")
                    if sid in cited
                    else ("in scope, not assessed by any automated control" if cur else ("no approved effective version" if s else "standard not found"))
                ),
            }
        )
    for row in rows:
        if row["standard_id"] in mentioned and row["standard_id"] not in cited:
            row["status"] = "cited in finding evidence"
        if row["version_state"] not in (None, "current"):
            row["status"] += f"; version {row['version']} is {row['version_state']}, no current version"
    return {
        "evaluated_on": date.today().isoformat(),
        "template": {"code": tmpl.code, "name": tmpl.name, "version": tv.version, "effective_from": tv.effective_from.isoformat()} if tv and tmpl else None,
        "template_status": "applied" if tv else "not assessed: no template version effective for this architecture type",
        "standards": rows,
    }


_SEV_ORDER = ("informational", "low", "medium", "high", "critical")


def _std_setting(f, stds: dict) -> tuple[str, bool]:
    """A standard downgraded by its owner (e.g. Optional, Low) caps the rule findings that cite it."""
    s = stds.get(f.standard_id or "")
    if s is None:
        return f.severity, f.is_mandatory
    sev = f.severity
    if s.severity in _SEV_ORDER and f.severity in _SEV_ORDER and _SEV_ORDER.index(s.severity) < _SEV_ORDER.index(f.severity):
        sev = s.severity
    return sev, bool(f.is_mandatory and (s.classification or "mandatory") == "mandatory")


async def _persist_results(db: AsyncSession, ev: Evaluation, state: dict) -> None:
    stds = {s.standard_id: s for s in (await db.execute(select(Standard))).scalars()}
    card = state["scorecard"]
    settings = get_settings()
    for r in state["results"]:
        for f in r.findings:
            row = Finding(
                finding_ref=f"{ev.reference}-{f.finding_id}",
                evaluation_id=ev.id,
                standard_id=f.standard_id,
                rule_id=f.rule_id,
                agent_code=r.agent_code,
                agent_name=r.agent_name,
                domain=f.domain,
                title=f.title,
                description=f.description,
                severity=_std_setting(f, stds)[0],
                evaluation_status=f.status,
                evaluation_method=f.method,
                is_mandatory=_std_setting(f, stds)[1],
                diagram_reference=f.diagram_reference,
                component_keys=f.component_ids,
                confidence=f.confidence,
                remediation_status="open" if f.status in ("non_compliant", "partially_compliant") else "n/a",
                created_by=f"agent:{r.agent_code}",
                modified_by=f"agent:{r.agent_code}",
            )
            db.add(row)
            await db.flush()
            if f.recommendation:
                db.add(Recommendation(finding_id=row.id, text=f.recommendation, priority={"critical": "high", "high": "high"}.get(f.severity, "medium")))
            for e in f.evidence:
                db.add(EvidenceReference(finding_id=row.id, evidence_type=e.type, reference=e.reference, excerpt=e.excerpt, location=e.location, score=e.score))
    for d in card.domains:
        db.add(
            EvaluationScore(
                evaluation_id=ev.id,
                domain=d.domain,
                weight=d.weight,
                score=d.score,
                weighted_score=d.weighted_score,
                status=d.status,
                controls_evaluated=d.controls_evaluated,
                controls_passed=d.controls_passed,
                evidence_coverage=d.evidence_coverage,
                agent_confidence=d.agent_confidence,
                explanation=d.explanation,
            )
        )
    ev.overall_score, ev.outcome, ev.auto_approval_blocked = card.overall, card.outcome, card.auto_approval_blocked
    ev.supervisor_plan = state["plan"].model_dump()
    consolidator = (
        (await db.execute(select(AgentExecution).where(AgentExecution.evaluation_id == ev.id, AgentExecution.agent_code == "consolidator"))).scalars().first()
    )
    if consolidator is not None:
        consolidator.input_tokens, consolidator.output_tokens = state["tokens"]["input"], state["tokens"]["output"]
    ev.scoring_explanation = {
        "manifest": await _manifest(db, ev, state),
        "lines": card.explanation,
        "risk_counts": card.risk_counts,
        "blocking_findings": card.blocking_findings,
        "outcome_label": card.outcome_label,
        "summary": state["summary"],
        "conflicts": state["conflicts"],
        "agent_failures": state.get("failures", {}),
    }
    tin = sum(r.input_tokens for r in state["results"]) + state["tokens"]["input"]
    tout = sum(r.output_tokens for r in state["results"]) + state["tokens"]["output"]
    ev.total_input_tokens, ev.total_output_tokens = tin, tout
    ev.estimated_cost_usd = round(tin / 1000 * settings.llm_cost_per_1k_input_tokens + tout / 1000 * settings.llm_cost_per_1k_output_tokens, 4)


async def cancel(db: AsyncSession, ev: Evaluation, actor: str) -> Evaluation:
    if ev.status in TERMINAL:
        raise ConflictError(f"Evaluation is already {ev.status}")
    res = await db.execute(
        update(Evaluation)
        .where(Evaluation.id == ev.id, Evaluation.status.notin_(TERMINAL))
        .values(status="cancelled", stage="cancelled")
        .execution_options(synchronize_session=False)
    )
    if res.rowcount == 0:
        await db.rollback()
        raise ConflictError("The evaluation finished before it could be cancelled")
    ev.status, ev.stage = "cancelled", "cancelled"
    ev.architecture.status = "submitted"
    await audit(db, actor, "evaluation.cancelled", "evaluation", ev.id)
    return ev


async def get_or_404(db: AsyncSession, evaluation_id: str) -> Evaluation:
    ev = await db.get(Evaluation, evaluation_id)
    if ev is None:
        ev = (await db.execute(select(Evaluation).where(Evaluation.reference == evaluation_id))).scalars().first()
    if ev is None:
        raise NotFoundError("Evaluation not found")
    return ev
