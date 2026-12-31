import mimetypes
import re

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import serializers as S
from app.api.deps import PageParams, page_params, paginate
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailed
from app.core.security import Principal, require
from app.document_processing.extractor import detect_format
from app.document_processing.parsers import DiagramRejected, validate_upload
from app.integrations.malware import get_scanner
from app.integrations.storage import get_storage, sha256
from app.models.base import utcnow
from app.models.entities import Architecture, ArchitectureDocument, AuditLog, Evaluation
from app.schemas.api import ArchitectureCreate, ArchitectureUpdate, ClarificationAnswer
from app.services.audit import audit
from app.services.evaluation_service import new_reference

router = APIRouter(prefix="/architectures", tags=["architectures"])

MAGIC = {"pdf": [b"%PDF"], "image": [b"\x89PNG", b"\xff\xd8\xff"], "vsdx": [b"PK\x03\x04"], "drawio": [b"<", b"\xef\xbb\xbf<"], "svg": [b"<", b"\xef\xbb\xbf<"]}


async def _get(db: AsyncSession, architecture_id: str) -> Architecture:
    arch = await db.get(Architecture, architecture_id)
    if arch is None or arch.is_deleted:
        raise NotFoundError("Architecture not found")
    return arch


def _ensure_can_modify(arch, p: Principal) -> None:
    if p.email == arch.created_by or {"Administrator", "Enterprise Architect"} & set(p.roles):
        return
    raise ForbiddenError("Only the architecture's submitter, an Enterprise Architect or an Administrator can change it")


@router.get("")
async def list_architectures(
    params: PageParams = Depends(page_params),
    search: str | None = Query(None, max_length=100),
    domain: str | None = None,
    status: str | None = None,
    architecture_type: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require("architecture:read")),
):
    stmt = select(Architecture).where(Architecture.is_deleted.is_(False))
    if search:
        like = f"%{search}%"
        stmt = stmt.where(or_(Architecture.name.ilike(like), Architecture.reference.ilike(like), Architecture.application.ilike(like)))
    if domain:
        stmt = stmt.where(Architecture.domain == domain)
    if status:
        stmt = stmt.where(Architecture.status == status)
    if architecture_type:
        stmt = stmt.where(Architecture.architecture_type == architecture_type)
    if not params.sort:
        stmt = stmt.order_by(Architecture.modified_date.desc())
    return await paginate(db, stmt, params, Architecture, S.architecture, {"name", "created_date", "modified_date", "latest_score", "status", "domain"})


@router.post("", status_code=201)
async def create_architecture(
    body: ArchitectureCreate, request: Request, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("architecture:write"))
):
    arch = Architecture(reference=new_reference("ARCH"), created_by=p.email, modified_by=p.email, **body.model_dump())
    db.add(arch)
    await db.flush()
    await audit(db, p.email, "architecture.created", "architecture", arch.id, {"name": arch.name}, request.client.host if request.client else None)
    await db.commit()
    await db.refresh(arch)
    return S.architecture(arch)


@router.get("/{architecture_id}")
async def get_architecture(architecture_id: str, db: AsyncSession = Depends(get_db), _: Principal = Depends(require("architecture:read"))):
    arch = await _get(db, architecture_id)
    evals = (await db.execute(select(Evaluation).where(Evaluation.architecture_id == arch.id).order_by(Evaluation.created_date.desc()))).scalars().all()
    history = (
        (
            await db.execute(
                select(AuditLog).where(AuditLog.entity_id.in_([arch.id] + [d.id for d in arch.documents])).order_by(AuditLog.timestamp.desc()).limit(50)
            )
        )
        .scalars()
        .all()
    )
    return {**S.architecture(arch), "evaluations": [S.evaluation(e) for e in evals], "history": [S.audit(h) for h in history]}


@router.put("/{architecture_id}")
@router.patch("/{architecture_id}")
async def update_architecture(
    architecture_id: str, body: ArchitectureUpdate, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("architecture:write"))
):
    arch = await _get(db, architecture_id)
    _ensure_can_modify(arch, p)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(arch, k, v)
    arch.modified_by = p.email
    await audit(db, p.email, "architecture.updated", "architecture", arch.id, {"fields": list(changes)})
    await db.commit()
    return S.architecture(await _get(db, architecture_id))


@router.delete("/{architecture_id}", status_code=204)
async def delete_architecture(architecture_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("architecture:write"))):
    arch = await _get(db, architecture_id)
    _ensure_can_modify(arch, p)
    arch.is_deleted, arch.deleted_date, arch.modified_by = True, utcnow(), p.email
    await audit(db, p.email, "architecture.deleted", "architecture", arch.id)
    await db.commit()


