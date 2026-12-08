"""Request/response schemas for auth and accounts (API_SPECIFICATION.md §2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.modules.identity.models import BUSINESS_TYPES

Language = Literal["en", "kok", "mr", "hi"]
BusinessType = Literal[
    "trader", "processor", "retailer", "exporter", "hotel_restaurant", "fpo", "institution", "other"
]
assert set(BusinessType.__args__) == set(BUSINESS_TYPES)  # type: ignore[attr-defined]


class _Strict(BaseModel):
    # Unknown fields are rejected, so a "role" field in a public body is an error, never ignored.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegisterFarmerIn(_Strict):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=8, max_length=20)
    password: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = None
    state_id: int | None = None
    district_id: int | None = None
    village: str | None = Field(default=None, max_length=120)
    preferred_language: Language = "en"


class RegisterBuyerIn(_Strict):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    business_name: str = Field(min_length=2, max_length=160)
    business_type: BusinessType = "other"
    gstin: str | None = Field(default=None, max_length=15)
    state_id: int | None = None
    district_id: int | None = None
    preferred_language: Language = "en"

    @field_validator("gstin")
    @classmethod
    def _upper(cls, v: str | None) -> str | None:
        return v.upper() if v else None


class LoginIn(_Strict):
    identifier: str = Field(min_length=3, max_length=254, description="Email or phone number")
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordIn(_Strict):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


class ForgotPasswordIn(_Strict):
    identifier: str = Field(min_length=3, max_length=254)


class ResetTokenIn(_Strict):
    token: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    code: str | None = Field(default=None, min_length=6, max_length=6)


class ResetPasswordIn(ResetTokenIn):
    new_password: str = Field(min_length=1, max_length=200)


class AcceptInviteIn(_Strict):
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=20)


class PreferencesIn(_Strict):
    preferred_language: Language


class FarmerProfilePatch(_Strict):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    village: str | None = Field(default=None, max_length=120)
    taluka: str | None = Field(default=None, max_length=120)
    state_id: int | None = None
    district_id: int | None = None
    farming_experience_years: int | None = Field(default=None, ge=0, le=80)
    share_village_with_buyers: bool | None = None


class BuyerProfilePatch(_Strict):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    business_name: str | None = Field(default=None, min_length=2, max_length=160)
    business_type: BusinessType | None = None
    gstin: str | None = Field(default=None, max_length=15)
    fssai_licence: str | None = Field(default=None, max_length=40)
    apmc_licence: str | None = Field(default=None, max_length=40)
    address_line: str | None = Field(default=None, max_length=300)
    state_id: int | None = None
    district_id: int | None = None
    pincode: str | None = Field(default=None, max_length=6)
    contact_phone: str | None = Field(default=None, max_length=20)


# ---------------------------------------------------------------- responses
class FarmerSummary(BaseModel):
    state_id: int | None
    district_id: int | None
    village: str | None
    taluka: str | None
    farming_experience_years: int | None
    share_village_with_buyers: bool


class BuyerSummary(BaseModel):
    id: uuid.UUID
    business_name: str
    business_type: str
    gstin: str | None
    state_id: int | None
    district_id: int | None
    verification_status: str
    can_contact_farmers: bool


class WhatsAppStatus(BaseModel):
    linked: bool = False
    available: bool = False  # becomes true when WhatsApp linking ships (Phase 8)


class MeOut(BaseModel):
    id: uuid.UUID
    role: str
    full_name: str
    email: str | None
    phone: str | None
    status: str
    preferred_language: str
    farmer: FarmerSummary | None = None
    buyer: BuyerSummary | None = None
    whatsapp: WhatsAppStatus = WhatsAppStatus()


class SessionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    user_agent: str | None
    ip: str | None
    current: bool


class StatusOut(BaseModel):
    status: str


class ResetVerifyOut(BaseModel):
    valid: bool
    expires_at: datetime


# ---------------------------------------------------------------- admin
class AdminUserOut(BaseModel):
    id: uuid.UUID
    role: str
    full_name: str
    email: str | None
    phone: str | None
    status: str
    created_at: datetime
    last_login_at: datetime | None
    buyer_verification_status: str | None = None


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int


class AdminUserPatch(_Strict):
    status: Literal["active", "suspended", "deactivated"]
    reason: str | None = Field(default=None, max_length=300)


class InviteIn(_Strict):
    email: EmailStr


class InviteOut(BaseModel):
    id: uuid.UUID
    email: str
    created_at: datetime
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    invite_url: str | None = None  # shown once, on creation only


class ResetLinkOut(BaseModel):
    reset_url: str
    expires_at: datetime
