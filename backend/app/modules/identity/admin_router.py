"""Admin user management, invites and reset links (API_SPECIFICATION.md §2, admin section)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import not_found
from app.modules.identity import service
from app.modules.identity.deps import AuthContext, request_meta, require_role
from app.modules.identity.models import AdminInvite, AppUser, BuyerProfile
from app.modules.identity.schemas import (
    AdminUserOut,
    AdminUserPatch,
    InviteIn,
    InviteOut,
    Page,
    ResetLinkOut,
)
from app.modules.platform.audit import record
from app.modules.platform.models import AuditLog

router = APIRouter(prefix="/admin", tags=["admin"])
admin_only = require_role("admin")


def _user_out(u: AppUser, verification: str | None = None) -> AdminUserOut:
    return AdminUserOut(
        id=u.id,
        role=u.role,
        full_name=u.full_name,
        email=u.email,
        phone=u.phone_e164,
        status=u.status,
        created_at=u.created_at,
        last_login_at=u.last_login_at,
        buyer_verification_status=verification,
    )


@router.get("/users", response_model=Page[AdminUserOut])
def list_users(
    role: str | None = Query(default=None, pattern="^(farmer|buyer|admin)$"),
    user_status: str | None = Query(default=None, alias="status", pattern="^(active|suspended|deactivated)$"),
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> Page[AdminUserOut]:
    stmt = select(AppUser, BuyerProfile.verification_status).outerjoin(
        BuyerProfile, BuyerProfile.user_id == AppUser.id
    )
    if role:
        stmt = stmt.where(AppUser.role == role)
    if user_status:
        stmt = stmt.where(AppUser.status == user_status)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(AppUser.full_name).like(like),
                func.lower(AppUser.email).like(like),
                AppUser.phone_e164.like(f"%{q}%"),
                func.lower(BuyerProfile.business_name).like(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(AppUser.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return Page[AdminUserOut](
        items=[_user_out(u, v) for u, v in rows], page=page, page_size=page_size, total=total
    )


@router.get("/users/{user_id}", response_model=AdminUserOut)
def get_user(
    user_id: uuid.UUID, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> AdminUserOut:
    u = db.get(AppUser, user_id)
    if u is None:
        raise not_found("User not found.")
    return _user_out(u, u.buyer_profile.verification_status if u.buyer_profile else None)


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def patch_user(
    user_id: uuid.UUID,
    data: AdminUserPatch,
    request: Request,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> AdminUserOut:
    u = service.set_user_status(db, ctx.user, user_id, data.status, data.reason, request_meta(request))
    return _user_out(u, u.buyer_profile.verification_status if u.buyer_profile else None)


@router.post("/users/{user_id}/sessions/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_user_sessions(
    user_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> Response:
    if db.get(AppUser, user_id) is None:
        raise not_found("User not found.")
    n = service.revoke_all_sessions(db, user_id, "admin_revoked")
    record(
        db,
        "admin.sessions_revoke",
        actor_id=ctx.user.id,
        entity_type="app_user",
        entity_id=user_id,
        changes={"revoked": n},
        meta=request_meta(request),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/users/{user_id}/password-reset-link", response_model=ResetLinkOut)
def password_reset_link(
    user_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> ResetLinkOut:
    url, expires = service.admin_reset_link(db, ctx.user, user_id, request_meta(request))
    return ResetLinkOut(reset_url=url, expires_at=expires)


def _invite_out(inv: AdminInvite, url: str | None = None) -> InviteOut:
    return InviteOut(
        id=inv.id,
        email=inv.email,
        created_at=inv.created_at,
        expires_at=inv.expires_at,
        accepted_at=inv.accepted_at,
        revoked_at=inv.revoked_at,
        invite_url=url,
    )


@router.post("/invites", response_model=InviteOut, status_code=status.HTTP_201_CREATED)
def create_invite(
    data: InviteIn, request: Request, ctx: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> InviteOut:
    inv, url = service.create_invite(db, ctx.user, str(data.email), request_meta(request))
    return _invite_out(inv, url)


@router.get("/invites", response_model=list[InviteOut])
def list_invites(_: AuthContext = Depends(admin_only), db: Session = Depends(get_db)) -> list[InviteOut]:
    return [_invite_out(i) for i in db.scalars(select(AdminInvite).order_by(AdminInvite.created_at.desc()))]


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invite(
    invite_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> Response:
    service.revoke_invite(db, ctx.user, invite_id, request_meta(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=200),
    _: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    return [
        {
            "id": a.id,
            "action": a.action,
            "actor_type": a.actor_type,
            "actor_user_id": str(a.actor_user_id) if a.actor_user_id else None,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "changes": a.changes,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]
