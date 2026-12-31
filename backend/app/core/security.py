"""Authentication and RBAC.

`demo` mode issues short-lived HS256 tokens for seeded DEMO users so the app runs locally without Entra ID.
`entra` mode validates Microsoft Entra ID access tokens (RS256, JWKS) and maps app roles to local roles.
"""

import time
from dataclasses import dataclass, field

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError, ForbiddenError

ROLES = [
    "Enterprise Architect",
    "Solution Architect",
    "Security Architect",
    "Cloud Architect",
    "Data Architect",
    "Integration Architect",
    "ARB Reviewer",
    "Project Team Member",
    "Administrator",
    "Auditor",
]

PERMISSIONS: dict[str, str] = {
    "architecture:read": "View architectures and evaluations",
    "architecture:write": "Submit and edit architectures",
    "evaluation:run": "Start, retry and cancel evaluations",
    "finding:review": "Accept, reject or modify findings",
    "approval:decide": "Approve, reject or request changes",
    "waiver:request": "Request waivers",
    "waiver:approve": "Approve waivers",
    "template:manage": "Manage architecture templates",
    "standard:manage": "Manage standards and rules",
    "agent:manage": "Configure agents and scoring weights",
    "report:generate": "Generate and export reports",
    "audit:read": "Read audit logs",
    "admin": "Administer users and settings",
}

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "Enterprise Architect": [p for p in PERMISSIONS if p not in ("admin",)],
    "Solution Architect": ["architecture:read", "architecture:write", "evaluation:run", "waiver:request", "report:generate"],
    "Security Architect": ["architecture:read", "evaluation:run", "finding:review", "waiver:approve", "standard:manage", "report:generate"],
    "Cloud Architect": ["architecture:read", "evaluation:run", "finding:review", "standard:manage", "report:generate"],
    "Data Architect": ["architecture:read", "evaluation:run", "finding:review", "standard:manage", "report:generate"],
    "Integration Architect": ["architecture:read", "evaluation:run", "finding:review", "standard:manage", "report:generate"],
    "ARB Reviewer": ["architecture:read", "finding:review", "approval:decide", "waiver:approve", "report:generate", "audit:read"],
    "Project Team Member": ["architecture:read", "architecture:write", "waiver:request"],
    "Administrator": list(PERMISSIONS),
    "Auditor": ["architecture:read", "report:generate", "audit:read"],
}


class AuthError(AppError):
    status_code = 401
    code = "unauthorized"


@dataclass
class Principal:
    user_id: str
    email: str
    name: str
    roles: list[str] = field(default_factory=list)
    is_demo: bool = False

    @property
    def permissions(self) -> set[str]:
        perms: set[str] = set()
        for role in self.roles:
            perms.update(ROLE_PERMISSIONS.get(role, []))
        return perms

    def has(self, permission: str) -> bool:
        return permission in self.permissions or "admin" in self.permissions


bearer = HTTPBearer(auto_error=False)


def issue_demo_token(user_id: str, email: str, name: str, roles: list[str], ttl_seconds: int = 8 * 3600) -> str:
    settings = get_settings()
    now = int(time.time())
    claims = {"sub": user_id, "email": email, "name": name, "roles": roles, "iat": now, "exp": now + ttl_seconds, "iss": "aea-demo"}
    return jwt.encode(claims, settings.demo_token_secret, algorithm="HS256")


_jwks_client: jwt.PyJWKClient | None = None


def _decode_entra(token: str) -> dict:
    global _jwks_client
    settings = get_settings()
    if not settings.entra_tenant_id or not settings.entra_api_audience:
        raise AuthError("Entra ID is not configured")
    if _jwks_client is None:
        _jwks_client = jwt.PyJWKClient(f"https://login.microsoftonline.com/{settings.entra_tenant_id}/discovery/v2.0/keys")
    key = _jwks_client.get_signing_key_from_jwt(token).key
    return jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        audience=settings.entra_api_audience,
        issuer=f"https://login.microsoftonline.com/{settings.entra_tenant_id}/v2.0",
    )


def decode_token(token: str) -> Principal:
    settings = get_settings()
    try:
        if settings.auth_mode == "entra":
            claims = _decode_entra(token)
            return Principal(
                user_id=claims.get("oid", claims["sub"]),
                email=claims.get("preferred_username", claims.get("upn", "")),
                name=claims.get("name", ""),
                roles=[r for r in claims.get("roles", []) if r in ROLES],
            )
        claims = jwt.decode(token, settings.demo_token_secret, algorithms=["HS256"], issuer="aea-demo")
        return Principal(user_id=claims["sub"], email=claims["email"], name=claims["name"], roles=claims.get("roles", []), is_demo=True)
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid or expired token") from exc


async def get_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> Principal:
    token = credentials.credentials if credentials else None
    if token is None and request.url.path.endswith("/events"):
        token = request.query_params.get("access_token")  # browsers' EventSource cannot send headers
    if not token:
        raise AuthError("Authentication required")
    principal = decode_token(token)
    if principal.is_demo:
        from app.models.entities import User

        user = (await db.execute(select(User).where(User.id == principal.user_id, User.is_demo.is_(True)))).scalar_one_or_none()
        if user is None or user.email != principal.email:
            raise AuthError("Invalid or expired token")
        principal = Principal(user_id=user.id, email=user.email, name=user.display_name, roles=[r.name for r in user.roles], is_demo=True)
    request.state.principal = principal
    request.state.actor = principal.email
    return principal


def require(permission: str):
    async def checker(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has(permission):
            raise ForbiddenError(f"Missing permission: {permission}")
        return principal

    return checker
