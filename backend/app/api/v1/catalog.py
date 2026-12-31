"""Templates, standards (with knowledge-base ingestion), rules and agent configuration."""

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import serializers as S
from app.core.database import get_db
from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.core.security import Principal, require
from app.knowledge_base.index import get_index
from app.knowledge_base.ingest import extract_text
from app.models.entities import ArchitectureTemplate, EvaluationAgent, EvaluationRule, Standard, StandardVersion, TemplateVersion
from app.schemas.api import AgentUpdate, StandardCreate, StandardVersionCreate, TemplateCreate, TemplateVersionCreate
from app.services.audit import audit

router = APIRouter(tags=["catalog"])


@router.get("/templates")
async def list_templates(db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    return [
        S.template(t)
        for t in (
            await db.execute(select(ArchitectureTemplate).where(ArchitectureTemplate.is_deleted.is_(False)).order_by(ArchitectureTemplate.name))
        ).scalars()
    ]


@router.post("/templates", status_code=201)
async def create_template(body: TemplateCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("template:manage"))):
    if (await db.execute(select(ArchitectureTemplate).where(ArchitectureTemplate.code == body.code))).scalar_one_or_none():
        raise ConflictError("Template code already exists")
    t = ArchitectureTemplate(**body.model_dump(), current_version="0.0", created_by=p.email, modified_by=p.email)
    db.add(t)
    await db.flush()
    await audit(db, p.email, "template.created", "template", t.id, {"code": t.code})
    await db.commit()
    return S.template(await db.get(ArchitectureTemplate, t.id))


@router.post("/templates/{template_id}/versions", status_code=201)
async def add_template_version(
    template_id: str, body: TemplateVersionCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("template:manage"))
):
    t = await db.get(ArchitectureTemplate, template_id)
    if t is None:
        raise NotFoundError("Template not found")
    if any(v.version == body.version for v in t.versions):
        raise ConflictError("Version already exists; template versions are immutable")
    if body.scoring_weights and abs(sum(body.scoring_weights.values()) - 1) > 0.01:
        raise ValidationFailed("Scoring weights must sum to 1.0")
    v = TemplateVersion(template_id=t.id, created_by=p.email, modified_by=p.email, **body.model_dump())
    db.add(v)
    t.current_version = body.version
    await audit(db, p.email, "template.version_added", "template", t.id, {"version": body.version})
    await db.commit()
    await db.refresh(t)
    return S.template(t)


@router.get("/standards")
async def list_standards(domain: str | None = None, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    stmt = select(Standard).where(Standard.is_deleted.is_(False)).order_by(Standard.standard_id)
    if domain:
        stmt = stmt.where(Standard.domain == domain)
    return [S.standard(s) for s in (await db.execute(stmt)).scalars()]


@router.get("/standards/{standard_pk}")
async def get_standard(standard_pk: str, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    s = await db.get(Standard, standard_pk)
    if s is None:
        raise NotFoundError("Standard not found")
    return S.standard(s, with_content=True)


@router.post("/standards", status_code=201)
async def create_standard(body: StandardCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("standard:manage"))):
    if (await db.execute(select(Standard).where(Standard.standard_id == body.standard_id))).scalar_one_or_none():
        raise ConflictError("Standard ID already exists")
    data = body.model_dump(exclude={"content"})
    s = Standard(description=body.content.split("\n")[0][:500], created_by=p.email, modified_by=p.email, **data)
    s.versions = [StandardVersion(version=body.version, content=body.content, effective_date=body.effective_date, approval_status=body.approval_status)]
    db.add(s)
    await db.flush()
    s.versions[0].chunk_count = get_index().upsert_standard(
        s.standard_id, s.name, s.domain, body.version, body.effective_date, body.approval_status, body.content
    )
    s.versions[0].indexed = True
    await audit(db, p.email, "standard.created", "standard", s.id, {"standard_id": s.standard_id})
    await db.commit()
    return S.standard(await db.get(Standard, s.id))


@router.post("/standards/{standard_pk}/versions", status_code=201)
async def add_standard_version(
    standard_pk: str, body: StandardVersionCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("standard:manage"))
):
    s = await db.get(Standard, standard_pk)
    if s is None:
        raise NotFoundError("Standard not found")
    return await _add_version(db, s, body.version, body.content, body.effective_date, body.approval_status, p, None, None)


