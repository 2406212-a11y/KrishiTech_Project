"""Market intelligence, import pipeline, quarantine, rules, and forecasts (API_SPECIFICATION.md §9)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import not_found
from app.modules.identity.deps import AuthContext, ensure_owner, get_auth, request_meta, require_role
from app.modules.market import forecast_eval, service
from app.modules.market.models import (
    Commodity,
    CropCommodityLink,
    DataImportIssueSummary,
    DataImportJob,
    DataSource,
    DataSyncRun,
    Grade,
    ImportRule,
    Market,
    MarketVariety,
    PriceAlert,
    PriceConflict,
    PriceForecast,
    PriceForecastModel,
    PriceObservation,
    PriceQuarantineRecord,
)
from app.modules.market.schemas import (
    ImportCreateIn,
    ImportJobOut,
    ImportRuleIn,
    ImportRuleOut,
    PriceAlertIn,
    PriceObservationOut,
    QuarantineActionIn,
    QuarantineOut,
    SellingEstimateIn,
    TrainForecastIn,
)
from app.modules.reference.models import State, Unit

router = APIRouter(tags=["market"])
admin_only = require_role("admin")
farmer_only = require_role("farmer")


def _obs_out(o: PriceObservation, db: Session) -> PriceObservationOut:
    mkt = db.get(Market, o.market_id)
    st = db.get(State, mkt.state_id) if mkt else None
    comm = db.get(Commodity, o.commodity_id)
    var = db.get(MarketVariety, o.variety_id)
    gr = db.get(Grade, o.grade_id)
    unit = db.get(Unit, o.unit_id)
    src = db.get(DataSource, o.first_source_id)
    return PriceObservationOut(
        id=o.id,
        market_id=o.market_id,
        market_name=mkt.name if mkt else "",
        state_name=st.name if st else "",
        commodity_id=o.commodity_id,
        commodity_name=comm.name if comm else "",
        variety_name=var.name if var else "Unspecified",
        grade_code=gr.code if gr else "Unspecified",
        unit_code=unit.code if unit else "",
        reported_date=o.reported_date,
        min_price=o.min_price,
        max_price=o.max_price,
        modal_price=o.modal_price,
        quality_flags=o.quality_flags,
        source_name=src.name if src else "",
        source_count=o.source_count,
        is_simulated=o.is_simulated,
    )


def _job_out(j: DataImportJob, db: Session) -> ImportJobOut:
    src = db.get(DataSource, j.source_id)
    return ImportJobOut(
        id=j.id,
        source_code=src.code if src else "",
        file_name=j.file_name,
        status=j.status,
        profile=j.profile,
        rows_total=j.rows_total,
        rows_new=j.rows_new,
        rows_provenance_only=j.rows_provenance_only,
        rows_duplicate_in_file=j.rows_duplicate_in_file,
        rows_conflicts=j.rows_conflicts,
        rows_flagged=j.rows_flagged,
        rows_quarantined=j.rows_quarantined,
        rows_rejected_by_rule=j.rows_rejected_by_rule,
        issues_media_id=j.issues_media_id,
        created_at=j.created_at,
    )


# ---------------------------------------------------------------- Reference
@router.get("/ref/commodities")
def list_commodities(
    q: str | None = None, _: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    stmt = select(Commodity).where(Commodity.is_active.is_(True)).order_by(Commodity.name)
    if q:
        stmt = stmt.where(func.lower(Commodity.name).like(f"%{q.lower()}%"))
    return [{"id": c.id, "name": c.name} for c in db.scalars(stmt)]


@router.get("/ref/markets")
def list_markets(
    state: int | None = None,
    district: int | None = None,
    q: str | None = None,
    _: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(Market).where(Market.is_active.is_(True)).order_by(Market.name)
    if state is not None:
        stmt = stmt.where(Market.state_id == state)
    if district is not None:
        stmt = stmt.where(Market.district_id == district)
    if q:
        stmt = stmt.where(func.lower(Market.name).like(f"%{q.lower()}%"))
    return [
        {"id": m.id, "name": m.name, "state_id": m.state_id, "district_id": m.district_id}
        for m in db.scalars(stmt)
    ]


# ---------------------------------------------------------------- Price Intelligence
@router.get("/prices/latest", response_model=list[PriceObservationOut])
def latest_prices(
    crop: int | None = None,
    commodity: int | None = None,
    state: int | None = None,
    district: int | None = None,
    market: int | None = None,
    _: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[PriceObservationOut]:
    comm_ids: list[int] = []
    if commodity is not None:
        comm_ids = [commodity]
    elif crop is not None:
        comm_ids = list(
            db.scalars(select(CropCommodityLink.commodity_id).where(CropCommodityLink.crop_id == crop))
        )

    stmt = select(PriceObservation).join(Market, Market.id == PriceObservation.market_id)
    if comm_ids:
        stmt = stmt.where(PriceObservation.commodity_id.in_(comm_ids))
    if state is not None:
        stmt = stmt.where(Market.state_id == state)
    if district is not None:
        stmt = stmt.where(Market.district_id == district)
    if market is not None:
        stmt = stmt.where(PriceObservation.market_id == market)
    rows = list(db.scalars(stmt.order_by(PriceObservation.reported_date.desc()).limit(50)))
    return [_obs_out(o, db) for o in rows]


@router.get("/prices/series", response_model=list[PriceObservationOut])
def price_series(
    commodity: int,
    market: int,
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    _: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[PriceObservationOut]:
    stmt = (
        select(PriceObservation)
        .where(PriceObservation.commodity_id == commodity, PriceObservation.market_id == market)
        .order_by(PriceObservation.reported_date)
    )
    if from_date:
        stmt = stmt.where(PriceObservation.reported_date >= from_date)
    if to_date:
        stmt = stmt.where(PriceObservation.reported_date <= to_date)
    return [_obs_out(o, db) for o in db.scalars(stmt)]


@router.get("/prices/forecast-card")
def price_forecast_card(
    commodity: int,
    market: int,
    as_of: date | None = None,
    _: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.execute(
        select(PriceObservation.reported_date, PriceObservation.modal_price, Unit.code)
        .join(Unit, Unit.id == PriceObservation.unit_id)
        .where(
            PriceObservation.market_id == market,
            PriceObservation.commodity_id == commodity,
            PriceObservation.modal_price.is_not(None),
        )
        .order_by(PriceObservation.reported_date.asc())
    ).all()
    # Deduplicate by date if multiple varieties/grades exist; keep QUINTAL first if present.
    by_date: dict[date, tuple[Decimal, str]] = {}
    for rep_date, modal, ucode in rows:
        if modal is None:
            continue
        if rep_date not in by_date or ucode == "QUINTAL":
            by_date[rep_date] = (modal, ucode)

    obs = [(d, p) for d, (p, _) in sorted(by_date.items())]
    unit_code = next((u for _, u in by_date.values()), "QUINTAL")
    eval_as_of = as_of or forecast_eval.today_ist()
    if len(obs) < 2:
        return {
            "available": False,
            "reason": "Forecast unavailable — insufficient historical observations.",
            "as_of_date": eval_as_of.isoformat(),
            "latest_reported_date": obs[-1][0].isoformat() if obs else None,
            "unit_code": unit_code,
            "horizons": [],
        }

    report = forecast_eval.evaluate_series(obs, as_of_date=eval_as_of)
    latest_iso = report.latest_report_as_of.isoformat() if report.latest_report_as_of else None
    if not report.as_of_fresh:
        return {
            "available": False,
            "reason": "Forecast unavailable — latest report is more than seven days old",
            "as_of_date": report.as_of_date.isoformat(),
            "latest_reported_date": latest_iso,
            "unit_code": unit_code,
            "horizons": [],
        }

    qualified = [r for r in report.rows if r.show_as_of and r.predicted_modal is not None]
    if not qualified:
        return {
            "available": False,
            "reason": "Forecast unavailable — no horizon met accuracy and sample thresholds.",
            "as_of_date": report.as_of_date.isoformat(),
            "latest_reported_date": latest_iso,
            "unit_code": unit_code,
            "horizons": [],
        }

    return {
        "available": True,
        "reason": None,
        "as_of_date": report.as_of_date.isoformat(),
        "latest_reported_date": latest_iso,
        "unit_code": unit_code,
        "horizons": [
            {
                "horizon_days": r.horizon_days,
                "target_date": r.target_date.isoformat() if r.target_date else None,
                "predicted_modal": str(r.predicted_modal),
                "alpha": r.alpha,
                "held_out_scored": r.held_out_scored,
                "baseline_mae": str(r.baseline_mae) if r.baseline_mae is not None else None,
                "model_mae": str(r.model_mae) if r.model_mae is not None else None,
            }
            for r in qualified
        ],
    }


@router.get("/prices/compare")
def compare_markets(
    commodity: int,
    markets: str = "",
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    _: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    mkt_ids = [int(x) for x in markets.split(",") if x.strip().isdigit()]
    stmt = select(PriceObservation).where(PriceObservation.commodity_id == commodity)
    if mkt_ids:
        stmt = stmt.where(PriceObservation.market_id.in_(mkt_ids))
    if from_date:
        stmt = stmt.where(PriceObservation.reported_date >= from_date)
    if to_date:
        stmt = stmt.where(PriceObservation.reported_date <= to_date)
    rows = [
        _obs_out(o, db) for o in db.scalars(stmt.order_by(PriceObservation.reported_date.desc()).limit(200))
    ]
    return {"observations": rows}


@router.get("/prices/coverage")
def price_coverage(
    commodity: int,
    state: int | None = None,
    _: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(
            func.count(PriceObservation.id),
            func.min(PriceObservation.reported_date),
            func.max(PriceObservation.reported_date),
        )
        .join(Market, Market.id == PriceObservation.market_id)
        .where(PriceObservation.commodity_id == commodity)
    )
    if state is not None:
        stmt = stmt.where(Market.state_id == state)
    cnt, min_d, max_d = db.execute(stmt).one()
    return {"observation_count": int(cnt or 0), "first_date": min_d, "last_reported_date": max_d}


@router.post("/prices/selling-estimate")
def selling_estimate(
    data: SellingEstimateIn, _: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> dict[str, Any]:
    comm_ids = list(
        db.scalars(select(CropCommodityLink.commodity_id).where(CropCommodityLink.crop_id == data.crop_id))
    )
    if not comm_ids:
        return {
            "available": False,
            "is_estimate": True,
            "reason": "No linked market commodity observations yet.",
        }
    obs = db.scalar(
        select(PriceObservation)
        .where(PriceObservation.commodity_id.in_(comm_ids), PriceObservation.modal_price.is_not(None))
        .order_by(PriceObservation.reported_date.desc())
        .limit(1)
    )
    if obs is None or obs.modal_price is None:
        return {"available": False, "is_estimate": True, "reason": "No reported market prices available."}
    req_u = db.get(Unit, data.unit_id)
    obs_u = db.get(Unit, obs.unit_id)
    if not req_u or not obs_u or req_u.kind != obs_u.kind or not req_u.to_base or not obs_u.to_base:
        return {
            "available": False,
            "is_estimate": True,
            "reason": "Unit conversion unavailable between selected unit and market unit.",
        }
    qty_in_obs_unit = (data.quantity * req_u.to_base) / obs_u.to_base
    gross = (qty_in_obs_unit * obs.modal_price).quantize(Decimal("0.01"))
    net = max(Decimal("0.00"), gross - data.transport_cost)
    return {
        "available": True,
        "is_estimate": True,
        "gross_estimate_inr": str(gross),
        "net_estimate_inr": str(net),
        "reference_modal_price": str(obs.modal_price),
        "reference_unit_code": obs_u.code,
        "reported_date": str(obs.reported_date),
    }


@router.get("/price-alerts")
def list_alerts(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(PriceAlert).where(PriceAlert.user_id == ctx.user.id).order_by(PriceAlert.created_at.desc())
    )
    return [
        {
            "id": str(a.id),
            "commodity_id": a.commodity_id,
            "market_id": a.market_id,
            "condition": a.condition,
            "threshold": str(a.threshold),
            "is_active": a.is_active,
        }
        for a in rows
    ]


@router.post("/price-alerts", status_code=201)
def create_alert(
    data: PriceAlertIn, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> dict[str, Any]:
    a = PriceAlert(
        user_id=ctx.user.id,
        commodity_id=data.commodity_id,
        market_id=data.market_id,
        state_id=data.state_id,
        unit_id=data.unit_id,
        condition=data.condition,
        threshold=data.threshold,
    )
    db.add(a)
    db.commit()
    return {"id": str(a.id), "condition": a.condition, "threshold": str(a.threshold)}


@router.delete("/price-alerts/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_alert(
    alert_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> Response:
    a = db.get(PriceAlert, alert_id)
    if a is None:
        raise not_found("Alert not found.")
    ensure_owner(a.user_id, ctx, admin_can_read=False)
    db.delete(a)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/forecasts")
def get_forecasts(
    commodity: int,
    market: int,
    _: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    model = db.scalar(
        select(PriceForecastModel)
        .where(
            PriceForecastModel.commodity_id == commodity,
            PriceForecastModel.market_id == market,
            PriceForecastModel.passed_gate.is_(True),
        )
        .order_by(PriceForecastModel.trained_at.desc())
        .limit(1)
    )
    if model is None:
        return {
            "available": False,
            "reason": "No validated forecast passes the accuracy gate for this series.",
        }
    pts = list(
        db.scalars(
            select(PriceForecast)
            .where(PriceForecast.model_id == model.id)
            .order_by(PriceForecast.horizon_days)
        )
    )
    return {
        "available": True,
        "model_type": model.model_type,
        "mae": str(model.mae),
        "baseline_mae": str(model.baseline_mae),
        "points": [
            {
                "target_date": str(p.target_date),
                "horizon_days": p.horizon_days,
                "predicted_modal": str(p.predicted_modal),
                "lower": str(p.lower),
                "upper": str(p.upper),
            }
            for p in pts
        ],
    }


@router.get("/sources/status")
def sources_status(_: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    service.ensure_market_defaults(db)
    db.commit()
    sources = list(db.scalars(select(DataSource).order_by(DataSource.id)))
    out: list[dict[str, Any]] = []
    for s in sources:
        last_job = db.scalar(
            select(DataImportJob)
            .where(DataImportJob.source_id == s.id)
            .order_by(DataImportJob.created_at.desc())
            .limit(1)
        )
        last_sync = db.scalar(
            select(DataSyncRun)
            .where(DataSyncRun.source_id == s.id)
            .order_by(DataSyncRun.started_at.desc())
            .limit(1)
        )
        out.append(
            {
                "code": s.code,
                "name": s.name,
                "is_external_dependency": s.is_external_dependency,
                "last_import_status": last_job.status if last_job else None,
                "last_sync_status": last_sync.status if last_sync else None,
                "last_sync_error": last_sync.error if last_sync else None,
            }
        )
    return out


# ---------------------------------------------------------------- Admin Market Data Management
@router.post("/admin/imports", response_model=ImportJobOut, status_code=201)
def create_import(
    data: ImportCreateIn,
    request: Request,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> ImportJobOut:
    return _job_out(service.create_import_job(db, ctx, data, request_meta(request)), db)


@router.post("/admin/imports/{job_id}/profile", response_model=ImportJobOut)
def profile_import(
    job_id: uuid.UUID, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> ImportJobOut:
    return _job_out(service.profile_import_job(db, job_id), db)


@router.post("/admin/imports/{job_id}/commit", response_model=ImportJobOut)
def commit_import(
    job_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> ImportJobOut:
    return _job_out(service.commit_import_job(db, ctx, job_id, request_meta(request)), db)


@router.get("/admin/imports", response_model=list[ImportJobOut])
def list_imports(_: AuthContext = Depends(admin_only), db: Session = Depends(get_db)) -> list[ImportJobOut]:
    return [
        _job_out(j, db) for j in db.scalars(select(DataImportJob).order_by(DataImportJob.created_at.desc()))
    ]


@router.get("/admin/imports/{job_id}/issues")
def import_issues(
    job_id: uuid.UUID, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = db.scalars(select(DataImportIssueSummary).where(DataImportIssueSummary.job_id == job_id))
    return [
        {"reason_code": r.reason_code, "outcome": r.outcome, "count": r.count, "sample_rows": r.sample_rows}
        for r in rows
    ]


@router.get("/admin/quarantine", response_model=list[QuarantineOut])
def list_quarantine(
    status_filter: str | None = Query(default=None, alias="status"),
    _: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> list[QuarantineOut]:
    stmt = select(PriceQuarantineRecord).order_by(PriceQuarantineRecord.created_at.desc()).limit(100)
    if status_filter:
        stmt = stmt.where(PriceQuarantineRecord.status == status_filter)
    return [
        QuarantineOut(
            id=q.id,
            import_job_id=q.import_job_id,
            source_row_number=q.source_row_number,
            raw=q.raw,
            reason_codes=q.reason_codes,
            status=q.status,
            released_observation_id=q.released_observation_id,
            rule_id=q.rule_id,
            review_note=q.review_note,
            created_at=q.created_at,
        )
        for q in db.scalars(stmt)
    ]


@router.post("/admin/quarantine/{q_id}/release", response_model=QuarantineOut)
def release_quarantine(
    q_id: int,
    data: QuarantineActionIn,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> QuarantineOut:
    q = service.release_quarantine(db, ctx, q_id, unit_id=data.unit_id, note=data.note)
    return QuarantineOut(
        id=q.id,
        import_job_id=q.import_job_id,
        source_row_number=q.source_row_number,
        raw=q.raw,
        reason_codes=q.reason_codes,
        status=q.status,
        released_observation_id=q.released_observation_id,
        rule_id=q.rule_id,
        review_note=q.review_note,
        created_at=q.created_at,
    )


@router.post("/admin/quarantine/{q_id}/reject", response_model=QuarantineOut)
def reject_quarantine(
    q_id: int,
    data: QuarantineActionIn,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> QuarantineOut:
    q = service.reject_quarantine(db, ctx, q_id, data.note)
    return QuarantineOut(
        id=q.id,
        import_job_id=q.import_job_id,
        source_row_number=q.source_row_number,
        raw=q.raw,
        reason_codes=q.reason_codes,
        status=q.status,
        released_observation_id=q.released_observation_id,
        rule_id=q.rule_id,
        review_note=q.review_note,
        created_at=q.created_at,
    )


@router.get("/admin/import-rules", response_model=list[ImportRuleOut])
def list_rules(_: AuthContext = Depends(admin_only), db: Session = Depends(get_db)) -> list[ImportRuleOut]:
    return [
        ImportRuleOut(
            id=r.id,
            rule_code=r.rule_code,
            description=r.description,
            condition=r.condition,
            action=r.action,
            status=r.status,
            version=r.version,
            created_at=r.created_at,
        )
        for r in db.scalars(select(ImportRule).order_by(ImportRule.created_at.desc()))
    ]


@router.post("/admin/import-rules", response_model=ImportRuleOut, status_code=201)
def propose_rule(
    data: ImportRuleIn, ctx: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> ImportRuleOut:
    r = service.propose_import_rule(db, ctx, data)
    return ImportRuleOut(
        id=r.id,
        rule_code=r.rule_code,
        description=r.description,
        condition=r.condition,
        action=r.action,
        status=r.status,
        version=r.version,
        created_at=r.created_at,
    )


@router.post("/admin/import-rules/{rule_id}/approve", response_model=ImportRuleOut)
def approve_rule(
    rule_id: int, request: Request, ctx: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> ImportRuleOut:
    r = service.approve_import_rule(db, ctx, rule_id, request_meta(request))
    return ImportRuleOut(
        id=r.id,
        rule_code=r.rule_code,
        description=r.description,
        condition=r.condition,
        action=r.action,
        status=r.status,
        version=r.version,
        created_at=r.created_at,
    )


@router.post("/admin/sync/datagov")
def trigger_datagov_sync(
    state_id: int | None = None, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> dict[str, Any]:
    run = service.sync_datagov(db, state_id=state_id)
    return {
        "id": str(run.id),
        "status": run.status,
        "rows_new": run.rows_new,
        "rows_provenance_only": run.rows_provenance_only,
        "error": run.error,
    }


@router.get("/admin/price-conflicts")
def list_conflicts(
    _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = db.scalars(select(PriceConflict).order_by(PriceConflict.created_at.desc()).limit(50))
    return [
        {
            "id": c.id,
            "observation_id": c.observation_id,
            "existing_values": c.existing_values,
            "incoming_values": c.incoming_values,
            "status": c.status,
        }
        for c in rows
    ]


@router.post("/admin/forecasts/train")
def train_forecast(
    data: TrainForecastIn, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> dict[str, Any]:
    m = service.train_forecast_model(
        db,
        commodity_id=data.commodity_id,
        market_id=data.market_id,
        variety_id=data.variety_id,
        unit_id=data.unit_id,
    )
    return {
        "id": str(m.id),
        "passed_gate": m.passed_gate,
        "mae": str(m.mae),
        "baseline_mae": str(m.baseline_mae),
        "gate_report": m.gate_report,
    }
