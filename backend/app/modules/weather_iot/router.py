"""Weather and ESP32 IoT sensor endpoints (API_SPECIFICATION.md §10)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, not_found
from app.core.security import token_hash
from app.modules.farms.models import Plot
from app.modules.identity.deps import AuthContext, ensure_owner, get_auth, require_role
from app.modules.weather_iot import service
from app.modules.weather_iot.models import SensorDevice, SensorReading
from app.modules.weather_iot.schemas import (
    BatchReadingsIn,
    CalibrationIn,
    SensorCreateIn,
    SensorPatchIn,
    SimulateReadingsIn,
)

router = APIRouter(tags=["weather-iot"])
farmer_only = require_role("farmer")
admin_only = require_role("admin")


def _require_device(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> SensorDevice:
    tok = authorization.removeprefix("Bearer ").strip()
    if not tok:
        raise AppError(401, "unauthenticated", "Missing device token.")
    dev = db.scalar(select(SensorDevice).where(SensorDevice.token_hash == token_hash(tok)))
    if dev is None or dev.status == "retired":
        raise AppError(401, "unauthenticated", "Invalid or retired device token.")
    return dev


@router.get("/weather/plots/{plot_id}")
def plot_weather(
    plot_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return service.get_plot_weather(db, ctx, plot_id)


@router.get("/weather/advisories")
def weather_advisories(
    cycle: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> list[dict[str, str]]:
    return service.get_weather_advisories(db, ctx, cycle)


@router.get("/plots/{plot_id}/sensors")
def plot_sensors(
    plot_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    plot = db.get(Plot, plot_id)
    if plot is None:
        raise not_found("Plot not found.")
    ensure_owner(plot.farm.owner_id, ctx)
    rows = db.scalars(select(SensorDevice).where(SensorDevice.plot_id == plot.id))
    return [
        {
            "id": str(d.id),
            "serial_number": d.serial_number,
            "model": d.model,
            "status": d.status,
            "depth_cm": d.depth_cm,
            "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
            "is_simulated": d.is_simulated,
        }
        for d in rows
    ]


@router.get("/sensors/{sensor_id}/readings")
def sensor_readings(
    sensor_id: uuid.UUID,
    metric: str | None = None,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    dev = db.get(SensorDevice, sensor_id)
    if dev is None:
        raise not_found("Sensor not found.")
    if not ctx.is_admin:
        if dev.plot_id is None:
            raise not_found("Sensor not found.")
        plot = db.get(Plot, dev.plot_id)
        if plot is None:
            raise not_found("Sensor not found.")
        ensure_owner(plot.farm.owner_id, ctx)

    stmt = (
        select(SensorReading)
        .where(SensorReading.device_id == dev.id)
        .order_by(SensorReading.recorded_at.desc())
        .limit(200)
    )
    if metric:
        stmt = stmt.where(SensorReading.metric == metric)
    if from_ts:
        stmt = stmt.where(SensorReading.recorded_at >= from_ts)
    if to_ts:
        stmt = stmt.where(SensorReading.recorded_at <= to_ts)

    return [
        {
            "id": r.id,
            "metric": r.metric,
            "recorded_at": r.recorded_at.isoformat(),
            "raw_value": str(r.raw_value),
            "calibrated_value": str(r.calibrated_value) if r.calibrated_value is not None else None,
            "is_calibrated": r.calibrated_value is not None,
            "quality": r.quality,
            "is_simulated": r.is_simulated,
        }
        for r in db.scalars(stmt)
    ]


@router.post("/iot/readings")
def ingest_iot_readings(
    batch: BatchReadingsIn,
    dev: SensorDevice = Depends(_require_device),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return service.ingest_readings(db, dev, batch)


@router.get("/admin/sensors")
def admin_list_sensors(
    _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(d.id),
            "serial_number": d.serial_number,
            "model": d.model,
            "plot_id": str(d.plot_id) if d.plot_id else None,
            "status": d.status,
            "is_simulated": d.is_simulated,
            "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
        }
        for d in db.scalars(select(SensorDevice).order_by(SensorDevice.created_at.desc()))
    ]


@router.post("/admin/sensors", status_code=201)
def admin_register_sensor(
    data: SensorCreateIn, ctx: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> dict[str, Any]:
    dev, token = service.register_sensor(db, ctx, data)
    return {
        "id": str(dev.id),
        "serial_number": dev.serial_number,
        "device_token": token,
        "status": dev.status,
    }


@router.patch("/admin/sensors/{sensor_id}")
def admin_patch_sensor(
    sensor_id: uuid.UUID,
    data: SensorPatchIn,
    _: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dev = service.update_sensor(db, sensor_id, data)
    return {"id": str(dev.id), "status": dev.status, "plot_id": str(dev.plot_id) if dev.plot_id else None}


@router.post("/admin/sensors/{sensor_id}/token")
def admin_rotate_token(
    sensor_id: uuid.UUID, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> dict[str, str]:
    return {"device_token": service.rotate_sensor_token(db, sensor_id)}


@router.post("/admin/sensors/{sensor_id}/calibrations", status_code=201)
def admin_add_calibration(
    sensor_id: uuid.UUID,
    data: CalibrationIn,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cal = service.add_calibration(db, ctx, sensor_id, data)
    return {"id": str(cal.id), "metric": cal.metric, "is_active": cal.is_active}


@router.post("/admin/sensors/{sensor_id}/simulate")
def admin_simulate_sensor(
    sensor_id: uuid.UUID,
    data: SimulateReadingsIn | None = None,
    _: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return service.simulate_readings(db, sensor_id, data.count if data else 6)
