"""Auth (demo login), dashboard analytics, reports, audit log and notifications."""

from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import serializers as S
from app.api.deps import PageParams, page_params, paginate
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError, NotFoundError, ValidationFailed
from app.core.security import ROLES, Principal, get_principal, issue_demo_token, require
from app.integrations.document_intelligence import get_document_intelligence
from app.integrations.llm import get_llm
from app.integrations.malware import get_scanner
from app.integrations.storage import get_storage
from app.knowledge_base.index import get_index
from app.models.entities import AgentExecution, Architecture, AuditLog, Evaluation, EvaluationScore, Finding, Notification, Role, User
from app.orchestration.queue import get_queue
from app.services import report_service as R
from app.services.audit import audit

router = APIRouter()


@router.get("/auth/demo-users", tags=["auth"])
async def demo_users(db: AsyncSession = Depends(get_db)):
    if get_settings().auth_mode != "demo":
        return []
    users = (await db.execute(select(User).where(User.is_demo.is_(True)))).scalars().all()
    return [{"email": u.email, "display_name": u.display_name, "roles": [r.name for r in u.roles]} for u in users]


@router.put("/admin/users/{email}/roles", tags=["admin"])
async def set_user_roles(email: str, body: dict, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("admin"))):
    roles = body.get("roles")
    if not isinstance(roles, list) or not roles or any(r not in ROLES for r in roles):
        raise ValidationFailed("Pick at least one role", details={"allowed": ROLES})
    user = (await db.execute(select(User).where(User.email == email, User.is_deleted.is_(False)))).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found")
    if user.email == p.email and "Administrator" not in roles:
        raise ValidationFailed("You cannot remove your own Administrator role")
    found = (await db.execute(select(Role).where(Role.name.in_(roles)))).scalars().all()
    if len(found) != len(set(roles)):
        raise ValidationFailed("Unknown role", details={"allowed": ROLES})
    before = [r.name for r in user.roles]
    user.roles = list(found)
    user.modified_by = p.email
    await audit(db, p.email, "user.roles_changed", "user", user.id, {"email": user.email, "before": before, "after": sorted(roles)})
    await db.commit()
    return {"email": user.email, "display_name": user.display_name, "roles": [r.name for r in found]}


@router.post("/auth/demo-login", tags=["auth"])
async def demo_login(body: dict, request: Request, db: AsyncSession = Depends(get_db)):
    if get_settings().auth_mode != "demo":
        raise AppError("Demo login is disabled; sign in with Microsoft Entra ID")
    email = body.get("email")
    if not isinstance(email, str):
        raise ValidationFailed("email must be a string")
    user = (await db.execute(select(User).where(User.email == email, User.is_demo.is_(True)))).scalar_one_or_none()
    ip = request.client.host if request.client else None
    if user is None:
        await audit(db, str(body.get("email") or "anonymous")[:200], "auth.failed", "user", None, {"reason": "Unknown demo user"}, ip=ip)
        await db.commit()
        raise NotFoundError("Unknown demo user")
    roles = [r.name for r in user.roles]
    await audit(db, user.email, "auth.demo_login", "user", user.id, ip=ip)
    await db.commit()
    return {
        "access_token": issue_demo_token(user.id, user.email, user.display_name, roles),
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "display_name": user.display_name, "roles": roles, "is_demo": True},
    }


@router.get("/auth/me", tags=["auth"])
async def me(p: Principal = Depends(get_principal)):
    return {"id": p.user_id, "email": p.email, "display_name": p.name, "roles": p.roles, "permissions": sorted(p.permissions), "is_demo": p.is_demo}


@router.get("/system/adapters", tags=["system"])
async def adapters(_: Principal = Depends(get_principal)):
    s = get_settings()
    return {
        "environment": s.environment,
        "auth_mode": s.auth_mode,
        "adapters": {
            "storage": get_storage().name,
            "queue": get_queue().name,
            "llm": get_llm().name,
            "search": get_index().name,
            "document_intelligence": get_document_intelligence().name,
            "malware_scanning": get_scanner().name,
        },
    }


