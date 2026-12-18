"""Market intelligence, historical import pipeline, quarantine, rules, and forecasting service."""

from __future__ import annotations

import csv
import hashlib
import io
import math
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.integrations import providers
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import AppUser
from app.modules.market.models import (
    Commodity,
    DataImportIssueSummary,
    DataImportJob,
    DataSource,
    DataSyncRun,
    Grade,
    ImportRule,
    Market,
    MarketVariety,
    PriceConflict,
    PriceForecast,
    PriceForecastModel,
    PriceObservation,
    PriceProvenance,
    PriceQuarantineRecord,
)
from app.modules.market.schemas import ImportCreateIn, ImportRuleIn
from app.modules.media.models import MediaAsset
from app.modules.platform.audit import RequestMeta, record
from app.modules.reference.models import District, State, Unit

DEFAULT_SOURCES = [
    ("agmarknet_import", "AGMARKNET Historical Import", "https://agmarknet.gov.in", False),
    ("datagov_api", "data.gov.in Agmarknet API", "https://api.data.gov.in", True),
    ("krishlal_raw", "Krishlal Raw Dataset", None, False),
    ("krishlal_cleaned", "Krishlal Cleaned Dataset", None, False),
    ("manual_daily_upload", "Manual Daily Price Upload", None, False),
]


def ensure_market_defaults(db: Session) -> dict[str, DataSource]:
    sources = {s.code: s for s in db.scalars(select(DataSource))}
    for code, name, url, ext in DEFAULT_SOURCES:
        if code not in sources:
            src = DataSource(code=code, name=name, url=url, is_external_dependency=ext)
            db.add(src)
            sources[code] = src
    if db.scalar(select(Grade).where(Grade.code == "Unspecified")) is None:
        db.add(Grade(code="Unspecified", name="Unspecified"))
    db.flush()
    return sources


def _parse_date(raw: str) -> date | None:
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(raw: str | None) -> tuple[Decimal | None, bool]:
    if raw is None:
        return None, True
    s = raw.strip().replace(",", "")
    if not s or s.upper() in ("NR", "NA", "-", "NULL"):
        return None, True
    try:
        return Decimal(s), True
    except InvalidOperation:
        return None, False


def _get_or_create_market(
    db: Session, state_name: str, district_name: str, market_name: str
) -> Market | None:
    st = db.scalar(select(State).where(func.lower(State.name) == state_name.strip().lower()))
    if st is None:
        st = db.scalar(select(State).where(State.is_active.is_(True)).order_by(State.id))
    if st is None:
        return None
    dist = (
        db.scalar(
            select(District).where(
                District.state_id == st.id, func.lower(District.name) == district_name.strip().lower()
            )
        )
        if district_name.strip()
        else None
    )
    stmt = select(Market).where(
        Market.state_id == st.id, func.lower(Market.name) == market_name.strip().lower()
    )
    if dist:
        stmt = stmt.where(Market.district_id == dist.id)
    mkt = db.scalar(stmt)
    if mkt is None:
        mkt = Market(state_id=st.id, district_id=dist.id if dist else None, name=market_name.strip())
        db.add(mkt)
        db.flush()
    return mkt


def _get_or_create_commodity(
    db: Session, raw_name: str, default_unit_id: int
) -> tuple[Commodity, MarketVariety]:
    name = raw_name.strip()
    comm = db.scalar(select(Commodity).where(func.lower(Commodity.name) == name.lower()))
    if comm is None:
        comm = Commodity(name=name, default_unit_id=default_unit_id)
        db.add(comm)
        db.flush()
    var = db.scalar(
        select(MarketVariety).where(
            MarketVariety.commodity_id == comm.id, MarketVariety.name == "Unspecified"
        )
    )
    if var is None:
        var = MarketVariety(commodity_id=comm.id, name="Unspecified")
        db.add(var)
        db.flush()
    return comm, var


