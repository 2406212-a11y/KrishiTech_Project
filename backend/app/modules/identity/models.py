"""Identity tables (DATABASE_SCHEMA.md §3)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import BYTEA, CITEXT, INET, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col, uuid_pk

ROLES = ("farmer", "buyer", "admin")
USER_STATUSES = ("active", "suspended", "deactivated")
LANGUAGES = ("en", "kok", "mr", "hi")
BUSINESS_TYPES = (
    "trader",
    "processor",
    "retailer",
    "exporter",
    "hotel_restaurant",
    "fpo",
    "institution",
    "other",
)
VERIFICATION_STATUSES = ("unsubmitted", "pending", "verified", "rejected", "suspended")
RESET_CHANNELS = ("email_link", "whatsapp_code", "admin_link")


class AppUser(Base):
    __tablename__ = register_updated_at("app_user")
    __table_args__ = (
        check_in("role", "role", ROLES),
        check_in("status", "status", USER_STATUSES),
        check_in("preferred_language", "preferred_language", LANGUAGES),
        CheckConstraint("role <> 'farmer' OR phone_e164 IS NOT NULL", name="farmer_has_phone"),
        CheckConstraint("role = 'farmer' OR email IS NOT NULL", name="buyer_admin_has_email"),
        CheckConstraint(
            "phone_e164 IS NULL OR phone_e164 ~ '^\\+[1-9][0-9]{7,14}$'", name="phone_e164_format"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    role: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    phone_e164: Mapped[str | None] = mapped_column(Text, unique=True)
    email: Mapped[str | None] = mapped_column(CITEXT, unique=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    preferred_language: Mapped[str] = mapped_column(Text, nullable=False, server_default="en")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    farmer_profile: Mapped[FarmerProfile | None] = relationship(back_populates="user", uselist=False)
    buyer_profile: Mapped[BuyerProfile | None] = relationship(
        back_populates="user", uselist=False, foreign_keys="BuyerProfile.user_id"
    )


class UserSession(Base):
    __tablename__ = "user_session"
    __table_args__ = (
        Index("ix_user_session_active_user", "user_id", postgresql_where=text("revoked_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False, unique=True)
    csrf_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = created_at_col()
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(400))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(Text)

    user: Mapped[AppUser] = relationship()


class AdminInvite(Base):
    __tablename__ = "admin_invite"

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    token_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False, unique=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = created_at_col()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PasswordResetToken(Base):
    __tablename__ = "password_reset_token"
    __table_args__ = (
        check_in("channel", "channel", RESET_CHANNELS),
        Index(
            "ix_password_reset_token_open_user",
            "user_id",
            postgresql_where=text("used_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False, unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    requested_ip: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[datetime] = created_at_col()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FarmerProfile(Base):
    __tablename__ = register_updated_at("farmer_profile")
    __table_args__ = (
        ForeignKeyConstraint(
            ["state_id", "district_id"],
            ["district.state_id", "district.id"],
            name="fk_farmer_profile_district",
        ),
        CheckConstraint(
            "farming_experience_years IS NULL OR farming_experience_years BETWEEN 0 AND 80",
            name="experience_range",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    village: Mapped[str | None] = mapped_column(Text)
    taluka: Mapped[str | None] = mapped_column(Text)
    state_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("state.id"))
    district_id: Mapped[int | None] = mapped_column()
    farming_experience_years: Mapped[int | None] = mapped_column(SmallInteger)
    share_village_with_buyers: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    user: Mapped[AppUser] = relationship(back_populates="farmer_profile")


class BuyerProfile(Base):
    __tablename__ = register_updated_at("buyer_profile")
    __table_args__ = (
        check_in("business_type", "business_type", BUSINESS_TYPES),
        check_in("verification_status", "verification_status", VERIFICATION_STATUSES),
        ForeignKeyConstraint(
            ["state_id", "district_id"],
            ["district.state_id", "district.id"],
            name="fk_buyer_profile_district",
        ),
        CheckConstraint(
            "gstin IS NULL OR gstin ~ '^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]Z[0-9A-Z]$'", name="gstin_format"
        ),
        CheckConstraint("pincode IS NULL OR pincode ~ '^[1-9][0-9]{5}$'", name="pincode_format"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    business_name: Mapped[str] = mapped_column(Text, nullable=False)
    business_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="other")
    gstin: Mapped[str | None] = mapped_column(Text)
    fssai_licence: Mapped[str | None] = mapped_column(Text)
    apmc_licence: Mapped[str | None] = mapped_column(Text)
    address_line: Mapped[str | None] = mapped_column(Text)
    state_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("state.id"))
    district_id: Mapped[int | None] = mapped_column()
    pincode: Mapped[str | None] = mapped_column(Text)
    contact_phone: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="unsubmitted")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    user: Mapped[AppUser] = relationship(back_populates="buyer_profile", foreign_keys=[user_id])


class BuyerVerificationRequest(Base):
    __tablename__ = "buyer_verification_request"
    __table_args__ = (check_in("status", "status", ("pending", "approved", "rejected", "needs_info")),)

    id: Mapped[uuid.UUID] = uuid_pk()
    buyer_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submitted_at: Mapped[datetime] = created_at_col()
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewer_notes: Mapped[str | None] = mapped_column(Text)


class BuyerVerificationDocument(Base):
    __tablename__ = "buyer_verification_document"
    __table_args__ = (
        check_in(
            "doc_type",
            "doc_type",
            ("gst_certificate", "fssai_licence", "apmc_licence", "shop_establishment", "other"),
        ),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_verification_request.id", ondelete="CASCADE"), primary_key=True
    )
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_asset.id"), primary_key=True
    )
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
