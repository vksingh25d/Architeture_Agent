"""Findings review, ARB approvals and waivers. Agents never approve: every decision here requires a human principal."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import serializers as S
from app.api.deps import PageParams, page_params, paginate
from app.core.database import get_db
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailed
from app.core.security import Principal, require
from app.models.entities import Approval, Architecture, Evaluation, EvidenceReference, Finding, Recommendation, Waiver
from app.schemas.api import ApprovalDecision, FindingReview, WaiverCreate, WaiverDecision
from app.services import evaluation_service as svc
from app.services.audit import audit, notify

router = APIRouter(tags=["governance"])


@router.get("/evaluations/{evaluation_id}/findings")
async def list_findings(
    evaluation_id: str,
    params: PageParams = Depends(page_params),
    severity: str | None = None,
    domain: str | None = None,
    status: str | None = Query(None, alias="evaluation_status"),
    method: str | None = None,
    search: str | None = Query(None, max_length=100),
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require("architecture:read")),
):
    ev = await svc.get_or_404(db, evaluation_id)
    stmt = select(Finding).where(Finding.evaluation_id == ev.id)
    for col, val in ((Finding.severity, severity), (Finding.domain, domain), (Finding.evaluation_status, status), (Finding.evaluation_method, method)):
        if val:
            stmt = stmt.where(col == val)
    if search:
        stmt = stmt.where(Finding.title.ilike(f"%{search}%"))
    if not params.sort:
        stmt = stmt.order_by(Finding.finding_ref)
    page = await paginate(db, stmt, params, Finding, S.finding, {"severity", "domain", "evaluation_status", "confidence", "finding_ref"})
    ids = [i["id"] for i in page["items"]]
    if ids:
        by_finding: dict[str, list] = {}
        for e in (await db.execute(select(EvidenceReference).where(EvidenceReference.finding_id.in_(ids)))).scalars():
            by_finding.setdefault(e.finding_id, []).append(
                {"type": e.evidence_type, "reference": e.reference, "excerpt": e.excerpt, "location": e.location, "score": e.score}
            )
        for i in page["items"]:
            if not i.get("evidence"):
                i["evidence"] = by_finding.get(i["id"], [])
    return page


@router.get("/findings/{finding_id}")
async def get_finding(finding_id: str, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    f = await db.get(Finding, finding_id)
    if f is None:
        raise NotFoundError("Finding not found")
    recs = (await db.execute(select(Recommendation).where(Recommendation.finding_id == f.id))).scalars().all()
    ev = (await db.execute(select(EvidenceReference).where(EvidenceReference.finding_id == f.id))).scalars().all()
    waivers = (await db.execute(select(Waiver).where(Waiver.finding_id == f.id))).scalars().all()
    return {**S.finding(f, recs, ev), "waivers": [S.waiver(w) for w in waivers]}


async def lock_reason(db: AsyncSession, evaluation_id: str) -> tuple[str, dict] | None:
    """Why an evaluation's findings and waivers can no longer change, or None while it is open for review."""
    ev = await db.get(Evaluation, evaluation_id)
    final = (
        (await db.execute(select(Approval).where(Approval.evaluation_id == evaluation_id, Approval.decision.notin_(["deferred", "escalated"]))))
        .scalars()
        .first()
    )
    if final is not None:
        return f"Evaluation {ev.reference} has a final ARB decision ({final.decision.replace('_', ' ')}); its findings and waivers are locked", {}
    latest = (
        (
            await db.execute(
                select(Evaluation)
                .where(Evaluation.architecture_id == ev.architecture_id, Evaluation.status == "completed")
                .order_by(Evaluation.completed_at.desc())
            )
        )
        .scalars()
        .first()
    )
    if latest is not None and latest.id != ev.id:
        return f"Evaluation {ev.reference} is superseded by {latest.reference}; review the latest run", {"latest_evaluation_id": latest.id}
    return None


async def _ensure_reviewable(db: AsyncSession, evaluation_id: str) -> None:
    if lock := await lock_reason(db, evaluation_id):
        msg, details = lock
        raise ConflictError(msg, details=details) if details else ConflictError(msg)


async def _with_context(db: AsyncSession, page: dict) -> dict:
    ids = {i["evaluation_id"] for i in page["items"] if i.get("evaluation_id")}
    if ids:
        rows = (
            await db.execute(
                select(Evaluation.id, Evaluation.reference, Architecture.name)
                .join(Architecture, Architecture.id == Evaluation.architecture_id)
                .where(Evaluation.id.in_(ids))
            )
        ).all()
        info = {r[0]: (r[1], r[2]) for r in rows}
        for i in page["items"]:
            i["evaluation_reference"], i["architecture_name"] = info.get(i.get("evaluation_id"), (None, None))
    return page


