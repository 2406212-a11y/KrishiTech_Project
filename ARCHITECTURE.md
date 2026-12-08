# KrishiTech — System Architecture

**KrishiTech: AI-Powered Crop Lifecycle & Market Intelligence Platform**
Status: **Phase 1 design, revision 2 (8 Dec 2026) — awaiting approval. No application code exists yet.**
Last updated: 7 December 2026

This document is the reference for how KrishiTech is built. Companion documents:

| Document | Contents |
|---|---|
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Entities, relationships, constraints, indexes, ER diagrams |
| [API_SPECIFICATION.md](API_SPECIFICATION.md) | REST endpoints, roles, request/response rules |
| [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md) | Visual identity, tokens, components, motion, role navigation, screen layouts |
| [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) | WhatsApp, AGMARKNET import, data.gov.in, weather, AI/RAG, news, TTS, IoT, storage, credentials |
| [docs/RISKS_AND_ASSUMPTIONS.md](docs/RISKS_AND_ASSUMPTIONS.md) | Assumptions, risks, trade-offs, open questions |
| [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) | Phases, entry/exit criteria, module status, acceptance tests |

---

## 1. What was reviewed before designing

Only material actually present in the working environment was inspected. [Inventory taken 7 Dec 2026.]

| Material | Available? | What was taken from it |
|---|---|---|
| Earlier KrishiTech builds (`krishitech-*.zip`, latest `krishitech-qa-audit.zip`, 304 files) | Yes | Reference only: provider-adapter pattern, WhatsApp signature/dedupe logic, data-honesty rules (`is_simulated`, stale flags), forecasting backtest approach. Its domain (post-harvest allocation) is **not** reused; no code is copied. |
| Independent product review (Claude Docs, 6 Dec 2026) | Yes | Price provenance rules, forecast gate, raw-vs-calibrated sensor rule, CropCycle-centred model, role mapping, security findings. |
| Team product plan (`KrishiTech_PreBuild_Product_Review_and_Project_Plan_No_Deadline.docx`) | Yes | Farm → Plot → CropCycle chain, buyer pre-harvest workflow, AI tool boundaries. |
| Historical mandi file (`krishlal_historical_all_states_all_commodities_2022-12-01_to_2026-12-01.csv`, 367 MB) and Niraj's cleaned outputs (`cleaned_mandi_data.parquet`, quality report, dictionary) | Yes | Import adapter requirements: three source-ID formats, `Qui` vs `Quintal` units, all-zero placeholder rows, duplicate copies, no arrivals/variety/grade columns, 192-day gap (23 Apr–31 Oct 2026). |
| Team's own `KrishiTech_Project.zip` (with `legacy_prototype/`, TTS work) | **No** | Not inspected. TTS work reported by Vaishnav is unverified; see Risks. |
| New AGMARKNET files being collected by the team for Goa, Maharashtra, Karnataka | **No** (not yet supplied) | Import is designed to profile any supplied file before committing it. |
| IoT spreadsheet (`IoT_Soil_Monitoring_Project_Plan-v2.xlsx`) | **No** | Hardware assumptions come from the specification only. |

---

## 2. Architecture at a glance

KrishiTech is a **modular monolith**: one Next.js web app, one FastAPI backend, one PostgreSQL database. WhatsApp, the web app and scheduled jobs all call the **same service layer**, so there is one source of truth.

```mermaid
flowchart LR
  subgraph Clients
    F[Farmer browser / phone]
    B[Buyer browser]
    A[Admin browser]
    W[Farmer on WhatsApp]
    D[ESP32 soil sensor]
  end

  subgraph Vercel
    N[Next.js app<br/>UI + /api proxy]
  end

  subgraph Render["Render (backend)"]
    API[FastAPI<br/>routers]
    SVC[Service layer<br/>business rules + permissions]
    WH[WhatsApp webhook]
    IOT[Sensor ingestion]
    JOB[Job endpoints<br/>/api/v1/internal/jobs/*]
  end

  subgraph Data
    PG[(Neon PostgreSQL<br/>+ pgvector)]
    R2[(Cloudflare R2<br/>photos, documents, imports)]
  end

  subgraph External
    META[Meta WhatsApp Cloud API]
    DG[data.gov.in API]
    OM[Open-Meteo]
    LLM[Anthropic Claude]
    VOY[Voyage AI embeddings]
    TTS[Sarvam Bulbul TTS]
    NEWS[GNews + RSS]
  end

  GHA[GitHub Actions cron] --> JOB
  F & B & A --> N --> API
  W --> META --> WH
  D --> IOT
  API & WH & IOT & JOB --> SVC
  SVC --> PG
  SVC --> R2
  SVC --> META
  SVC --> DG & OM & LLM & VOY & TTS & NEWS
```

