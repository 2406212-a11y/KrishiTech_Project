# KrishiTech

**AI-Powered Crop Lifecycle & Market Intelligence Platform** — a farmer-centred platform that helps farmers manage their crop lifecycle, understand market conditions and connect with buyers, on the web and on WhatsApp.

> **Status: Phase 2 (foundation) complete — 8 Dec 2026.** Phase 1 design (revision 2.1) is approved and remains the implementation reference.
> Built and tested locally: backend foundation, database migrations, authentication and role permissions, and the frontend design system with sign-in and registration. **Not yet done:** deployment to Render/Vercel and a connection test against Neon (no credentials have been provided; see the verification log).

PLAN → SOW → MONITOR → GROW → FIND BUYERS → HARVEST → COMPARE PRICES → SELL

## Users

| Role | Core jobs |
|---|---|
| **Farmer** (primary) | Farms and plots, crop cycles, progress updates with photos, tasks and reminders, weather, soil sensors, mandi prices, harvest windows, publishing upcoming supply, answering buyer enquiries and offers, harvest and produce lots, AI assistant, WhatsApp |
| **Buyer** | Verified business profile, procurement requirements, discovering upcoming crops, explainable matches, enquiries, offers and counter-offers, orders, mandi benchmarks, AI assistant |
| **Admin** | Users, buyer verification, crop and market reference data, data imports and sync, procurement and crop monitoring, sensors, news, reports, audit log |

Initial focus: **Goa, Maharashtra and Karnataka**; designed so other Indian states can be added as data.

## Phase 1 documents

| Document | What it covers |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System architecture, modules and dependencies, key decisions, auth and permissions, notifications and jobs, storage, security, deployment, folder structure, testing |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | All entities with keys, constraints and indexes; ER diagrams in [docs/erd](docs/erd) |
| [API_SPECIFICATION.md](API_SPECIFICATION.md) | REST endpoints by module, roles, conventions, example payloads |
| [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md) | Visual identity, tokens, motion, components, role navigation, screen layouts |
| [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) | WhatsApp, AGMARKNET import, data.gov.in, weather, AI/RAG, news, TTS, IoT, external services and credentials |
| [docs/WORKFLOWS.md](docs/WORKFLOWS.md) | State machines and rules: crop lifecycles, harvest events → lots → allocations → orders, procurement, password reset, import review |
| [docs/RISKS_AND_ASSUMPTIONS.md](docs/RISKS_AND_ASSUMPTIONS.md) | Assumptions, risks, trade-offs, decisions needed |
| [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) | Phases 2–9, module status, acceptance tests, what the team supplies |
| [.env.example](.env.example) | Every configuration variable planned |
| [docs/design/screens](docs/design/screens) | Source of the screen designs (design canvas artboards) |
| [docs/design/png](docs/design/png) · [docs/design/standalone](docs/design/standalone) | The same screens as PNG images and standalone HTML pages, viewable without the canvas tool |

## Stack

Next.js · TypeScript · Tailwind CSS · shadcn/ui · Framer Motion · Recharts · React Hook Form + Zod — Python 3.12 · FastAPI · SQLAlchemy · Alembic · Pydantic — Neon PostgreSQL + pgvector — Cloudflare R2 — Meta WhatsApp Cloud API — data.gov.in — Open-Meteo — Anthropic Claude — Voyage AI — Sarvam TTS. Hosting: Vercel (frontend), Render (backend). Details and trade-offs in [ARCHITECTURE.md](ARCHITECTURE.md).

## Repository layout

```
backend/    FastAPI modular monolith (Python 3.12) — app/, alembic/, seeds/, tests/
frontend/   Next.js 15.5 app — src/app (public, farmer, buyer, admin), src/components (ui, kt, layout), e2e/
docs/       integration notes, workflows, risks, ER diagrams, design sources
infra/      render.yaml (Render Blueprint)
.github/    CI (lint, types, migrations, tests, e2e, gitleaks, audit) and the scheduled-jobs workflow
scripts/    check_database.py (connection check for Neon or local PostgreSQL)
```

