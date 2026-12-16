"""Operator CLI.  Usage (from backend/):  .venv/bin/python -m app.cli --help

create-admin    first admin (no public route can create admins)
invite-admin    single-use admin invite link (48 h)
seed-reference  idempotent reference data from seeds/*.json
"""

from __future__ import annotations

import getpass
import json
import os
from datetime import date
from pathlib import Path

import typer

import app.models_registry  # noqa: F401
from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.modules.identity import service
from app.modules.market.dry_run import (
    DryRunError,
    dry_run_pune_onion_csv,
    ensure_pune_pimpri_market,
    format_dry_run_summary,
    import_pune_onion_csv,
)
from app.modules.market.forecast_eval import (
    evaluate_series,
    format_eval_report,
    load_pune_onion_observations,
    save_eval_artifact,
)
from app.modules.platform.audit import RequestMeta
from app.modules.reference.seed import seed_reference

cli = typer.Typer(no_args_is_help=True, add_completion=False)


@cli.command("create-admin")
def create_admin(
    email: str = typer.Option(..., help="Admin email (used to sign in)"),
    name: str = typer.Option(..., help="Full name"),
    phone: str | None = typer.Option(None, help="Optional mobile number"),
) -> None:
    """Create an admin. Password from KT_ADMIN_PASSWORD or an interactive prompt (never a CLI argument)."""
    password = os.environ.get("KT_ADMIN_PASSWORD") or getpass.getpass("Password: ")
    if not os.environ.get("KT_ADMIN_PASSWORD") and password != getpass.getpass("Repeat password: "):
        typer.echo("Passwords do not match.", err=True)
        raise typer.Exit(1)
    with get_sessionmaker()() as db:
        try:
            user = service.create_admin(db, email=email, full_name=name, password=password, phone=phone)
        except AppError as exc:
            typer.echo(f"Error: {exc.message}", err=True)
            raise typer.Exit(1) from exc
    typer.echo(f"Admin created: {user.email} ({user.id})")


@cli.command("invite-admin")
def invite_admin(email: str = typer.Option(..., help="Email of the person to invite")) -> None:
    """Print a single-use admin invite link."""
    with get_sessionmaker()() as db:
        try:
            inv, url = service.create_invite(db, None, email, RequestMeta())
        except AppError as exc:
            typer.echo(f"Error: {exc.message}", err=True)
            raise typer.Exit(1) from exc
    typer.echo(f"Invite for {inv.email}, valid until {inv.expires_at:%Y-%m-%d %H:%M %Z}:\n{url}")


@cli.command("seed-reference")
def seed(
    update: bool = typer.Option(False, "--update", help="Overwrite existing rows with seed values"),
) -> None:
    """Insert missing states, districts, units and crops. Existing rows are kept unless --update."""
    with get_sessionmaker()() as db:
        report = seed_reference(db, update_existing=update)
        db.commit()
    typer.echo(f"inserted={report.inserted} updated={report.updated} unchanged={report.unchanged}")


@cli.command("dry-run-pune-onion")
def dry_run_pune_onion(
    csv_path: Path = typer.Argument(..., help="Path to the local historical AGMARKNET CSV file"),
    as_json: bool = typer.Option(False, "--json", help="Print the dry-run summary as JSON"),
) -> None:
    """Run a read-only dry run for Maharashtra / Pune / Pune(Pimpri) / Onion prices."""
    try:
        summary = dry_run_pune_onion_csv(csv_path)
    except DryRunError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    if as_json:
        typer.echo(json.dumps(summary.to_dict(), indent=2))
    else:
        typer.echo(format_dry_run_summary(summary))


@cli.command("seed-pune-market")
def seed_pune_market() -> None:
    """Idempotently create Maharashtra -> Pune -> Pune (Pimpri) market and alias."""
    with get_sessionmaker()() as db:
        try:
            mkt = ensure_pune_pimpri_market(db)
            db.commit()
        except DryRunError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(1) from exc
    typer.echo(f"Market ready: {mkt.name} (id={mkt.id})")


@cli.command("import-pune-onion")
def import_pune_onion(
    csv_path: Path = typer.Argument(..., help="Path to the local historical AGMARKNET CSV file"),
) -> None:
    """Import Maharashtra / Pune / Pune (Pimpri) / Onion prices idempotently."""
    with get_sessionmaker()() as db:
        try:
            res = import_pune_onion_csv(db, csv_path)
        except DryRunError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(1) from exc
    typer.echo(
        f"market={res.market_name} (id={res.market_id}) "
        f"observations_inserted={res.observations_inserted} "
        f"observations_existing={res.observations_existing} "
        f"provenance_inserted={res.provenance_inserted} provenance_skipped={res.provenance_skipped} "
        f"date_range={res.dry_run.first_date}..{res.dry_run.last_date}"
    )


@cli.command("eval-pune-onion-forecast")
def eval_pune_onion_forecast(
    as_of: str | None = typer.Option(None, "--as-of", help="YYYY-MM-DD date for freshness check"),
    as_json: bool = typer.Option(False, "--json", help="Print evaluation report as JSON"),
    write_artifact: bool = typer.Option(
        False, "--write-artifact", help="Save frozen offline evaluation artifact for API serving"
    ),
) -> None:
    """Run read-only rolling-backtest evaluation for Pune (Pimpri) Onion prices."""
    parsed_as_of = date.fromisoformat(as_of) if as_of else None
    with get_sessionmaker()() as db:
        try:
            obs = load_pune_onion_observations(db)
            report = evaluate_series(obs, as_of_date=parsed_as_of)
        except (DryRunError, ValueError) as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(1) from exc
    if write_artifact:
        saved = save_eval_artifact(report)
        typer.echo(f"Saved evaluation artifact: {saved}", err=True)
    if as_json:
        typer.echo(json.dumps(report.to_dict(), indent=2))
    else:
        typer.echo(format_eval_report(report))


if __name__ == "__main__":
    cli()
