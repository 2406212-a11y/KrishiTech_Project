# KrishiTech — Development Roadmap

Status: Phase 1 complete, **awaiting approval**. Phases are ordered by dependency. Each phase ends with a Git checkpoint (`phase-N` tag) and passes its exit tests before the next begins.

---

## 1. Module status

Statuses: **Designed** (Phase 1 design only) · In progress · Implemented (code + tests) · Verified (acceptance workflow passes) · Blocked (with reason). Nothing is marked Implemented because a screen renders.

| Module | Priority | Phase | Status | Notes |
|---|---|---|---|---|
| Authentication, sessions, roles, admin provisioning | P0 | 2 | Designed | |
| Reference data (geography, crops, units, commodities) | P0 | 2–3 | Designed | 20 crops seeded |
| Farmer, Buyer, Admin dashboards and layouts | P0 | 2–4 | Designed | Initial designs on the canvas |
| Farms and plots | P0 | 3 | Designed | |
| Crop cycles, progress updates, harvest estimates | P0 | 3 | Designed | Calendars need cited sources |
| Tasks and reminders | P0 | 3 | Designed | WhatsApp reminders arrive in Phase 8 |
| Buyer profiles and verification | P0 | 4 | Designed | |
| Procurement requirements, availability, matching | P0 | 4 | Designed | Deterministic, explainable |
| Enquiries, offers, counter-offers, orders | P0 | 4 | Designed | |
| Harvest confirmation, produce lots, allocation | P0 | 4 | Designed | |
| Historical import (AGMARKNET / cleaned files) | P0 | 5 | Designed | Needs team's files |
| data.gov.in latest prices | P0 | 5 | Designed — **API unverified** | Verification script first |
| Price intelligence (trends, compare, alerts, offer vs mandi) | P0 | 5 | Designed | |
| Notifications (in-app) | P0 | 2–4 | Designed | |
| WhatsApp core architecture (adapter, mapping, mock) | P0 | 2 (boundary) + 8 | Designed | Live sending needs Meta credentials |
| Responsive design | P0 | all | Designed | Farmer mobile-first |
| Weather | P1 | 6 | Designed | |
| IoT sensors (ingestion, calibration, simulator) | P1 | 6 | Designed | Hardware optional; simulator labelled |
| AI assistant + RAG + tools | P1 | 7 | Designed | Needs Anthropic and Voyage keys |
| News intelligence | P1 | 7 | Designed | |
| Text-to-speech | P1 | 8 | Designed | Konkani voice unavailable (R10) |
| Price forecasting | P2 | 5–7 | Designed | Only for series passing the gate |
| Extended languages (kok, mr, hi) | P2 | after 9 | Designed (i18n-ready) | |
| Advanced demand/supply analytics | P2 | after 9 | Not designed in detail | |
| Crop disease detection | — | — | **Excluded by specification** | Photos are progress records only |
| Payments, escrow, auctions, logistics | — | — | Deferred by specification | |

---

## 2. Phases

Relative effort: S (small) · M · L · XL. No calendar dates are set.

### Phase 1 — Architecture and UI design ✅ (this package)
Deliverables: ARCHITECTURE.md, DATABASE_SCHEMA.md + ER diagrams, API_SPECIFICATION.md, UI_DESIGN_SYSTEM.md + design canvas, docs/INTEGRATIONS.md, docs/RISKS_AND_ASSUMPTIONS.md, this roadmap, README.md, .env.example.
Exit: **your approval**, plus decisions in RISKS §4.

### Phase 2 — Foundation (L)
- Monorepo scaffolding: `backend/` (FastAPI, SQLAlchemy, Alembic, pytest, ruff, mypy) and `frontend/` (Next.js, Tailwind, shadcn/ui themed with KrishiTech tokens, Framer Motion, Recharts, RHF + Zod, next-intl, Playwright, Vitest).
- Neon dev database (pooled + direct URLs); local PostgreSQL via Docker for tests.
- Migrations for identity, reference, media, notifications, audit, job runs.
- Server-side sessions, CSRF, registration (farmer/buyer), admin CLI + invites, role guards, ownership helper.
- Role shells (sidebar, top bar, farmer bottom nav), page transitions, skeleton/empty/error components, toasts.
- Provider adapter framework with mock implementations (WhatsApp, weather, data.gov.in, LLM, embeddings, TTS, storage).
- CI: lint, type-check, tests, `alembic check`, gitleaks, build. Render + Vercel preview deployment.
Exit tests: register farmer and buyer; login/logout; admin cannot be self-registered; permission matrix tests; frontend builds; deployment health check green.

### Phase 3 — Farmer workflows (L)
- Farms, plots (area units, location precision), crop cycles (3-step guided form), progress updates with photos (R2 upload, EXIF stripped), history preserved, reported vs estimated stage, harvest estimates with history, tasks (calendar-generated, farmer-created, overdue), crop calendars admin with sources, farmer dashboard.
Prerequisite: R2 bucket; at least one cited calendar per demo crop (team to supply sources).
Exit tests: **Farmer workflow** (register → farm → plot → crop cycle → updates) minus prices/availability; mobile Playwright run.

### Phase 4 — B2B procurement (XL)
- Buyer registration + verification (documents, admin queue), requirements, farmer availability with visibility controls, matching engine with factor explanations, enquiries, offers, counter-offers, acceptance → orders, harvest confirmation → produce lots, allocation, order tracking, in-app notifications for every step.
Exit tests: **Buyer workflow**, **Procurement workflow**, farmer "publish availability" step of the Farmer workflow; concurrency tests on lot allocation and offer acceptance.

