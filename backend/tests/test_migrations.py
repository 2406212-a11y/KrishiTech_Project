"""Migration and schema tests: run against a separate scratch database so ordering never matters."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from alembic.util.exc import CommandError
from tests.conftest import TEST_DB, alembic_config

SCRATCH = f"kt_mig_{uuid.uuid4().hex[:8]}"
SCRATCH_URL = TEST_DB.rsplit("/", 1)[0] + "/" + SCRATCH


@pytest.fixture(scope="module")
def scratch_db() -> Iterator[str]:
    admin = create_engine(TEST_DB, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{SCRATCH}"'))
    yield SCRATCH_URL
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH}" WITH (FORCE)'))
    admin.dispose()


def test_upgrade_check_downgrade_upgrade(scratch_db: str) -> None:
    cfg = alembic_config(scratch_db)
    command.upgrade(cfg, "head")
    command.check(cfg)  # raises if models and migrations differ

    eng = create_engine(scratch_db)
    tables = set(inspect(eng).get_table_names())
    assert {"app_user", "user_session", "password_reset_token", "crop", "audit_log", "job_run"} <= tables

    command.downgrade(cfg, "base")
    assert set(inspect(eng).get_table_names()) == {"alembic_version"}
    with eng.connect() as c:
        assert c.execute(text("select count(*) from pg_proc where proname = 'set_updated_at'")).scalar() == 0

    command.upgrade(cfg, "head")
    import app.models_registry  # noqa: F401
    from app.core.models import TABLES_WITH_UPDATED_AT

    with eng.connect() as c:
        triggers = c.execute(
            text("select count(*) from pg_trigger where tgname like 'trg_%_updated_at'")
        ).scalar()
    assert triggers == len(TABLES_WITH_UPDATED_AT)
    eng.dispose()


def test_check_detects_drift_message_is_clean(scratch_db: str) -> None:
    # Sanity: check succeeds at head (a drift would raise CommandError).
    try:
        command.check(alembic_config(scratch_db))
    except CommandError as exc:  # pragma: no cover - only on drift
        pytest.fail(f"model/migration drift: {exc}")


def test_uuid_primary_keys_are_v4(db: Session) -> None:
    from app.modules.identity.models import AppUser

    u = AppUser(role="admin", full_name="Test", email="a@example.com", password_hash="x")
    db.add(u)
    db.flush()
    assert u.id.version == 4
    server_id = db.execute(text("select gen_random_uuid()")).scalar_one()
    assert server_id.version == 4
    db.rollback()


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"role": "farmer", "email": "f@example.com"}, "farmer_has_phone"),
        ({"role": "buyer", "phone_e164": "+919800000001"}, "buyer_admin_has_email"),
        ({"role": "superuser", "email": "x@example.com"}, "ck_app_user_role"),
        ({"role": "farmer", "phone_e164": "9800000001"}, "phone_e164_format"),
    ],
)
def test_app_user_constraints(db: Session, values: dict[str, str], constraint: str) -> None:
    from app.modules.identity.models import AppUser

    db.add(AppUser(full_name="X", password_hash="x", **values))
    with pytest.raises(IntegrityError) as exc:
        db.flush()
    assert constraint in str(exc.value)
    db.rollback()


def test_email_is_case_insensitive_unique(db: Session) -> None:
    from app.modules.identity.models import AppUser

    db.add(AppUser(role="admin", full_name="A", email="Admin@Example.com", password_hash="x"))
    db.flush()
    db.add(AppUser(role="admin", full_name="B", email="admin@example.com", password_hash="x"))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_updated_at_trigger(db: Session) -> None:
    from app.modules.identity.models import AppUser

    u = AppUser(role="admin", full_name="A", email="t@example.com", password_hash="x")
    db.add(u)
    db.commit()
    before = db.execute(text("select updated_at from app_user where id = :i"), {"i": u.id}).scalar_one()
    db.execute(text("select pg_sleep(0.01)"))
    db.execute(text("update app_user set full_name = 'B' where id = :i"), {"i": u.id})
    db.commit()
    after = db.execute(text("select updated_at from app_user where id = :i"), {"i": u.id}).scalar_one()
    assert after > before


def test_reference_seed_counts_and_idempotency(db: Session) -> None:
    from app.modules.reference.models import Crop, District, State
    from app.modules.reference.seed import seed_reference

    assert db.query(State).count() == 36
    assert db.query(State).filter_by(is_active=True).count() == 3
    assert db.query(District).count() == 2 + 36 + 31
    assert db.query(Crop).count() == 20
    report = seed_reference(db)
    assert report.inserted == {}
    assert report.unchanged["crop"] == 20
    db.rollback()


def test_crop_lifecycle_is_configuration(db: Session) -> None:
    from app.modules.reference.models import Crop
    from app.modules.reference.seed import seed_reference

    banana = db.query(Crop).filter_by(name="Banana").one()
    assert banana.default_lifecycle_type == "perennial"
    assert set(banana.allowed_lifecycle_types) == {"perennial", "annual_single_harvest"}

    # An admin edit survives re-seeding (no hard-coded classification).
    banana.default_lifecycle_type = "annual_single_harvest"
    db.flush()
    seed_reference(db)
    db.refresh(banana)
    assert banana.default_lifecycle_type == "annual_single_harvest"
    db.rollback()


def test_crop_default_must_be_allowed(db: Session) -> None:
    from app.modules.reference.models import Crop

    mango = db.query(Crop).filter_by(name="Mango").one()
    mango.default_lifecycle_type = "annual_multi_harvest"  # not in allowed_lifecycle_types
    with pytest.raises(IntegrityError) as exc:
        db.flush()
    assert "default_is_allowed" in str(exc.value)
    db.rollback()


def test_units_have_confirmed_base_factors(db: Session) -> None:
    from app.modules.reference.models import Unit

    q = db.query(Unit).filter_by(code="QUINTAL").one()
    assert (q.kind, str(q.to_base)) == ("mass", "100.00000000")
    db.add(Unit(code="BAD", name="bad", kind="mass", to_base=None, confirmed=True))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
