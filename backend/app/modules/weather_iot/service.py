"""Weather caching/advisories and ESP32 IoT sensor ingestion & calibration service."""

from __future__ import annotations

import hashlib
import math
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import not_found
from app.core.security import token_hash
from app.integrations import providers
from app.modules.crops.models import CropCycle
from app.modules.farms.models import Plot
from app.modules.identity.deps import AuthContext, ensure_owner
from app.modules.reference.models import District
from app.modules.weather_iot.models import (
    SensorCalibration,
    SensorDevice,
    SensorReading,
    WeatherAlert,
    WeatherLocation,
    WeatherSnapshot,
)
from app.modules.weather_iot.schemas import BatchReadingsIn, CalibrationIn, SensorCreateIn, SensorPatchIn


def _grid_coord(val: float) -> Decimal:
    return Decimal(str(round(val, 1)))


def _resolve_plot_coords(db: Session, plot: Plot) -> tuple[float, float]:
    if plot.lat is not None and plot.lng is not None:
        return float(plot.lat), float(plot.lng)
    if plot.farm.lat is not None and plot.farm.lng is not None:
        return float(plot.farm.lat), float(plot.farm.lng)
    dist = db.get(District, plot.farm.district_id)
    if dist and dist.centroid_lat is not None and dist.centroid_lng is not None:
        return float(dist.centroid_lat), float(dist.centroid_lng)
    return 15.49, 73.83  # Goa fallback


def get_plot_weather(db: Session, ctx: AuthContext, plot_id: uuid.UUID) -> dict[str, Any]:
    plot = db.get(Plot, plot_id)
    if plot is None or plot.archived_at is not None:
        raise not_found("Plot not found.")
    ensure_owner(plot.farm.owner_id, ctx)

    lat, lng = _resolve_plot_coords(db, plot)
    lat_g, lng_g = _grid_coord(lat), _grid_coord(lng)

    loc = db.scalar(
        select(WeatherLocation).where(WeatherLocation.lat_grid == lat_g, WeatherLocation.lng_grid == lng_g)
    )
    if loc is None:
        loc = WeatherLocation(lat_grid=lat_g, lng_grid=lng_g)
        db.add(loc)
        db.flush()

    cutoff = datetime.now(UTC) - timedelta(hours=3)
    snap = db.scalar(
        select(WeatherSnapshot)
        .where(WeatherSnapshot.location_id == loc.id, WeatherSnapshot.fetched_at >= cutoff)
        .order_by(WeatherSnapshot.fetched_at.desc())
        .limit(1)
    )

    if snap is None:
        s = get_settings()
        if s.weather_mode == "live":
            try:
                resp = httpx.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": lat,
                        "longitude": lng,
                        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
                        "timezone": "Asia/Kolkata",
                    },
                    timeout=10.0,
                )
                resp.raise_for_status()
                payload = resp.json()
                d_data = payload.get("daily", {})
                times = d_data.get("time", [])
                daily = [
                    {
                        "day": times[i],
                        "temp_max_c": d_data["temperature_2m_max"][i],
                        "temp_min_c": d_data["temperature_2m_min"][i],
                        "rain_mm": d_data["precipitation_sum"][i],
                    }
                    for i in range(len(times))
                ]
                snap = WeatherSnapshot(
                    location_id=loc.id,
                    provider="open-meteo",
                    current=daily[0] if daily else {},
                    daily=daily,
                    is_simulated=False,
                )
            except Exception:
                snap = None

        if snap is None:
            f = providers.MockWeather().forecast(lat, lng, days=7)
            daily = [
                {
                    "day": str(d.day),
                    "temp_max_c": d.temp_max_c,
                    "temp_min_c": d.temp_min_c,
                    "rain_mm": d.rain_mm,
                }
                for d in f.days
            ]
            snap = WeatherSnapshot(
                location_id=loc.id,
                provider=f.source,
                current=daily[0] if daily else {},
                daily=daily,
                is_simulated=True,
            )
        db.add(snap)
        db.commit()

    alerts = list(
        db.scalars(
            select(WeatherAlert)
            .where(WeatherAlert.location_id == loc.id)
            .order_by(WeatherAlert.starts_at.desc())
            .limit(5)
        )
    )
    return {
        "plot_id": str(plot.id),
        "provider": snap.provider,
        "fetched_at": snap.fetched_at.isoformat(),
        "is_simulated": snap.is_simulated,
        "current": snap.current,
        "daily": snap.daily,
        "alerts": [
            {"alert_type": a.alert_type, "severity": a.severity, "message": a.message} for a in alerts
        ],
    }