### Request paths

- **Browser → Next.js → `/api/*` rewrite → FastAPI.** The browser only ever talks to the Next.js domain, so session cookies are first-party (no third-party-cookie problems in Safari or Chrome).
- **WhatsApp → Meta → `POST /api/v1/webhooks/whatsapp`.** Signature-verified, stored, acknowledged within milliseconds, processed asynchronously.
- **Sensor → `POST /api/v1/iot/readings`.** Per-device bearer token, batched readings, idempotent.
- **Scheduler → `POST /api/v1/internal/jobs/{job}`.** GitHub Actions cron calls job endpoints with a shared secret (reminders, data.gov.in sync, weather refresh, news, outbound retries, match refresh).
- **Health → `GET /api/v1/health` and `/api/v1/health/ready`.** Every backend route, without exception, sits under `/api/v1`; [API_SPECIFICATION.md §16](API_SPECIFICATION.md#16-system-endpoints) lists the full paths.

---

## 3. Module map and dependencies

Modules live inside one backend package (`app/modules/<module>`). Each owns its models, schemas, services and routers. Modules call each other **only through service functions**, never through another module's tables.

| Module | Owns | Depends on |
|---|---|---|
| `identity` | users, sessions, roles, invites, profiles, buyer verification, audit log | — |
| `reference` | states, districts, markets, crops, varieties, commodities, units, calendars | identity (admin) |
| `farms` | farms, plots | identity, reference |
| `crops` | crop cycles (annual and perennial lifecycles), progress updates, tasks, harvest estimates, **harvest events**, stage estimation | farms, reference, media, notifications |
| `procurement` | requirements, availability, matches, enquiries, offers, counter-offers, orders, order change requests, produce lots (created via harvest events), allocations | crops, identity, reference, market (benchmarks), notifications |
| `market` | price records, provenance, imports, quarantine, import rules, sync runs, alerts, forecasts | reference, media (import files), notifications |
| `weather` | weather snapshots, crop-aware weather alerts | farms, crops, reference (advisory rules), notifications |
| `iot` | devices, readings, calibrations, sensor alerts | farms, notifications |
| `news` | sources, articles, insights | reference, ai (extraction) |
| `ai` | conversations, messages, knowledge documents/chunks, tools, pending actions | **every module's read services** (through permission-checked tools) |
| `whatsapp` | account mappings, link codes, webhook events, messages, templates | identity, ai, crops, market, procurement, notifications |
| `notifications` | notifications, deliveries, outbox | identity, whatsapp (channel), tts |
| `media` | media assets (R2 objects) | identity |
| `tts` | speech synthesis cache | media |
| `analytics` | admin metrics, reports (read-only queries) | all (read) |

**Build-order consequence:** identity → reference → farms → crops → procurement → market → weather/iot → ai/news → whatsapp/tts. WhatsApp is designed now (Phase 1) and its adapter boundary is built in Phase 2, because notifications from procurement (Phase 4) must already flow through the channel abstraction.

---

## 4. Key decisions

Each decision lists the main alternative rejected and why. Verified facts carry their source; see [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) for links.

| # | Decision | Chosen | Rejected and why |
|---|---|---|---|
| D1 | Architecture style | Modular monolith (Next.js + FastAPI + PostgreSQL) | Microservices: no scaling need, more ops for a 5-person team. |
| D2 | Frontend | Next.js **15.5** (App Router; actively patched line — 16.x adopted later as a planned upgrade), TypeScript, Tailwind CSS 4, shadcn/ui-style components (Radix + cva, written in-repo), Framer Motion, Recharts 3, React Hook Form + Zod 4, lucide-react, next-intl 4, self-hosted Inter. TanStack Query is added in Phase 3 when list/detail data pages arrive (Phase 2 uses a small typed fetch client and an auth context) | Plain React SPA: weaker routing, no server components, harder i18n. |
| D3 | Backend | **Python 3.12** (pinned on Render, in CI and in `pyproject.toml`), FastAPI, SQLAlchemy 2 (sync, psycopg 3), Alembic, Pydantic v2. Primary keys are **UUIDv4** from the standard library `uuid.uuid4()`, with `gen_random_uuid()` as the database default | Async SQLAlchemy: more complexity, little benefit at this load. UUIDv7: `uuid.uuid7()` exists only from Python 3.14 and would need a third-party package on 3.12; the index-locality gain is negligible at this data size. |
| D4 | Database | Neon PostgreSQL 16+, pooled URL for the app, direct URL for Alembic, `pgvector` for RAG | Separate vector DB (Pinecone etc.): unnecessary at this corpus size; adds a service and a cost. |
| D5 | Authentication | **Server-side sessions**: random 256-bit token in an `httpOnly`, `Secure`, `SameSite=Lax` cookie; SHA-256 hash stored in `user_session`; argon2id passwords; CSRF double-submit token | JWT in browser storage (earlier build): cannot be revoked, exposed to XSS. Third-party auth (Clerk/Auth0): extra cost and vendor lock for phone-first farmers. |
| D6 | Roles | Exactly three roles: `farmer`, `buyer`, `admin`. Public registration offers only Farmer or Buyer. Admins are created by CLI or single-use admin invitation. | Self-selected admin role: forbidden by spec. Aggregator role (earlier build): dropped. |
| D7 | Object storage | Cloudflare R2 (S3 API; free 10 GB-month, 1M Class A, 10M Class B ops, free egress — [R2 pricing](https://developers.cloudflare.com/r2/pricing)) with presigned uploads; local filesystem adapter in development | Storing images in PostgreSQL: bloats the 1 GB Neon free storage. |
| D8 | Hosting | Frontend on **Vercel**; backend on **Render** web service; DB on Neon | Single host for both: Next.js is best served on Vercel; FastAPI needs a long-running Python process. |
| D9 | Scheduled work | **GitHub Actions cron → authenticated `/api/v1/internal/jobs/*` endpoints**; idempotent jobs; every run logged in `job_run` | In-process APScheduler: duplicates with several workers and stops when Render's free instance sleeps. Render cron jobs: paid. |
| D10 | LLM | Anthropic **Claude Haiku 5.5** for assistant, extraction and summaries ($0.10 / $0.50 per million input/output tokens for prompts ≤100k tokens — [pricing](https://platform.claude.com/en/docs/about-claude/pricing)); provider interface allows swapping | Training/fine-tuning a model: out of scope and forbidden by spec. |
| D11 | Embeddings | **Voyage AI `voyage-4-lite`** (200M free tokens per account, then $0.02 / M tokens — [pricing](https://docs.voyageai.com/docs/pricing)); vectors in pgvector | Local sentence-transformers: too much RAM for a free backend instance. |
| D12 | Weather | **Open-Meteo** (no key; free for non-commercial use, <10,000 calls/day; CC BY 4.0 attribution — [terms](https://open-meteo.com/en/terms)) | Paid APIs: unnecessary for an academic, non-commercial deployment. |
| D13 | Text-to-speech | Web: browser **Web Speech API** (free, device voices). WhatsApp voice replies: **Sarvam Bulbul** (supports en-IN, hi-IN, mr-IN, kn-IN; Opus output; 2,500 chars per request — [docs](https://docs.sarvam.ai/api/getting-started/models/bulbul)). **Konkani is not supported by Bulbul**; see Risks. | Google Cloud TTS: needs a GCP billing account; no Konkani either. |
| D14 | WhatsApp | Official Meta Cloud API; mock adapter for development; account linking by **inbound "LINK <code>" message** (proves possession of the WhatsApp number without paid authentication templates) | Twilio sandbox: forbidden as final architecture. OTP via authentication templates: charged per message. |
| D15 | Matching | Deterministic, explainable factor scoring (no ML) with versioned weights | Black-box ML score: no training data; not explainable. |
| D16 | Forecasting | Statistical baselines + regularised regression per commodity-market series, shown **only** when a series passes the forecast gate | Deep models: insufficient data per series. |
| D17 | Market data identity | One `price_observation` per (market, commodity, variety, grade, unit, date) with **many provenance rows** — overlapping AGMARKNET and data.gov.in reports are not double-counted | Separate tables per source: double counting and conflicting charts. |
| D18 | i18n | `next-intl` with English messages now; locale files for `kok`, `mr`, `hi` added later; Noto Sans Devanagari in the font stack | Hard-coded strings: blocks localisation. |
| D19 | Harvest model | **HarvestEvent** between CropCycle and ProduceLot; the cycle's `lifecycle_type` (`annual_single_harvest` · `annual_multi_harvest` · `perennial`), chosen per cycle from configurable crop defaults, decides how a cycle ends; quantities totalled only in normalised base units of one kind; perennials end only when retired; order status follows allocations only ([WORKFLOWS](docs/WORKFLOWS.md)) | One "confirm harvest" per cycle: cannot represent repeated pickings (tomato, okra) or yearly harvests (mango, coconut), and wrongly moved orders on harvest. |
| D20 | Suspicious market data | **Flag or quarantine, never auto-reject or delete**; raw rows and provenance kept; automatic rejection only under an approved, documented, source-specific `import_rule` | Rejecting all-zero or odd rows on import: loses evidence and can hide a parsing bug. |
| D21 | data.gov.in | Treated as an **external dependency**: configurable adapter (`DATAGOV_MODE=off\|mock\|live`, resource ID in settings); historical AGMARKNET/krishlal import and manual daily upload work without it | Making the live API a prerequisite: access may need to be requested and has not been tested from this project. |

---

## 5. Authentication, authorisation and permissions

### Sessions

1. `POST /api/v1/auth/login` verifies argon2id hash → creates `user_session` (token hash, expires 7 days, sliding renewal, IP + user agent) → sets `kt_session` (httpOnly, Secure, SameSite=Lax, Path=/) and `kt_csrf` (readable) cookies.
2. Every state-changing request must send `X-CSRF-Token` equal to `kt_csrf`.
3. Logout and password change revoke sessions. Admin can revoke any user's sessions.
5. **Forgotten password:** `POST /api/v1/auth/password/forgot` always answers 202 with the same body; a single-use reset token (hash only, 30 min email link / 10 min WhatsApp code / 24 h admin link) is sent through the first configured channel; `POST /api/v1/auth/password/reset` sets the new password and revokes every session. Flow and limits: [docs/WORKFLOWS.md](docs/WORKFLOWS.md#5-forgotten-password-and-reset).
4. Login rate limit: 5 failures per identifier per 15 minutes, 20 per IP per 15 minutes. Unsafe requests with an `Origin` outside `CORS_ORIGINS`/`APP_BASE_URL` are rejected. Behind Render/Vercel, `TRUST_PROXY_HEADERS=true` makes rate limits and audit use the first `X-Forwarded-For` address.

### Registration

| Path | Who | Result |
|---|---|---|
| `/register/farmer` | Anyone | `farmer` account, active immediately; phone required, email optional |
| `/register/buyer` | Anyone | `buyer` account + `buyer_profile` with `verification_status = unsubmitted` (→ `pending` when documents are submitted); can browse but cannot send enquiries/offers until an admin verifies |
| `python -m app.cli create-admin` | Server operator | First admin |
| `/invite/{token}` | Person holding a single-use admin invite (48 h, hashed) | `admin` account |

The `role` field is **never** read from a public registration body.

### Permission model

- Route-level: `require_role("farmer")` etc.
- **Object-level ownership checks in services**, not routers: every query for farmer data is scoped `WHERE owner_id = current_user.id` unless the caller is admin or the record is explicitly shared (crop availability visibility rules).
- Buyer-visible farmer data passes through a **visibility projection** that applies the farmer's sharing settings (e.g. village hidden, only district shown).
- AI tools and WhatsApp handlers call the same permission-checked service functions with the resolved user; they never receive raw SQL access.

| Capability | Farmer | Buyer (verified) | Buyer (unverified) | Admin |
|---|---|---|---|---|
| Own farms, plots, crop cycles | CRUD | — | — | Read all |
| Publish crop availability | Yes | — | — | Moderate |
| Browse published availability | — | Yes | Yes (no contact) | Yes |
| Create procurement requirement | — | Yes | Draft only | Moderate |
| Enquiries, offers, counter-offers | Respond / counter | Create / counter | — | Read |
| Orders | Own | Own | — | All |
| Market prices, weather | Yes | Yes | Yes | Yes + manage imports |
| Sensor readings | Own plots | — | — | All + manage devices |
| AI assistant | Farmer tools | Buyer tools | Buyer tools (limited) | Admin tools |
| User management, verification, reference data | — | — | — | Yes |

---

## 6. Notifications and background work

```mermaid
flowchart LR
  E[Domain event<br/>e.g. offer created] --> NS[NotificationService.create]
  NS --> N[(notification)]
  NS --> O[(notification_delivery<br/>in_app / whatsapp)]
  O -->|immediate attempt| CH{Channel}
  CH -->|in_app| DONE[shown in bell + page]
  CH -->|whatsapp| WA[WhatsAppSender]
  WA -->|window open| FREE[free-form message]
  WA -->|window closed| TPL[approved utility template]
  WA -->|failure| RETRY[next_retry_at + backoff]
  CRON[jobs/dispatch-outbox every 10 min] --> RETRY
```

- Domain services emit notifications **inside the same database transaction** as the change (transactional outbox). Delivery happens after commit.
- WhatsApp delivery respects consent (`opted_in`), the 24-hour customer-service window and Meta's template rules.
- Retries: exponential backoff (1, 5, 30, 120 min), max 5 attempts; permanent 4xx errors stop retrying and are shown to admins.

### Scheduled jobs (GitHub Actions → `/api/v1/internal/jobs/*`)

| Job | Frequency | Purpose |
|---|---|---|
| `dispatch-outbox` | every 10 min | Send/retry pending deliveries |
| `task-reminders` | every 10 min | Create reminders for due tasks; mark overdue |
| `sync-datagov` | daily 20:30 IST + manual — **only when `DATAGOV_MODE=live`** | Pull latest reported prices for Goa, Maharashtra, Karnataka; otherwise records a `not_configured` run and the UI shows the last imported date with a stale label |
| `price-alerts` | after each sync | Evaluate user price alerts against new observations only |
| `refresh-weather` | every 3 h | Refresh forecasts for active plot locations (grid-cached) |
| `ingest-news` | every 6 h | Fetch + deduplicate + extract insights |
| `refresh-matches` | hourly | Recompute matches for changed requirements/availability |
| `sensor-health` | every 30 min | Flag devices not seen within their expected interval |
| `cleanup` | daily | Expire link codes, password-reset tokens, pending AI actions, old sessions |

Each job takes a Postgres advisory lock (no overlapping runs) and writes a `job_run` row (start, end, status, counts, error).

**Keep-warm:** Render's free instance sleeps after 15 minutes without inbound traffic and takes about a minute to wake ([Render docs](https://render.com/docs/free)). The 10-minute jobs keep it awake; 24 × 31 = 744 hours fits inside the 750 free instance-hours per month for **one** service. GitHub Actions schedules can be delayed, so an external uptime pinger (5-minute interval) is added as a second keep-warm signal. If the instance is asleep when Meta sends a webhook, the delivery fails and Meta retries it later.

---

## 7. File storage and media

- Upload flow: client asks `POST /api/v1/media/upload-url` (type, size, purpose) → backend validates and returns a presigned R2 PUT URL (5-minute expiry) → client uploads → client calls `POST /api/v1/media/{id}/complete` → backend verifies size/type, **strips EXIF location data**, creates a 1280 px web version and 320 px thumbnail, records `media_asset`.
- Allowed: JPEG, PNG, WebP (≤10 MB) for photos; PDF/JPEG/PNG (≤10 MB) for buyer verification documents; CSV/Parquet/ZIP (≤200 MB) for admin imports.
- Private by default: objects are served through short-lived presigned GET URLs issued after a permission check.
- WhatsApp photos: downloaded from Meta (URLs expire after 5 minutes; media IDs in webhooks expire after 7 days — [Meta media docs](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media)) and stored in R2 immediately.

---

## 8. Security controls (summary)

| Area | Control |
|---|---|
| Passwords | argon2id (`argon2-cffi`), min 8 chars, common-password check against the SecLists top-10k list (MIT; also catches a common word with digits/symbols appended), must not contain the user's phone number or email name |
| Sessions | Server-side, revocable, httpOnly cookies, CSRF token |
| Admin provisioning | CLI or single-use invite; no public path |
| Authorisation | Role guard + service-level ownership checks + visibility projections |
| Input validation | Pydantic (backend) and Zod (frontend) schemas; enum-constrained fields |
| Webhooks | Meta `X-Hub-Signature-256` HMAC over raw body; verify token for subscription; replay-safe via unique message IDs |
| Sensors | Per-device token (hashed), payload size limit, rate limit, idempotent readings |
| Jobs | `/api/v1/internal/jobs/*` require `Authorization: Bearer <JOBS_SECRET>`; not exposed in OpenAPI |
| Uploads | Presigned, size/type checked, EXIF stripped, private bucket |
| Rate limits | Login, registration, WhatsApp inbound per number, AI messages per user, sensor ingestion per device |
| AI | Tool whitelist per role, no model-generated SQL, retrieved text treated as data, write actions need explicit confirmation |
| Audit | `audit_log` for admin actions, verification decisions, role changes, offer/order state changes, data imports |
| Secrets | Environment variables only; `.env` git-ignored; gitleaks in CI |
| Headers | HSTS, CSP, X-Frame-Options DENY, Referrer-Policy, Permissions-Policy (set in Next.js and FastAPI) |

---

## 9. Observability

- Structured JSON logs with `request_id` (also returned in error bodies).
- `/api/v1/health` (liveness) and `/api/v1/health/ready` (DB + migrations + provider configuration).
- Admin **System** page: job runs, sync runs, import jobs, outbound delivery failures, provider status.
- Error tracking: Sentry free tier is optional (adds an account, not a cost); decided in Phase 9.

---

## 10. Repository and folder structure

```
krishitech-platform/
├── README.md  ARCHITECTURE.md  DATABASE_SCHEMA.md  API_SPECIFICATION.md
├── UI_DESIGN_SYSTEM.md  DEVELOPMENT_ROADMAP.md  .env.example
├── docs/                      # integrations, workflows, risks, ERD sources (.mmd) and renders (.svg), design (canvas, PNG, standalone HTML)
├── backend/
│   ├── pyproject.toml         # ruff, mypy, pytest config
│   ├── alembic.ini  alembic/versions/
│   ├── app/
│   │   ├── main.py            # app factory, middleware, routers
│   │   ├── core/              # config, db (sessions, pooled vs direct), security, errors, logging, pagination
│   │   ├── modules/
│   │   │   ├── identity/      # models.py schemas.py service.py router.py permissions.py
│   │   │   ├── reference/  farms/  crops/  procurement/  market/
│   │   │   ├── weather/  iot/  news/  ai/  whatsapp/  notifications/  media/  tts/  analytics/
│   │   │   ├── platform/      # audit log helper, app settings
│   │   │   └── system/        # /api/v1/health, /api/v1/health/ready
│   │   ├── integrations/      # providers.py: interfaces + labelled mocks + factory (real adapters added per phase); email/
│   │   ├── jobs/              # job registry + /api/v1/internal/jobs router
│   │   └── cli.py             # create-admin, seed, import
│   ├── seeds/                 # crops, varieties, states/districts, units (with sources)
│   └── tests/                 # unit/, api/, workflows/ (acceptance), fixtures/
├── frontend/
│   ├── package.json  next.config.ts  tailwind config  components.json (shadcn)
│   ├── messages/en.json       # i18n strings (kok/mr/hi later)
│   ├── src/
│   │   ├── app/
│   │   │   ├── (public)/      # landing, login, register/farmer, register/buyer, invite/[token]
│   │   │   ├── farmer/        # dashboard, farms, crops, tasks, prices, opportunities, offers, harvest, orders, assistant, notifications, profile
│   │   │   ├── buyer/         # dashboard, profile, discover, requirements, matches, offers, orders, prices, assistant, notifications
│   │   │   └── admin/         # dashboard, users, verification, catalogue, market-data, procurement, crop-cycles, sensors, news, knowledge, whatsapp, reports, audit, settings
│   │   ├── components/
│   │   │   ├── ui/            # shadcn primitives (generated, then themed)
│   │   │   ├── kt/            # KrishiTech components: StageTimeline, PriceCard, SourceBadge, MatchFactors, OfferThread …
│   │   │   ├── charts/        # Recharts wrappers with shared theme
│   │   │   └── layout/        # RoleShell, Sidebar, MobileBottomNav, PageHeader
│   │   ├── lib/               # api client (typed from OpenAPI), auth, formatting (INR, dates IST), units, motion
│   │   ├── hooks/  schemas/   # Zod schemas mirroring API contracts
│   │   └── styles/            # tokens.css
│   └── e2e/                   # Playwright acceptance tests
├── infra/
│   └── render.yaml            # backend service definition
├── .github/workflows/         # ci.yml, jobs-cron.yml (keep-warm.yml added at deployment if needed)
└── scripts/                   # verify_datagov.py, dev helpers
```

---

## 11. Deployment architecture and trade-offs

| Component | Service | Plan | Notes |
|---|---|---|---|
| Frontend | Vercel | Hobby (free) | Rewrites `/api/*` to the backend; Hobby is for non-commercial use — fine for an academic project. |
| Backend | Render web service | Free to start | Sleeps after 15 min idle; ~1 min cold start; 750 instance-hours/month. **Recommended upgrade before the final demo: a paid always-on instance** (cost decision needed — see Risks). |
| Database | Neon | Free | 1 GB storage per project, 100 CU-hours/month, scale-to-zero after 5 min, 6 h restore window ([Neon free plan](https://neon.com/docs/introduction/free-tier)). Separate **dev** and **prod** branches/projects. |
| Object storage | Cloudflare R2 | Free tier | 10 GB-month. |
| Scheduler | GitHub Actions | Free for public repos; included minutes for private repos | Cron can run late; jobs are idempotent. |

**Backup and recovery:** Neon free instant restore covers 6 hours only, so a **nightly `pg_dump` job** (GitHub Actions) uploads an encrypted dump to R2 with 14-day retention; a restore drill is part of Phase 9.

**Environments:** `development` (local Postgres in Docker or a Neon dev branch, mock providers), `production` (Neon prod, real providers where credentials exist). Provider mode is chosen per provider (`WHATSAPP_MODE=mock|cloud` etc.) and shown in the admin System page and in the UI wherever simulated data appears.

---

## 12. Testing strategy

| Level | Tool | Scope |
|---|---|---|
| Backend unit | pytest | Services, matching factors, unit conversion, stage estimation, forecast gate, import parsing |
| Backend API | pytest + httpx TestClient against a real PostgreSQL (Docker / CI service) | Every endpoint: auth, role, ownership, validation, pagination |
| Workflow (acceptance) | pytest scenario tests | The seven mandatory workflows in the spec, end to end through the API, including WhatsApp via the mock adapter |
| Frontend unit | Vitest + Testing Library | Components with logic (forms, price card, factor list) |
| Browser E2E | Playwright | Farmer, buyer, procurement, admin workflows on a seeded database; mobile viewport for farmer flows |
| Accessibility | axe-core in Playwright | No critical violations on key pages |
| Security | gitleaks, pip-audit, npm audit, permission matrix tests | CI |

No module is marked complete until its acceptance workflow passes (see [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md)).
