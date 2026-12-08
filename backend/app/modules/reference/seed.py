"""Idempotent reference seeding from backend/seeds/*.json.

Existing rows are never overwritten unless update_existing=True, so admin edits (for example
a crop's lifecycle classification) survive re-seeding.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.reference.models import Crop, District, State, Unit

SEEDS_DIR = Path(__file__).resolve().parents[3] / "seeds"


@dataclass
class SeedReport:
    inserted: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    unchanged: dict[str, int] = field(default_factory=dict)

    def bump(self, kind: str, table: str) -> None:
        bucket = getattr(self, kind)
        bucket[table] = bucket.get(table, 0) + 1


def _load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SEEDS_DIR / name).read_text(encoding="utf-8"))
    return data


def seed_reference(db: Session, *, update_existing: bool = False) -> SeedReport:
    report = SeedReport()

    states = {s.code: s for s in db.scalars(select(State))}
    for row in _load("states.json")["states"]:
        st = states.get(row["code"])
        if st is None:
            st = State(name=row["name"], code=row["code"], is_active=row["is_active"])
            db.add(st)
            states[row["code"]] = st
            report.bump("inserted", "state")
        elif update_existing:
            st.name, st.is_active = row["name"], row["is_active"]
            report.bump("updated", "state")
        else:
            report.bump("unchanged", "state")
    db.flush()

    for code, rows in _load("districts.json")["districts"].items():
        state = states[code]
        existing = {d.name: d for d in db.scalars(select(District).where(District.state_id == state.id))}
        for row in rows:
            d = existing.get(row["name"])
            if d is None:
                db.add(District(state_id=state.id, name=row["name"], former_names=row["former_names"]))
                report.bump("inserted", "district")
            elif update_existing:
                d.former_names = row["former_names"]
                report.bump("updated", "district")
            else:
                report.bump("unchanged", "district")

    units = {u.code: u for u in db.scalars(select(Unit))}
    for row in _load("units.json")["units"]:
        u = units.get(row["code"])
        values = {
            "name": row["name"],
            "kind": row["kind"],
            "to_base": Decimal(row["to_base"]),
            "display_decimals": row["display_decimals"],
            "confirmed": row["confirmed"],
        }
        if u is None:
            u = Unit(code=row["code"], **values)
            db.add(u)
            units[row["code"]] = u
            report.bump("inserted", "unit")
        elif update_existing:
            for k, v in values.items():
                setattr(u, k, v)
            report.bump("updated", "unit")
        else:
            report.bump("unchanged", "unit")
    db.flush()

    crops = {c.name: c for c in db.scalars(select(Crop))}
    for row in _load("crops.json")["crops"]:
        c = crops.get(row["name"])
        values = {
            "scientific_name": row["scientific_name"],
            "category": row["category"],
            "default_lifecycle_type": row["default_lifecycle_type"],
            "allowed_lifecycle_types": row["allowed_lifecycle_types"],
            "lifecycle_note": row["lifecycle_note"],
            "default_unit_id": units[row["default_unit"]].id,
        }
        if c is None:
            db.add(Crop(name=row["name"], local_names=row["local_names"], **values))
            report.bump("inserted", "crop")
        elif update_existing:
            for k, v in values.items():
                setattr(c, k, v)
            report.bump("updated", "crop")
        else:
            report.bump("unchanged", "crop")
    db.flush()
    return report
