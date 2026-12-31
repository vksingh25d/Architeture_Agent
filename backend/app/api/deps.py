from dataclasses import dataclass

from fastapi import Query
from sqlalchemy import Select, asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class PageParams:
    page: int
    page_size: int
    sort: str | None


def page_params(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200), sort: str | None = Query(None, max_length=60)) -> PageParams:
    return PageParams(page, page_size, sort)


async def paginate(db: AsyncSession, stmt: Select, params: PageParams, model, serializer, allowed_sort: set[str]) -> dict:
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    if params.sort:
        field = params.sort.lstrip("-")
        if field in allowed_sort:
            col = getattr(model, field)
            stmt = stmt.order_by(desc(col) if params.sort.startswith("-") else asc(col))
    rows = (await db.execute(stmt.offset((params.page - 1) * params.page_size).limit(params.page_size))).scalars().all()
    return {"items": [serializer(r) for r in rows], "total": total, "page": params.page, "page_size": params.page_size}