def get_weather_advisories(db: Session, ctx: AuthContext, cycle_id: uuid.UUID) -> list[dict[str, str]]:
    cycle = db.get(CropCycle, cycle_id)
    if cycle is None or cycle.archived_at is not None:
        raise not_found("Crop cycle not found.")
    ensure_owner(cycle.farmer_id, ctx)
    w = get_plot_weather(db, ctx, cycle.plot_id)
    stage = cycle.reported_stage or cycle.estimated_stage or "vegetative"
    advisories: list[dict[str, str]] = []
    rain_3d = sum(float(d.get("rain_mm", 0)) for d in w["daily"][:3])
    max_t = max((float(d.get("temp_max_c", 0)) for d in w["daily"][:3]), default=0.0)
    if rain_3d >= 20.0 and stage in ("harvesting", "maturity", "flowering"):
        advisories.append(
            {
                "severity": "warning",
                "title": "Heavy rain expected during sensitive stage",
                "message": (
                    f"{rain_3d:.1f} mm rain forecast in the next 3 days while crop is in "
                    f"{stage.replace('_', ' ')}. Ensure drainage or cover harvested produce."
                ),
            }
        )
    if max_t >= 37.0:
        advisories.append(
            {
                "severity": "info",
                "title": "High temperature advisory",
                "message": (
                    f"Daytime high up to {max_t:.1f}°C forecast. "
                    "Schedule irrigation during early morning or evening."
                ),
            }
        )
    return advisories


# ---------------------------------------------------------------- IoT Sensors
def register_sensor(db: Session, ctx: AuthContext, data: SensorCreateIn) -> tuple[SensorDevice, str]:
    raw_token = f"kt_dev_{secrets.token_urlsafe(24)}"
    dev = SensorDevice(
        serial_number=data.serial_number.strip(),
        model=data.model,
        plot_id=data.plot_id,
        depth_cm=data.depth_cm,
        expected_interval_sec=data.expected_interval_sec,
        token_hash=token_hash(raw_token),
        token_rotated_at=datetime.now(UTC),
        status="active" if data.plot_id else "registered",
        is_simulated=data.is_simulated,
        created_by=ctx.user.id,
    )
    db.add(dev)
    db.commit()
    return dev, raw_token


def update_sensor(db: Session, sensor_id: uuid.UUID, data: SensorPatchIn) -> SensorDevice:
    dev = db.get(SensorDevice, sensor_id)
    if dev is None:
        raise not_found("Sensor device not found.")
    for field in ("plot_id", "depth_cm", "status"):
        val = getattr(data, field)
        if val is not None:
            setattr(dev, field, val)
    db.commit()
    return dev


def rotate_sensor_token(db: Session, sensor_id: uuid.UUID) -> str:
    dev = db.get(SensorDevice, sensor_id)
    if dev is None:
        raise not_found("Sensor device not found.")
    raw_token = f"kt_dev_{secrets.token_urlsafe(24)}"
    dev.token_hash = token_hash(raw_token)
    dev.token_rotated_at = datetime.now(UTC)
    db.commit()
    return raw_token


