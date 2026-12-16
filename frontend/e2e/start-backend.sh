#!/usr/bin/env bash
# Starts the API for end-to-end tests on a fresh local database (never Neon).
set -euo pipefail
cd "$(dirname "$0")/../../backend"
export DATABASE_URL="${E2E_DATABASE_URL:-postgresql+psycopg://kt:kt_local_only@localhost:5432/kt_e2e}"
case "$DATABASE_URL" in *neon.tech*) echo "refusing to use Neon for e2e" >&2; exit 1;; esac
export APP_ENV=test EMAIL_MODE=console CORS_ORIGINS=http://localhost:3000 APP_BASE_URL=http://localhost:3000 REGISTER_LIMIT_IP_PER_HOUR=1000
DB_NAME="${DATABASE_URL##*/}"
ADMIN_URL="${DATABASE_URL%/*}/postgres"
.venv/bin/python - "$ADMIN_URL" "$DB_NAME" <<'PY'
import sys
from sqlalchemy import create_engine, text
url, name = sys.argv[1], sys.argv[2]
eng = create_engine(url, isolation_level="AUTOCOMMIT")
with eng.connect() as c:
    c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    c.execute(text(f'CREATE DATABASE "{name}"'))
PY
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli seed-reference
KT_ADMIN_PASSWORD='Konkan-Server-2027' .venv/bin/python -m app.cli create-admin --email e2e-admin@krishitech.local --name "E2E Admin"
exec .venv/bin/uvicorn app.main:app --port 8000
