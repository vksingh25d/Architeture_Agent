import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class AuditMixin:
    """CreatedBy / CreatedDate / ModifiedBy / ModifiedDate columns required by the data standard."""

    created_by: Mapped[str] = mapped_column(String(200), default="system")
    created_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    modified_by: Mapped[str] = mapped_column(String(200), default="system")
    modified_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SoftDeleteMixin:
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    deleted_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
