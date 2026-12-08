"""Auth and account endpoints (API_SPECIFICATION.md §2). Paths are relative to /api/v1."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError, not_found
from app.modules.identity import service
from app.modules.identity.deps import AuthContext, check_origin, get_auth, request_meta, require_role
from app.modules.identity.models import AppUser, UserSession
from app.modules.identity.schemas import (
    AcceptInviteIn,
    BuyerProfilePatch,
    BuyerSummary,
    ChangePasswordIn,
    FarmerProfilePatch,
    FarmerSummary,
    ForgotPasswordIn,
    LoginIn,
    MeOut,
    PreferencesIn,
    RegisterBuyerIn,
    RegisterFarmerIn,
    ResetPasswordIn,
    ResetTokenIn,
    ResetVerifyOut,
    SessionOut,
    StatusOut,
)

router = APIRouter(tags=["auth"])


def set_session_cookies(response: Response, new: service.NewSession) -> None:
    s = get_settings()
    max_age = s.session_ttl_days * 86400
    response.set_cookie(
        s.session_cookie_name,
        new.token,
        max_age=max_age,
        httponly=True,
        secure=s.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    # Readable by the frontend so it can echo it in X-CSRF-Token; useless to another site.
    response.set_cookie(
        s.csrf_cookie_name,
        new.csrf,
        max_age=max_age,
        httponly=False,
        secure=s.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.session_cookie_name, path="/")
    response.delete_cookie(s.csrf_cookie_name, path="/")


def me_out(user: AppUser) -> MeOut:
    out = MeOut(
        id=user.id,
        role=user.role,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone_e164,
        status=user.status,
        preferred_language=user.preferred_language,
    )
    if user.role == "farmer" and user.farmer_profile:
        p = user.farmer_profile
        out.farmer = FarmerSummary(
            state_id=p.state_id,
            district_id=p.district_id,
            village=p.village,
            taluka=p.taluka,
            farming_experience_years=p.farming_experience_years,
            share_village_with_buyers=p.share_village_with_buyers,
        )
    if user.role == "buyer" and user.buyer_profile:
        b = user.buyer_profile
        out.buyer = BuyerSummary(
            id=b.id,
            business_name=b.business_name,
            business_type=b.business_type,
            gstin=b.gstin,
            state_id=b.state_id,
            district_id=b.district_id,
            verification_status=b.verification_status,
            can_contact_farmers=b.verification_status == "verified",
        )
    return out


def _start_session(db: Session, user: AppUser, request: Request, response: Response) -> MeOut:
    new = service.create_session(db, user, request_meta(request))
    set_session_cookies(response, new)
    return me_out(user)


@router.post("/auth/register/farmer", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def register_farmer(
    data: RegisterFarmerIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> MeOut:
    check_origin(request)
    user = service.register_farmer(db, data, request_meta(request))
    return _start_session(db, user, request, response)


@router.post("/auth/register/buyer", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def register_buyer(
    data: RegisterBuyerIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> MeOut:
    check_origin(request)
    user = service.register_buyer(db, data, request_meta(request))
    return _start_session(db, user, request, response)


@router.post("/auth/login", response_model=MeOut)
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> MeOut:
    check_origin(request)
    user = service.authenticate(db, data.identifier, data.password, request_meta(request))
    return _start_session(db, user, request, response)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> Response:
    service.revoke_session(db, ctx.session, "logout")
    response.status_code = status.HTTP_204_NO_CONTENT
    clear_session_cookies(response)
    return response


@router.get("/auth/me", response_model=MeOut)
def me(ctx: AuthContext = Depends(get_auth)) -> MeOut:
    return me_out(ctx.user)


@router.post("/auth/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    data: ChangePasswordIn,
    request: Request,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    service.change_password(
        db, ctx.user, ctx.session, data.current_password, data.new_password, request_meta(request)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/password/forgot", response_model=StatusOut, status_code=status.HTTP_202_ACCEPTED)
def forgot_password(data: ForgotPasswordIn, request: Request, db: Session = Depends(get_db)) -> StatusOut:
    check_origin(request)
    service.forgot_password(db, data.identifier, request_meta(request))
    return StatusOut(status="if_account_exists_instructions_sent")


def _token_args(data: ResetTokenIn) -> tuple[str | None, str | None, str | None]:
    if not data.token and not (data.phone and data.code):
        raise AppError(400, "reset_token_invalid", "This reset link or code is invalid or has expired.")
    return data.token, data.phone, data.code


@router.post("/auth/password/reset/verify", response_model=ResetVerifyOut)
def verify_reset(data: ResetTokenIn, request: Request, db: Session = Depends(get_db)) -> ResetVerifyOut:
    check_origin(request)
    row = service.verify_reset(db, *_token_args(data))
    return ResetVerifyOut(valid=True, expires_at=row.expires_at)


@router.post("/auth/password/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(data: ResetPasswordIn, request: Request, db: Session = Depends(get_db)) -> Response:
    check_origin(request)
    service.reset_password(db, *_token_args(data), data.new_password, request_meta(request))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(response)
    return response


@router.get("/auth/sessions", response_model=list[SessionOut])
def list_sessions(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> list[SessionOut]:
    return [
        SessionOut(
            id=s.id,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            expires_at=s.expires_at,
            user_agent=s.user_agent,
            ip=str(s.ip) if s.ip else None,
            current=s.id == ctx.session.id,
        )
        for s in service.list_sessions(db, ctx.user.id)
    ]


@router.delete("/auth/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> Response:
    sess = db.get(UserSession, session_id)
    if sess is None or sess.user_id != ctx.user.id:
        raise not_found("Session not found.")
    service.revoke_session(db, sess, "user_revoked")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/invites/{token}/accept", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def accept_invite(
    token: str, data: AcceptInviteIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> MeOut:
    check_origin(request)
    user = service.accept_invite(db, token, data, request_meta(request))
    return _start_session(db, user, request, response)


@router.get("/me/profile", response_model=MeOut)
def get_profile(ctx: AuthContext = Depends(require_role("farmer", "buyer"))) -> MeOut:
    return me_out(ctx.user)


@router.patch("/me/profile", response_model=MeOut)
def patch_profile(
    request: Request,
    payload: dict[str, object],
    ctx: AuthContext = Depends(require_role("farmer", "buyer")),
    db: Session = Depends(get_db),
) -> MeOut:
    # Validate against the role's own schema so a farmer cannot set business fields and vice versa.
    if ctx.user.role == "farmer":
        service.update_farmer_profile(db, ctx.user, FarmerProfilePatch.model_validate(payload))
    else:
        service.update_buyer_profile(db, ctx.user, BuyerProfilePatch.model_validate(payload))
    db.refresh(ctx.user)
    return me_out(ctx.user)


@router.patch("/me/preferences", response_model=MeOut)
def patch_preferences(
    data: PreferencesIn, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> MeOut:
    ctx.user.preferred_language = data.preferred_language
    db.commit()
    return me_out(ctx.user)