@router.post("/findings/{finding_id}/review")
async def review_finding(finding_id: str, body: FindingReview, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("finding:review"))):
    f = await db.get(Finding, finding_id)
    if f is None:
        raise NotFoundError("Finding not found")
    await _ensure_reviewable(db, f.evaluation_id)
    fields = ("severity", "evaluation_status", "assigned_owner", "remediation_status")
    before = {k: getattr(f, k) for k in fields}
    changes = {k: getattr(body, k) for k in fields if getattr(body, k) is not None and getattr(body, k) != getattr(f, k)}
    if body.decision == "modified" and not changes:
        raise ValidationFailed("A 'modified' review must change the severity, status, owner or remediation")
    blocker = f.is_mandatory and f.severity == "critical" and f.evaluation_status == "non_compliant"
    lowers = changes.get("remediation_status") in ("resolved", "waived", "n/a") or "severity" in changes or "evaluation_status" in changes
    if blocker and lowers:
        ev = await db.get(Evaluation, f.evaluation_id)
        arch = await db.get(Architecture, ev.architecture_id) if ev else None
        if p.email in (ev.created_by if ev else None, arch.created_by if arch else None):
            raise ForbiddenError(
                "Segregation of duties: the architecture's submitter cannot resolve or downgrade its mandatory critical findings; "
                "request a waiver or ask an independent reviewer"
            )
        if len((body.comment or "").strip()) < 20:
            raise ValidationFailed("Resolving or downgrading a mandatory critical finding needs evidence in the comment (at least 20 characters)")
    if blocker and changes.get("remediation_status") in ("resolved", "waived", "n/a") and body.decision != "modified":
        raise ValidationFailed("Resolve a mandatory critical violation through a 'modified' review with evidence, or request a waiver")
    f.review_decision, f.architect_comment, f.modified_by = body.decision, body.comment, p.email
    for k, v in changes.items():
        setattr(f, k, v)
    if body.decision == "rejected" and not blocker:
        f.remediation_status = "n/a"
    await audit(
        db,
        p.email,
        "finding.reviewed",
        "finding",
        f.id,
        {
            "finding": f.finding_ref,
            "title": f.title,
            "decision": body.decision,
            "before": before,
            "after": {k: getattr(f, k) for k in fields},
            "comment": body.comment,
        },
    )
    await db.commit()
    return S.finding(f)