def _get_or_create_unit(db: Session, raw_unit: str) -> Unit:
    code = raw_unit.strip().upper() or "QUINTAL"
    if code in ("QUI", "QTL", "QUINTAL", "RS/QUINTAL"):
        code = "QUINTAL"
    elif code in ("KG", "KGS", "KILOGRAM"):
        code = "KG"
    u = db.scalar(select(Unit).where(func.upper(Unit.code) == code))
    if u is None:
        u_code = f"UNCONFIRMED:{raw_unit.strip()}"
        u = db.scalar(select(Unit).where(Unit.code == u_code))
        if u is None:
            u = Unit(code=u_code, name=raw_unit.strip() or "Unconfirmed", kind="unconfirmed", confirmed=False)
            db.add(u)
            db.flush()
    return u


def _rule_matches(rule: ImportRule, *, all_zeros: bool) -> bool:
    cond = rule.condition or {}
    if cond.get("all_prices_zero") is True and not all_zeros:
        return False
    return bool(cond.get("all_prices_zero") is True and all_zeros)


# ---------------------------------------------------------------- Import Jobs
def create_import_job(
    db: Session, ctx: AuthContext, data: ImportCreateIn, meta: RequestMeta
) -> DataImportJob:
    sources = ensure_market_defaults(db)
    src = sources.get(data.source_code)
    if src is None:
        raise AppError(422, "invalid_source", "Unknown data source.")
    media = db.get(MediaAsset, data.media_id)
    if media is None or media.deleted_at is not None:
        raise not_found("Uploaded file not found.")
    raw_bytes = providers.storage(get_settings()).get(media.storage_key)
    sha = hashlib.sha256(raw_bytes).hexdigest()

    existing = db.scalar(
        select(DataImportJob).where(
            DataImportJob.source_id == src.id,
            DataImportJob.file_sha256 == sha,
            DataImportJob.status.notin_(("failed", "cancelled")),
        )
    )
    if existing is not None:
        return existing

    job = DataImportJob(
        source_id=src.id,
        uploaded_by=ctx.user.id,
        media_asset_id=media.id,
        file_name=media.storage_key.split("/")[-1],
        file_sha256=sha,
        file_size=len(raw_bytes),
        format_adapter=data.format_adapter,
        options=data.options,
    )
    db.add(job)
    db.commit()
    return job


def _read_csv_rows(raw_bytes: bytes) -> list[dict[str, str]]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return [{k.strip().lower(): (v or "").strip() for k, v in row.items() if k} for row in reader]


def profile_import_job(db: Session, job_id: uuid.UUID) -> DataImportJob:
    job = db.get(DataImportJob, job_id)
    if job is None:
        raise not_found("Import job not found.")
    media = db.get(MediaAsset, job.media_asset_id)
    assert media is not None
    raw_bytes = providers.storage(get_settings()).get(media.storage_key)
    rows = _read_csv_rows(raw_bytes)
    all_zeros = 0
    dates: list[date] = []
    for r in rows:
        d = _parse_date(r.get("arrival_date") or r.get("reported_date") or "")
        if d:
            dates.append(d)
        pmin, _ = _parse_decimal(r.get("min_price"))
        pmax, _ = _parse_decimal(r.get("max_price"))
        pmod, _ = _parse_decimal(r.get("modal_price"))
        if pmin == 0 and pmax == 0 and pmod == 0:
            all_zeros += 1
    job.rows_total = len(rows)
    job.status = "profiled"
    job.profile = {
        "rows_total": len(rows),
        "all_prices_zero_rows": all_zeros,
        "date_min": str(min(dates)) if dates else None,
        "date_max": str(max(dates)) if dates else None,
        "estimated_db_bytes": len(rows) * 160,
    }
    db.commit()
    return job


