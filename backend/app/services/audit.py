from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import correlation_id_var
from app.models.base import utcnow
from app.models.entities import AuditLog, Notification


async def audit(db: AsyncSession, actor: str, action: str, entity_type: str, entity_id: str | None, details: dict | None = None, ip: str | None = None) -> None:
    db.add(
        AuditLog(
            timestamp=utcnow(),
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            correlation_id=correlation_id_var.get(),
            details=details or {},
            ip_address=ip,
        )
    )


async def notify(db: AsyncSession, recipient: str, title: str, message: str, link: str | None = None) -> None:
    db.add(Notification(recipient=recipient, title=title, message=message, link=link, created_by="system", modified_by="system"))