@router.post("/standards/{standard_pk}/documents", status_code=201)
async def upload_standard_document(
    standard_pk: str,
    version: str = Form(..., pattern=r"^\d+\.\d+$"),
    effective_date: str = Form(...),
    approval_status: str = Form("draft"),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require("standard:manage")),
):
    from datetime import date

    s = await db.get(Standard, standard_pk)
    if s is None:
        raise NotFoundError("Standard not found")
    data = await file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise ValidationFailed("File exceeds 20 MB")
    fmt, text = extract_text(file.filename or "upload", data)
    if len(text.strip()) < 20:
        raise ValidationFailed("No extractable text in the document")
    return await _add_version(db, s, version, text, date.fromisoformat(effective_date), approval_status, p, file.filename, fmt)


async def _add_version(db, s: Standard, version, content, effective_date, approval_status, p, file_name, fmt):
    if any(v.version == version for v in s.versions):
        raise ConflictError("Version already exists")
    v = StandardVersion(
        standard_pk=s.id,
        version=version,
        content=content,
        effective_date=effective_date,
        approval_status=approval_status,
        source_file_name=file_name,
        source_format=fmt,
        created_by=p.email,
        modified_by=p.email,
    )
    v.chunk_count = get_index().upsert_standard(s.standard_id, s.name, s.domain, version, effective_date, approval_status, content)
    v.indexed = True
    db.add(v)
    if approval_status == "approved":
        s.version, s.effective_date = version, effective_date
    await audit(db, p.email, "standard.version_added", "standard", s.id, {"version": version, "chunks": v.chunk_count, "source": file_name})
    await db.commit()
    await db.refresh(s)
    return S.standard(s)


@router.get("/knowledge/search")
async def knowledge_search(q: str, domain: str | None = None, top_k: int = 5, _: Principal = Depends(require("architecture:read"))):
    hits = get_index().search(q, domains=[domain] if domain else None, top_k=min(top_k, 20))
    return {
        "query": q,
        "provider": get_index().name,
        "results": [
            {
                "citation": h.citation(),
                "standard_id": h.chunk.standard_id,
                "standard_name": h.chunk.standard_name,
                "domain": h.chunk.domain,
                "version": h.chunk.version,
                "score": h.score,
                "keyword_rank": h.keyword_rank,
                "vector_rank": h.vector_rank,
                "text": h.chunk.text,
            }
            for h in hits
        ],
    }


@router.get("/rules")
async def list_rules(db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    rows = (await db.execute(select(EvaluationRule).order_by(EvaluationRule.rule_id))).scalars().all()
    return [
        {
            "id": r.id,
            "rule_id": r.rule_id,
            "version": r.version,
            "name": r.name,
            "description": r.description,
            "domain": r.domain,
            "severity": r.severity,
            "standard_id": r.standard_id,
            "is_mandatory": r.is_mandatory,
            "is_enabled": r.is_enabled,
            "rule_type": r.rule_type,
        }
        for r in rows
    ]


@router.get("/agents")
async def list_agents(db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    from app.agents.specialists import BY_CODE

    rows = (await db.execute(select(EvaluationAgent).order_by(EvaluationAgent.name))).scalars().all()
    return [
        {
            "id": a.id,
            "code": a.code,
            "name": a.name,
            "domain": a.domain,
            "description": a.description,
            "weight": a.weight,
            "is_enabled": a.is_enabled,
            "version": a.version,
            "responsibilities": BY_CODE[a.code].responsibilities if a.code in BY_CODE else [],
        }
        for a in rows
    ]


@router.patch("/agents/{agent_id}")
async def update_agent(agent_id: str, body: AgentUpdate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("agent:manage"))):
    a = await db.get(EvaluationAgent, agent_id)
    if a is None:
        raise NotFoundError("Agent not found")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(a, k, v)
    await audit(db, p.email, "agent.updated", "agent", a.id, changes)
    await db.commit()
    return {"id": a.id, "code": a.code, "weight": a.weight, "is_enabled": a.is_enabled}
