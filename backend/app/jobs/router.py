"""Scheduled-job endpoint: POST /api/v1/internal/jobs/{job_name} with Authorization: Bearer <JOBS_SECRET>.

Hidden from the public OpenAPI document (ARCHITECTURE.md §6, §8). GitHub Actions cron calls it.
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db, get_engine
from app.core.errors import AppError, not_found
from app.jobs.models import JobRun
from app.modules.ai_news.service import sync_live_news
from app.modules.identity.models import PasswordResetToken, UserSession
from app.modules.market.service import sync_datagov
from app.modules.reference.models import State

router = APIRouter(prefix="/internal/jobs", tags=["internal"], include_in_schema=False)


def _require_jobs_secret(authorization: str = Header(default="")) -> None:
    secret = get_settings().jobs_secret
    supplied = authorization.removeprefix("Bearer ").strip()
    if not secret or not hmac.compare_digest(supplied.encode(), secret.encode()):
        raise AppError(401, "unauthenticated", "Invalid job credentials.")


def cleanup(db: Session) -> dict[str, Any]:
    now = datetime.now(UTC)
    expired_tokens = db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.revoked_at.is_(None),
            PasswordResetToken.expires_at < now,
        )
        .values(revoked_at=now)
    )
    old_sessions = db.execute(delete(UserSession).where(UserSession.expires_at < now - timedelta(days=365)))
    return {
        "reset_tokens_expired": getattr(expired_tokens, "rowcount", 0),
        "sessions_deleted": getattr(old_sessions, "rowcount", 0),
    }


def mandi_sync(db: Session) -> dict[str, Any]:
    """Scheduled daily sync scoped initially to Pune (Pimpri) Onion."""
    mh = db.scalar(select(State).where(State.code == "MH"))
    run = sync_datagov(
        db,
        state_id=mh.id if mh else None,
        district="Pune",
        market="Pune(Pimpri)",
        commodity="Onion",
    )
    return {
        "sync_status": run.status,
        "rows_new": run.rows_new,
        "rows_provenance_only": run.rows_provenance_only,
        "rows_quarantined": run.rows_quarantined,
        "latest_reported_date": str(run.latest_reported_date) if run.latest_reported_date else None,
    }


def news_sync(db: Session) -> dict[str, Any]:
    """Scheduled news intelligence refresh via GNews/mock provider."""
    return sync_live_news(db)


JOBS: dict[str, Callable[[Session], dict[str, Any]]] = {
    "cleanup": cleanup,
    "mandi_sync": mandi_sync,
    "news_sync": news_sync,
}


def _job_lock_key(job_name: str) -> int:
    digest = hashlib.sha256(f"krishitech:job:{job_name}".encode()).digest()[:8]
    return int(struct.unpack(">q", digest)[0])


@router.post("/{job_name}", dependencies=[Depends(_require_jobs_secret)], response_model=None)
def run_job(job_name: str, db: Session = Depends(get_db)) -> dict[str, Any] | JSONResponse:
    job = JOBS.get(job_name)
    if job is None:
        raise not_found("Unknown job.")
    lock_key = _job_lock_key(job_name)
    with get_engine().connect() as lock_conn:
        acquired = bool(
            lock_conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": lock_key}).scalar()
        )
        lock_conn.commit()
        if not acquired:
            return {"job": job_name, "status": "skipped_locked"}

        run = JobRun(job_name=job_name)
        db.add(run)
        db.commit()
        try:
            stats = job(db)
            run.status, run.stats = "succeeded", stats
            run.finished_at = datetime.now(UTC)
            db.add(run)
            db.commit()
            return {"job": job_name, "status": run.status, "stats": stats}
        except Exception as exc:
            db.rollback()
            err = f"{type(exc).__name__}: {exc}"[:500]
            run.status, run.error = "failed", err
            run.finished_at = datetime.now(UTC)
            db.add(run)
            db.commit()
            return JSONResponse(
                status_code=500,
                content={"job": job_name, "status": "failed", "error": type(exc).__name__, "stats": {}},
            )
        finally:
            try:
                lock_conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": lock_key})
                lock_conn.commit()
            except Exception:
                lock_conn.rollback()
