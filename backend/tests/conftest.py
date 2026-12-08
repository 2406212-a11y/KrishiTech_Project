"""Test setup: a disposable PostgreSQL database migrated with Alembic (never Neon production).

TEST_DATABASE_URL defaults to the local database documented in .env.test.example.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://kt:kt_local_only@localhost:5432/kt_test")
if "neon.tech" in TEST_DB:
    raise RuntimeError("Refusing to run tests against a Neon database; use a disposable local database.")
os.environ["DATABASE_URL"] = TEST_DB
os.environ.pop("DATABASE_DIRECT_URL", None)
os.environ["APP_ENV"] = "test"
os.environ["EMAIL_MODE"] = "console"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
REFERENCE_TABLES = {
    "state",
    "district",
    "unit",
    "crop",
    "crop_variety",
    "crop_calendar",
    "crop_calendar_stage",
    "crop_calendar_activity",
    "alembic_version",
}


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture(scope="session", autouse=True)
def migrated_db() -> Iterator[str]:
    engine = create_engine(TEST_DB, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    command.upgrade(alembic_config(TEST_DB), "head")

    from app.core.db import get_sessionmaker
    from app.modules.reference.seed import seed_reference

    with get_sessionmaker()() as db:
        seed_reference(db)
        db.commit()
    yield TEST_DB


@pytest.fixture(autouse=True)
def clean_tables(migrated_db: str) -> Iterator[None]:
    yield
    import app.models_registry  # noqa: F401
    from app.core.db import Base, get_engine

    with get_engine().begin() as conn:
        conn.execute(text("UPDATE crop SET created_by = NULL WHERE created_by IS NOT NULL"))
        for table in reversed(Base.metadata.sorted_tables):
            if table.name not in REFERENCE_TABLES:
                conn.execute(table.delete())
    from app.core.ratelimit import limiter

    limiter.reset()


@pytest.fixture
def db() -> Iterator[Session]:
    from app.core.db import get_sessionmaker

    with get_sessionmaker()() as s:
        yield s


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app(), base_url="http://testserver") as c:
        yield c
