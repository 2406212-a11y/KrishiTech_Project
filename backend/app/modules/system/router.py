"""Liveness and readiness endpoints: /api/v1/health and /api/v1/health/ready."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.db import check_database

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict[str, str]:
    """Process is up. Used by Render's health check; does not touch the database."""
    return {"status": "ok"}


@router.get("/health/ready", response_model=None)
def ready() -> dict[str, Any] | JSONResponse:
    """Database reachable and migrations applied."""
    try:
        info = check_database()
    except Exception as exc:  # database down or unreachable
        return JSONResponse(
            {"status": "unavailable", "database": "unreachable", "detail": type(exc).__name__},
            status_code=503,
        )
    if not info["alembic_revision"]:
        return JSONResponse({"status": "unavailable", "database": "not_migrated", **info}, status_code=503)
    return {"status": "ready", "database": "ok", **info}
