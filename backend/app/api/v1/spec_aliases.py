"""Paths named in the product specification, served by the canonical v1 handlers."""

from fastapi import APIRouter, Depends, File, Form, Path, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import serializers as S
from app.api.v1 import architectures, evaluations, governance, platform
from app.core.database import get_db
from app.core.errors import NotFoundError
from app.core.security import Principal, require
from app.models.entities import AgentExecution, ArchitectureDocument, ArchitectureTemplate, Standard
from app.schemas.api import ApprovalDecision, EvaluationStart
from app.services import evaluation_service as svc
from app.services.audit import audit

router = APIRouter(tags=["specification paths"])

_INLINE_PREVIEW = {"png", "jpg", "jpeg", "pdf"}


class EvaluationCreate(EvaluationStart):
    architecture_id: str = Field(max_length=36)


class ApprovalCreate(ApprovalDecision):
    evaluation_id: str = Field(max_length=60)


class TemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool | None = None


async def _document(db: AsyncSession, document_id: str) -> ArchitectureDocument:
    doc = await db.get(ArchitectureDocument, document_id)
    if doc is None or doc.is_deleted:
        raise NotFoundError("Document not found")
    return doc


@router.post("/documents/upload", status_code=201)
async def upload_document(
    request: Request,
    architecture_id: str = Form(..., max_length=36),
    file: UploadFile = File(...),
    version: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require("architecture:write")),
):
    return await architectures.upload_document(architecture_id, request, file, version, db, p)


@router.get("/documents/{document_id}")
async def get_document(document_id: str, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    return S.document(await _document(db, document_id))


@router.get("/documents/{document_id}/preview")
async def preview_document(document_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("architecture:read"))):
    doc = await _document(db, document_id)
    resp = await architectures.download_document(doc.architecture_id, doc.id, db, p)
    if doc.file_format in _INLINE_PREVIEW:
        resp.headers["Content-Disposition"] = resp.headers["Content-Disposition"].replace("attachment", "inline", 1)
    return resp


@router.post("/evaluations", status_code=202)
async def create_evaluation(body: EvaluationCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("evaluation:run"))):
    return await evaluations.start_evaluation(body.architecture_id, EvaluationStart(idempotency_key=body.idempotency_key), db, p)


@router.get("/evaluations/{evaluation_id}/agents")
async def evaluation_agents(evaluation_id: str, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    ev = await svc.get_or_404(db, evaluation_id)
    rows = (await db.execute(select(AgentExecution).where(AgentExecution.evaluation_id == ev.id))).scalars().all()
    return [S.execution(x) for x in rows]


@router.post("/approvals", status_code=201)
async def create_approval(body: ApprovalCreate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("approval:decide"))):
    return await governance.decide(body.evaluation_id, ApprovalDecision(**body.model_dump(exclude={"evaluation_id"})), db, p)


@router.get("/reports/{evaluation_id}/{kind}")
async def report(
    evaluation_id: str,
    kind: str = Path(pattern="^(pdf|json|excel|html)$"),
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require("report:generate")),
):
    return await platform.report(evaluation_id, "xlsx" if kind == "excel" else kind, db, p)


@router.put("/templates/{template_id}")
async def update_template(template_id: str, body: TemplateUpdate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("template:manage"))):
    t = await db.get(ArchitectureTemplate, template_id)
    if t is None or t.is_deleted:
        raise NotFoundError("Template not found")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(t, k, v)
    await audit(db, p.email, "template.updated", "template", t.id, changes)
    await db.commit()
    return S.template(t)


@router.delete("/standards/{standard_pk}", status_code=204)
async def delete_standard(standard_pk: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("standard:manage"))):
    """Retires the standard and every version; evaluations already run keep their citations."""
    s = await db.get(Standard, standard_pk)
    if s is None or s.is_deleted:
        raise NotFoundError("Standard not found")
    s.is_deleted = True
    s.approval_status = "retired"
    for v in s.versions:
        v.approval_status = "retired"
    await audit(db, p.email, "standard.retired", "standard", s.id, {"standard_id": s.standard_id})
    await db.commit()
