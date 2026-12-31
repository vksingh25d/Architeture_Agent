"""Templates, standards (with knowledge-base ingestion), rules and agent configuration."""

import re
from datetime import date, timedelta
from html.parser import HTMLParser

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from markdown_it import MarkdownIt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import serializers as S
from app.core.database import get_db
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailed
from app.core.security import Principal, require
from app.core.versioning import current_standard_version, effective_template_version
from app.evaluation.scoring import DEFAULT_WEIGHTS
from app.integrations.malware import get_scanner
from app.knowledge_base.index import get_index
from app.knowledge_base.ingest import STANDARD_DOMAINS, SUPPORTED_FORMATS, UnreadableDocument, extract_text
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
    await db.refresh(t, attribute_names=["versions"])
    return S.template(t)


@router.post("/templates/{template_id}/versions", status_code=201)
async def add_template_version(
    template_id: str, body: TemplateVersionCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("template:manage"))
):
    t = await db.get(ArchitectureTemplate, template_id)
    if t is None:
        raise NotFoundError("Template not found")
    if any(v.version == body.version for v in t.versions):
        raise ConflictError("Version already exists; template versions are immutable")
    if body.scoring_weights:
        keys = [str(k).strip().lower() for k in body.scoring_weights]
        if dups := sorted({k for k in keys if keys.count(k) > 1}):
            raise ValidationFailed(f"Duplicate scoring weight keys (keys ignore case): {', '.join(dups)}", details={"duplicates": dups})
        body.scoring_weights = {str(k).strip().lower(): v for k, v in body.scoring_weights.items()}
    if body.scoring_weights and (unknown := sorted(set(body.scoring_weights) - set(DEFAULT_WEIGHTS))):
        raise ValidationFailed(f"Unknown scoring weight keys: {', '.join(unknown)}", details={"allowed": sorted(DEFAULT_WEIGHTS)})
    if body.scoring_weights and any(not 0 <= w <= 1 for w in body.scoring_weights.values()):
        raise ValidationFailed("Each scoring weight must be between 0 and 1", details={"weights": body.scoring_weights})
    if body.scoring_weights and abs(sum(body.scoring_weights.values()) - 1) > 0.01:
        raise ValidationFailed("Scoring weights must sum to 1.0")
    if body.effective_to and body.effective_to < body.effective_from:
        raise ValidationFailed("effective_to must be on or after effective_from")
    new_end = body.effective_to or date.max
    for old in t.versions:
        old_end = old.effective_to or date.max
        if old.effective_from <= new_end and body.effective_from <= old_end:
            if old.effective_to is None and old.effective_from < body.effective_from:
                old.effective_to = body.effective_from - timedelta(days=1)
            else:
                raise ValidationFailed(
                    f"Validity {body.effective_from}..{body.effective_to or 'open'} overlaps version {old.version} "
                    f"({old.effective_from}..{old.effective_to or 'open'})"
                )
    v = TemplateVersion(template_id=t.id, created_by=p.email, modified_by=p.email, **body.model_dump())
    db.add(v)
    await db.flush()
    await db.refresh(t, attribute_names=["versions"])
    eff = effective_template_version(t.versions)
    t.current_version = eff.version if eff else "0.0"
    await audit(db, p.email, "template.version_added", "template", t.id, {"version": body.version})
    await db.commit()
    await db.refresh(t, attribute_names=["versions"])
    return S.template(t)


_ACTIVE_ELEMENTS = {"script", "iframe", "frame", "frameset", "object", "embed", "applet", "base", "form", "portal"}
_URL_ATTRS = {"href", "src", "action", "formaction", "xlink:href", "data", "poster", "background", "codebase", "srcset", "ping"}
_ANIMATION = {"animate", "set", "animatemotion", "animatetransform"}
_RASTER = ("data:image/png", "data:image/jpeg", "data:image/jpg", "data:image/gif", "data:image/webp", "data:image/bmp", "data:image/avif")
_MD = MarkdownIt("commonmark", {"html": True})
_MD.validateLink = lambda url: True  # keep every link so the HTML check judges it


