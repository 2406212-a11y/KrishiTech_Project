"""Identity service: registration, sessions, passwords, admin provisioning.

All business rules live here (routers stay thin). Every function that changes data commits.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, conflict, forbidden, not_found, rate_limited
from app.core.ratelimit import limiter
from app.core.security import (
    InvalidPhone,
    hash_password,
    looks_like_email,
    needs_rehash,
    new_token,
    normalise_phone,
    password_problems,
    token_hash,
    verify_password,
)
from app.integrations.email.adapter import OutgoingEmail, get_email_sender
from app.modules.identity.models import (
    AdminInvite,
    AppUser,
    BuyerProfile,
    FarmerProfile,
    PasswordResetToken,
    UserSession,
)
from app.modules.identity.schemas import (
    AcceptInviteIn,
    BuyerProfilePatch,
    FarmerProfilePatch,
    RegisterBuyerIn,
    RegisterFarmerIn,
)
from app.modules.notifications.models import Notification
from app.modules.platform.audit import RequestMeta, record
from app.modules.reference.models import District


def now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- validation helpers
def _password_or_422(password: str, personal: list[str | None]) -> None:
    problems = password_problems(password, personal=personal)
    if problems:
        raise AppError(
            422,
            "weak_password",
            problems[0],
            {"fields": [{"field": "password", "message": p} for p in problems]},
        )


def _phone_or_422(raw: str, field: str = "phone") -> str:
    try:
        return normalise_phone(raw)
    except InvalidPhone as exc:
        raise AppError(
            422,
            "invalid_phone",
            "Enter a valid mobile number.",
            {"fields": [{"field": field, "message": "Enter a valid mobile number."}]},
        ) from exc


def _check_location(db: Session, state_id: int | None, district_id: int | None) -> None:
    if district_id is None:
        return
    d = db.get(District, district_id)
    if d is None or (state_id is not None and d.state_id != state_id):
        raise AppError(
            422,
            "invalid_district",
            "Choose a district from the list.",
            {"fields": [{"field": "district_id", "message": "Unknown district for this state."}]},
        )


def _state_for(db: Session, state_id: int | None, district_id: int | None) -> int | None:
    if district_id is not None and state_id is None:
        d = db.get(District, district_id)
        return d.state_id if d else None
    return state_id


def _unique_violation(exc: IntegrityError) -> AppError:
    msg = str(exc.orig)
    if "email" in msg:
        return conflict("email_taken", "An account with this email already exists.")
    if "phone" in msg:
        return conflict("phone_taken", "An account with this phone number already exists.")
    return conflict("account_exists", "This account already exists.")


def _registration_rate_limit(ip: str | None) -> None:
    s = get_settings()
    if ip and not limiter.allow(f"register:ip:{ip}", s.register_limit_ip_per_hour, 3600):
        raise rate_limited()


# ---------------------------------------------------------------- registration
def register_farmer(db: Session, data: RegisterFarmerIn, meta: RequestMeta) -> AppUser:
    _registration_rate_limit(meta.ip)
    phone = _phone_or_422(data.phone)
    _password_or_422(data.password, [phone, str(data.email) if data.email else None])
    _check_location(db, data.state_id, data.district_id)
    user = AppUser(
        role="farmer",  # fixed by the endpoint; never read from the request body
        full_name=data.full_name,
        phone_e164=phone,
        email=str(data.email).lower() if data.email else None,
        password_hash=hash_password(data.password),
        preferred_language=data.preferred_language,
    )
    user.farmer_profile = FarmerProfile(
        state_id=_state_for(db, data.state_id, data.district_id),
        district_id=data.district_id,
        village=data.village,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise _unique_violation(exc) from exc
    record(
        db,
        "user.register",
        actor_id=user.id,
        entity_type="app_user",
        entity_id=user.id,
        changes={"role": "farmer"},
        meta=meta,
    )
    db.commit()
    return user


def register_buyer(db: Session, data: RegisterBuyerIn, meta: RequestMeta) -> AppUser:
    _registration_rate_limit(meta.ip)
    phone = _phone_or_422(data.phone) if data.phone else None
    _password_or_422(data.password, [str(data.email), phone])
    _check_location(db, data.state_id, data.district_id)
    user = AppUser(
        role="buyer",
        full_name=data.full_name,
        email=str(data.email).lower(),
        phone_e164=phone,
        password_hash=hash_password(data.password),
        preferred_language=data.preferred_language,
    )
    user.buyer_profile = BuyerProfile(
        business_name=data.business_name,
        business_type=data.business_type,
        gstin=data.gstin,
        state_id=_state_for(db, data.state_id, data.district_id),
        district_id=data.district_id,
        contact_phone=phone,
        verification_status="unsubmitted",  # becomes 'pending' when documents are submitted (Phase 3)
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if "gstin_format" in str(exc.orig):
            raise AppError(
                422, "invalid_gstin", "Enter a valid 15-character GSTIN or leave it empty."
            ) from exc
        raise _unique_violation(exc) from exc
    record(
        db,
        "user.register",
        actor_id=user.id,
        entity_type="app_user",
        entity_id=user.id,
        changes={"role": "buyer", "business_name": data.business_name},
        meta=meta,
    )
    db.commit()
    return user


# ---------------------------------------------------------------- login and sessions
@dataclass
class NewSession:
    session: UserSession
    token: str
    csrf: str


def find_user_by_identifier(db: Session, identifier: str) -> AppUser | None:
    ident = identifier.strip()
    if looks_like_email(ident):
        return db.scalar(select(AppUser).where(func.lower(AppUser.email) == ident.lower()))
    try:
        phone = normalise_phone(ident)
    except InvalidPhone:
        return None
    return db.scalar(select(AppUser).where(AppUser.phone_e164 == phone))


def _login_keys(identifier: str, ip: str | None) -> tuple[str, str | None]:
    return f"login:id:{identifier.strip().lower()}", (f"login:ip:{ip}" if ip else None)


def authenticate(db: Session, identifier: str, password: str, meta: RequestMeta) -> AppUser:
    s = get_settings()
    window = s.login_window_minutes * 60
    id_key, ip_key = _login_keys(identifier, meta.ip)
    if (ip_key and limiter.count(ip_key, window) >= s.login_fail_limit_ip) or (
        limiter.count(id_key, window) >= s.login_fail_limit_identifier
    ):
        raise rate_limited("Too many failed sign-in attempts. Please wait 15 minutes and try again.")

    user = find_user_by_identifier(db, identifier)
    ok = verify_password(user.password_hash if user else None, password)
    if not user or not ok:
        if ip_key:
            limiter.hit(ip_key, window)
        limiter.hit(id_key, window)
        raise AppError(401, "invalid_credentials", "The phone/email or password is not correct.")
    if user.status != "active":
        raise AppError(
            403, "account_inactive", "This account is not active. Please contact KrishiTech support."
        )
    limiter.clear(id_key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = now()
    return user


def create_session(db: Session, user: AppUser, meta: RequestMeta) -> NewSession:
    s = get_settings()
    token, csrf = new_token(), new_token()
    sess = UserSession(
        user_id=user.id,
        token_hash=token_hash(token),
        csrf_hash=token_hash(csrf),
        expires_at=now() + timedelta(days=s.session_ttl_days),
        ip=meta.ip,
        user_agent=(meta.user_agent or "")[:400] or None,
    )
    db.add(sess)
    db.commit()
    return NewSession(sess, token, csrf)


def resolve_session(db: Session, token: str) -> tuple[UserSession, AppUser] | None:
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now():
        return None
    user = db.get(AppUser, sess.user_id)
    if user is None or user.status != "active":
        return None
    # Sliding renewal: extend when less than half the lifetime remains; touch at most every 5 minutes.
    s = get_settings()
    ttl = timedelta(days=s.session_ttl_days)
    changed = False
    if sess.expires_at - now() < ttl / 2:
        sess.expires_at = now() + ttl
        changed = True
    if now() - sess.last_seen_at > timedelta(minutes=5):
        sess.last_seen_at = now()
        changed = True
    if changed:
        db.commit()
    return sess, user


def revoke_session(db: Session, sess: UserSession, reason: str) -> None:
    if sess.revoked_at is None:
        sess.revoked_at = now()
        sess.revoke_reason = reason
    db.commit()


def revoke_all_sessions(
    db: Session, user_id: uuid.UUID, reason: str, *, except_id: uuid.UUID | None = None
) -> int:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now(), revoke_reason=reason)
    )
    if except_id is not None:
        stmt = stmt.where(UserSession.id != except_id)
    result = db.execute(stmt)
    return int(getattr(result, "rowcount", 0) or 0)


def list_sessions(db: Session, user_id: uuid.UUID) -> list[UserSession]:
    return list(
        db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now(),
            )
            .order_by(UserSession.created_at.desc())
        )
    )


# ---------------------------------------------------------------- passwords
def change_password(
    db: Session, user: AppUser, current_session: UserSession, current: str, new: str, meta: RequestMeta
) -> None:
    if not verify_password(user.password_hash, current):
        raise AppError(400, "wrong_password", "Your current password is not correct.")
    _password_or_422(new, [user.phone_e164, user.email])
    user.password_hash = hash_password(new)
    revoke_all_sessions(db, user.id, "password_changed", except_id=current_session.id)
    record(db, "user.password_change", actor_id=user.id, entity_type="app_user", entity_id=user.id, meta=meta)
    _security_notice(
        db,
        user,
        "Your password was changed",
        "Your KrishiTech password was changed. If this wasn't you, contact support.",
    )
    db.commit()


def _security_notice(db: Session, user: AppUser, title: str, body: str) -> None:
    db.add(Notification(user_id=user.id, type="account_security", title=title, body=body, priority="high"))


def _issue_reset_token(
    db: Session, user: AppUser, channel: str, ttl: timedelta, *, created_by: uuid.UUID | None, ip: str | None
) -> tuple[str, PasswordResetToken]:
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.revoked_at.is_(None),
        )
        .values(revoked_at=now())
    )
    token = new_token()
    row = PasswordResetToken(
        user_id=user.id,
        channel=channel,
        token_hash=token_hash(token),
        created_by=created_by,
        requested_ip=ip,
        expires_at=now() + ttl,
    )
    db.add(row)
    return token, row


FORGOT_MIN_SECONDS = 0.35  # equalise response time whether or not the account exists


def forgot_password(db: Session, identifier: str, meta: RequestMeta) -> None:
    """Always returns normally; never reveals whether an account exists (API §2)."""
    started = time.monotonic()
    s = get_settings()
    key = identifier.strip().lower()
    ip_allowed = True
    if meta.ip:
        ip_allowed = limiter.allow(f"forgot:ip:{meta.ip}", s.reset_limit_ip_per_hour, 3600)
    allowed = ip_allowed and limiter.allow(f"forgot:id:{key}", s.reset_limit_identifier_per_hour, 3600)
    user = find_user_by_identifier(db, identifier) if allowed else None
    # Channels in order: verified email link now; WhatsApp code in Phase 8 (approved auth template).
    if user is not None and user.status == "active" and user.email and user.email_verified_at is not None:
        token, _ = _issue_reset_token(
            db,
            user,
            "email_link",
            timedelta(minutes=s.password_reset_email_ttl_minutes),
            created_by=None,
            ip=meta.ip,
        )
        url = f"{s.app_base_url}/reset-password?token={token}"
        get_email_sender().send(
            OutgoingEmail(
                to=user.email,
                subject="Reset your KrishiTech password",
                text=(
                    f"Hello {user.full_name},\n\n"
                    f"Use this link within {s.password_reset_email_ttl_minutes} minutes "
                    f"to choose a new password:\n{url}\n\n"
                    "If you did not ask for this, ignore this email. Your password has not changed."
                ),
            )
        )
        record(
            db,
            "user.password_reset_requested",
            actor_id=None,
            actor_type="system",
            entity_type="app_user",
            entity_id=user.id,
            changes={"channel": "email_link"},
            meta=meta,
        )
        db.commit()
    if s.app_env != "test":
        elapsed = time.monotonic() - started
        if elapsed < FORGOT_MIN_SECONDS:
            time.sleep(FORGOT_MIN_SECONDS - elapsed)


def _find_reset_token(
    db: Session, token: str | None, phone: str | None, code: str | None
) -> PasswordResetToken:
    invalid = AppError(400, "reset_token_invalid", "This reset link or code is invalid or has expired.")
    row: PasswordResetToken | None = None
    if token:
        row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash(token)))
    elif phone and code:
        try:
            e164 = normalise_phone(phone)
        except InvalidPhone as exc:
            raise invalid from exc
        user = db.scalar(select(AppUser).where(AppUser.phone_e164 == e164))
        if user is not None:
            row = db.scalar(
                select(PasswordResetToken)
                .where(
                    PasswordResetToken.user_id == user.id,
                    PasswordResetToken.channel == "whatsapp_code",
                    PasswordResetToken.used_at.is_(None),
                    PasswordResetToken.revoked_at.is_(None),
                )
                .order_by(PasswordResetToken.created_at.desc())
            )
            if row is not None and not _code_matches(row, user.id, code):
                row.attempts += 1
                if row.attempts >= 5:
                    row.revoked_at = now()
                db.commit()
                raise invalid
    if row is None or row.used_at is not None or row.revoked_at is not None or row.expires_at <= now():
        raise invalid
    return row


def _code_matches(row: PasswordResetToken, user_id: uuid.UUID, code: str) -> bool:
    from app.core.security import tokens_equal

    return tokens_equal(row.token_hash, token_hash(f"{user_id}:{code}"))


def verify_reset(db: Session, token: str | None, phone: str | None, code: str | None) -> PasswordResetToken:
    return _find_reset_token(db, token, phone, code)


def reset_password(
    db: Session, token: str | None, phone: str | None, code: str | None, new_password: str, meta: RequestMeta
) -> None:
    row = _find_reset_token(db, token, phone, code)
    user = db.get(AppUser, row.user_id)
    if user is None or user.status != "active":
        raise AppError(400, "reset_token_invalid", "This reset link or code is invalid or has expired.")
    _password_or_422(new_password, [user.phone_e164, user.email])
    user.password_hash = hash_password(new_password)
    row.used_at = now()
    revoke_all_sessions(db, user.id, "password_reset")
    limiter.clear(f"login:id:{(user.email or '').lower()}")
    record(
        db,
        "user.password_reset",
        actor_id=user.id,
        entity_type="app_user",
        entity_id=user.id,
        changes={"channel": row.channel},
        meta=meta,
    )
    _security_notice(
        db,
        user,
        "Your password was reset",
        "Your KrishiTech password was reset and you were signed out everywhere.",
    )
    db.commit()


def admin_reset_link(
    db: Session, admin: AppUser, user_id: uuid.UUID, meta: RequestMeta
) -> tuple[str, datetime]:
    user = db.get(AppUser, user_id)
    if user is None:
        raise not_found("User not found.")
    if user.id == admin.id:
        raise forbidden("Use 'Change password' for your own account.")
    s = get_settings()
    token, row = _issue_reset_token(
        db,
        user,
        "admin_link",
        timedelta(hours=s.password_reset_admin_link_ttl_hours),
        created_by=admin.id,
        ip=meta.ip,
    )
    record(
        db,
        "admin.password_reset_link",
        actor_id=admin.id,
        entity_type="app_user",
        entity_id=user.id,
        meta=meta,
    )
    db.commit()
    return f"{s.app_base_url}/reset-password?token={token}", row.expires_at


# ---------------------------------------------------------------- admin provisioning
def create_admin(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    phone: str | None = None,
    actor_type: str = "system",
) -> AppUser:
    """Operator-only path (CLI). There is no public route that creates admins."""
    e164 = _phone_or_422(phone) if phone else None
    _password_or_422(password, [email, e164])
    user = AppUser(
        role="admin",
        full_name=full_name,
        email=email.lower(),
        phone_e164=e164,
        password_hash=hash_password(password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise _unique_violation(exc) from exc
    record(
        db,
        "admin.create",
        actor_id=None,
        actor_type=actor_type,
        entity_type="app_user",
        entity_id=user.id,
        changes={"email": user.email},
    )
    db.commit()
    return user


def create_invite(
    db: Session, admin: AppUser | None, email: str, meta: RequestMeta
) -> tuple[AdminInvite, str]:
    s = get_settings()
    if db.scalar(select(AppUser.id).where(func.lower(AppUser.email) == email.lower())):
        raise conflict("email_taken", "An account with this email already exists.")
    token = new_token()
    inv = AdminInvite(
        email=email.lower(),
        token_hash=token_hash(token),
        invited_by=admin.id if admin else None,
        expires_at=now() + timedelta(hours=s.admin_invite_ttl_hours),
    )
    db.add(inv)
    db.flush()
    record(
        db,
        "admin.invite_create",
        actor_id=admin.id if admin else None,
        actor_type="user" if admin else "system",
        entity_type="admin_invite",
        entity_id=inv.id,
        changes={"email": inv.email},
        meta=meta,
    )
    db.commit()
    return inv, f"{s.app_base_url}/invite/{token}"


def accept_invite(db: Session, token: str, data: AcceptInviteIn, meta: RequestMeta) -> AppUser:
    inv = db.scalar(select(AdminInvite).where(AdminInvite.token_hash == token_hash(token)).with_for_update())
    if inv is None or inv.accepted_at or inv.revoked_at or inv.expires_at <= now():
        raise AppError(400, "invite_invalid", "This invitation is invalid or has expired.")
    phone = _phone_or_422(data.phone) if data.phone else None
    _password_or_422(data.password, [inv.email, phone])
    user = AppUser(
        role="admin",
        full_name=data.full_name,
        email=inv.email,
        phone_e164=phone,
        password_hash=hash_password(data.password),
        email_verified_at=now(),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise _unique_violation(exc) from exc
    inv.accepted_at, inv.accepted_user_id = now(), user.id
    record(
        db, "admin.invite_accept", actor_id=user.id, entity_type="admin_invite", entity_id=inv.id, meta=meta
    )
    db.commit()
    return user


def revoke_invite(db: Session, admin: AppUser, invite_id: uuid.UUID, meta: RequestMeta) -> None:
    inv = db.get(AdminInvite, invite_id)
    if inv is None:
        raise not_found("Invitation not found.")
    if inv.accepted_at is None and inv.revoked_at is None:
        inv.revoked_at = now()
        record(
            db,
            "admin.invite_revoke",
            actor_id=admin.id,
            entity_type="admin_invite",
            entity_id=inv.id,
            meta=meta,
        )
    db.commit()


def set_user_status(
    db: Session, admin: AppUser, user_id: uuid.UUID, status: str, reason: str | None, meta: RequestMeta
) -> AppUser:
    user = db.get(AppUser, user_id)
    if user is None:
        raise not_found("User not found.")
    if user.id == admin.id:
        raise forbidden("You cannot change the status of your own account.")
    before = user.status
    user.status = status
    if status != "active":
        revoke_all_sessions(db, user.id, f"status_{status}")
    record(
        db,
        "admin.user_status",
        actor_id=admin.id,
        entity_type="app_user",
        entity_id=user.id,
        changes={"status": [before, status], "reason": reason},
        meta=meta,
    )
    db.commit()
    return user


# ---------------------------------------------------------------- profile
def update_farmer_profile(db: Session, user: AppUser, data: FarmerProfilePatch) -> AppUser:
    fields = data.model_dump(exclude_unset=True)
    prof = user.farmer_profile or FarmerProfile(user_id=user.id)
    if "full_name" in fields:
        user.full_name = fields.pop("full_name")
    state_id = fields.get("state_id", prof.state_id)
    district_id = fields.get("district_id", prof.district_id)
    _check_location(db, state_id, district_id)
    for k, v in fields.items():
        setattr(prof, k, v)
    prof.state_id = _state_for(db, state_id, district_id)
    db.add(prof)
    db.commit()
    return user


def update_buyer_profile(db: Session, user: AppUser, data: BuyerProfilePatch) -> AppUser:
    fields = data.model_dump(exclude_unset=True)
    prof = user.buyer_profile
    if prof is None:
        raise not_found("Business profile not found.")
    if "full_name" in fields:
        user.full_name = fields.pop("full_name")
    if fields.get("contact_phone"):
        fields["contact_phone"] = _phone_or_422(fields["contact_phone"], "contact_phone")
    if fields.get("gstin"):
        fields["gstin"] = fields["gstin"].upper()
    state_id = fields.get("state_id", prof.state_id)
    district_id = fields.get("district_id", prof.district_id)
    _check_location(db, state_id, district_id)
    for k, v in fields.items():
        setattr(prof, k, v)
    prof.state_id = _state_for(db, state_id, district_id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(422, "invalid_business_details", "Check the GSTIN and pincode format.") from exc
    return user