def commit_import_job(db: Session, ctx: AuthContext, job_id: uuid.UUID, meta: RequestMeta) -> DataImportJob:
    job = db.get(DataImportJob, job_id)
    if job is None:
        raise not_found("Import job not found.")
    if job.status in ("completed", "completed_with_quarantine"):
        return job

    ensure_market_defaults(db)
    unspec_grade = db.scalar(select(Grade).where(Grade.code == "Unspecified"))
    q_unit = db.scalar(select(Unit).where(Unit.code == "QUINTAL"))
    assert unspec_grade and q_unit

    approved_rules = list(
        db.scalars(
            select(ImportRule).where(ImportRule.source_id == job.source_id, ImportRule.status == "approved")
        )
    )

    media = db.get(MediaAsset, job.media_asset_id)
    assert media is not None
    rows = _read_csv_rows(providers.storage(get_settings()).get(media.storage_key))

    job.status = "importing"
    job.started_at = datetime.now(UTC)
    job.rows_total = len(rows)
    seen_keys: set[tuple[Any, ...]] = set()
    issue_counts: dict[tuple[str, str], list[dict[str, Any]]] = {}

    def _bump_issue(reason: str, outcome: str, row_dict: dict[str, Any]) -> None:
        bucket = issue_counts.setdefault((reason, outcome), [])
        if len(bucket) < 20:
            bucket.append(row_dict)

    for idx, r in enumerate(rows, start=1):
        market_name = r.get("market") or ""
        comm_name = r.get("commodity") or ""
        date_str = r.get("arrival_date") or r.get("reported_date") or ""
        rep_date = _parse_date(date_str)
        pmin, ok_min = _parse_decimal(r.get("min_price"))
        pmax, ok_max = _parse_decimal(r.get("max_price"))
        pmod, ok_mod = _parse_decimal(r.get("modal_price"))

        reasons: list[str] = []
        if not market_name:
            reasons.append("missing_market")
        if not comm_name:
            reasons.append("missing_commodity")
        if rep_date is None:
            reasons.append("unparseable_date")
        if not (ok_min and ok_max and ok_mod):
            reasons.append("non_numeric_price")
        if any(p is not None and p < 0 for p in (pmin, pmax, pmod)):
            reasons.append("negative_price")
        if pmin is not None and pmax is not None and pmin > pmax:
            reasons.append("min_greater_than_max")

        all_zeros = (
            pmin is not None
            and pmax is not None
            and pmod is not None
            and pmin == 0
            and pmax == 0
            and pmod == 0
        )
        if all_zeros:
            reasons.append("all_prices_zero")

        if reasons:
            matched_rule = next((rl for rl in approved_rules if _rule_matches(rl, all_zeros=all_zeros)), None)
            if matched_rule and matched_rule.action == "reject":
                q_status = "rejected_by_rule"
                job.rows_rejected_by_rule += 1
                outcome = "rejected_by_rule"
            else:
                q_status = "pending_review"
                job.rows_quarantined += 1
                outcome = "quarantined"
            db.add(
                PriceQuarantineRecord(
                    import_job_id=job.id,
                    source_id=job.source_id,
                    source_row_number=idx,
                    raw=r,
                    reason_codes=reasons,
                    status=q_status,
                    rule_id=matched_rule.id if matched_rule else None,
                )
            )
            _bump_issue(reasons[0], outcome, r)
            continue

        mkt = _get_or_create_market(db, r.get("state") or "", r.get("district") or "", market_name)
        if mkt is None:
            job.rows_quarantined += 1
            db.add(
                PriceQuarantineRecord(
                    import_job_id=job.id,
                    source_id=job.source_id,
                    source_row_number=idx,
                    raw=r,
                    reason_codes=["missing_market"],
                    status="pending_review",
                )
            )
            continue

        comm, var = _get_or_create_commodity(db, comm_name, q_unit.id)
        unit = _get_or_create_unit(db, r.get("unit") or "QUINTAL")
        assert rep_date is not None

        dedupe_key = (mkt.id, comm.id, var.id, unspec_grade.id, unit.id, rep_date)
        if dedupe_key in seen_keys:
            job.rows_duplicate_in_file += 1
            continue
        seen_keys.add(dedupe_key)

        flags = 0
        if pmin is not None and pmax is not None and pmod is not None and (pmod < pmin or pmod > pmax):
            flags |= 1
        if any(p == 0 for p in (pmin, pmax, pmod)) and any(
            p is not None and p > 0 for p in (pmin, pmax, pmod)
        ):
            flags |= 32

        # Outlier detection against recent 30 observations (flag=2, never deleted)
        if pmod is not None and pmod > 0:
            recent = list(
                db.scalars(
                    select(PriceObservation.modal_price)
                    .where(
                        PriceObservation.market_id == mkt.id,
                        PriceObservation.commodity_id == comm.id,
                        PriceObservation.modal_price.is_not(None),
                    )
                    .order_by(PriceObservation.reported_date.desc())
                    .limit(30)
                )
            )
            vals = sorted(v for v in recent if v is not None and v > 0)
            if len(vals) >= 5:
                med = vals[len(vals) // 2]
                if pmod > med * 3 or pmod < med * Decimal("0.2"):
                    flags |= 2
        if flags:
            job.rows_flagged += 1
            _bump_issue("quality_flagged", "flagged", r)

        obs = db.scalar(
            select(PriceObservation).where(
                PriceObservation.market_id == mkt.id,
                PriceObservation.commodity_id == comm.id,
                PriceObservation.variety_id == var.id,
                PriceObservation.grade_id == unspec_grade.id,
                PriceObservation.unit_id == unit.id,
                PriceObservation.reported_date == rep_date,
            )
        )
        rec_id = f"job-{job.id}-row-{idx}"
        if obs is None:
            obs = PriceObservation(
                market_id=mkt.id,
                commodity_id=comm.id,
                variety_id=var.id,
                grade_id=unspec_grade.id,
                unit_id=unit.id,
                reported_date=rep_date,
                min_price=pmin,
                max_price=pmax,
                modal_price=pmod,
                quality_flags=flags,
                first_source_id=job.source_id,
                source_count=1,
            )
            db.add(obs)
            db.flush()
            db.add(
                PriceProvenance(
                    observation_id=obs.id,
                    source_id=job.source_id,
                    import_job_id=job.id,
                    source_record_id=rec_id,
                    raw_variety=r.get("variety"),
                    raw_grade=r.get("grade"),
                )
            )
            job.rows_new += 1
        else:
            existing_prov = db.scalar(
                select(PriceProvenance).where(
                    PriceProvenance.observation_id == obs.id,
                    PriceProvenance.source_id == job.source_id,
                    func.coalesce(PriceProvenance.source_record_id, "") == rec_id,
                )
            )
            if existing_prov is None:
                db.add(
                    PriceProvenance(
                        observation_id=obs.id,
                        source_id=job.source_id,
                        import_job_id=job.id,
                        source_record_id=rec_id,
                        raw_variety=r.get("variety"),
                        raw_grade=r.get("grade"),
                    )
                )
                obs.source_count += 1
            if obs.modal_price != pmod or obs.min_price != pmin or obs.max_price != pmax:
                obs.quality_flags |= 8
                db.add(
                    PriceConflict(
                        observation_id=obs.id,
                        source_id=job.source_id,
                        import_job_id=job.id,
                        existing_values={
                            "min": str(obs.min_price),
                            "max": str(obs.max_price),
                            "modal": str(obs.modal_price),
                        },
                        incoming_values={"min": str(pmin), "max": str(pmax), "modal": str(pmod)},
                    )
                )
                job.rows_conflicts += 1
            else:
                job.rows_provenance_only += 1

    for (reason, outcome), samples in issue_counts.items():
        db.add(
            DataImportIssueSummary(
                job_id=job.id,
                reason_code=reason,
                outcome=outcome,
                count=len(samples),
                sample_rows=samples,
            )
        )

    job.finished_at = datetime.now(UTC)
    job.status = "completed_with_quarantine" if job.rows_quarantined > 0 else "completed"
    record(
        db,
        "market_import.commit",
        actor_id=ctx.user.id,
        entity_type="data_import_job",
        entity_id=job.id,
        meta=meta,
    )
    db.commit()
    return job


def release_quarantine(
    db: Session, ctx: AuthContext, q_id: int, *, unit_id: int | None = None, note: str | None = None
) -> PriceQuarantineRecord:
    q = db.get(PriceQuarantineRecord, q_id)
    if q is None:
        raise not_found("Quarantine record not found.")
    if q.status != "pending_review":
        raise AppError(409, "already_reviewed", "This quarantine record has already been reviewed.")

    ensure_market_defaults(db)
    unspec_grade = db.scalar(select(Grade).where(Grade.code == "Unspecified"))
    q_unit = db.scalar(select(Unit).where(Unit.code == "QUINTAL"))
    assert unspec_grade and q_unit

    r = q.raw
    rep_date = _parse_date(r.get("arrival_date") or r.get("reported_date") or "") or date.today()
    mkt = _get_or_create_market(
        db, r.get("state") or "", r.get("district") or "", r.get("market") or "Unknown"
    )
    assert mkt is not None
    comm, var = _get_or_create_commodity(db, r.get("commodity") or "Unknown", q_unit.id)
    unit = db.get(Unit, unit_id) if unit_id else _get_or_create_unit(db, r.get("unit") or "QUINTAL")
    assert unit is not None
    pmin, _ = _parse_decimal(r.get("min_price"))
    pmax, _ = _parse_decimal(r.get("max_price"))
    pmod, _ = _parse_decimal(r.get("modal_price"))

    obs = db.scalar(
        select(PriceObservation).where(
            PriceObservation.market_id == mkt.id,
            PriceObservation.commodity_id == comm.id,
            PriceObservation.variety_id == var.id,
            PriceObservation.grade_id == unspec_grade.id,
            PriceObservation.unit_id == unit.id,
            PriceObservation.reported_date == rep_date,
        )
    )
    if obs is None:
        obs = PriceObservation(
            market_id=mkt.id,
            commodity_id=comm.id,
            variety_id=var.id,
            grade_id=unspec_grade.id,
            unit_id=unit.id,
            reported_date=rep_date,
            min_price=pmin,
            max_price=pmax,
            modal_price=pmod,
            quality_flags=16,
            first_source_id=q.source_id,
        )
        db.add(obs)
        db.flush()
    else:
        obs.quality_flags |= 16

    q.status = "released"
    q.released_observation_id = obs.id
    q.reviewed_by = ctx.user.id
    q.reviewed_at = datetime.now(UTC)
    q.review_note = note
    db.commit()
    return q


def reject_quarantine(db: Session, ctx: AuthContext, q_id: int, note: str | None) -> PriceQuarantineRecord:
    q = db.get(PriceQuarantineRecord, q_id)
    if q is None:
        raise not_found("Quarantine record not found.")
    q.status = "rejected_by_admin"
    q.reviewed_by = ctx.user.id
    q.reviewed_at = datetime.now(UTC)
    q.review_note = note
    db.commit()
    return q


def propose_import_rule(db: Session, ctx: AuthContext, data: ImportRuleIn) -> ImportRule:
    sources = ensure_market_defaults(db)
    src = sources.get(data.source_code)
    if src is None:
        raise AppError(422, "invalid_source", "Unknown data source.")
    rule = ImportRule(
        source_id=src.id,
        rule_code=data.rule_code,
        description=data.description,
        condition=data.condition,
        action=data.action,
        evidence_text=data.evidence_text,
        proposed_by=ctx.user.id,
        status="proposed",
    )
    db.add(rule)
    db.commit()
    return rule


def approve_import_rule(db: Session, ctx: AuthContext, rule_id: int, meta: RequestMeta) -> ImportRule:
    rule = db.get(ImportRule, rule_id)
    if rule is None:
        raise not_found("Import rule not found.")
    admin_count = db.scalar(select(func.count(AppUser.id)).where(AppUser.role == "admin")) or 0
    if admin_count >= 2 and rule.proposed_by == ctx.user.id:
        raise AppError(403, "same_admin_approval", "Another admin must approve this rule.")
    rule.status = "approved"
    rule.approved_by = ctx.user.id
    rule.approved_at = datetime.now(UTC)
    record(
        db,
        "import_rule.approve",
        actor_id=ctx.user.id,
        entity_type="import_rule",
        entity_id=rule.id,
        meta=meta,
    )
    db.commit()
    return rule


def sync_datagov(
    db: Session,
    state_id: int | None = None,
    *,
    district: str | None = None,
    market: str | None = None,
    commodity: str | None = None,
) -> DataSyncRun:
    sources = ensure_market_defaults(db)
    src = sources["datagov_api"]
    s = get_settings()
    st = db.get(State, state_id) if state_id else db.scalar(select(State).where(State.code == "GA"))
    state_name = st.name if st else "Goa"

    try:
        client = providers.market_prices(s)
    except providers.ProviderNotConfigured as exc:
        run = DataSyncRun(
            source_id=src.id,
            state_id=st.id if st else None,
            status="not_configured",
            finished_at=datetime.now(UTC),
            error=str(exc),
        )
        db.add(run)
        db.commit()
        return run

    if client is None:
        run = DataSyncRun(
            source_id=src.id,
            state_id=st.id if st else None,
            status="not_configured",
            finished_at=datetime.now(UTC),
            error="DATAGOV_MODE=off; use historical or manual import.",
        )
        db.add(run)
        db.commit()
        return run

    unspec_grade = db.scalar(select(Grade).where(Grade.code == "Unspecified"))
    q_unit = db.scalar(select(Unit).where(Unit.code == "QUINTAL"))
    assert unspec_grade and q_unit

    quarantine_rows: list[PriceQuarantineRecord] = []
    rows_new = 0
    rows_prov = 0
    rows_quarantined = 0
    latest_d: date | None = None
    offset = 0
    limit = s.datagov_page_size
    pages = 0

    while pages < 20:
        pages += 1
        try:
            res = client.latest(
                state_name,
                district=district,
                market=market,
                commodity=commodity,
                offset=offset,
                limit=limit,
            )
        except providers.ProviderRequestError as exc:
            run = DataSyncRun(
                source_id=src.id,
                state_id=st.id if st else None,
                status="access_denied" if exc.status_code in (401, 403) else "failed",
                finished_at=datetime.now(UTC),
                error=str(exc)[:500],
                rows_new=rows_new,
                rows_provenance_only=rows_prov,
                rows_quarantined=rows_quarantined,
                request_log={
                    "state": state_name,
                    "district": district,
                    "market": market,
                    "commodity": commodity,
                },
            )
            db.add(run)
            db.flush()
            for q in quarantine_rows:
                q.sync_run_id = run.id
                db.add(q)
            db.commit()
            return run

        for idx, r in enumerate(res.records):
            row_num = offset + idx + 1
            rep_date = _parse_date(str(r.get("arrival_date", "")))
            if rep_date is None:
                rows_quarantined += 1
                quarantine_rows.append(
                    PriceQuarantineRecord(
                        source_id=src.id,
                        source_row_number=row_num,
                        raw=dict(r),
                        reason_codes=["missing_or_invalid_date"],
                        status="pending_review",
                    )
                )
                continue

            pmin, min_ok = _parse_decimal(str(r.get("min_price", "")))
            pmax, max_ok = _parse_decimal(str(r.get("max_price", "")))
            pmod, mod_ok = _parse_decimal(str(r.get("modal_price", "")))
            reasons: list[str] = []
            if not min_ok or not max_ok or not mod_ok:
                reasons.append("non_numeric_price")
            if pmod is None or pmod <= 0:
                reasons.append("non_positive_modal_price")
            if any(p is not None and p < 0 for p in (pmin, pmax, pmod)):
                reasons.append("negative_price")
            if pmin is not None and pmax is not None and pmin > pmax:
                reasons.append("min_greater_than_max")
            if reasons:
                rows_quarantined += 1
                quarantine_rows.append(
                    PriceQuarantineRecord(
                        source_id=src.id,
                        source_row_number=row_num,
                        raw=dict(r),
                        reason_codes=reasons,
                        status="pending_review",
                    )
                )
                continue

            mkt = _get_or_create_market(
                db, str(r.get("state", state_name)), str(r.get("district", "")), str(r.get("market", "APMC"))
            )
            if mkt is None:
                rows_quarantined += 1
                quarantine_rows.append(
                    PriceQuarantineRecord(
                        source_id=src.id,
                        source_row_number=row_num,
                        raw=dict(r),
                        reason_codes=["missing_market"],
                        status="pending_review",
                    )
                )
                continue

            latest_d = max(latest_d, rep_date) if latest_d else rep_date
            comm, var = _get_or_create_commodity(db, str(r.get("commodity", "Other")), q_unit.id)
            obs = db.scalar(
                select(PriceObservation).where(
                    PriceObservation.market_id == mkt.id,
                    PriceObservation.commodity_id == comm.id,
                    PriceObservation.variety_id == var.id,
                    PriceObservation.grade_id == unspec_grade.id,
                    PriceObservation.unit_id == q_unit.id,
                    PriceObservation.reported_date == rep_date,
                )
            )
            if obs is None:
                obs = PriceObservation(
                    market_id=mkt.id,
                    commodity_id=comm.id,
                    variety_id=var.id,
                    grade_id=unspec_grade.id,
                    unit_id=q_unit.id,
                    reported_date=rep_date,
                    min_price=pmin,
                    max_price=pmax,
                    modal_price=pmod,
                    first_source_id=src.id,
                    is_simulated=res.is_simulated,
                )
                db.add(obs)
                db.flush()
                db.add(
                    PriceProvenance(
                        observation_id=obs.id, source_id=src.id, source_record_id=f"sync-{rep_date}-{row_num}"
                    )
                )
                rows_new += 1
            elif obs.modal_price == pmod and obs.min_price == pmin and obs.max_price == pmax:
                existing_prov = db.scalar(
                    select(PriceProvenance).where(
                        PriceProvenance.observation_id == obs.id,
                        PriceProvenance.source_id == src.id,
                    )
                )
                if existing_prov is None:
                    db.add(
                        PriceProvenance(
                            observation_id=obs.id,
                            source_id=src.id,
                            source_record_id=f"sync-{rep_date}-{row_num}",
                        )
                    )
                rows_prov += 1
            else:
                rows_quarantined += 1
                quarantine_rows.append(
                    PriceQuarantineRecord(
                        source_id=src.id,
                        source_row_number=row_num,
                        raw=dict(r),
                        reason_codes=["conflicting_same_date_price"],
                        status="pending_review",
                    )
                )

        if not res.records or offset + len(res.records) >= res.total or len(res.records) < limit:
            break
        offset += len(res.records)

    run = DataSyncRun(
        source_id=src.id,
        state_id=st.id if st else None,
        status="succeeded",
        finished_at=datetime.now(UTC),
        latest_reported_date=latest_d,
        rows_new=rows_new,
        rows_provenance_only=rows_prov,
        rows_quarantined=rows_quarantined,
        request_log={
            "state": state_name,
            "district": district,
            "market": market,
            "commodity": commodity,
        },
    )
    db.add(run)
    db.flush()
    for q in quarantine_rows:
        q.sync_run_id = run.id
        db.add(q)
    db.commit()
    return run


# ---------------------------------------------------------------- Validated Forecasting
def train_forecast_model(
    db: Session,
    *,
    commodity_id: int,
    market_id: int,
    variety_id: int | None = None,
    unit_id: int | None = None,
) -> PriceForecastModel:
    comm = db.get(Commodity, commodity_id)
    if comm is None:
        raise not_found("Commodity not found.")
    var = (
        db.get(MarketVariety, variety_id)
        if variety_id
        else db.scalar(
            select(MarketVariety).where(
                MarketVariety.commodity_id == commodity_id, MarketVariety.name == "Unspecified"
            )
        )
    )
    if var is None:
        raise not_found("Variety not found.")
    uid = unit_id or comm.default_unit_id

    obs = list(
        db.scalars(
            select(PriceObservation)
            .where(
                PriceObservation.commodity_id == commodity_id,
                PriceObservation.market_id == market_id,
                PriceObservation.variety_id == var.id,
                PriceObservation.unit_id == uid,
                PriceObservation.modal_price.is_not(None),
                PriceObservation.modal_price > 0,
            )
            .order_by(PriceObservation.reported_date)
        )
    )
    if len(obs) < 14:
        raise AppError(
            422, "insufficient_history", "At least 14 observations are required to train a forecast."
        )

    prices = [float(o.modal_price or 0) for o in obs]
    split = max(7, int(len(prices) * 0.8))
    train_p, test_p = prices[:split], prices[split:]
    if not test_p:
        test_p = prices[-3:]

    # Baseline: naive persistence (last observed price in train)
    base_pred = train_p[-1]
    base_mae = sum(abs(y - base_pred) for y in test_p) / len(test_p)
    base_rmse = math.sqrt(sum((y - base_pred) ** 2 for y in test_p) / len(test_p))

    # Candidate: damped moving-average + linear trend
    win = train_p[-min(7, len(train_p)) :]
    ma_pred = sum(win) / len(win)
    cand_mae = sum(abs(y - ma_pred) for y in test_p) / len(test_p)
    cand_rmse = math.sqrt(sum((y - ma_pred) ** 2 for y in test_p) / len(test_p))

    passed = cand_mae <= base_mae
    model = PriceForecastModel(
        commodity_id=commodity_id,
        market_id=market_id,
        variety_id=var.id,
        unit_id=uid,
        model_type="moving_average_7d",
        params={"window": len(win), "last_ma": round(ma_pred, 2)},
        train_start=obs[0].reported_date,
        train_end=obs[split - 1].reported_date,
        test_start=obs[split].reported_date if split < len(obs) else obs[-1].reported_date,
        test_end=obs[-1].reported_date,
        mae=Decimal(str(round(cand_mae, 4))),
        rmse=Decimal(str(round(cand_rmse, 4))),
        baseline_mae=Decimal(str(round(base_mae, 4))),
        baseline_rmse=Decimal(str(round(base_rmse, 4))),
        passed_gate=passed,
        gate_report={
            "passed": passed,
            "test_size": len(test_p),
            "reason": "Passed MAE gate" if passed else "Did not beat naive baseline",
        },
    )
    db.add(model)
    db.flush()

    if passed:
        last_d = obs[-1].reported_date
        spread = max(ma_pred * 0.08, cand_rmse)
        for h in range(1, 8):
            db.add(
                PriceForecast(
                    model_id=model.id,
                    issued_on=last_d,
                    target_date=last_d + timedelta(days=h),
                    horizon_days=h,
                    predicted_modal=Decimal(str(round(ma_pred, 2))),
                    lower=Decimal(str(round(max(0.0, ma_pred - spread), 2))),
                    upper=Decimal(str(round(ma_pred + spread, 2))),
                )
            )

    db.commit()
    return model
