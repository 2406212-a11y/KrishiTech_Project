# KrishiTech

**AI-Powered Crop Lifecycle & Market Intelligence Platform** — a farmer-centred platform that helps farmers manage their crop lifecycle, understand market conditions and connect with buyers, on the web and on WhatsApp.

> **Status: Phase 1 (architecture and UI design), revision 2 (8 Dec 2026) — awaiting approval.**
> This repository currently contains design documents only. No application code has been written, and no feature, integration or deployment has been tested yet.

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

## Planned stack

Next.js · TypeScript · Tailwind CSS · shadcn/ui · Framer Motion · Recharts · React Hook Form + Zod — Python 3.12 · FastAPI · SQLAlchemy · Alembic · Pydantic — Neon PostgreSQL + pgvector — Cloudflare R2 — Meta WhatsApp Cloud API — data.gov.in — Open-Meteo — Anthropic Claude — Voyage AI — Sarvam TTS. Hosting: Vercel (frontend), Render (backend). Details and trade-offs in [ARCHITECTURE.md](ARCHITECTURE.md).

## Planned repository layout

```
backend/    FastAPI modular monolith (Phase 2)
frontend/   Next.js app (Phase 2)
docs/       integration notes, risks, ER diagrams, design sources
infra/      Render and GitHub Actions configuration (Phase 2)
scripts/    verification and developer scripts (Phase 2/5)
```

Setup, deployment, external API configuration and WhatsApp setup guides will be written as each phase is built, and only after the steps have been run.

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
| Application code, tests, deployment | Not started | — | Phase 2 onwards |
