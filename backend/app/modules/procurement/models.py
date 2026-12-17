"""B2B procurement models: availability, requirements, matches, enquiries, offers, orders, allocations."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col, uuid_pk

AVAILABILITY_STATUSES = ("draft", "published", "paused", "closed", "fulfilled")
LOCATION_LEVELS = ("district", "taluka", "village")
REQUIREMENT_STATUSES = ("draft", "open", "paused", "fulfilled", "closed", "expired")
LOGISTICS_MODES = ("buyer_pickup", "farmer_delivery", "either")
MATCH_STATUSES = ("suggested", "viewed", "dismissed_by_buyer", "dismissed_by_farmer", "converted")
ENQUIRY_STATUSES = ("open", "answered", "closed")
OFFER_STATUSES = ("pending", "countered", "accepted", "rejected", "withdrawn", "expired")
COUNTER_STATUSES = ("pending", "accepted", "rejected", "superseded", "withdrawn")
ORDER_STATUSES = (
    "confirmed",
    "partially_allocated",
    "allocated",
    "ready_for_pickup",
    "in_transit",
    "delivered",
    "completed",
    "cancelled",
    "disputed",
)
ORDER_TRIGGERS = ("offer_accepted", "allocation_changed", "party_action", "change_request", "system")
CHANGE_TYPES = ("reduce_quantity", "extend_delivery_window", "cancel_remaining")
CHANGE_STATUSES = ("pending", "accepted", "rejected", "withdrawn")
ALLOCATION_STATUSES = ("reserved", "dispatched", "released")


class CropAvailability(Base):
    __tablename__ = register_updated_at("crop_availability")
    __table_args__ = (
        check_in("location_level", "location_level", LOCATION_LEVELS),
        check_in("status", "status", AVAILABILITY_STATUSES),
        CheckConstraint("expected_to >= expected_from", name="window_order"),
        CheckConstraint("quantity_estimate > 0", name="quantity_positive"),
        Index(
            "uq_crop_availability_open_cycle",
            "crop_cycle_id",
            unique=True,
            postgresql_where=text("status IN ('draft', 'published', 'paused')"),
        ),
        Index("ix_crop_availability_crop_status", "crop_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    crop_cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_cycle.id", ondelete="CASCADE"), nullable=False
    )
    season_label: Mapped[str | None] = mapped_column(Text)
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    crop_id: Mapped[int] = mapped_column(Integer, ForeignKey("crop.id"), nullable=False)
    variety_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("crop_variety.id"))
    variety_text: Mapped[str | None] = mapped_column(Text)
    expected_from: Mapped[date] = mapped_column(Date, nullable=False)
    expected_to: Mapped[date] = mapped_column(Date, nullable=False)
    quantity_estimate: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    grade: Mapped[str | None] = mapped_column(Text)
    quality_notes: Mapped[str | None] = mapped_column(Text)
    expected_price_per_unit: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    price_unit_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("unit.id"))
    location_level: Mapped[str] = mapped_column(Text, nullable=False, server_default="district")
    show_farmer_name: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    show_photos: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    shared_photo_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    show_progress: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class BuyerRequirement(Base):
    __tablename__ = register_updated_at("buyer_requirement")
    __table_args__ = (
        check_in("logistics", "logistics", LOGISTICS_MODES),
        check_in("status", "status", REQUIREMENT_STATUSES),
        CheckConstraint("period_end >= period_start", name="period_order"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(
            "price_min IS NULL OR price_max IS NULL OR price_max >= price_min", name="price_range"
        ),
        Index("ix_buyer_requirement_crop_status", "crop_id", "status", "period_start"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    buyer_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_profile.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    crop_id: Mapped[int] = mapped_column(Integer, ForeignKey("crop.id"), nullable=False)
    variety_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("crop_variety.id"))
    variety_text: Mapped[str | None] = mapped_column(Text)
    any_variety: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    min_lot_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    grade_requirement: Mapped[str | None] = mapped_column(Text)
    quality_specs: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    price_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    price_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    price_unit_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("unit.id"))
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_location_text: Mapped[str | None] = mapped_column(Text)
    delivery_district_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("district.id"))
    max_distance_km: Mapped[int | None] = mapped_column(Integer)
    logistics: Mapped[str] = mapped_column(Text, nullable=False, server_default="either")
    special_requirements: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class Match(Base):
    __tablename__ = "match"
    __table_args__ = (
        UniqueConstraint("requirement_id", "availability_id", name="uq_match_req_avail"),
        check_in("status", "status", MATCH_STATUSES),
        Index("ix_match_req_score", "requirement_id", text("overall_score DESC")),
        Index("ix_match_avail_score", "availability_id", text("overall_score DESC")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_requirement.id", ondelete="CASCADE"), nullable=False
    )
    availability_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_availability.id", ondelete="CASCADE"), nullable=False
    )
    engine_version: Mapped[str] = mapped_column(Text, nullable=False, server_default="v1")
    overall_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    factors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    hard_fail: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="suggested")
    computed_at: Mapped[datetime] = created_at_col()


class Enquiry(Base):
    __tablename__ = register_updated_at("enquiry")
    __table_args__ = (
        check_in("initiated_by", "initiated_by", ("buyer", "farmer")),
        check_in("status", "status", ENQUIRY_STATUSES),
        CheckConstraint("requirement_id IS NOT NULL OR availability_id IS NOT NULL", name="has_target"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_requirement.id")
    )
    availability_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_availability.id")
    )
    match_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("match.id"))
    buyer_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_profile.id"), nullable=False
    )
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    initiated_by: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    messages: Mapped[list[EnquiryMessage]] = relationship(
        back_populates="enquiry", order_by="EnquiryMessage.created_at"
    )


class EnquiryMessage(Base):
    __tablename__ = "enquiry_message"

    id: Mapped[uuid.UUID] = uuid_pk()
    enquiry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("enquiry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    source_channel: Mapped[str] = mapped_column(Text, nullable=False, server_default="web")
    created_at: Mapped[datetime] = created_at_col()

    enquiry: Mapped[Enquiry] = relationship(back_populates="messages")


class Offer(Base):
    __tablename__ = register_updated_at("offer")
    __table_args__ = (
        check_in("initiated_by", "initiated_by", ("buyer", "farmer")),
        check_in("status", "status", OFFER_STATUSES),
        CheckConstraint("quantity > 0 AND price_per_unit > 0", name="positive_terms"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    enquiry_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("enquiry.id"))
    match_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("match.id"))
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_requirement.id")
    )
    availability_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_availability.id")
    )
    buyer_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_profile.id"), nullable=False, index=True
    )
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False, index=True
    )
    crop_id: Mapped[int] = mapped_column(Integer, ForeignKey("crop.id"), nullable=False)
    crop_cycle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("crop_cycle.id"))
    initiated_by: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    price_per_unit: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    price_unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    delivery_from: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_to: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_terms: Mapped[str | None] = mapped_column(Text)
    quality_terms: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    current_round: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mandi_reference: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    counter_offers: Mapped[list[CounterOffer]] = relationship(
        back_populates="offer", order_by="CounterOffer.round_no"
    )


class CounterOffer(Base):
    __tablename__ = "counter_offer"
    __table_args__ = (
        UniqueConstraint("offer_id", "round_no", name="uq_counter_offer_round"),
        check_in("proposed_by", "proposed_by", ("buyer", "farmer")),
        check_in("status", "status", COUNTER_STATUSES),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    offer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("offer.id", ondelete="CASCADE"), nullable=False
    )
    round_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    proposed_by: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    price_per_unit: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    price_unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    delivery_from: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_to: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_terms: Mapped[str | None] = mapped_column(Text)
    quality_terms: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    created_at: Mapped[datetime] = created_at_col()
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    offer: Mapped[Offer] = relationship(back_populates="counter_offers")


class ProcurementOrder(Base):
    __tablename__ = register_updated_at("procurement_order")
    __table_args__ = (
        check_in("status", "status", ORDER_STATUSES),
        CheckConstraint("agreed_quantity > 0", name="agreed_positive"),
        CheckConstraint(
            "allocated_quantity >= 0 AND allocated_quantity <= agreed_quantity", name="allocated_bounds"
        ),
        Index("ix_procurement_order_farmer_status", "farmer_id", "status"),
        Index("ix_procurement_order_buyer_status", "buyer_profile_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    order_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    offer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("offer.id"), nullable=False, unique=True
    )
    buyer_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buyer_profile.id"), nullable=False
    )
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    crop_id: Mapped[int] = mapped_column(Integer, ForeignKey("crop.id"), nullable=False)
    crop_cycle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("crop_cycle.id"))
    availability_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_availability.id")
    )
    season_label: Mapped[str | None] = mapped_column(Text)
    agreed_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    agreed_price_per_unit: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    price_unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    agreed_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    grade_requirement: Mapped[str | None] = mapped_column(Text)
    delivery_from: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_to: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_terms: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="confirmed")
    allocated_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, server_default="0")
    dispatched_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, server_default="0")
    received_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    shortfall_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    events: Mapped[list[OrderStatusEvent]] = relationship(
        back_populates="order", order_by="OrderStatusEvent.id"
    )
    allocations: Mapped[list[LotAllocation]] = relationship(back_populates="order")


class OrderStatusEvent(Base):
    __tablename__ = "order_status_event"
    __table_args__ = (check_in("trigger", "trigger", ORDER_TRIGGERS),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("procurement_order.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    trigger: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()

    order: Mapped[ProcurementOrder] = relationship(back_populates="events")


class OrderChangeRequest(Base):
    __tablename__ = "order_change_request"
    __table_args__ = (
        check_in("proposed_by", "proposed_by", ("buyer", "farmer")),
        check_in("change_type", "change_type", CHANGE_TYPES),
        check_in("status", "status", CHANGE_STATUSES),
        Index(
            "uq_order_change_request_pending",
            "order_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("procurement_order.id", ondelete="CASCADE"), nullable=False
    )
    proposed_by: Mapped[str] = mapped_column(Text, nullable=False)
    change_type: Mapped[str] = mapped_column(Text, nullable=False)
    new_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    new_delivery_to: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    responded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = created_at_col()
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LotAllocation(Base):
    __tablename__ = register_updated_at("lot_allocation")
    __table_args__ = (
        check_in("status", "status", ALLOCATION_STATUSES),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    lot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("produce_lot.id"), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("procurement_order.id"), nullable=False, index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    quantity_base: Mapped[Decimal] = mapped_column(Numeric(16, 3), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="reserved")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    order: Mapped[ProcurementOrder] = relationship(back_populates="allocations")