ARCHITECTURE_STATUSES = (
    "draft",
    "submitted",
    "evaluating",
    "evaluation_failed",
    "pending_review",
    "escalated",
    "deferred",
    "approved",
    "approved_with_conditions",
    "changes_requested",
    "rejected",
)
DECISION_STATUSES = ("pending_review", "escalated", "deferred", "approved", "approved_with_conditions", "changes_requested", "rejected")


def _r1(x: float) -> float:
    return float(Decimal(str(round(x, 9))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _avg(values: list[float]) -> float | None:
    return _r1(sum(values) / len(values)) if values else None


@router.get("/dashboard", tags=["dashboard"])
async def dashboard(domain: str | None = None, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    """Portfolio exposure uses only each architecture's latest completed evaluation; history feeds the monthly trend."""
    all_archs = (await db.execute(select(Architecture).where(Architecture.is_deleted.is_(False)))).scalars().all()
    archs = [a for a in all_archs if not domain or a.domain == domain]
    by_id = {a.id: a for a in archs}
    evals = [e for e in (await db.execute(select(Evaluation).order_by(Evaluation.created_date))).scalars().all() if e.architecture_id in by_id]
    done = [e for e in evals if e.status == "completed"]
    latest: dict[str, Evaluation] = {}
    for e in sorted(done, key=lambda e: e.completed_at):
        latest[e.architecture_id] = e
    current = list(latest.values())
    current_ids = {e.id for e in current}
    findings = [
        f
        for f in (
            await db.execute(
                select(Finding).where(
                    Finding.evaluation_id.in_(current_ids),
                    Finding.evaluation_status.in_(["non_compliant", "partially_compliant"]),
                    Finding.remediation_status.notin_(["waived", "resolved"]),
                )
            )
        ).scalars()
    ]
    scores = (await db.execute(select(EvaluationScore).where(EvaluationScore.evaluation_id.in_(current_ids)))).scalars().all()
    execs = (await db.execute(select(AgentExecution).where(AgentExecution.evaluation_id.in_({e.id for e in done})))).scalars().all()
    trend: dict[str, list[float]] = defaultdict(list)
    for e in done:
        trend[e.completed_at.strftime("%Y-%m")].append(e.overall_score or 0)
    dom = defaultdict(list)
    for sc in scores:
        if sc.status != "not_assessed":
            dom[sc.domain].append(sc.score)
    agent_stats = defaultdict(lambda: {"runs": 0, "failed": 0, "ms": [], "conf": []})
    for x in execs:
        st = agent_stats[x.agent_name]
        st["runs"] += 1
        st["failed"] += x.status == "failed"
        if x.duration_ms is not None:
            st["ms"].append(x.duration_ms)
        if x.confidence is not None:
            st["conf"].append(x.confidence)
    arch_status = {k: 0 for k in ARCHITECTURE_STATUSES} | dict(Counter(a.status for a in archs))
    eval_by_arch = {e.architecture_id: e for e in current}
    return {
        "totals": {
            "architectures": len(archs),
            "evaluations": len(evals),
            "completed": len(done),
            "in_progress": sum(e.status in ("queued", "running") for e in evals),
            "failed": sum(e.status == "failed" for e in evals),
            "pending_arb_reviews": sum(a.status in ("pending_review", "escalated", "deferred") for a in archs),
            "under_evaluation": arch_status["evaluating"],
            "approved": arch_status["approved"],
            "approved_with_conditions": arch_status["approved_with_conditions"],
            "rejected": arch_status["rejected"],
            "average_score": _avg([e.overall_score or 0 for e in current]),
            "average_evaluation_seconds": round(sum(e.duration_seconds or 0 for e in done) / len(done), 2) if done else None,
        },
        "architecture_status": arch_status,
        "evaluation_status": dict(Counter(e.status for e in evals)),
        "approval_status": {k: arch_status[k] for k in DECISION_STATUSES},
        "risk_counts": {sev: sum(f.severity == sev for f in findings) for sev in ["critical", "high", "medium", "low"]},
        "open_findings": [
            {
                "id": f.id,
                "finding_ref": f.finding_ref,
                "title": f.title,
                "severity": f.severity,
                "domain": f.domain,
                "evaluation_id": f.evaluation_id,
                "architecture": by_id[latest_arch].name
                if (latest_arch := next((k for k, e in eval_by_arch.items() if e.id == f.evaluation_id), None))
                else None,
            }
            for f in sorted(findings, key=lambda f: ["critical", "high", "medium", "low", "informational"].index(f.severity))
        ],
        "domain_compliance": [{"domain": d, "average_score": _avg(v)} for d, v in sorted(dom.items())],
        "compliance_trend": [{"month": m, "date": m, "reviews": len(v), "count": len(v), "average_score": _avg(v)} for m, v in sorted(trend.items())],
        "by_business_domain": dict(Counter(a.domain for a in archs)),
        "business_domains": sorted({a.domain for a in all_archs if a.domain}),
        "agent_statistics": [
            {
                "agent": k,
                "runs": v["runs"],
                "failed": v["failed"],
                "avg_ms": round(sum(v["ms"]) / len(v["ms"])) if v["ms"] else None,
                "avg_confidence": round(sum(v["conf"]) / len(v["conf"]), 2) if v["conf"] else None,
            }
            for k, v in sorted(agent_stats.items())
        ],
        "top_gaps": [{"title": t, "count": c} for t, c in Counter(f.title for f in findings).most_common(8)],
        "recent_evaluations": [S.evaluation(e) for e in sorted(evals, key=lambda e: e.created_date, reverse=True)[:8]],
    }


@router.get("/evaluations/{evaluation_id}/report", tags=["reports"])
async def report(
    evaluation_id: str,
    format: str = Query("json", pattern="^(json|html|pdf|xlsx)$"),
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require("report:generate")),
):
    data = await R.build_report(db, evaluation_id)
    await audit(db, p.email, "report.generated", "evaluation", evaluation_id, {"format": format})
    await db.commit()
    name = f"{data['architecture']['reference']}-{data['evaluation']['reference']}"
    if format == "html":
        return HTMLResponse(R.to_html(data))
    if format == "pdf":
        return Response(R.to_pdf(data), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
    if format == "xlsx":
        return Response(
            R.to_xlsx(data),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
        )
    return Response(R.to_json(data), media_type="application/json")


@router.get("/audit-logs", tags=["audit"])
async def audit_logs(
    params: PageParams = Depends(page_params),
    actor: str | None = None,
    action: str | None = None,
    entity_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require("audit:read")),
):
    stmt = select(AuditLog).order_by(AuditLog.timestamp.desc())
    if actor:
        stmt = stmt.where(AuditLog.actor == actor)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    return await paginate(db, stmt, params, AuditLog, S.audit, set())


@router.get("/notifications", tags=["notifications"])
async def notifications(db: AsyncSession = Depends(get_db), p: Principal = Depends(get_principal)):
    rows = (
        (await db.execute(select(Notification).where(Notification.recipient == p.email).order_by(Notification.created_date.desc()).limit(50))).scalars().all()
    )
    unread = (await db.execute(select(func.count(Notification.id)).where(Notification.recipient == p.email, Notification.is_read.is_(False)))).scalar_one()
    return {
        "unread": unread,
        "items": [
            {"id": n.id, "title": n.title, "message": n.message, "link": n.link, "is_read": n.is_read, "created_date": n.created_date.isoformat()} for n in rows
        ],
    }


@router.post("/notifications/{notification_id}/read", tags=["notifications"])
async def mark_read(notification_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(get_principal)):
    n = await db.get(Notification, notification_id)
    if n is None or n.recipient != p.email:
        raise NotFoundError("Notification not found")
    n.is_read = True
    await db.commit()
    return {"ok": True}
