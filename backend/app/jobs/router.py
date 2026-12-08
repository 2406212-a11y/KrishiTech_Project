"""Scheduled-job endpoint: POST /api/v1/internal/jobs/{job_name} with Authorization: Bearer <JOBS_SECRET>.

Hidden from the public OpenAPI document (ARCHITECTURE.md §6, §8). GitHub Actions cron calls it.
"""

from __future__ import annotations

import hmac
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Header
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError, not_found
from app.jobs.models import JobRun
from app.modules.identity.models import PasswordResetToken, UserSession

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


JOBS: dict[str, Callable[[Session], dict[str, Any]]] = {"cleanup": cleanup}


@router.post("/{job_name}", dependencies=[Depends(_require_jobs_secret)])
def run_job(job_name: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    job = JOBS.get(job_name)
    if job is None:
        raise not_found("Unknown job.")
    if db.scalar(select(JobRun.id).where(JobRun.job_name == job_name, JobRun.status == "running")):
        return {"job": job_name, "status": "skipped_locked"}
    run = JobRun(job_name=job_name)
    db.add(run)
    db.commit()
    try:
        stats = job(db)
        run.status, run.stats = "succeeded", stats
    except Exception as exc:
        db.rollback()
        run.status, run.error = "failed", type(exc).__name__
        stats = {}
    run.finished_at = datetime.now(UTC)
    db.add(run)
    db.commit()
    return {"job": job_name, "status": run.status, "stats": stats}