@router.post("/evaluations/{evaluation_id}/approvals", status_code=201)
async def decide(evaluation_id: str, body: ApprovalDecision, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("approval:decide"))):
    ev = await svc.get_or_404(db, evaluation_id)
    if ev.status != "completed":
        raise ConflictError("Only completed evaluations can be decided")
    arch = await db.get(Architecture, ev.architecture_id)
    if p.email.startswith("agent:") or p.email in (ev.created_by, arch.created_by if arch else None):
        raise ForbiddenError(
            "Segregation of duties: the architecture's submitter, the user who started the evaluation, or an agent cannot record its ARB decision"
        )
    latest = (
        (
            await db.execute(
                select(Evaluation)
                .where(Evaluation.architecture_id == ev.architecture_id, Evaluation.status == "completed")
                .order_by(Evaluation.completed_at.desc())
            )
        )
        .scalars()
        .first()
    )
    if latest is not None and latest.id != ev.id:
        raise ConflictError(
            f"Evaluation {ev.reference} is superseded by {latest.reference}; decide the latest evaluation",
            details={"latest_evaluation_id": latest.id},
        )
    prior = (await db.execute(select(Approval).where(Approval.evaluation_id == ev.id).order_by(Approval.created_date.desc()))).scalars().first()
    if prior is not None and prior.decision not in ("deferred", "escalated"):
        raise ConflictError(
            f"Evaluation {ev.reference} already has a final decision ({prior.decision.replace('_', ' ')}); re-evaluate the architecture to reconsider"
        )
    if body.conditions and body.decision != "approved_with_conditions":
        raise ValidationFailed("Conditions can only be recorded on a conditional approval")
    if body.decision in ("approved", "approved_with_conditions") and ev.auto_approval_blocked:
        open_blockers = (
            (
                await db.execute(
                    select(Finding).where(
                        Finding.evaluation_id == ev.id,
                        Finding.is_mandatory.is_(True),
                        Finding.severity == "critical",
                        Finding.evaluation_status == "non_compliant",
                        Finding.remediation_status.notin_(["waived", "resolved"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        if open_blockers:
            raise ConflictError(
                "Mandatory critical controls failed; approve waivers or resolve them first",
                details={"blocking_findings": [f.finding_ref for f in open_blockers]},
            )
    if body.decision == "approved_with_conditions" and not body.conditions:
        raise ConflictError("Conditions are required for a conditional approval")
    appr = Approval(
        evaluation_id=ev.id,
        architecture_id=ev.architecture_id,
        decision=body.decision,
        comments=body.comments,
        conditions=body.conditions,
        decided_by=p.email,
        decided_by_role=", ".join(p.roles),
        created_by=p.email,
        modified_by=p.email,
    )
    db.add(appr)
    if body.decision not in ("deferred", "escalated"):
        pending = (await db.execute(select(Waiver).where(Waiver.evaluation_id == ev.id, Waiver.status == "requested"))).scalars().all()
        for w in pending:
            w.status, w.modified_by = "closed", p.email
            w.decision_comment = f"Closed without a decision: {ev.reference} received a final ARB decision ({body.decision.replace('_', ' ')})"
    ev.architecture.status = {
        "approved": "approved",
        "approved_with_conditions": "approved_with_conditions",
        "rejected": "rejected",
        "changes_requested": "changes_requested",
        "escalated": "escalated",
        "deferred": "deferred",
    }[body.decision]
    await audit(
        db,
        p.email,
        f"approval.{body.decision}",
        "evaluation",
        ev.id,
        {"architecture": ev.architecture.name, "evaluation": ev.reference, "comments": body.comments, "conditions": body.conditions},
    )
    await notify(
        db,
        ev.architecture.solution_architect or ev.created_by,
        f"ARB decision: {body.decision.replace('_', ' ')}",
        f"{ev.architecture.name}: {body.comments}" + (f" Conditions: {'; '.join(body.conditions)}" if body.conditions else ""),
        f"/evaluations/{ev.id}",
    )
    await db.commit()
    return S.approval(appr)


@router.get("/approvals")
async def list_approvals(params: PageParams = Depends(page_params), db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    return await _with_context(db, await paginate(db, select(Approval).order_by(Approval.created_date.desc()), params, Approval, S.approval, set()))


@router.get("/reviews/pending")
async def pending_reviews(db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    evs = (await db.execute(select(Evaluation).where(Evaluation.status == "completed").order_by(Evaluation.completed_at.desc()))).scalars().all()
    latest: dict[str, Evaluation] = {}
    for e in evs:
        latest.setdefault(e.architecture_id, e)
    queue = [e for e in latest.values() if e.architecture.status in ("pending_review", "escalated", "deferred")]
    blocked = set(
        (
            await db.execute(
                select(Finding.evaluation_id).where(
                    Finding.evaluation_id.in_([e.id for e in queue]),
                    Finding.is_mandatory.is_(True),
                    Finding.severity == "critical",
                    Finding.evaluation_status == "non_compliant",
                    Finding.remediation_status.notin_(["waived", "resolved"]),
                )
            )
        )
        .scalars()
        .all()
    )
    return [{**S.evaluation(e), "auto_approval_blocked": e.id in blocked} for e in queue]


@router.post("/waivers", status_code=201)
async def request_waiver(body: WaiverCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("waiver:request"))):
    f = await db.get(Finding, body.finding_id)
    if f is None:
        raise NotFoundError("Finding not found")
    await _ensure_reviewable(db, f.evaluation_id)
    if f.evaluation_status not in ("non_compliant", "partially_compliant"):
        raise ConflictError("Waivers can only be requested for non-compliant findings")
    existing = (await db.execute(select(Waiver).where(Waiver.finding_id == f.id, Waiver.status.in_(["requested", "approved"])))).scalars().first()
    if existing is not None:
        raise ConflictError(f"Finding {f.finding_ref} already has a {existing.status} waiver", details={"waiver_id": existing.id})
    w = Waiver(
        finding_id=f.id,
        evaluation_id=f.evaluation_id,
        reason=body.reason,
        owner=body.owner,
        expiry_date=body.expiry_date,
        compensating_controls=body.compensating_controls,
        created_by=p.email,
        modified_by=p.email,
    )
    db.add(w)
    await db.flush()
    await audit(db, p.email, "waiver.requested", "waiver", w.id, {"finding": f.finding_ref, "title": f.title, "expiry": body.expiry_date.isoformat()})
    await db.commit()
    return S.waiver(w)


@router.get("/waivers")
async def list_waivers(
    params: PageParams = Depends(page_params),
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require("architecture:read")),
):
    stmt = select(Waiver).order_by(Waiver.created_date.desc())
    if status:
        stmt = stmt.where(Waiver.status == status)
    page = await _with_context(db, await paginate(db, stmt, params, Waiver, S.waiver, set()))
    for item in page["items"]:
        lock = await lock_reason(db, item["evaluation_id"]) if item.get("status") == "requested" and item.get("evaluation_id") else None
        item["locked_reason"] = lock[0] if lock else None
    return page


@router.post("/waivers/{waiver_id}/decision")
async def decide_waiver(waiver_id: str, body: WaiverDecision, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("waiver:approve"))):
    w = await db.get(Waiver, waiver_id)
    if w is None:
        raise NotFoundError("Waiver not found")
    if w.status != "requested":
        raise ConflictError(f"Waiver already {w.status}")
    if w.created_by == p.email:
        raise ForbiddenError("A requester cannot approve their own waiver")
    await _ensure_reviewable(db, w.evaluation_id)
    w.status, w.approved_by, w.modified_by, w.decision_comment = body.decision, p.email, p.email, body.comment
    f = await db.get(Finding, w.finding_id)
    if body.decision == "approved":
        f.remediation_status = "waived"
    await audit(db, p.email, f"waiver.{body.decision}", "waiver", w.id, {"finding": f.finding_ref, "title": f.title, "comment": body.comment})
    await notify(
        db,
        w.created_by,
        f"Waiver {body.decision} for {f.finding_ref}",
        f"{f.title}: {body.comment}",
        f"/evaluations/{w.evaluation_id}",
    )
    await db.commit()
    return S.waiver(w)