## Run locally (tested on Ubuntu 24.04, Python 3.12.3, Node 22, PostgreSQL 16)

```bash
# 1. Database: any PostgreSQL 16 you control (local or a Neon dev branch)
createdb krishitech_dev

# 2. Backend
cd backend
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp ../.env.example .env            # set DATABASE_URL (and DATABASE_DIRECT_URL for Neon)
.venv/bin/python ../scripts/check_database.py        # prints host, SSL, migration state — never the password
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli seed-reference            # states, districts, units, 20 crops
.venv/bin/python -m app.cli create-admin --email you@example.com --name "Your Name"   # prompts for a password
.venv/bin/uvicorn app.main:app --reload --port 8000  # API docs: http://localhost:8000/api/v1/docs

# 3. Frontend (second terminal)
cd frontend && npm install && npm run dev            # http://localhost:3000

# Tests
cd backend && .venv/bin/pytest                        # uses TEST_DATABASE_URL (local, disposable; refuses Neon)
cd frontend && npm test && npm run build && npm run e2e
```

Deployment, external API and WhatsApp setup guides are written only after the steps have been run for real.

## Data honesty rules (apply to every phase)

- Prices show their market, reporting date, unit and source; daily reported prices are never called "live".
- Expected harvests and quantities are labelled estimates and never treated as stock; stock exists only as produce lots created by recorded harvest events.
- Suspicious market rows are flagged or quarantined with their raw values, never silently dropped or deleted.
- Forecasts appear only for series that pass the documented forecast gate.
- Raw sensor values are never shown as calibrated moisture percentages.
- Simulated or demo data is always labelled.
- Crop disease detection is **not** part of KrishiTech.

## Verification log

| Item | Verified? | Date | Evidence |
|---|---|---|---|
| Meta webhook verification (team test app) | Yes (GET verification only) | 2 Dec 2026 | Backend log `GET /api/v1/webhooks/whatsapp → 200` on the team's machine |
| data.gov.in API | No — not reachable from the design environment; access may need to be requested (reported by the Phase 1 reviewer) | 7–8 Dec 2026 | Connection reset by proxy; resource page blocked to automated fetch; treated as an external dependency (`DATAGOV_MODE=off`) until the Phase 5 verification script passes |
| WhatsApp Graph API version | Not chosen | — | Set and tested at the start of Phase 8 |
| Third-party plan limits (Neon, Render, R2, Open-Meteo, Meta pricing, Anthropic, Voyage, Sarvam) | Documentation checked | 6–7 Dec 2026 | Links in [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) |
| Backend: migrations upgrade → `alembic check` → downgrade → upgrade | Yes (local PostgreSQL 16.15) | 8 Dec 2026 | `tests/test_migrations.py`; CI runs `alembic upgrade head && alembic check` |
| Backend tests (auth, permissions, migrations, config, providers, jobs) | Yes — 66 passed, 88% line coverage | 8 Dec 2026 | `pytest` on local PostgreSQL 16.15 |
| Frontend unit tests, lint, type-check, production build | Yes — 12 passed; build OK | 8 Dec 2026 | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` |
| End-to-end (fresh DB → FastAPI → Next.js production build) | Yes — 8 passed (desktop + phone) | 8 Dec 2026 | `npm run e2e` |
| Dependency audit (frontend production deps) | 0 known vulnerabilities | 8 Dec 2026 | `npm audit --omit=dev` |
| Secret scan | No leaks (test-only passwords allow-listed) | 8 Dec 2026 | gitleaks 8.21.2 over full history |
| Neon PostgreSQL connection | **No — not tested** (no credentials provided) | — | Run `scripts/check_database.py` with the team's Neon URLs; then `alembic upgrade head` |
| GitHub Actions CI | **Not run yet** (workflow written and YAML-validated; no remote repository connected) | — | Runs on the first push |
| Render / Vercel deployment and health check | **Not done** (no accounts connected) | — | `infra/render.yaml`; Vercel project with root `frontend/` and `BACKEND_ORIGIN` |