class _ActiveContent(HTMLParser):
    """Tokenizes like a browser: real start tags with entity-decoded attribute values; text, comments and escaped markup are ignored."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {k.lower(): v or "" for k, v in attrs}
        image = tag in ("img", "image")
        self.found = self.found or (
            tag in _ACTIVE_ELEMENTS
            or any(k.startswith("on") for k in a)
            or (tag == "meta" and a.get("http-equiv", "").strip().lower() == "refresh")
            or any(_unsafe_url(u, image) for k in _URL_ATTRS & a.keys() for u in (a[k].split(",") if k == "srcset" else [a[k]]))
            or (tag in _ANIMATION and any(_unsafe_url(u) for k in ("to", "from", "by", "values") for u in a.get(k, "").split(";")))
        )


def _decode(data: bytes) -> str:
    """UTF-16 files (with or without a BOM) must be read as UTF-16, or their tags hide behind null bytes."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "ignore")
    head = data[:400]
    if head.count(0) > len(head) // 4:
        return data.decode("utf-16-le" if head[1::2].count(0) > head[0::2].count(0) else "utf-16-be", "ignore")
    return data.decode("utf-8-sig", "ignore")


def _unsafe_url(value: str, image: bool = False) -> bool:
    """javascript:/vbscript: targets and data: documents run code; an <img> may still show any data: image, since images cannot run scripts."""
    v = re.sub(r"[\x00-\x20]+", "", value).lower()
    if v.startswith(("javascript:", "vbscript:")):
        return True
    return v.startswith("data:") and not v.startswith("data:image/" if image else _RASTER)


def _active_content(data: bytes, markdown: bool = False) -> bool:
    """Judges a file the way it would be displayed: Markdown is rendered by markdown-it with raw HTML kept, then the HTML is tokenized
    and only real tags and attribute values count, never code blocks, escaped text or prose."""
    p = _ActiveContent()
    p.feed(_MD.render(_decode(data)) if markdown else _decode(data))
    p.close()
    return p.found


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
    if body.domain not in STANDARD_DOMAINS:
        raise ValidationFailed(f"Unknown domain '{body.domain}'", details={"allowed": list(STANDARD_DOMAINS)})
    data = body.model_dump(exclude={"content"})
    s = Standard(description=body.content.split("\n")[0][:500], created_by=p.email, modified_by=p.email, **data)
    _no_self_approval(body.approval_status)
    s.versions = [
        StandardVersion(
            version=body.version,
            content=body.content,
            effective_date=body.effective_date,
            approval_status=body.approval_status,
            created_by=p.email,
            modified_by=p.email,
        )
    ]
    db.add(s)
    await db.flush()
    s.versions[0].chunk_count = get_index().upsert_standard(
        s.standard_id, s.name, s.domain, body.version, body.effective_date, body.approval_status, body.content
    )
    s.versions[0].indexed = True
    await audit(db, p.email, "standard.created", "standard", s.id, {"standard_id": s.standard_id})
    await db.commit()
    await db.refresh(s, attribute_names=["versions"])
    return S.standard(s)


@router.post("/standards/{standard_pk}/versions", status_code=201)
async def add_standard_version(
    standard_pk: str, body: StandardVersionCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("standard:manage"))
):
    s = await db.get(Standard, standard_pk)
    if s is None:
        raise NotFoundError("Standard not found")
    _no_self_approval(body.approval_status)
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
    s = await db.get(Standard, standard_pk)
    if s is None:
        raise NotFoundError("Standard not found")
    data = await file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise ValidationFailed("File exceeds 20 MB")
    if approval_status not in ("draft", "approved", "retired"):
        raise ValidationFailed("approval_status must be draft, approved or retired")
    _no_self_approval(approval_status)
    fname = file.filename or "upload"
    ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
    if ext not in SUPPORTED_FORMATS:
        raise ValidationFailed(f"File type .{ext or '(none)'} is not supported for standards", details={"allowed": list(SUPPORTED_FORMATS)})
    if ext in ("html", "htm", "xhtml", "md", "markdown") and _active_content(data, markdown=ext in ("md", "markdown")):
        raise ValidationFailed(
            "Standards cannot contain scripts, frames, forms, event handlers, meta refresh or javascript:/data: links; remove them and upload again"
        )
    scan_status, scan_message = await get_scanner().scan(data, fname)
    if scan_status == "infected":
        await audit(db, p.email, "standard.document_rejected", "standard", s.id, {"file_name": fname, "scan_message": scan_message})
        await db.commit()
        raise ValidationFailed("The document was rejected by the malware scan")
    try:
        eff = date.fromisoformat(effective_date)
    except ValueError:
        raise ValidationFailed("effective_date must be an ISO date (YYYY-MM-DD)") from None
    try:
        fmt, text = extract_text(file.filename or "upload", data)
    except UnreadableDocument as e:
        raise ValidationFailed(str(e)) from None
    if len(text.strip()) < 20:
        raise ValidationFailed("No extractable text in the document")
    return await _add_version(db, s, version, text, eff, approval_status, p, file.filename, fmt)


