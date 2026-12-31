import asyncio
import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.api import serializers as S
from app.api.deps import PageParams, page_params, paginate
from app.core.database import SessionLocal, get_db
from app.core.errors import ConflictError, NotFoundError
from app.core.security import Principal, require
from app.evaluation import graph as graph_checks
from app.models.entities import AgentExecution, Approval, Architecture, Evaluation, EvaluationScore, Finding
from app.orchestration.queue import get_queue
from app.schemas.api import EvaluationStart
from app.schemas.canonical import CanonicalArchitecture
from app.services import evaluation_service as svc
from app.services.audit import audit

router = APIRouter(tags=["evaluations"])


@router.post("/architectures/{architecture_id}/evaluations", status_code=202)
async def start_evaluation(
    architecture_id: str, body: EvaluationStart | None = None, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("evaluation:run"))
):
    arch = await db.get(Architecture, architecture_id)
    if arch is None or arch.is_deleted:
        raise NotFoundError("Architecture not found")
    ev = await svc.create_evaluation(db, arch, p.email, body.idempotency_key if body else None)
    await db.commit()
    if ev.status == "queued":
        await get_queue().enqueue(ev.id)
    return S.evaluation(ev)


async def _current_run_ids(db: AsyncSession) -> list[str]:
    """The latest completed run of each live architecture: what the dashboard counts."""
    done = (
        await db.execute(
            select(Evaluation.id, Evaluation.architecture_id, Evaluation.completed_at)
            .join(Architecture, Architecture.id == Evaluation.architecture_id)
            .where(Evaluation.status == "completed", Architecture.is_deleted.is_(False))
        )
    ).all()
    return list({r.architecture_id: r.id for r in sorted(done, key=lambda r: str(r.completed_at or ""))}.values())


