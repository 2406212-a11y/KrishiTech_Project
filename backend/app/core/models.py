"""Shared column helpers and constraint naming convention (keeps Alembic diffs deterministic)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, MetaData, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
Base.metadata.naming_convention = NAMING_CONVENTION
metadata: MetaData = Base.metadata


def uuid_pk() -> Mapped[uuid.UUID]:
    """UUIDv4 primary key: generated in Python (uuid.uuid4) with gen_random_uuid() as DB fallback."""
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )


def created_at_col() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


def updated_at_col() -> Mapped[datetime]:
    # Maintained by the set_updated_at() trigger (see the initial migration) and by the ORM.
    return mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


def check_in(name: str, column: str, values: Iterable[str]) -> CheckConstraint:
    """text + CHECK (col IN (...)) enumerations, as agreed in DATABASE_SCHEMA.md §1."""
    quoted = ", ".join("'" + v.replace("'", "''") + "'" for v in values)
    return CheckConstraint(f"{column} IN ({quoted})", name=name)


# Tables that carry updated_at and therefore get the trigger.
TABLES_WITH_UPDATED_AT: list[str] = []


def register_updated_at(table_name: str) -> str:
    TABLES_WITH_UPDATED_AT.append(table_name)
    return table_name