@router.put("/{architecture_id}/clarifications")
async def answer_clarification(
    architecture_id: str, body: ClarificationAnswer, request: Request, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("architecture:write"))
):
    """An architect's answer (technology and role) for an element the extractor could not classify; the next evaluation applies it. An empty answer clears it."""
    arch = await _get(db, architecture_id)
    _ensure_can_modify(arch, p)
    element = body.element.strip()
    answers = dict(arch.clarification_answers or {})
    if body.answer.strip():
        answers[element.lower()] = {"element": element, "answer": body.answer.strip(), "answered_by": p.email, "answered_at": utcnow().isoformat()}
    else:
        answers.pop(element.lower(), None)
    arch.clarification_answers = answers
    arch.modified_by = p.email
    await audit(
        db, p.email, "architecture.clarification_answered", "architecture", arch.id, {"element": element}, request.client.host if request.client else None
    )
    await db.commit()
    return S.architecture(await _get(db, architecture_id))


@router.post("/{architecture_id}/documents", status_code=201)
async def upload_document(
    architecture_id: str,
    request: Request,
    file: UploadFile = File(...),
    version: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require("architecture:write")),
):
    settings = get_settings()
    arch = await _get(db, architecture_id)
    _ensure_can_modify(arch, p)
    if any(ord(c) < 32 or ord(c) == 127 for c in file.filename or "") or re.search(r"%(0[0-9a-f]|1[0-9a-f]|7f)", file.filename or "", re.I):
        raise ValidationFailed("File names must not contain control characters")
    name = (file.filename or "upload").replace("\\", "/").rsplit("/", 1)[-1][:200]
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in settings.allowed_upload_extensions:
        raise ValidationFailed(f"File type {ext or '(none)'} is not allowed", details={"allowed": settings.allowed_upload_extensions})
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ValidationFailed(f"File exceeds the {settings.max_upload_mb} MB limit")
    if not data:
        raise ValidationFailed("File is empty")
    fmt = detect_format(name)
    if not any(data.startswith(m) for m in MAGIC.get(fmt, [b""])):
        raise ValidationFailed("File content does not match its extension")
    if fmt == "drawio" and b"<mxfile" not in data[:8192] and b"<mxGraphModel" not in data[:8192]:
        raise ValidationFailed("This XML file is not a draw.io diagram (no <mxfile> or <mxGraphModel> root)")
    try:
        validate_upload(fmt, data)
    except DiagramRejected as e:
        raise ValidationFailed(str(e)) from None
    if version is None:
        version = (arch.document_version or "1.0")[:30]
    elif not re.fullmatch(r"\d{1,3}\.\d{1,3}", version):
        raise ValidationFailed("Document version must look like 1.0")
    digest = sha256(data)
    dup = next((d for d in arch.documents if not d.is_deleted and d.sha256 == digest and d.malware_scan_status == "clean"), None)
    if dup is not None:
        raise ConflictError(f"This file was already uploaded as {dup.file_name} (version {dup.version})", details={"document_id": dup.id})
    scan_status, scan_message = await get_scanner().scan(data, name)
    uri = (
        await get_storage().put(f"{arch.id}/{digest[:12]}-{name}", data, file.content_type or "application/octet-stream")
        if scan_status != "infected"
        else "quarantined://"
    )
    doc = ArchitectureDocument(
        architecture_id=arch.id,
        file_name=name,
        content_type=file.content_type or "application/octet-stream",
        file_format=fmt,
        size_bytes=len(data),
        sha256=digest,
        storage_uri=uri,
        version=version,
        malware_scan_status=scan_status,
        created_by=p.email,
        modified_by=p.email,
    )
    db.add(doc)
    await db.flush()
    await audit(
        db,
        p.email,
        "document.rejected" if scan_status == "infected" else "document.uploaded",
        "document",
        doc.id,
        {"architecture_id": arch.id, "file_name": name, "size": len(data), "sha256": digest, "scan": scan_status, "scan_message": scan_message},
        request.client.host if request.client else None,
    )
    await db.commit()
    if scan_status == "infected":
        raise ValidationFailed(f"Upload rejected by malware scan: {scan_message}", details={"document_id": doc.id})
    return S.document(doc)


@router.get("/{architecture_id}/documents/{document_id}/content")
async def download_document(architecture_id: str, document_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("architecture:read"))):
    doc = await db.get(ArchitectureDocument, document_id)
    if doc is None or doc.architecture_id != architecture_id or doc.is_deleted or doc.malware_scan_status != "clean":
        raise NotFoundError("Document not found")
    data = await get_storage().get(doc.storage_uri)
    await audit(db, p.email, "document.downloaded", "document", doc.id, {"file_name": doc.file_name})
    await db.commit()
    safe = re.sub(r"[^\w.\- ]", "_", doc.file_name)
    return Response(
        data,
        media_type=mimetypes.guess_type(safe)[0] or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{safe}"', "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{architecture_id}/documents/{document_id}", status_code=204)
async def delete_document(architecture_id: str, document_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(require("architecture:write"))):
    doc = await db.get(ArchitectureDocument, document_id)
    if doc is None or doc.architecture_id != architecture_id:
        raise NotFoundError("Document not found")
    _ensure_can_modify(await _get(db, architecture_id), p)
    doc.is_deleted, doc.deleted_date = True, utcnow()
    await audit(db, p.email, "document.deleted", "document", doc.id)
    await db.commit()
