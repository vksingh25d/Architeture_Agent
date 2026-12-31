from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import correlation_id_var, get_logger

logger = get_logger(__name__)


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class ValidationFailed(AppError):
    status_code = 422
    code = "validation_failed"


def _body(code: str, message: str, details: dict | list | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}, "correlation_id": correlation_id_var.get()}}


async def _audit_denied(request: Request, exc: AppError) -> None:
    from app.core.database import SessionLocal
    from app.services.audit import audit

    try:
        async with SessionLocal() as db:
            await audit(
                db,
                getattr(request.state, "actor", None) or "anonymous",
                "auth.failed" if exc.status_code == 401 else "access.denied" if exc.status_code == 403 else "document.rejected",
                "request",
                None,
                {"method": request.method, "path": request.url.path, "reason": exc.message},
                ip=request.client.host if request.client else None,
            )
            await db.commit()
    except Exception:
        logger.exception("Could not audit denied request")


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        upload = request.method == "POST" and request.url.path.endswith("/documents") and "document_id" not in exc.details
        if exc.status_code in (401, 403) or upload:
            await _audit_denied(request, exc)
        return JSONResponse(status_code=exc.status_code, content=_body(exc.code, exc.message, exc.details))

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError):
        errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return JSONResponse(status_code=422, content=_body("validation_failed", "Request validation failed", errors))

    @app.exception_handler(Exception)
    async def unhandled_handler(_: Request, exc: Exception):
        # Secure error handling: never leak stack traces or internals to the client.
        logger.exception("Unhandled error")
        return JSONResponse(status_code=500, content=_body("internal_error", "An unexpected error occurred"))