def add_calibration(
    db: Session, ctx: AuthContext, sensor_id: uuid.UUID, data: CalibrationIn
) -> SensorCalibration:
    dev = db.get(SensorDevice, sensor_id)
    if dev is None:
        raise not_found("Sensor device not found.")
    db.execute(
        update(SensorCalibration)
        .where(
            SensorCalibration.device_id == dev.id,
            SensorCalibration.metric == data.metric,
            SensorCalibration.is_active.is_(True),
        )
        .values(is_active=False, valid_to=datetime.now(UTC))
    )
    cal = SensorCalibration(
        device_id=dev.id,
        metric=data.metric,
        method=data.method,
        coefficients=data.coefficients,
        soil_type=data.soil_type,
        rmse=data.rmse,
        notes=data.notes,
        is_active=True,
        created_by=ctx.user.id,
    )
    db.add(cal)
    db.commit()
    return cal


def _apply_calibration(raw_val: Decimal, cal: SensorCalibration | None) -> Decimal | None:
    if cal is None:
        return None
    a = Decimal(str(cal.coefficients.get("a", 1.0)))
    b = Decimal(str(cal.coefficients.get("b", 0.0)))
    val = (a * raw_val + b).quantize(Decimal("0.001"))
    return max(Decimal("0"), min(Decimal("100"), val)) if cal.metric == "soil_moisture_raw" else val


def ingest_readings(
    db: Session, dev: SensorDevice, batch: BatchReadingsIn, *, simulated: bool | None = None
) -> dict[str, int]:
    accepted = duplicates = rejected = 0
    cals = {
        c.metric: c
        for c in db.scalars(
            select(SensorCalibration).where(
                SensorCalibration.device_id == dev.id, SensorCalibration.is_active.is_(True)
            )
        )
    }
    now = datetime.now(UTC)
    is_sim = dev.is_simulated if simulated is None else simulated

    for item in batch.readings:
        existing = db.scalar(
            select(SensorReading.id).where(
                SensorReading.device_id == dev.id,
                SensorReading.metric == item.metric,
                SensorReading.recorded_at == item.recorded_at,
            )
        )
        if existing is not None:
            duplicates += 1
            continue

        quality = "ok"
        if (item.metric == "battery_v" and (item.raw_value < 0 or item.raw_value > 10)) or (
            item.metric == "soil_temperature_c" and (item.raw_value < -20 or item.raw_value > 80)
        ):
            quality = "out_of_range"
        elif item.recorded_at > now + timedelta(minutes=15):
            quality = "clock_skew"

        cal = cals.get(item.metric)
        cal_val = _apply_calibration(item.raw_value, cal)
        db.add(
            SensorReading(
                device_id=dev.id,
                metric=item.metric,
                recorded_at=item.recorded_at,
                raw_value=item.raw_value,
                calibrated_value=cal_val,
                calibration_id=cal.id if cal else None,
                quality=quality,
                is_simulated=is_sim,
            )
        )
        accepted += 1

    dev.last_seen_at = now
    if dev.status in ("registered", "offline"):
        dev.status = "active"
    db.commit()
    return {"accepted": accepted, "duplicates": duplicates, "rejected": rejected}


def simulate_readings(db: Session, sensor_id: uuid.UUID, count: int) -> dict[str, int]:
    dev = db.get(SensorDevice, sensor_id)
    if dev is None:
        raise not_found("Sensor device not found.")
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    items = []
    for i in range(count):
        ts = now - timedelta(minutes=15 * (count - i))
        h = int(hashlib.sha256(f"{dev.id}:{i}".encode()).hexdigest()[:4], 16)
        raw_moisture = Decimal(str(round(1800 + 300 * math.sin(i / 2) + (h % 50), 1)))
        items.append({"metric": "soil_moisture_raw", "raw_value": raw_moisture, "recorded_at": ts})
    batch = BatchReadingsIn.model_validate({"readings": items})
    return ingest_readings(db, dev, batch, simulated=True)
