# KrishiTech — Assumptions, Risks and Trade-offs

Status: Phase 1, revision 2 (8 Dec 2026). Review at every phase boundary.

## 1. Assumptions

| # | Assumption | How it will be confirmed |
|---|---|---|
| A1 | The platform is an academic, non-commercial deployment (affects Open-Meteo and Vercel Hobby terms). | Professor / team confirmation. |
| A2 | The team will supply AGMARKNET historical files for Goa, Maharashtra and Karnataka, in CSV or similar. | Files arrive; import profile runs. |
| A3 | data.gov.in is **optional**. If access is granted (it may need to be requested, as reported by the Phase 1 reviewer) and the daily-price resource serves Goa, Maharashtra and Karnataka, live sync is switched on; otherwise historical and manual daily imports are used. | `scripts/verify_datagov.py` report with the real resource, key and endpoint (Phase 5). Until then the API is described as untested. |
| A4 | The team's Meta app (already webhook-verified on 2 Dec 2026) can be reused, and a permanent System User token can be created. | Phase 8 setup. |
| A5 | English is sufficient for the first release; Konkani, Marathi and Hindi follow. | Spec §2. |
| A6 | One buyer account represents one business (no multi-user buyer teams yet). | Revisit if a pilot buyer needs several staff logins. |
| A7 | Sensor hardware may not be available; the simulator is acceptable for demos if labelled. | Spec §10. |
| A8 | Crop durations and calendars will come from cited sources (agricultural universities, ICAR, state departments). Where none is entered, the farmer's own expected duration is used. | Admin enters calendars with source in Phase 3. |
| A9 | One backend instance is enough; in-memory rate-limit counters are acceptable with a single instance. | Re-evaluate before scaling. |
| A10 | The seeded crop lifecycle types (single-harvest: Paddy, Onion, Potato, Cabbage, Cauliflower, Sweet Potato; multi-harvest: Tomato, Brinjal, Okra, Green Chilli, Dry Chilli; perennial: Coconut, Cashew Nut, Arecanut, Mango, Jackfruit, Banana, Pineapple, Grapes, Pomegranate) are a working classification. Banana and pineapple are treated as perennial because farmers usually keep ratoon crops; grapes and pomegranate because vines/trees bear for years. | Team agronomy lead reviews before Phase 3 seeds. Classification is configuration: admin edits a crop's default and allowed types at any time (new cycles only), and farmers choose among allowed types per cycle. |
| A11 | For a multi-harvest annual crop the farmer marks the last picking as final or closes the cycle; the system never guesses that harvesting has ended. | Phase 3 acceptance test; reminder after the estimated window ends. |
| A12 | One harvest event may produce several lots (for example one per grade); an order may be filled from several lots and several harvest events of the same farmer and crop. | Phase 4 acceptance test. |
| A13 | Password resets: email needs an SMTP provider (to be chosen and tested); WhatsApp codes need an approved authentication template, which is charged; until either exists the admin-issued link is the working route. | Phase 2 (console + admin link) and Phase 8 (real channels). |
| A14 | No import rule is approved at launch, so all-zero and unparseable rows are quarantined, not rejected, until the team documents a source-specific rule with evidence. | Admin Quarantine page in Phase 5. |
| A15 | Mass and count are never converted automatically (e.g. coconuts in pieces vs an order in kg). Whether to support an agreed conversion factor on an order is decided in Phase 4. | Phase 4 design check. |

## 2. Risks

| # | Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|---|
| R1 | **Goa has very little mandi price history.** Niraj's cleaned dataset has 515 Goa records; the longest Goa series is 64 days. | Goa price charts sparse; no Goa forecasts | High | Charts appear only where data exists; neighbouring Maharashtra/Karnataka markets shown as references; forecast gate suppresses unsupported forecasts. |
| R2 | **Neon free storage is 1 GB per project.** Multi-year variety-level data for three states plus embeddings may exceed it. | Imports fail or must be trimmed | Medium | Compact schema; storage estimate before each import; limit to three states; keep raw files in R2; upgrade decision (paid) if needed. |
| R3 | **Render free instance sleeps** after 15 min and needs ~1 min to wake. | Slow first page load; delayed WhatsApp replies | High on free tier | Keep-warm jobs and pinger; recommend a paid always-on instance for the final demo (approval needed). |
| R4 | data.gov.in access may need to be requested and the API is untested (could not be reached from the design environment). | No live daily prices | Medium | External dependency behind `DATAGOV_MODE` (default `off`); historical import and manual daily upload as fallback; stale labels; verification script before enabling `live`. |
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
| R15 | Quarantine grows large (the krishlal data has many all-zero rows) and uses database storage. | Neon 1 GB limit pressure | Medium | Raw rows ~250 B each; the import profile estimates size; summaries keep samples only; if needed, an approved rule rejects a documented placeholder pattern (raw rows still kept in the R2 file and issues CSV). |
| R16 | Shortfalls: a final harvest leaves an order under-allocated. | Disputes | Medium | Order stays `partially_allocated`; both parties are notified; resolution only through an accepted `order_change_request` or cancellation, never automatically. |
| R17 | The WhatsApp Graph API version is not fixed in the design. | Breaking change at Phase 8 | Low | `WHATSAPP_API_VERSION` setting; adapter contract tests; version chosen and tested at Phase 8. |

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
4. Share the team's AGMARKNET files when Phase 5 starts; request data.gov.in access/API key if the team wants live sync.
6. Confirm the crop lifecycle classification (A10).
7. Choose an email provider for password resets (A13).
5. Share the team's `KrishiTech_Project.zip` (sanitised) if Vaishnav's TTS work should be reviewed.
