"""Check a PostgreSQL connection (e.g. Neon) without printing credentials.

Usage (from backend/, with DATABASE_URL / DATABASE_DIRECT_URL in backend/.env or the environment):
    .venv/bin/python ../scripts/check_database.py
Reports server version, SSL use, pooled vs direct, and whether migrations are applied.
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import text

from app.core.config import get_settings
from app.core.db import build_engine


def describe(label: str, url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or "?"
    pooled = "-pooler." in host
    print(f"[{label}] host={host} db={parts.path.lstrip('/')} pooled={pooled}")
    try:
        engine = build_engine(url, pooled_neon=pooled, pool_size=1, max_overflow=0)
        with engine.connect() as conn:
            version = conn.execute(text("show server_version")).scalar_one()
            ssl = conn.execute(
                text("select coalesce((select ssl from pg_stat_ssl where pid = pg_backend_pid()), false)")
            ).scalar_one()
            try:
                rev = conn.execute(text("select version_num from alembic_version")).scalar_one_or_none()
            except Exception:
                conn.rollback()
                rev = None
        print(f"[{label}] OK  server_version={version} ssl={ssl} alembic_revision={rev or 'not migrated'}")
        return True
    except Exception as exc:
        print(f"[{label}] FAILED  {type(exc).__name__}: {str(exc).splitlines()[0][:200]}")
        return False


if __name__ == "__main__":
    s = get_settings()
    ok = describe("app (DATABASE_URL)", s.database_url)
    if s.database_direct_url:
        ok = describe("migrations (DATABASE_DIRECT_URL)", s.database_direct_url) and ok
    sys.exit(0 if ok else 1)
