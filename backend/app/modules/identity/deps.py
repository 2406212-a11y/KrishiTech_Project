"""Auth dependencies: session cookie, CSRF, role guards and the ownership helper.

Route level:   Depends(require_role("farmer")), Depends(require_verified_buyer)
Object level:  ensure_owner(record.owner_id, ctx)  -> 404 for other users' records (API §1)
"""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError, forbidden, not_found, unauthenticated
from app.core.security import token_hash, tokens_equal
from app.modules.identity.models import AppUser, UserSession
from app.modules.identity.service import resolve_session
from app.modules.platform.audit import RequestMeta

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class AuthContext:
    user: AppUser
    session: UserSession

    @property
    def role(self) -> str:
        return self.user.role

    @property
    def is_admin(self) -> bool:
        return self.user.role == "admin"


def _valid_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def client_ip(request: Request) -> str | None:
    """Client IP. Behind Render/Vercel set TRUST_PROXY_HEADERS=true to use the first X-Forwarded-For hop."""
    if get_settings().trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0]
        if ip := _valid_ip(forwarded):
            return ip
    return _valid_ip(request.client.host if request.client else None)


def request_meta(request: Request) -> RequestMeta:
    return RequestMeta(
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )


def _origin_allowed(origin: str) -> bool:
    s = get_settings()
    allowed = {o.rstrip("/") for o in s.cors_origins} | {s.app_base_url.rstrip("/")}
    parts = urlsplit(origin)
    return f"{parts.scheme}://{parts.netloc}" in allowed


def check_origin(request: Request) -> None:
    """Reject cross-site state-changing requests (defence in depth alongside SameSite=Lax + CSRF)."""
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin and not _origin_allowed(origin):
        raise AppError(403, "origin_not_allowed", "Request origin not allowed.")


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    s = get_settings()
    token = request.cookies.get(s.session_cookie_name)
    if not token:
        raise unauthenticated()
    resolved = resolve_session(db, token)
    if resolved is None:
        raise unauthenticated("Your session has ended. Please sign in again.")
    sess, user = resolved
    if request.method not in SAFE_METHODS:
        check_origin(request)
        header = request.headers.get("x-csrf-token", "")
        if not header or not tokens_equal(token_hash(header), sess.csrf_hash):
            raise AppError(403, "csrf_failed", "Security check failed. Please reload the page and try again.")
    return AuthContext(user=user, session=sess)


def require_role(*roles: str) -> Callable[[AuthContext], AuthContext]:
    def _guard(ctx: AuthContext = Depends(get_auth)) -> AuthContext:
        if ctx.user.role not in roles:
            raise forbidden()
        return ctx

    return _guard


def require_verified_buyer(ctx: AuthContext = Depends(require_role("buyer"))) -> AuthContext:
    prof = ctx.user.buyer_profile
    if prof is None or prof.verification_status != "verified":
        raise AppError(
            403, "buyer_not_verified", "Your business must be verified by KrishiTech before you can do this."
        )
    return ctx


def ensure_owner(owner_id: uuid.UUID | None, ctx: AuthContext, *, admin_can_read: bool = True) -> None:
    """Object-level check used by services. Other users' records look like they don't exist."""
    if ctx.is_admin and admin_can_read:
        return
    if owner_id is None or owner_id != ctx.user.id:
        raise not_found()
