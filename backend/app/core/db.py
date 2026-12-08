"""Database engine and session handling.

The app uses Neon's *pooled* URL (PgBouncer, transaction mode). Server-side prepared
statements do not survive transaction pooling, so psycopg's automatic preparation is
disabled for pooled URLs. Alembic uses the *direct* URL (see alembic/env.py).
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def build_engine(url: str, *, pooled_neon: bool, pool_size: int = 5, max_overflow: int = 5) -> Engine:
    connect_args: dict[str, object] = {"application_name": "krishitech-api"}
    if pooled_neon:
        connect_args["prepare_threshold"] = None
    return create_engine(
        url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,  # Neon scales to zero; stale connections are replaced
        pool_recycle=300,
        connect_args=connect_args,
    )


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return build_engine(
        s.database_url, pooled_neon=s.is_pooled_neon, pool_size=s.db_pool_size, max_overflow=s.db_max_overflow
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, committed by the service layer."""
    db = get_sessionmaker()()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database(engine: Engine | None = None) -> dict[str, object]:
    """Readiness probe: database reachable and migrations at head."""
    eng = engine or get_engine()
    with eng.connect() as conn:
        version = conn.execute(text("select current_setting('server_version')")).scalar_one()
        try:
            revision = conn.execute(text("select version_num from alembic_version")).scalar_one_or_none()
        except Exception:
            conn.rollback()
            revision = None
    return {"server_version": version, "alembic_revision": revision}
