# KrishiTech — Assumptions, Risks and Trade-offs

Status: Phase 1. Review at every phase boundary.

## 1. Assumptions

| # | Assumption | How it will be confirmed |
|---|---|---|
| A1 | The platform is an academic, non-commercial deployment (affects Open-Meteo and Vercel Hobby terms). | Professor / team confirmation. |
| A2 | The team will supply AGMARKNET historical files for Goa, Maharashtra and Karnataka, in CSV or similar. | Files arrive; import profile runs. |
| A3 | A data.gov.in API key can be obtained and the daily-price resource still serves Goa, Maharashtra and Karnataka. | `scripts/verify_datagov.py` report (Phase 5). |
| A4 | The team's Meta app (already webhook-verified on 2 Dec 2026) can be reused, and a permanent System User token can be created. | Phase 8 setup. |
| A5 | English is sufficient for the first release; Konkani, Marathi and Hindi follow. | Spec §2. |
| A6 | One buyer account represents one business (no multi-user buyer teams yet). | Revisit if a pilot buyer needs several staff logins. |
| A7 | Sensor hardware may not be available; the simulator is acceptable for demos if labelled. | Spec §10. |
| A8 | Crop durations and calendars will come from cited sources (agricultural universities, ICAR, state departments). Where none is entered, the farmer's own expected duration is used. | Admin enters calendars with source in Phase 3. |
| A9 | One backend instance is enough; in-memory rate-limit counters are acceptable with a single instance. | Re-evaluate before scaling. |

## 2. Risks

| # | Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|---|
| R1 | **Goa has very little mandi price history.** Niraj's cleaned dataset has 515 Goa records; the longest Goa series is 64 days. | Goa price charts sparse; no Goa forecasts | High | Charts appear only where data exists; neighbouring Maharashtra/Karnataka markets shown as references; forecast gate suppresses unsupported forecasts. |
| R2 | **Neon free storage is 1 GB per project.** Multi-year variety-level data for three states plus embeddings may exceed it. | Imports fail or must be trimmed | Medium | Compact schema; storage estimate before each import; limit to three states; keep raw files in R2; upgrade decision (paid) if needed. |
| R3 | **Render free instance sleeps** after 15 min and needs ~1 min to wake. | Slow first page load; delayed WhatsApp replies | High on free tier | Keep-warm jobs and pinger; recommend a paid always-on instance for the final demo (approval needed). |
| R4 | data.gov.in API behaviour unverified (could not be reached from the design environment). | Phase 5 rework | Medium | Verification script before building the sync; import path works independently of the API. |
| R5 | **B2B liquidity**: few or no real buyers during the project. | Procurement workflows demonstrated only with test accounts | High | Demo data clearly labelled; acceptance tests use seeded accounts; no claims of real transactions. |
| R6 | Farmers may not update crop progress regularly. | Stale crop cycles; weak harvest estimates and matches | Medium | WhatsApp reminders, one-tap updates, "last updated" shown on every availability, stale availability auto-paused after 21 days. |
| R7 | WhatsApp template approval delays or rejections. | Business-initiated notifications blocked outside the 24-h window | Medium | Submit templates early in Phase 8; in-app notifications always work; free-form replies inside the window. |
| R8 | Unit ambiguity (`Qui` vs `Quintal`, bag-size commodities ~100× normal). | Wrong price comparisons | High if unmanaged | Units preserved; only admin-confirmed unit aliases convert; flagged rows hidden from charts by default. |
| R9 | LLM hallucination or prompt injection via retrieved documents/news. | Wrong advice, data leaks | Medium | Tools return cited data only; permission checks in services; confirmation for writes; evaluation suite in CI. |
| R10 | Konkani TTS unavailable from the chosen provider. | No Konkani voice | Certain (today) | English/Marathi/Hindi voice first; revisit Bhashini or other providers when Konkani UI is added. |
| R11 | Low-cost capacitive moisture sensors need soil-specific calibration (a 2025 study found 4.5–4.9% RMSE after calibration and 6.5–16% sensor-to-sensor variation — [Sensors 25(2):343](https://pmc.ncbi.nlm.nih.gov/articles/PMC11768944/)). | Misleading moisture % | High if uncalibrated | Raw vs calibrated stored separately; no % without calibration. |
| R12 | The team's separate codebase (`KrishiTech_Project.zip`) contained credential-like literals (reported in review). | Leaked keys | Medium | Not used by this build; keys must be rotated; gitleaks in CI. |
| R13 | Scope is large for a five-person team. | Partial delivery | Medium | Priority order (P0 → P2), module status tracked openly, nothing marked complete without its acceptance test. |
| R14 | Licensing of the scraped historical dataset is unknown. | Cannot publish derived charts publicly | Medium | Provenance stored; confirm terms before public deployment. |

## 3. Trade-offs accepted

| Trade-off | Chosen | Cost of the choice |
|---|---|---|
| Free hosting vs reliability | Free tiers first | Cold starts, sleep; mitigated, not eliminated |
| Server sessions vs JWT | Server sessions | One DB lookup per request (indexed, cheap) |
| Sync SQLAlchemy vs async | Sync | Fewer concurrent connections per worker; fine at this scale |
| Deterministic matching vs ML | Deterministic factors | Less "intelligent", fully explainable |
| pgvector vs dedicated vector DB | pgvector | Shares the 1 GB storage limit |
| GitHub Actions cron vs worker process | Cron + job endpoints | Schedules can run late; jobs are idempotent |
| Web Speech API vs server TTS on web | Browser voices | Voice quality varies by device |

## 4. Decisions needed from the team / professor

1. Approve Phase 1 (architecture, schema, API, UI direction).
2. Approve spending, if any: always-on backend for the final demo; Anthropic usage; WhatsApp templates outside the window; Sarvam TTS.
3. Confirm the academic/non-commercial status (A1).
4. Share the team's AGMARKNET files and data.gov.in API key when Phase 5 starts.
5. Share the team's `KrishiTech_Project.zip` (sanitised) if Vaishnav's TTS work should be reviewed.
