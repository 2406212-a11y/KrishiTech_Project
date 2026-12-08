"""Operator CLI.  Usage (from backend/):  .venv/bin/python -m app.cli --help

create-admin    first admin (no public route can create admins)
invite-admin    single-use admin invite link (48 h)
seed-reference  idempotent reference data from seeds/*.json
"""

from __future__ import annotations

import getpass
import os

import typer

import app.models_registry  # noqa: F401
from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.modules.identity import service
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


if __name__ == "__main__":
    cli()