@router.get("/evaluations")
async def list_evaluations(
    params: PageParams = Depends(page_params),
    status: str | None = None,
    architecture_id: str | None = None,
    outcome: str | None = None,
    gap: str | None = Query(None, max_length=300),
    gap_domain: str | None = Query(None, max_length=60),
    score_domain: str | None = Query(None, max_length=60),
    month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    risk: str | None = Query(None, pattern="^(critical|high|medium|low)$"),
    business_domain: str | None = Query(None, max_length=120),
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require("architecture:read")),
):
    stmt = select(Evaluation)
    if status:
        stmt = stmt.where(Evaluation.status == status)
    if outcome:
        stmt = stmt.where(Evaluation.outcome == outcome)
    if gap or gap_domain:
        open_gaps = select(Finding.evaluation_id).where(
            Finding.evaluation_status.in_(("non_compliant", "partially_compliant")), Finding.remediation_status.notin_(("waived", "resolved"))
        )
        if gap:
            open_gaps = open_gaps.where(Finding.title == gap)
        if gap_domain:
            open_gaps = open_gaps.where(Finding.domain == gap_domain)
        stmt = stmt.where(Evaluation.id.in_(open_gaps))
    if business_domain:
        stmt = stmt.where(Evaluation.architecture_id.in_(select(Architecture.id).where(Architecture.domain == business_domain)))
    if gap:
        stmt = stmt.where(Evaluation.id.in_(await _current_run_ids(db)))
    if score_domain:
        assessed = select(EvaluationScore.evaluation_id).where(EvaluationScore.domain == score_domain, EvaluationScore.status != "not_assessed")
        stmt = stmt.where(Evaluation.id.in_(assessed), Evaluation.id.in_(await _current_run_ids(db)))
    if risk:
        done = (
            await db.execute(
                select(Evaluation.id, Evaluation.architecture_id, Evaluation.completed_at)
                .join(Architecture, Architecture.id == Evaluation.architecture_id)
                .where(Evaluation.status == "completed", Architecture.is_deleted.is_(False))
            )
        ).all()
        latest = {r.architecture_id: r.id for r in sorted(done, key=lambda r: str(r.completed_at or ""))}
        open_risks = select(Finding.evaluation_id).where(
            Finding.evaluation_id.in_(list(latest.values())),
            Finding.severity == risk,
            Finding.evaluation_status.in_(("non_compliant", "partially_compliant")),
            Finding.remediation_status.notin_(("waived", "resolved")),
        )
        stmt = stmt.where(Evaluation.id.in_(open_risks))
    if month:
        y, m = (int(x) for x in month.split("-"))
        start = datetime(y, m, 1, tzinfo=UTC)
        stmt = stmt.where(Evaluation.completed_at >= start, Evaluation.completed_at < datetime(y + m // 12, m % 12 + 1, 1, tzinfo=UTC))
    if architecture_id:
        stmt = stmt.where(Evaluation.architecture_id == architecture_id)
    if not params.sort:
        stmt = stmt.order_by(Evaluation.created_date.desc())
    return await paginate(db, stmt, params, Evaluation, S.evaluation, {"created_date", "overall_score", "status", "duration_seconds"})


@router.get("/evaluations/{evaluation_id}")
async def get_evaluation(evaluation_id: str, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    from app.api.v1.governance import lock_reason

    ev = await svc.get_or_404(db, evaluation_id)
    scores = (await db.execute(select(EvaluationScore).where(EvaluationScore.evaluation_id == ev.id))).scalars().all()
    execs = (await db.execute(select(AgentExecution).where(AgentExecution.evaluation_id == ev.id))).scalars().all()
    approvals = (await db.execute(select(Approval).where(Approval.evaluation_id == ev.id).order_by(Approval.created_date))).scalars().all()
    blockers = (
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
    superseded = (
        latest is not None and latest.id != ev.id and ev.status == "completed" and ev.completed_at is not None and latest.completed_at > ev.completed_at
    )
    graph_stats = graph_checks.stats(CanonicalArchitecture.model_validate(ev.canonical_model)) if ev.canonical_model else None
    return {
        **S.evaluation(ev, include_model=True),
        "scores": [S.score(s) for s in scores],
        "agent_executions": [S.execution(x) for x in execs],
        "graph_stats": graph_stats,
        "approvals": [S.approval(x) for x in approvals],
        "open_blocking_findings": [f.finding_ref for f in blockers],
        "locked_reason": (lock[0] if (lock := await lock_reason(db, ev.id)) else None),
        "superseded_by": latest.reference if superseded else None,
        "superseded_by_id": latest.id if superseded else None,
        "architecture_created_by": ev.architecture.created_by,
    }


@router.get("/evaluations/{evaluation_id}/status")
async def evaluation_status(evaluation_id: str, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    ev = await svc.get_or_404(db, evaluation_id)
    execs = (await db.execute(select(AgentExecution).where(AgentExecution.evaluation_id == ev.id))).scalars().all()
    return {"id": ev.id, "status": ev.status, "stage": ev.stage, "progress": ev.progress, "agents": [S.execution(x) for x in execs]}


@router.get("/evaluations/{evaluation_id}/events")
async def evaluation_events(evaluation_id: str, request: Request, _: Principal = Depends(require("architecture:read"))):
    """Server-sent events with progress updates until the evaluation reaches a terminal state."""

    async def stream():
        last = None
        while not await request.is_disconnected():
            async with SessionLocal() as db:
                ev = await db.get(Evaluation, evaluation_id)
                if ev is None:
                    yield {"event": "error", "data": json.dumps({"message": "not found"})}
                    return
                execs = (await db.execute(select(AgentExecution).where(AgentExecution.evaluation_id == ev.id))).scalars().all()
                payload = {
                    "status": ev.status,
                    "stage": ev.stage,
                    "progress": ev.progress,
                    "agents": [{"agent_code": x.agent_code, "status": x.status} for x in execs],
                }
            if payload != last:
                yield {"event": "progress", "data": json.dumps(payload)}
                last = payload
            if payload["status"] in svc.TERMINAL:
                yield {"event": "done", "data": json.dumps(payload)}
                return
            await asyncio.sleep(1)

    return EventSourceResponse(stream())


@router.post("/evaluations/{evaluation_id}/retry", status_code=202)
async def retry_evaluation(evaluation_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("evaluation:run"))):
    ev = await svc.get_or_404(db, evaluation_id)
    if ev.status not in ("failed", "cancelled"):
        raise ConflictError("Only failed or cancelled evaluations can be retried")
    ev.status, ev.stage, ev.progress, ev.error_message, ev.attempt = "queued", "queued", 0, None, ev.attempt + 1
    ev.architecture.status = "evaluating"
    await audit(db, p.email, "evaluation.retried", "evaluation", ev.id, {"attempt": ev.attempt})
    await db.commit()
    await get_queue().enqueue(ev.id)
    return S.evaluation(ev)


@router.post("/evaluations/{evaluation_id}/cancel")
async def cancel_evaluation(evaluation_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("evaluation:run"))):
    ev = await svc.cancel(db, await svc.get_or_404(db, evaluation_id), p.email)
    await db.commit()
    return S.evaluation(ev)


@router.get("/evaluations/{a_id}/compare/{b_id}")
async def compare(a_id: str, b_id: str, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    out = {}
    findings = {}
    for key, eid in (("a", a_id), ("b", b_id)):
        ev = await svc.get_or_404(db, eid)
        scores = (await db.execute(select(EvaluationScore).where(EvaluationScore.evaluation_id == eid))).scalars().all()
        fs = (await db.execute(select(Finding).where(Finding.evaluation_id == eid))).scalars().all()
        findings[key] = {(f.rule_id or f.title): f for f in fs}
        out[key] = {**S.evaluation(ev), "scores": [S.score(s) for s in scores], "component_count": len((ev.canonical_model or {}).get("components", []))}
    open_gaps = lambda fs: {  # noqa: E731
        k for k, f in fs.items() if f.evaluation_status in ("non_compliant", "partially_compliant") and f.remediation_status not in ("waived", "resolved")
    }
    waived = lambda fs: {k for k, f in fs.items() if f.remediation_status == "waived"}  # noqa: E731
    all_gaps = lambda fs: open_gaps(fs) | waived(fs)  # noqa: E731
    out["resolved"] = sorted(all_gaps(findings["a"]) - all_gaps(findings["b"]))
    out["new_gaps"] = sorted(all_gaps(findings["b"]) - all_gaps(findings["a"]))
    out["persisting"] = sorted(open_gaps(findings["a"]) & open_gaps(findings["b"]))
    out["waived"] = {k: sorted(waived(findings[k])) for k in ("a", "b")}
    out["governance"] = {}
    for key, eid in (("a", a_id), ("b", b_id)):
        appr = (await db.execute(select(Approval).where(Approval.evaluation_id == eid).order_by(Approval.created_date))).scalars().all()
        fs = findings[key].values()
        out["governance"][key] = {
            "decisions": [S.approval(x) for x in appr],
            "reviewed_findings": sum(1 for f in fs if f.review_decision),
            "waived_findings": sum(1 for f in fs if f.remediation_status == "waived"),
            "open_blocking_findings": sum(
                1
                for f in fs
                if f.is_mandatory and f.severity == "critical" and f.evaluation_status == "non_compliant" and f.remediation_status not in ("waived", "resolved")
            ),
        }
    out["score_delta"] = round((out["b"]["overall_score"] or 0) - (out["a"]["overall_score"] or 0), 1)
    return out
