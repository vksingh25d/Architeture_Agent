from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import architectures, catalog, evaluations, governance, platform, spec_aliases
from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import CorrelationIdMiddleware, RateLimitMiddleware, SecurityHeadersMiddleware
from app.models import Base
from app.orchestration.queue import get_queue
from app.seed.loader import index_standards, seed
from app.services.evaluation_service import process_evaluation

settings = get_settings()
configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.database_url.startswith("sqlite"):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:
        if settings.seed_demo_data:
            await seed(db)
        else:
            await index_standards(db)
    queue = get_queue()
    queue.start(process_evaluation)
    yield
    await queue.stop()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    description="AI-powered Enterprise Architecture Evaluation Agent. Local runs use clearly labelled DEMO data and MOCK Azure adapters.",
)
app.add_middleware(RateLimitMiddleware, limit_per_minute=settings.rate_limit_per_minute)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["x-correlation-id"]
)
app.add_middleware(CorrelationIdMiddleware)
register_exception_handlers(app)
for r in (architectures.router, evaluations.router, governance.router, catalog.router, platform.router, spec_aliases.router):
    app.include_router(r, prefix=settings.api_prefix)


@app.get("/health", tags=["system"])
async def health():
    return {"status": "ok", "environment": settings.environment}