def _no_self_approval(approval_status: str) -> None:
    if approval_status == "approved":
        raise ValidationFailed("Add the version as draft; a second standards manager approves it (authors cannot approve their own standard)")


@router.post("/standards/{standard_pk}/versions/{version_id}/approve")
async def approve_standard_version(standard_pk: str, version_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("standard:manage"))):
    s = await db.get(Standard, standard_pk)
    v = await db.get(StandardVersion, version_id)
    if s is None or v is None or v.standard_pk != s.id:
        raise NotFoundError("Standard version not found")
    if v.approval_status != "draft":
        raise ConflictError(f"Version {v.version} is {v.approval_status}, not draft")
    if v.created_by == p.email:
        raise ForbiddenError("A second standards manager must approve this version; authors cannot approve their own")
    v.approval_status, v.modified_by = "approved", p.email
    v.chunk_count = get_index().upsert_standard(s.standard_id, s.name, s.domain, v.version, v.effective_date, "approved", v.content)
    await db.flush()
    await db.refresh(s, attribute_names=["versions"])
    cur = current_standard_version(s.versions)
    if cur:
        s.version, s.effective_date, s.approval_status = cur.version, cur.effective_date, "approved"
    await audit(db, p.email, "standard.version_approved", "standard", s.id, {"version": v.version, "author": v.created_by})
    await db.commit()
    await db.refresh(s)
    return S.standard(s)


@router.post("/standards/{standard_pk}/versions/{version_id}/retire")
async def retire_standard_version(standard_pk: str, version_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("standard:manage"))):
    s = await db.get(Standard, standard_pk)
    v = await db.get(StandardVersion, version_id)
    if s is None or v is None or v.standard_pk != s.id:
        raise NotFoundError("Standard version not found")
    if v.approval_status == "retired":
        raise ConflictError(f"Version {v.version} is already retired")
    v.approval_status, v.modified_by = "retired", p.email
    get_index().upsert_standard(s.standard_id, s.name, s.domain, v.version, v.effective_date, "retired", v.content)
    await db.flush()
    await db.refresh(s, attribute_names=["versions"])
    cur = current_standard_version(s.versions)
    if cur:
        s.version, s.effective_date, s.approval_status = cur.version, cur.effective_date, "approved"
    elif all(x.approval_status == "retired" for x in s.versions):
        s.approval_status = "retired"
    await audit(db, p.email, "standard.version_retired", "standard", s.id, {"version": v.version})
    await db.commit()
    await db.refresh(s)
    return S.standard(s)


_EDITABLE = {
    "name": None,
    "owner": None,
    "severity": {"critical", "high", "medium", "low", "informational"},
    "classification": {"mandatory", "recommended", "optional"},
}


@router.put("/standards/{standard_pk}")
@router.patch("/standards/{standard_pk}")
async def update_standard(standard_pk: str, body: dict, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("standard:manage"))):
    s = await db.get(Standard, standard_pk)
    if s is None:
        raise NotFoundError("Standard not found")
    for k, v in body.items():
        if k not in _EDITABLE:
            raise ValidationFailed(f"Field '{k}' cannot be edited", details={"editable": list(_EDITABLE)})
        if _EDITABLE[k] and v not in _EDITABLE[k]:
            raise ValidationFailed(f"Invalid {k} '{v}'", details={"allowed": sorted(_EDITABLE[k])})
        if k == "name" and not (isinstance(v, str) and 3 <= len(v.strip()) <= 300):
            raise ValidationFailed("Name must be 3 to 300 characters")
    for k, v in body.items():
        setattr(s, k, v.strip() if isinstance(v, str) else v)
    s.modified_by = p.email
    await audit(db, p.email, "standard.updated", "standard", s.id, body)
    await db.commit()
    await db.refresh(s)
    for v in s.versions:
        get_index().upsert_standard(s.standard_id, s.name, s.domain, v.version, v.effective_date, v.approval_status, v.content)
    return S.standard(s)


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
    await db.flush()
    await db.refresh(s, attribute_names=["versions"])
    cur = current_standard_version(s.versions)
    if cur:
        s.version, s.effective_date, s.approval_status = cur.version, cur.effective_date, "approved"
    await audit(db, p.email, "standard.version_added", "standard", s.id, {"version": version, "chunks": v.chunk_count, "source": file_name})
    await db.commit()
    await db.refresh(s)
    return S.standard(s)


@router.get("/knowledge/search")
async def knowledge_search(q: str, domain: str | None = None, top_k: int = Query(5, ge=1, le=20), _: Principal = Depends(require("architecture:read"))):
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