### Phase 5 — Market intelligence (L)
- Run `scripts/verify_datagov.py` on a normal network; commit the report; adjust the client to verified fields.
- Import pipeline (profile → review → commit), alias/unit confirmation, provenance, conflicts, rejection CSVs; daily sync job; price pages (latest, series, compare, coverage), alerts, offer-vs-mandi, selling estimate; forecast gate + training for eligible series.
Prerequisite: team's AGMARKNET files; data.gov.in API key.
Exit tests: **Market workflow** (re-import creates no duplicates; overlapping API rows add provenance only; UI shows reported dates and sources); offer shows mandi reference.

### Phase 6 — Weather and IoT (M)
- Open-Meteo integration with grid cache, crop-stage advisory rules, weather alerts → tasks/notifications.
- Sensor registration, token rotation, ingestion endpoint, calibration records, charts (raw vs calibrated), offline alerts, simulator.
Exit tests: ingestion idempotency; uncalibrated moisture never shown as %; simulated readings labelled; weather source/time shown.

### Phase 7 — AI and news (L)
- Assistant service (Claude Haiku 5.5), role tool registry, pending actions with confirmation, streaming UI with citations; knowledge ingestion (chunk, embed with voyage-4-lite, pgvector HNSW), hybrid retrieval; news ingestion, dedupe, insight extraction, news UI.
Prerequisite: Anthropic + Voyage keys (cost approval); curated knowledge documents with licences.
Exit tests: **AI workflow** (authorised retrieval; refuses other users' data; prompt-injection documents ignored); 60-question evaluation passes.

### Phase 8 — WhatsApp and voice (L)
- Meta Cloud API sender + webhook processor, link-code verification, consent, command router and guided flows, photo handling, status tracking, retries, templates submitted, notification channel switch; TTS (web Speech API + Sarvam for WhatsApp audio).
Prerequisite: Meta app credentials (permanent token), approved templates, Sarvam key (cost approval).
Exit tests: **WhatsApp workflow** (verified farmer asks, gets authorised data, submits a progress update, sees it on the web); unverified number gets no data; duplicate webhook ignored; offer on web → WhatsApp notification → farmer reply updates the same offer.

### Phase 9 — Integration, testing and delivery (L)
- Full Playwright suite for all seven acceptance workflows (desktop + mobile), axe accessibility checks, security review (permission matrix, rate limits, headers, secrets scan, dependency audit), performance pass (query plans, indexes, caching), backup + restore drill, production deployment, keep-warm, demo seed data (labelled), documentation: API reference, setup, deployment, external API configuration, WhatsApp setup, known limitations, outstanding work.
Exit: all acceptance workflows pass against the deployed environment; README "Verified" table updated with dates.

---

## 3. Dependency graph

```mermaid
flowchart LR
  P1[1 Design] --> P2[2 Foundation]
  P2 --> P3[3 Farmer workflows]
  P3 --> P4[4 Procurement]
  P2 --> P5[5 Market intelligence]
  P4 --> P5
  P3 --> P6[6 Weather + IoT]
  P4 --> P7[7 AI + news]
  P5 --> P7
  P6 --> P7
  P4 --> P8[8 WhatsApp + voice]
  P5 --> P8
  P7 --> P8
  P8 --> P9[9 Integration + delivery]
  P6 --> P9
```

Critical path: 2 → 3 → 4 → 5 → 7 → 8 → 9. Phase 6 can run alongside 5. The data.gov.in verification can run as soon as an API key exists, independent of other work.

---

## 4. Mandatory acceptance tests → phase

| Acceptance workflow (spec §23) | Automated where | First passes in |
|---|---|---|
| Farmer: register → farm → plot → crop cycle → updates → market prices → publish availability | pytest workflow + Playwright (mobile) | Phase 5 (all steps) |
| Buyer: register → verification → requirement → suitable matches | pytest + Playwright | Phase 4 |
| Procurement: offer → accept/counter → harvest confirmed → order tracked | pytest + Playwright | Phase 4 |
| WhatsApp: verified farmer message → authorised response → update → visible on web | pytest via mock adapter; manual check on real number | Phase 8 |
| AI: authorised retrieval; refuses another user's private data | pytest evaluation suite | Phase 7 |
| Market: import without duplicates; API latest records; correct dates and sources in UI | pytest + Playwright | Phase 5 |
| Admin: manage users, verify buyers, monitor crop/procurement activity, review imports | pytest + Playwright | Phase 5 |

---

## 5. What the team supplies (and when)

| Item | Needed by | From |
|---|---|---|
| Approval of Phase 1 and cost decisions | Phase 2 start | Niraj / team / professor |
| Neon project, Render, Vercel, GitHub access | Phase 2 | Team account owner |
| Cited crop calendars / variety durations for demo crops | Phase 3 | Team (agronomy research) |
| Cloudflare R2 bucket | Phase 3 | Team account owner |
| AGMARKNET historical files (Goa, Maharashtra, Karnataka) | Phase 5 | Niraj / data team |
| data.gov.in API key | Phase 5 | Team |
| Sensor hardware and soil samples for calibration (optional) | Phase 6 | Omkar, Rohit |
| Anthropic and Voyage API keys; knowledge documents | Phase 7 | Team |
| Meta app credentials and template approval | Phase 8 | Team (Meta app already exists) |
