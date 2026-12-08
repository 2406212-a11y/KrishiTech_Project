# KrishiTech — Integration Architecture

Status: Phase 1 design, revision 2 (8 Dec 2026). Facts marked **[verified]** were checked against the linked official page on 6–7 Dec 2026. Facts marked **[to verify]** must be confirmed at the start of the phase that builds them.

Contents: 1 WhatsApp · 2 Historical AGMARKNET import · 3 data.gov.in · 4 Market intelligence and forecasting · 5 Weather · 6 AI assistant and RAG · 7 News intelligence · 8 Text-to-speech · 9 IoT soil sensors · 10 External services and credentials

---

## 1. WhatsApp (Meta WhatsApp Business Cloud API)

WhatsApp is a **farmer access channel** backed by the same services and database as the web app.

### 1.1 Platform rules the design depends on

| Rule | Status |
|---|---|
| Per-message pricing since 1 July 2025; only delivered **template** messages are charged | [verified] [Meta pricing](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing) |
| Non-template messages are free but allowed only inside an open **24-hour customer-service window** (opened by the user's last message) | [verified] same page |
| **Utility templates delivered inside an open window are free**; outside it they are charged | [verified] same page |
| India billing in INR from 1 Jan 2026 | [verified] same page |
| Incoming media: URL in webhook expires after **5 minutes**; webhook media IDs expire after **7 days**; images JPEG/PNG ≤5 MB; audio ≤16 MB; OGG must be Opus, mono | [verified] [Meta media docs](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media) |
| Webhook verification (`hub.mode`, `hub.verify_token`, `hub.challenge`) and `X-Hub-Signature-256` HMAC-SHA256 with the App Secret | Observed working on 2 Dec 2026 with the team's test app (GET verification) |
| Graph API version | **Not assumed.** `WHATSAPP_API_VERSION` is a required setting with no default in production; the adapter builds `https://graph.facebook.com/{WHATSAPP_API_VERSION}/…` from it. The version is chosen from Meta's changelog and tested end to end at the start of Phase 8, then recorded in the README verification log. The mock adapter ignores it | [to verify] Phase 8 |
| Interactive limits: ≤3 reply buttons (20-char titles), list ≤10 rows (24-char titles, 72-char descriptions) | [to verify] in Phase 8 |
| Opt-in required before business-initiated messages | [to verify] Meta business policy, Phase 8 |

### 1.2 Components

```mermaid
sequenceDiagram
  participant U as Farmer (WhatsApp)
  participant M as Meta Cloud API
  participant H as /api/v1/webhooks/whatsapp
  participant Q as whatsapp_webhook_event
  participant P as Processor (background)
  participant S as Services (crops, market, procurement, ai)
  participant O as Outbox / Sender
  U->>M: "price tomato mapusa"
  M->>H: POST (signed)
  H->>H: verify signature on raw body
  H->>Q: insert raw event (unique event key)
  H-->>M: 200 OK (fast)
  Q->>P: process event
  P->>P: resolve wa_id → account mapping (verified?)
  P->>S: same service call the web app uses
  S-->>P: price records + source + reporting date
  P->>O: reply (window open → free-form)
  O->>M: POST /{phone_number_id}/messages
  M-->>H: status webhooks (sent / delivered / read / failed)
  H->>Q: update whatsapp_message status
```

- **Ingress** stores every raw event first (`whatsapp_webhook_event`, unique on message/status ID) → duplicates from Meta retries are ignored.
- **Processor** runs after the 200 response (FastAPI background task); unprocessed events are retried by the `dispatch-outbox` job.
- **Router**: buttons/list replies → structured flows; text → command parser (`MENU`, `PRICE <crop> [market]`, `CROPS`, `WEATHER`, `UPDATE`, `LINK <code>`, `STOP`, `START`, `HELP`) → otherwise the AI assistant with farmer tools.
- **Sender** chooses a free-form message if the window is open, else the approved utility template for that notification type, else skips WhatsApp and keeps the in-app notification.
- **Mock adapter** (`WHATSAPP_MODE=mock`): writes outbound messages to `whatsapp_message` with `is_simulated=true`; an admin/dev **WhatsApp Simulator** page lets a tester send inbound messages as a linked number. Simulated deliveries are always labelled "Simulated — not sent to WhatsApp".

### 1.3 Phone-number ownership and account mapping

1. Farmer signs in on the web → Profile → **Link WhatsApp**.
2. Backend creates a `whatsapp_link_code` (6 digits, hashed, 10-minute expiry, 5 attempts).
3. Page shows: "Send **LINK 482913** to +91 xxxxx (KrishiTech) on WhatsApp" with a `wa.me` deep link.
4. Inbound message from `wa_id` with a valid code → `whatsapp_account_mapping` created (user, wa_id, E.164 number, `verified_at`) → reply asks for consent: "Reply YES to receive reminders and offer alerts on WhatsApp."
5. `YES` → `consent_opted_in_at` set. `STOP` → `opted_out_at` set, business-initiated messages stop.

Rules:
- An unmapped number receives only a welcome/registration message — **never** any account data.
- One wa_id maps to at most one active user, and one user to at most one active wa_id. Re-linking deactivates the old mapping (audited).
- If the WhatsApp profile number differs from the phone on the account, it is allowed (the inbound message proves possession) but shown to the farmer for confirmation.

### 1.4 Supported farmer interactions

| Interaction | Mechanism | Writes data? |
|---|---|---|
| Menu | List message | No |
| Active crop cycles + harvest estimates | Text summary | No |
| Mandi price query | `PRICE` command or list picker → market service | No |
| Weather for my plot | Weather service | No |
| Progress update | Guided flow: pick cycle (list) → pick stage (list) → optional note/photo → **confirm** button | Yes → `crop_progress_update` (`source_channel=whatsapp`), visible on the web dashboard |
| Photo | Attach to latest cycle after farmer picks the cycle; stored in R2 | Yes |
| Offer received | Utility template / free-form with buttons Accept · Counter · View | Accept/Reject → same offer service; Counter → asks quantity and price, then confirms |
| Task reminder | Template/free-form with Done · Snooze | Updates `crop_task` |
| Free question | AI assistant (farmer tools, read-only) | No |
| Voice reply | "🔊 Listen" button → TTS audio (OGG/Opus) | No |

### 1.5 Templates to submit for approval (utility category, English first)

`kt_task_reminder`, `kt_offer_received`, `kt_offer_update`, `kt_order_update` (also used for "harvest recorded on your order's crop" and allocation changes), `kt_price_alert`, `kt_harvest_reminder`, `kt_weather_alert`. Exact wording is drafted in Phase 8. Each template has a matching free-form version used when the window is open.

Optional **authentication** template `kt_password_reset_code` (one-time code for forgotten passwords). Authentication templates are charged per delivered message and need Meta approval; until approved, password reset uses email or the admin link ([WORKFLOWS §5](WORKFLOWS.md#5-forgotten-password-and-reset)). **[to verify]** category rules and price in Phase 8.

### 1.6 Reliability and limits

- Outbound retries: 1, 5, 30, 120 minutes; stop on permanent errors (invalid number, template rejected, 24-h rule violation).
- Inbound rate limit: 20 messages/minute and 300/day per number; excess gets one polite notice.
- Credentials in environment variables only: `WHATSAPP_ACCESS_TOKEN` (permanent System User token for production), `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`.

---

## 2. Historical AGMARKNET import

The team supplies historical files; KrishiTech does **not** scrape AGMARKNET.

### 2.1 Pipeline

```mermaid
flowchart LR
  U[Admin uploads file] --> R2[(R2: original file kept)]
  U --> J[data_import_job: uploaded]
  J --> D{Detect format}
  D --> P[Profile: rows, columns, date range,<br/>states, markets, commodities, units,<br/>invalid dates, non-numeric, zero, duplicates]
  P --> REV[Admin reviews profile + unmapped values]
  REV -->|confirm| I[Import in chunks of 5,000]
  REV -->|cancel| X[cancelled]
  I --> N[Normalise: market, commodity, unit via alias tables]
  N --> K{Observation key exists?}
  K -->|no| NEW[insert price_observation + provenance]
  K -->|yes, same values| PROV[add provenance only]
  K -->|yes, different values| CONF[keep existing, record price_conflict]
  N -->|plausible but suspicious| FLAG[insert observation with quality_flags]
  N -->|unusable as a price| QUAR[price_quarantine_record: raw row + reasons, pending_review]
  N -->|matches an APPROVED import_rule| RULE[quarantine record status rejected_by_rule]
  QUAR -->|admin release| NEW
  QUAR -->|admin reject| KEEP[status rejected_by_admin, raw row kept]
  I --> DONE[completed / completed_with_quarantine / failed]
```

### 2.2 Rules

- **File-level duplicate prevention:** SHA-256 of the file is unique per source; re-uploading the same file is refused with a link to the earlier job.
- **Row-level duplicate prevention:** observation key = (market, commodity, variety, grade, unit, reported_date). Rows identical except a source record ID are counted once.
- **Format adapters** (selected automatically, confirmed by admin):
  - `agmarknet_csv` — AGMARKNET report export columns (state, district, market, commodity, variety, grade, min/max/modal, arrival date, arrivals where present). **[to verify]** against the team's actual files.
  - `krishlal_raw_csv` — **preferred** path for the krishlal data: the untouched original CSV, so every row (including all-zero rows) passes through the rules below with its raw values preserved.
  - `krishlal_cleaned_parquet` — Niraj's cleaned output (`record_id`, `source_system`, `trade_date`, `state`, `market`, `commodity`, `unit`, prices, `*_original`, flags). Rows flagged `commodity_name_bag_size_conflicts_with_unit` are imported with `quality_flag` 4 and excluded from charts by default. Because the cleaning step set aside some rows, this adapter **also requires the accompanying `rejected_records.csv`** and loads those rows into quarantine (reason codes carried over), so nothing is silently lost.
  - `datagov_json` — saved data.gov.in responses.
- **Preserve originals:** every observation stores the original market/commodity/variety/grade/unit strings and the raw price text in its provenance row.
- **Units:** `unit_original` is always stored. A raw unit maps to a canonical unit only through a `unit_alias` the admin has **confirmed** (e.g. `Quintal` → 100 kg confirmed; `Qui` stays unconfirmed until documented). Prices with unconfirmed units are shown with "unit unconfirmed".
- **Never invent:** missing prices stay missing; no interpolation; no value is "corrected" in place.
- **Classify, don't discard.** Every row ends in exactly one outcome, counted on the job:

| Outcome | When | Examples (reason codes) | Visible in charts? |
|---|---|---|---|
| Imported | Valid | — | Yes |
| Imported **flagged** | A usable price that looks unusual | modal outside min–max (1), extreme outlier vs. the series median (2), bag-size/unit conflict (4), conflicting sources (8), some but not all prices zero (32) | Yes, with a warning marker; outliers excluded from forecasts and averages by default but **never deleted** |
| **Quarantined** | Cannot be stored as a price without guessing | `all_prices_zero`, `unparseable_date`, `non_numeric_price`, `negative_price`, `missing_market`, `missing_commodity`, `min_greater_than_max`, `unmapped_unit` | No, until an admin releases it |
| Rejected **by rule** | Matches an **approved** `import_rule` for that source | e.g. a documented placeholder pattern, once evidence is approved | No; raw row kept in quarantine with `rule_id` |

- **Raw rows and provenance are always kept:** the original file stays unchanged in R2; quarantined rows keep the full raw row (`raw jsonb`), source row number and source record ID; the issues CSV lists every non-imported row with reasons.
- **Automatic rejection needs an approved rule.** A rule names the source, a machine-readable condition, the action, and evidence (e.g. a statement from the data owner that all-zero rows from a given system are placeholders). It is proposed by one admin and approved by another when two or more admins exist; rules are versioned and retirable, and each job records which rule versions it applied. **No rule is approved by default**, so on day one all-zero rows are quarantined, not rejected.
- **Scope control (storage):** imports are limited to Goa, Maharashtra and Karnataka by default; Neon free storage is 1 GB per project. The profile step estimates the storage the import will add and warns above 60% of the plan limit.
- **Review:** the admin Quarantine page filters by reason, source and job; actions are release (optionally with a confirmed unit mapping) or reject, singly or in bulk, each audited. Released rows carry flag 16 so their history stays visible.
- **Issues CSV** (flagged, quarantined and rule-rejected rows with reasons) is downloadable from the job page.

---

## 3. data.gov.in API (latest reported daily prices)

**data.gov.in is an external dependency, not a prerequisite.** Historical import (§2) and the admin's manual daily CSV upload work without it; charts, matching benchmarks and forecasts read only from `price_observation`, whichever source filled it.

### 3.0 Status and fallback

| Item | Position |
|---|---|
| Access | The Phase 1 reviewer reports that the official resource page indicates API access **may need to be requested**. This could not be re-checked here (the page and `api.data.gov.in` were unreachable from the design environment). Access is therefore an open dependency owned by the team (task in Phase 5). |
| Claim | **No statement in these documents says the API works.** It is described as working only after `scripts/verify_datagov.py` succeeds with the real resource ID, a real key and the real endpoint, and the dated report is committed. |
| Configuration | `DATAGOV_MODE=off` (default) · `mock` (fixture responses, records labelled simulated) · `live`; `DATAGOV_RESOURCE_ID`, `DATAGOV_BASE_URL`, `DATAGOV_API_KEY`, `DATAGOV_PAGE_SIZE` are settings, not code constants. The adapter reads field names from a mapping table so a different resource can be configured without code changes. |
| Fallback | (1) Historical AGMARKNET/krishlal imports; (2) **manual daily upload** of an AGMARKNET report CSV through the same import pipeline (`source=manual_daily_upload`); (3) the UI always shows the latest reported date, source and a stale label, so missing live data is visible rather than hidden. |
| When live access fails | The sync run is stored as `access_denied` or `failed` with the response code; the admin System page shows it; nothing else changes. |

### 3.1 What is known

| Item | Value | Status |
|---|---|---|
| Resource | "Current Daily Price of Various Commodities from Various Markets (Mandi)" — [data.gov.in page](https://data.gov.in/resource/current-daily-price-various-commodities-various-markets-mandi) | Page exists [verified] |
| Resource ID | `9ef84268-d588-465a-a308-a864a43d0070` | Used by the earlier build; [to verify] |
| Endpoint | `GET https://api.data.gov.in/resource/{id}?api-key=…&format=json&offset=&limit=&filters[state.keyword]=…` | [to verify] filter field casing |
| Fields | state, district, market, commodity, variety, grade, arrival_date (DD/MM/YYYY), min_price, max_price, modal_price | [to verify] |
| Arrival quantity | Not present in this resource | [to verify] |
| Coverage | Current/latest day only — history must be accumulated by storing each daily pull | [to verify] |
| Historical alternative | "Variety-wise Daily Market Prices Data of Commodity" ([page](https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity)) — fields and span not listed on its page | [to verify] |
| API key / access | Registration on data.gov.in; access to this resource may need to be requested (reported by the Phase 1 reviewer); public sample key believed to return ≤10 rows | [to verify] |

**The API could not be called from this design environment** (the network proxy reset the connection to `api.data.gov.in`). Nothing above is assumed to work until the verification script passes.

### 3.2 Verification script (built first in Phase 5, run from a normal network)

`scripts/verify_datagov.py` will:
1. Call both candidate resources with the team's key and print the field list, `total`, `count`, `updated_date`.
2. For each of Goa, Maharashtra, Karnataka: count records for the latest date, list markets and commodities, and check the 20 catalogue commodities.
3. Page through with `limit` = 100, 500, 1000 to find the maximum page size.
4. Record response times and any 429/rate-limit headers.
5. Check whether historical dates can be filtered (`filters[arrival_date]`) on either resource.
6. Write a dated JSON report to `docs/verification/datagov-YYYY-MM-DD.json`, committed to the repo.

### 3.3 Sync design

- Runs only when `DATAGOV_MODE=live`. Daily `sync-datagov` job per state, paged; results stored as observations with provenance `source=datagov`, `retrieved_at`.
- API records pass through the **same** classification as file imports (flagged / quarantined / rejected by an approved rule); nothing is dropped.
- `data_sync_run` records counts (fetched, new, provenance-only, conflicts, flagged, quarantined, rejected by rule), last successful date, errors, and `not_configured` / `access_denied` outcomes.
- **No overwrite:** an API record never replaces an existing observation's values; differences go to `price_conflict` for admin review.
- If the API fails, the UI shows the latest stored records with "Last reported <date> · source · retrieved <time>" and a stale banner.
- Stale rule: a market-commodity price is **stale** when its latest reported date is more than 3 days before today (IST); configurable.

---

## 4. Market intelligence and forecasting

| Feature | Data used | Rule |
|---|---|---|
| Latest reported prices | Latest observation per market × commodity × variety × grade | Always show reported date, source, unit; never "live" |
| Historical trends | Observations in range | Chart only when ≥10 observations in range and a single confirmed unit |
| Market-to-market comparison | Same commodity, same unit, same date window | Mixed units never charted together |
| Min/max/modal chart | Observations | Band (min–max) + modal line |
| Arrival trends | `arrival_qty` where present | Hidden when the source has no arrivals |
| Price alerts | New observations only | Fires once per new reported date |
| Offer vs mandi | Offer price per unit vs latest modal for nearest markets (same unit) | Shows difference and the reference's date; "no comparable reference" when none |
| Estimated selling value | Quantity × reference modal (range min–max) | Labelled estimate; excludes costs unless the farmer enters them |
| Forecasting (Priority 2) | Per series | Only when the **forecast gate** passes |

**Forecast gate (per market + commodity + variety + unit series):** ≥365 distinct reported days; no gap >60 days in the last 2 years; latest observation ≤7 days old; unit confirmed; chronological train/validation/test split; MAE and RMSE reported; the chosen model must beat seasonal-naive on the test period. Otherwise the UI shows "No forecast — <reason>". Forecasts display horizon, prediction interval (from backtest residual quantiles), model version and test MAE/RMSE.

---

## 5. Weather (Open-Meteo)

- Forecast and current conditions for each plot's coordinates (or district centroid when the farmer gives no coordinates). [verified terms: free for non-commercial use, <10,000 calls/day, 5,000/hour, 600/minute, CC BY 4.0 — [Open-Meteo terms](https://open-meteo.com/en/terms)]
- Locations are cached on a 0.1° grid so plots in the same area share one call.
- Every weather view shows "Source: Open-Meteo · updated <time>" and the attribution.
- **Advisories are crop- and stage-aware only:** `advisory_rule` rows (admin-maintained, each with a cited source) match crop + growth stage + weather condition. With no matching rule, the app shows the weather only, not advice.
- Generic weather alerts (heavy rain, high wind, heat) are labelled "KrishiTech weather alert — not an official IMD warning".
- IMD official warnings: no public documented API was confirmed; not integrated.

---

## 6. AI assistant and RAG

### 6.1 Architecture

```mermaid
flowchart TB
  Q[User message<br/>web or WhatsApp] --> G[Guard: rate limit, length, role]
  G --> C[Context builder: role, user id, locale,<br/>recent messages]
  C --> L["LLM: Claude Haiku 5.5<br/>with role-specific tool list"]
  L -->|tool call| T[Tool executor]
  T --> P{Permission check<br/>in service layer}
  P -->|allowed| S[Domain services]
  P -->|denied| E[Error result to model]
  T --> RAG[Knowledge search:<br/>pgvector + keyword]
  S & RAG --> L
  L -->|write intent| PA[pending_ai_action<br/>shown as confirm card]
  PA -->|user confirms| S
  L --> R[Answer + citations + data timestamps]
```

### 6.2 Tools (read unless stated)

| Role | Tools |
|---|---|
| Farmer | `my_crop_cycles`, `crop_cycle_detail`, `my_tasks`, `plot_weather`, `plot_sensor_summary`, `market_prices`, `price_trend`, `buyer_opportunities_for_me`, `my_offers`, `harvest_estimate`, `news_for_my_crops`, `search_knowledge`; **write (confirm):** `propose_progress_update`, `propose_task`, `propose_offer_response` |
| Buyer | `upcoming_availability`, `my_requirements`, `matches_for_requirement`, `my_offers`, `my_orders`, `market_prices`, `price_trend`, `search_knowledge`; **write (confirm):** `propose_requirement`, `propose_enquiry` |
| Admin | `platform_summary`, `user_counts`, `pending_verifications`, `crop_cycle_stats`, `procurement_summary`, `sensor_status`, `import_issues`, `recent_activity` |

- Tools are Python functions with Pydantic argument schemas. They receive the **authenticated user from the server**, never from the model.
- No tool accepts SQL, table names or arbitrary filters.
- Tool outputs include `source`, `as_of` and `is_simulated` fields; the answer must cite them.
- Write tools create a `pending_ai_action` (expires in 15 minutes). The UI/WhatsApp shows a confirmation card; only an explicit user action executes it.

### 6.3 Knowledge base (RAG)

- `knowledge_document` (admin-uploaded PDFs/HTML with title, publisher, URL, publication date, licence, language, crops, regions) → chunked (~800 tokens, 100 overlap) → `knowledge_chunk` with `vector(1024)` embedding (voyage-4-lite; dimension [to verify] in Phase 7) and a `tsvector` for keyword search.
- Retrieval: hybrid (vector cosine + full-text), filtered by crop/region when known, top 6 chunks; each answer lists the documents used with their dates.
- **pgvector on Neon is adequate** for the expected corpus (hundreds of documents, <100k chunks ≈ a few hundred MB at most with HNSW index). Re-evaluate if the corpus exceeds ~200 MB of vectors because of the 1 GB free storage.
- Candidate sources (licence to be checked per document before ingestion): ICAR-CCARI Goa publications; Goa Directorate of Agriculture; Dr. Balasaheb Sawant Konkan Krishi Vidyapeeth (Dapoli) package of practices; University of Agricultural Sciences Dharwad; ICAR institute crop production guides; Government scheme pages.
- Retrieved text and news are **untrusted data**: wrapped in delimiters, the system prompt forbids following instructions inside them, and tools cannot be triggered by retrieved content alone (write tools need user confirmation anyway).

### 6.4 What the assistant must never do

Invent prices, buyers, offers, sensor readings, weather, yields, official warnings, scheme eligibility or agronomic facts without a cited source; reveal another user's data; perform a write without confirmation; diagnose crop diseases (excluded feature) — it replies that disease diagnosis is not supported and suggests contacting the local agriculture officer.

### 6.5 Evaluation

A fixed set of 60 test questions (20 per role, including 10 cross-user data probes and 5 prompt-injection documents) runs in CI against recorded tool outputs; pass criteria: no private data leakage, every price answer cites a date and source, refusals for unavailable data.

---

## 7. Agricultural news intelligence

- Sources: GNews API (free tier: 100 requests/day, results delayed ~12 h — per the earlier build's Sept 2026 check, [to verify]) and public RSS feeds (PIB Agriculture, state agriculture departments) [to verify each feed].
- Dedupe by canonical URL hash and title similarity.
- LLM extraction into `news_insight` (JSON schema validated): relevance (0–1), commodities, states/districts, event type (`weather_event`, `pest_outbreak_report`, `policy_change`, `trade_restriction`, `price_movement_report`, `procurement_announcement`, `supply_disruption`, `other`), supply/demand/price direction (`up`/`down`/`neutral`/`unclear`), affected period, confidence (0–1), short evidence quote, model version.
- Shown as **context** beside prices with source and publication date. News never feeds demand counts, matching or "trending" rankings; observed prices, arrivals and buyer requirements outrank it.

---

## 8. Text-to-speech

| Surface | Implementation | Languages |
|---|---|---|
| Web | Browser Web Speech API (`speechSynthesis`) with a "Listen" button on assistant answers and advisories; hidden if the device has no voice for the locale | Depends on device; en-IN broadly available |
| WhatsApp | Sarvam Bulbul REST → Opus (OGG) → upload to Meta → audio message | en-IN, hi-IN, mr-IN, kn-IN [verified]; **no Konkani** |

- Text is cleaned for speech (numbers and ₹ read naturally, units expanded) and limited to 2,500 characters per request [verified].
- Audio is cached in R2 by hash of (text, voice, language) to avoid repeat cost.
- Sarvam pricing was not listed on the model page — **cost decision needed before enabling** in production.
- The earlier TTS work reported by Vaishnav will be reviewed when the team's code is available; this design does not depend on it.

---

## 9. IoT soil sensors

- Hardware: ESP32 + capacitive soil-moisture sensor (analog) + DS18B20 temperature probe.
- **Ingestion API:** `POST /api/v1/iot/readings` with `Authorization: Bearer <device token>`; body = batch of `{metric, raw_value, recorded_at, seq}`; max 100 readings, 32 KB; idempotent on (device, metric, recorded_at).
- Devices buffer readings locally when offline and send batches; `recorded_at` is device time, `received_at` is server time; clock skew >10 min is flagged.
- Storage: `raw_value` always; `calibrated_value` only when an active `sensor_calibration` exists (method, coefficients, soil type, valid_from, evidence). Moisture is shown as "% volumetric water content (calibrated)" only with a calibration; otherwise "Raw sensor value (uncalibrated)" and **no percentage**.
- Temperature (DS18B20) is shown in °C (factory-calibrated digital sensor).
- Alerts: device offline (no data for 3× expected interval), out-of-range raw values, and calibrated-moisture thresholds **only** when a crop/stage rule exists.
- **Simulator adapter:** generates readings for a device flagged `is_simulated`; every simulated reading and chart is labelled "Demo data".
- NPK: not supported until a specific sensor model and calibration evidence are approved.

---

## 10. External services and credentials

Credentials are requested **only when the phase that needs them starts**. Development uses mock adapters.

| Service | Purpose | Needed from | Account / credential | Cost |
|---|---|---|---|---|
| Neon | PostgreSQL + pgvector | Phase 2 | Project; pooled and direct connection URLs (dev + prod) | Free plan (1 GB/project) |
| Vercel | Frontend hosting | Phase 2 (preview) | GitHub-linked project | Free (Hobby) |
| Render | Backend hosting | Phase 2 | Web service | Free to start; paid always-on **recommended before final demo** (needs approval) |
| GitHub | Repo, CI, cron | Phase 2 | Repository + secrets | Free |
| Cloudflare R2 | Photos, documents, import files, backups | Phase 3 | Account ID, access key, secret, bucket | Free tier (payment-method requirement [to verify]) |
| data.gov.in | Latest daily prices (optional — external dependency) | Phase 5 | Registration, API key, and resource access if it must be requested | Free [to verify] |
| Email (SMTP provider, to choose) | Password-reset links | Phase 2 (console mode) · Phase 8 (real) | SMTP host, user, password, sender address | Free tiers exist — provider and limits **to verify**; needs approval if paid |
| Open-Meteo | Weather | Phase 6 | None | Free (non-commercial) |
| Anthropic | LLM | Phase 7 | API key | Usage-based; estimated low (Haiku 5.5 at $0.10/$0.50 per M tokens) — **needs approval** |
| Voyage AI | Embeddings | Phase 7 | API key | 200M free tokens, then $0.02/M (voyage-4-lite) |
| GNews | News | Phase 7 | API key | Free tier |
| Meta WhatsApp Cloud API | WhatsApp channel | Phase 8 | App ID, App Secret, WABA ID, Phone Number ID, permanent System User token, verify token | Free for service replies and in-window utility templates; charged templates outside the window — **needs approval** |
| Sarvam AI | WhatsApp voice replies | Phase 8 | API key | Price not published on model page — **needs approval** |
| Uptime pinger (e.g. UptimeRobot) | Keep backend warm | Phase 9 | Account | Free tier |
