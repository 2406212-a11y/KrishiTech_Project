# KrishiTech — Database Schema

Status: Phase 1 design — awaiting approval. Target: PostgreSQL 16+ on Neon, extensions `pgvector`, `citext`, `pg_trgm`.

ER diagram sources and renders: [`docs/erd/`](docs/erd/) — overview plus six domain diagrams (`.mmd` source, `.svg` render).

---

## 1. Conventions

| Topic | Rule |
|---|---|
| Names | `snake_case`, singular table names (`crop_cycle`). |
| Primary keys | `uuid` (UUIDv7, generated in the app for index locality) for user-facing records; `bigint identity` for high-volume rows (`price_observation`, `sensor_reading`, `audit_log`); `smallint`/`int identity` for reference tables. |
| Timestamps | `created_at timestamptz not null default now()`, `updated_at timestamptz not null default now()` (trigger-maintained). Stored in UTC, displayed in Asia/Kolkata. |
| Dates | Agricultural and market dates (`sowing_date`, `reported_date`) are `date` in IST. |
| Enumerations | `text` + `CHECK (col IN (...))` — easier to migrate than PostgreSQL enum types. Allowed values listed below. |
| Money | `numeric(12,2)` INR. Never floating point. |
| Quantities | `numeric(14,3)` plus a `unit_id`. Expected quantities and actual quantities live in different columns/tables. |
| Area | As entered (`area`, `area_unit_id`) **and** normalised `area_ha numeric(12,4)` computed by the service. |
| History | Progress updates, harvest estimates, order status events, counter-offers and price provenance are **append-only**. Corrections create new rows. |
| Deletion | User-owned records are archived (`archived_at`), not deleted, so history and references survive. |
| Simulated data | Any table that can hold demo or simulated rows has `is_simulated boolean not null default false`. |
| Integrity across ownership | Composite foreign keys keep owner chains consistent (a crop cycle's plot must belong to its farm, and the farm to its farmer). |

### Stage values (used by several tables)

`land_preparation`, `sowing_transplanting`, `germination`, `vegetative`, `flowering`, `fruiting`, `maturity`, `harvesting`, `completed`

---

## 2. Overview

```mermaid
erDiagram
  APP_USER ||--o| FARMER_PROFILE : "is a"
  APP_USER ||--o| BUYER_PROFILE : "is a"
  APP_USER ||--o{ FARM : owns
  FARM ||--o{ PLOT : contains
  PLOT ||--o{ CROP_CYCLE : "hosts over time"
  CROP ||--o{ CROP_CYCLE : "is grown in"
  CROP_CYCLE ||--o{ CROP_PROGRESS_UPDATE : records
  CROP_CYCLE ||--o{ CROP_TASK : schedules
  CROP_CYCLE ||--o{ HARVEST_ESTIMATE : "is estimated by"
  CROP_CYCLE ||--o| CROP_AVAILABILITY : "is published as"
  CROP_CYCLE ||--o{ PRODUCE_LOT : "yields at harvest"
  BUYER_PROFILE ||--o{ BUYER_REQUIREMENT : publishes
  BUYER_REQUIREMENT ||--o{ MATCH : "is matched in"
  CROP_AVAILABILITY ||--o{ MATCH : "is matched in"
  MATCH ||--o{ ENQUIRY : "may start"
  MATCH ||--o{ OFFER : "may start"
  OFFER ||--o{ COUNTER_OFFER : "is negotiated by"
  OFFER ||--o| PROCUREMENT_ORDER : "becomes when accepted"
  PRODUCE_LOT ||--o{ LOT_ALLOCATION : "is allocated by"
  PROCUREMENT_ORDER ||--o{ LOT_ALLOCATION : "is fulfilled by"
  MARKET ||--o{ PRICE_OBSERVATION : reports
  COMMODITY ||--o{ PRICE_OBSERVATION : "is priced in"
  CROP }o--o{ COMMODITY : "linked by crop_commodity_link"
  PLOT ||--o{ SENSOR_DEVICE : "may carry"
  SENSOR_DEVICE ||--o{ SENSOR_READING : produces
  APP_USER ||--o| WHATSAPP_ACCOUNT_MAPPING : "verified link"
  APP_USER ||--o{ CONVERSATION : has
  APP_USER ||--o{ NOTIFICATION : receives
```

Domain diagrams: [identity](docs/erd/01-identity.svg) · [farm & crop](docs/erd/02-farm-crop.svg) · [procurement](docs/erd/03-procurement.svg) · [market](docs/erd/04-market.svg) · [IoT & weather](docs/erd/05-iot-weather.svg) · [AI, news & WhatsApp](docs/erd/06-ai-comm.svg)

### Spec entity → table mapping

| Spec entity | Table(s) |
|---|---|
| User, Role | `app_user` (`role` column; exactly one role per account) |
| FarmerProfile, BuyerProfile | `farmer_profile`, `buyer_profile`, `buyer_verification_request`, `buyer_verification_document` |
| Farm, Plot | `farm`, `plot` |
| Crop, CropVariety, CropCalendar | `crop`, `crop_variety`, `crop_calendar`, `crop_calendar_stage`, `crop_calendar_activity` |
| CropCycle, CropProgressUpdate, CropTask, HarvestEstimate | `crop_cycle`, `crop_progress_update` (+ `crop_progress_photo`), `crop_task`, `harvest_estimate` |
| SensorDevice, SensorReading, SensorCalibration | `sensor_device`, `sensor_reading`, `sensor_calibration`, `sensor_alert` |
| Market, CommodityPrice | `state`, `district`, `market`, `market_alias`, `commodity`, `commodity_alias`, `market_variety`, `grade`, `unit`, `unit_alias`, `price_observation` (+ `price_provenance`, `price_conflict`) |
| PriceForecast | `price_forecast_model`, `price_forecast` |
| DataImportJob | `data_import_job`, `data_import_rejection_summary`, `data_sync_run`, `data_source` |
| BuyerRequirement, CropAvailability, Match | `buyer_requirement`, `crop_availability`, `match` |
| Enquiry, Offer, CounterOffer | `enquiry` (+ `enquiry_message`), `offer`, `counter_offer` |
| ProduceLot, ProcurementOrder | `produce_lot`, `lot_allocation`, `procurement_order`, `order_status_event` |
| NewsArticle, NewsInsight, KnowledgeDocument | `news_source`, `news_article`, `news_insight`, `knowledge_document`, `knowledge_chunk` |
| Conversation, Message | `conversation`, `message`, `pending_ai_action` |
| Notification | `notification`, `notification_delivery` |
| WhatsAppAccountMapping | `whatsapp_account_mapping`, `whatsapp_link_code`, `whatsapp_webhook_event`, `whatsapp_message`, `whatsapp_conversation_state` |
| AuditLog | `audit_log` |
| (supporting) | `user_session`, `admin_invite`, `media_asset`, `price_alert`, `weather_location`, `weather_snapshot`, `weather_alert`, `advisory_rule`, `tts_audio`, `job_run`, `app_setting` |

---

## 3. Identity and platform

### `app_user`
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| role | text not null | `farmer` · `buyer` · `admin` |
| full_name | text not null | |
| phone_e164 | text unique null | Required for farmers (CHECK) |
| email | citext unique null | Required for buyers and admins (CHECK) |
| password_hash | text not null | argon2id |
| status | text not null | `active` · `suspended` · `deactivated` |
| preferred_language | text not null default `en` | `en` · `kok` · `mr` · `hi` |
| last_login_at | timestamptz | |
| created_at, updated_at | timestamptz | |

### `user_session`
`id uuid PK`, `user_id → app_user`, `token_hash bytea unique` (SHA-256 of cookie token), `csrf_hash bytea`, `created_at`, `expires_at`, `last_seen_at`, `ip inet`, `user_agent text`, `revoked_at`. Index `(user_id) WHERE revoked_at IS NULL`.

### `admin_invite`
`id uuid PK`, `email citext`, `token_hash bytea unique`, `invited_by → app_user`, `expires_at`, `accepted_at`, `accepted_user_id → app_user`. Single use; 48-hour expiry.

### `farmer_profile`
`user_id uuid PK → app_user`, `village`, `taluka`, `district_id → district`, `state_id → state`, `farming_experience_years smallint`, `primary_language`, timestamps.

### `buyer_profile`
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid unique → app_user | One buyer account per business (assumption A6) |
| business_name | text not null | |
| business_type | text | `trader` · `processor` · `retailer` · `exporter` · `hotel_restaurant` · `fpo` · `institution` · `other` |
| gstin, fssai_licence, apmc_licence | text null | Format-validated; not externally verified in v1 |
| address_line, district_id, state_id, pincode | | |
| contact_phone | text | |
| verification_status | text not null default `unsubmitted` | `unsubmitted` · `pending` · `verified` · `rejected` · `suspended` |
| verified_at, verified_by | | |

### `buyer_verification_request` / `buyer_verification_document`
Request: `id`, `buyer_profile_id`, `submitted_at`, `status` (`pending`·`approved`·`rejected`·`needs_info`), `reviewer_id`, `reviewed_at`, `reviewer_notes`. Document: `(request_id, media_asset_id)` PK, `doc_type` (`gst_certificate`·`fssai_licence`·`apmc_licence`·`shop_establishment`·`other`).

### `media_asset`
`id uuid PK`, `owner_user_id`, `purpose` (`crop_photo`·`lot_photo`·`verification_doc`·`import_file`·`knowledge_doc`·`tts_audio`·`backup`), `storage_key text unique`, `content_type`, `size_bytes`, `sha256`, `width`, `height`, `variants jsonb` (thumbnail/web keys), `source_channel` (`web`·`whatsapp`·`system`), `exif_stripped bool`, `created_at`, `deleted_at`.

### `notification` / `notification_delivery`
Notification: `id`, `user_id`, `type` (e.g. `offer_received`, `task_due`, `price_alert`, `order_update`, `verification_result`, `sensor_offline`, `weather_alert`), `title`, `body`, `data jsonb`, `entity_type`, `entity_id`, `priority`, `read_at`, `created_at`. Index `(user_id, created_at desc)`, partial `(user_id) WHERE read_at IS NULL`.
Delivery: `id`, `notification_id`, `channel` (`in_app`·`whatsapp`), `status` (`pending`·`sent`·`delivered`·`read`·`failed`·`skipped`), `skip_reason`, `attempts`, `next_retry_at`, `last_error`, `provider_message_id`, `is_simulated`, timestamps. Index `(status, next_retry_at)`.

### `audit_log`
`id bigint PK`, `actor_user_id`, `actor_type` (`user`·`system`·`job`·`whatsapp`·`device`·`assistant`), `action` (e.g. `buyer.verify`, `offer.accept`, `import.commit`), `entity_type`, `entity_id`, `changes jsonb` (before/after of changed fields only), `ip`, `user_agent`, `request_id`, `created_at`. Indexes `(entity_type, entity_id)`, `(actor_user_id, created_at desc)`, `(created_at)`.

### `job_run`, `app_setting`
`job_run`: `id`, `job_name`, `started_at`, `finished_at`, `status` (`running`·`succeeded`·`failed`·`skipped_locked`), `stats jsonb`, `error`. `app_setting`: `key text PK`, `value jsonb`, `updated_by`, `updated_at` (stale-price threshold, match weights, reminder hours…).

---

## 4. Reference data

| Table | Key columns | Constraints / notes |
|---|---|---|
| `state` | `id smallint`, `name`, `code` (GA/MH/KA…), `lgd_code` | unique `code`; seeded for all states, active flag for Goa/MH/KA |
| `district` | `id`, `state_id`, `name`, `lgd_code`, `centroid_lat`, `centroid_lng` | unique `(state_id, name)`; centroids used for distance when no coordinates |
| `market` | `id`, `district_id`, `name`, `market_type` (`apmc`·`sub_yard`·`other`), `lat`, `lng`, `is_active` | unique `(district_id, name)` |
| `market_alias` | `market_id`, `source`, `raw_state`, `raw_district`, `raw_market`, `confirmed` | unique `(source, raw_state, raw_district, raw_market)`; preserves original strings |
| `unit` | `id smallint`, `code` (`KG`, `QUINTAL`, `TONNE`, `NOS`, `ACRE`, `HECTARE`, `GUNTHA`, `UNCONFIRMED:<raw>`…), `kind` (`mass`·`count`·`area`·`unconfirmed`), `to_base numeric` (kg or hectare), `confirmed bool` | A raw unit with no confirmed meaning gets its own `UNCONFIRMED:<raw>` unit so it is never merged with a real one |
| `unit_alias` | `raw_text`, `source`, `unit_id`, `confirmed`, `confirmed_by`, `note` | unique `(source, raw_text)`; e.g. `Quintal`→`QUINTAL` confirmed, `Qui`→`UNCONFIRMED:Qui` until documented |
| `crop` | `id`, `name`, `local_names jsonb` (kok/mr/hi), `scientific_name`, `category` (`cereal`·`vegetable`·`fruit`·`plantation`·`spice`·`tuber`·`pulse`·`oilseed`), `default_unit_id`, `is_active`, `created_by` | unique `name`; 20 seeded crops (below); admin-editable |
| `crop_variety` | `crop_id`, `name`, `duration_min_days`, `duration_max_days`, `duration_source`, `notes` | unique `(crop_id, name)`; durations only with a source |
| `crop_calendar` | `crop_id`, `variety_id?`, `state_id?`, `season` (`kharif`·`rabi`·`summer`·`perennial`·`any`), `name`, `source_title`, `source_url`, `version`, `is_active` | Calendars are configurable and cited; none invented |
| `crop_calendar_stage` | `calendar_id`, `stage`, `start_day`, `end_day` | days after sowing/transplanting |
| `crop_calendar_activity` | `calendar_id`, `stage`, `title`, `description`, `day_offset`, `recurrence_days` | generates `crop_task` rows |
| `commodity` | `id`, `name` (market commodity as reported, e.g. `Paddy(Dhan)(Common)`, `Copra`, `Rice`), `category`, `is_active` | unique `name`; **separate from the crop catalogue** |
| `commodity_alias` | `commodity_id`, `raw_text`, `source`, `confirmed` | |
| `crop_commodity_link` | `(crop_id, commodity_id)` PK, `relation` (`same_product`·`related_product`), `note` | Only `same_product` links drive a crop's price charts. Paddy≠Rice, Green Chilli≠Dry Chilli, Coconut≠Copra, Cashew Nut≠processed cashew are `related_product` at most |
| `market_variety` | `id`, `commodity_id`, `name` | unique `(commodity_id, name)`; preserves AGMARKNET variety |
| `grade` | `id smallint`, `name` | unique `name` (e.g. `FAQ`, `Medium`, `Large`, `Non-FAQ`) |
| `advisory_rule` | `crop_id`, `stages text[]`, `condition jsonb`, `message`, `severity`, `source_title`, `source_url`, `is_active` | Crop + stage + weather/sensor condition; cited |

**Seed crops (20):** Paddy, Coconut, Cashew Nut, Arecanut, Mango, Banana, Pineapple, Jackfruit, Grapes, Pomegranate, Tomato, Onion, Potato, Brinjal, Green Chilli, Okra, Cabbage, Cauliflower, Dry Chilli, Sweet Potato. Commodity links are created only after checking actual commodity names in imported data.

---

## 5. Farms and crop lifecycle

### `farm`
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| owner_id | uuid → app_user (farmer) | unique `(owner_id, id)` for composite FKs |
| name | text not null | |
| village, taluka | text | |
| district_id, state_id | FK | required |
| lat, lng | numeric(9,6) null | optional |
| location_precision | text | `exact` · `village` · `district` |
| total_area, area_unit_id, area_ha | | |
| notes, created_at, updated_at, archived_at | | |

### `plot`
`id uuid PK`, `farm_id → farm` (unique `(farm_id, id)`), `name`, `area`, `area_unit_id`, `area_ha`, `soil_type` (`laterite`·`alluvial`·`black`·`red`·`sandy`·`loamy`·`clay`·`coastal_saline`·`unknown`), `irrigation_method` (`rainfed`·`drip`·`sprinkler`·`flood`·`canal`·`well`·`other`), `lat`, `lng`, `notes`, timestamps, `archived_at`. CHECK `area > 0`.

### `crop_cycle` (central entity)
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| farmer_id, farm_id | uuid | FK `(farmer_id, farm_id) → farm(owner_id, id)` |
| plot_id | uuid | FK `(farm_id, plot_id) → plot(farm_id, id)` |
| crop_id | int → crop | |
| variety_id | int → crop_variety null | |
| variety_text | text null | Farmer's own variety name when not in catalogue |
| season | text | `kharif` · `rabi` · `summer` · `perennial` · `other` |
| sowing_date | date not null | sowing or transplanting date |
| establishment_method | text | `direct_sowing` · `transplanting` · `planting` · `ratoon` · `other` |
| cultivated_area, area_unit_id, area_ha | | CHECK `area_ha <= plot.area_ha` in service |
| cultivation_method | text | `conventional` · `organic` · `natural` · `integrated` · `other` |
| expected_duration_days | int null | |
| duration_source | text | `calendar` · `variety` · `farmer` |
| calendar_id | int → crop_calendar null | |
| reported_stage, reported_stage_at | text, timestamptz | Latest **farmer-reported** stage (denormalised from updates) |
| estimated_stage | text null | **System estimate** from calendar + days since sowing |
| estimated_stage_basis | jsonb | calendar id/version, day count |
| expected_production_qty, expected_production_unit_id | | **Expected only — never stock** |
| status | text | `planned` · `active` · `harvesting` · `harvested` · `completed` · `abandoned` |
| notes, created_at, updated_at, archived_at | | |

Indexes: `(farmer_id, status)`, `(plot_id, sowing_date desc)`, `(crop_id, status)`.

### `crop_progress_update` (append-only)
`id`, `crop_cycle_id`, `author_user_id`, `update_date date`, `stage`, `notes`, `observations jsonb` (list of `{key, value, unit}` e.g. plant height cm, fruit count), `source_channel` (`web`·`whatsapp`·`assistant`), `corrects_update_id` (self FK, null), `created_at`. No UPDATE allowed (enforced in service; DB trigger blocks updates). Index `(crop_cycle_id, update_date desc)`.
`crop_progress_photo`: `(update_id, media_asset_id)` PK, `caption`.

### `crop_task`
`id`, `farmer_id`, `crop_cycle_id` null (general tasks allowed), `title`, `description`, `task_type` (`stage_reminder`·`activity`·`farmer_created`·`weather_alert`·`harvest_reminder`·`sensor_alert`), `due_date`, `due_time` null, `status` (`pending`·`done`·`skipped`·`cancelled`), `completed_at`, `origin` (`calendar`·`weather`·`sensor`·`system`·`farmer`·`assistant`), `origin_ref jsonb`, `remind_in_app bool`, `remind_whatsapp bool`, `last_reminded_at`, `snoozed_until`, timestamps. **Overdue is derived** (`status = 'pending' AND due_date < today IST`). Unique `(crop_cycle_id, origin_ref->>'activity_id', due_date)` prevents duplicate calendar tasks. Index `(farmer_id, status, due_date)`.

### `harvest_estimate` (history kept)
`id`, `crop_cycle_id`, `method` (`farmer_entered`·`calendar`·`variety_duration`·`stage_adjusted`), `window_start`, `window_end`, `quantity_low`, `quantity_high`, `unit_id`, `basis jsonb` (inputs and sources), `created_by` (user or null for system), `created_at`, `is_current bool`. Partial unique index `(crop_cycle_id) WHERE is_current`. CHECK `window_end >= window_start`.

---

## 6. Procurement

### `crop_availability` (farmer-published upcoming supply)
| Column | Notes |
|---|---|
| id uuid PK | |
| crop_cycle_id | → crop_cycle; partial unique `(crop_cycle_id) WHERE status IN ('draft','published','paused')` |
| farmer_id | owner |
| crop_id, variety_id, variety_text | copied from cycle at publish time |
| expected_from, expected_to | harvest window offered |
| quantity_estimate, quantity_unit_id | estimate, labelled as such |
| grade, quality_notes | optional |
| expected_price_per_unit, price_unit_id | optional farmer asking price |
| location_level | `district` · `taluka` · `village` — what buyers may see |
| show_farmer_name, show_photos, show_progress | farmer-controlled visibility |
| status | `draft` · `published` · `paused` · `closed` · `fulfilled` |
| published_at, last_confirmed_at | availability auto-pauses 21 days after last confirmation |
| created_at, updated_at | |

### `buyer_requirement`
`id`, `buyer_profile_id`, `created_by`, `crop_id`, `variety_id` null, `variety_text`, `any_variety bool`, `quantity`, `unit_id`, `min_lot_quantity` null, `grade_requirement`, `quality_specs jsonb`, `price_min`, `price_max`, `price_unit_id`, `period_start`, `period_end`, `delivery_location_text`, `delivery_district_id`, `delivery_lat`, `delivery_lng`, `max_distance_km` null, `logistics` (`buyer_pickup`·`farmer_delivery`·`either`), `special_requirements`, `status` (`draft`·`open`·`paused`·`fulfilled`·`closed`·`expired`), timestamps. CHECKs: `period_end >= period_start`, `price_max >= price_min`, `quantity > 0`. Index `(crop_id, status, period_start)`.

### `match`
`id`, `requirement_id`, `availability_id`, `engine_version`, `overall_score numeric(5,4)`, `factors jsonb` — list of `{factor, status: meets|partial|fails|unknown, score, weight, explanation}`, `hard_fail bool`, `status` (`suggested`·`viewed`·`dismissed_by_buyer`·`dismissed_by_farmer`·`converted`), `computed_at`. Unique `(requirement_id, availability_id)`. Index `(requirement_id, overall_score desc)`, `(availability_id, overall_score desc)`.

### `enquiry` / `enquiry_message`
Enquiry: `id`, `requirement_id` null, `availability_id` null, `match_id` null, `buyer_profile_id`, `farmer_id`, `initiated_by` (`buyer`·`farmer`), `subject`, `status` (`open`·`answered`·`closed`), timestamps. CHECK at least one of requirement/availability. Messages: `id`, `enquiry_id`, `sender_user_id`, `body`, `source_channel`, `created_at`.

### `offer` and `counter_offer`
Offer = one negotiation; original terms on the offer, later terms in counter-offers.
`offer`: `id`, `enquiry_id`, `match_id`, `requirement_id`, `availability_id`, `buyer_profile_id`, `farmer_id`, `initiated_by`, `quantity`, `unit_id`, `price_per_unit`, `price_unit_id`, `delivery_from`, `delivery_to`, `delivery_terms`, `quality_terms`, `message`, `status` (`pending`·`countered`·`accepted`·`rejected`·`withdrawn`·`expired`), `current_round smallint`, `expires_at`, `accepted_at`, `mandi_reference jsonb` (snapshot of the comparable price shown at offer time, with date and source), timestamps.
`counter_offer`: `id`, `offer_id`, `round_no`, `proposed_by` (`buyer`·`farmer`), same term columns, `message`, `status` (`pending`·`accepted`·`rejected`·`superseded`·`withdrawn`), `created_at`, `responded_at`. Unique `(offer_id, round_no)`.
Rules: exactly one pending proposal per offer; only the party that did **not** make the latest proposal can accept/reject/counter it; accepting creates a `procurement_order` in the same transaction.

### `procurement_order` / `order_status_event`
Order: `id`, `order_number` unique (`KT-YYYY-NNNNNN`), `offer_id` unique, `buyer_profile_id`, `farmer_id`, `crop_cycle_id`, `availability_id`, `agreed_quantity`, `unit_id`, `agreed_price_per_unit`, `price_unit_id`, `agreed_total` (stored), `delivery_from`, `delivery_to`, `delivery_terms`, `status` (`confirmed`·`awaiting_harvest`·`harvest_confirmed`·`ready_for_pickup`·`in_transit`·`delivered`·`completed`·`cancelled`·`disputed`), `fulfilled_quantity`, `cancel_reason`, timestamps.
Events: `id bigint`, `order_id`, `from_status`, `to_status`, `actor_user_id`, `note`, `created_at`. Allowed transitions enforced in the service (state machine).

### `produce_lot` / `lot_allocation`
Lot: `id`, `lot_code` unique, `crop_cycle_id`, `farmer_id`, `crop_id`, `variety_text`, `harvest_date`, `actual_quantity`, `unit_id`, `grade`, `quality_notes`, `reserved_quantity default 0`, `dispatched_quantity default 0`, `available_quantity` **generated** `= actual − reserved − dispatched`, `status` (`available`·`partially_reserved`·`fully_reserved`·`depleted`·`discarded`), timestamps. CHECK `reserved_quantity + dispatched_quantity <= actual_quantity`. "Remaining" in the UI = `actual − dispatched`.
Allocation: `id`, `lot_id`, `order_id`, `quantity`, `status` (`reserved`·`dispatched`·`released`), timestamps. Reservations lock the lot row (`SELECT … FOR UPDATE`).
**A ProduceLot exists only after harvest confirmation; expected quantities never appear here.**

---

## 7. Market data

### `price_observation` (one row per reported observation, de-duplicated across sources)
| Column | Type | Notes |
|---|---|---|
| id | bigint PK | |
| market_id | int → market | |
| commodity_id | int → commodity | |
| variety_id | int → market_variety | `Other`/unspecified is an explicit row, never null |
| grade_id | smallint → grade | same |
| unit_id | smallint → unit | canonical unit or `UNCONFIRMED:<raw>` |
| reported_date | date | |
| min_price, max_price, modal_price | numeric(12,2) null | Missing stays null; CHECK non-negative |
| arrival_qty | numeric(14,3) null | Only when the source provides it |
| arrival_unit_id | smallint null | |
| quality_flags | smallint default 0 | bitmask: 1 modal outside min–max, 2 extreme outlier, 4 bag-size/unit conflict, 8 conflicting sources |
| first_source_id | smallint | |
| source_count | smallint default 1 | number of independent provenance rows (shown, not used to weight) |
| created_at, updated_at | | |

Unique `(market_id, commodity_id, variety_id, grade_id, unit_id, reported_date)`. Indexes `(commodity_id, reported_date desc)`, `(market_id, commodity_id, reported_date desc)`, BRIN `(reported_date)`.

**Approximate size:** ~70 bytes/row + ~90 bytes of index per row → about 160 MB per million observations. With the 1 GB Neon free limit, the import profile reports the estimate before commit.

### `price_provenance`
`id bigint`, `observation_id`, `source_id`, `import_job_id` null, `sync_run_id` null, `source_record_id text` null, `market_alias_id`, `commodity_alias_id`, `unit_alias_id`, `raw_variety text`, `raw_grade text`, `retrieved_at`, `created_at`. Unique `(observation_id, source_id, coalesce(source_record_id,''))`. Original strings are preserved through the alias rows; the original file stays in R2.

### `price_conflict`
`id`, `observation_id`, `source_id`, `import_job_id`/`sync_run_id`, `existing_values jsonb`, `incoming_values jsonb`, `status` (`open`·`kept_existing`·`replaced`·`ignored`), `resolved_by`, `resolved_at`, `note`. Replacing requires an admin and is audited.

### `data_source`, `data_import_job`, `data_import_rejection_summary`, `data_sync_run`
- `data_source`: `id`, `code` (`agmarknet_import`·`datagov_api`·`krishlal_cleaned`·`manual`), `name`, `url`, `licence_note`.
- `data_import_job`: `id`, `source_id`, `uploaded_by`, `media_asset_id` (original file in R2), `file_name`, `file_sha256`, `file_size`, `format_adapter`, `options jsonb` (state filter, date range), `status` (`uploaded`·`profiling`·`profiled`·`importing`·`completed`·`completed_with_rejections`·`failed`·`cancelled`), `profile jsonb`, counts (`rows_total`, `rows_new`, `rows_provenance_only`, `rows_conflicts`, `rows_rejected`), `rejections_media_id` (full rejected-rows CSV in R2), `started_at`, `finished_at`, `error`. Partial unique `(source_id, file_sha256) WHERE status NOT IN ('failed','cancelled')`.
- `data_import_rejection_summary`: `job_id`, `reason_code`, `count`, `sample_rows jsonb` (≤20) — full rows live in the R2 CSV to save database storage.
- `data_sync_run`: `id`, `source_id`, `state_id`, `started_at`, `finished_at`, `status`, `latest_reported_date`, counts, `request_log jsonb`, `error`.

### `price_alert`
`id`, `user_id`, `commodity_id`, `market_id` null, `state_id` null, `variety_id` null, `unit_id`, `condition` (`above`·`below`·`change_pct`), `threshold`, `is_active`, `last_triggered_reported_date`, timestamps.

### `price_forecast_model` / `price_forecast`
Model: `id`, `commodity_id`, `market_id`, `variety_id`, `unit_id`, `model_type` (`seasonal_naive`·`ets`·`ridge_lags`·…), `params jsonb`, `train_start`, `train_end`, `test_start`, `test_end`, `mae`, `rmse`, `baseline_mae`, `baseline_rmse`, `passed_gate`, `gate_report jsonb`, `version`, `trained_at`.
Forecast: `id bigint`, `model_id`, `issued_on`, `target_date`, `horizon_days`, `predicted_modal`, `lower`, `upper`, `created_at`. Only models with `passed_gate = true` are visible to users.

---

## 8. Weather and IoT

- `weather_location`: `id`, `lat_grid`, `lng_grid` (0.1° grid), unique pair.
- `weather_snapshot`: `id bigint`, `location_id`, `provider`, `fetched_at`, `current jsonb`, `hourly jsonb`, `daily jsonb`, `is_simulated`. Keep latest + 7 days.
- `weather_alert`: `id`, `location_id`, `alert_type` (`heavy_rain`·`high_wind`·`heat`·`cold`), `severity`, `starts_at`, `ends_at`, `message`, `advisory_rule_id` null (crop-stage advice only via a rule), `official bool default false`, `created_at`.
- `sensor_device`: `id uuid`, `serial_number unique`, `model`, `hardware_version`, `firmware_version`, `plot_id` null, `installed_at`, `depth_cm`, `position_note`, `expected_interval_sec`, `token_hash`, `token_rotated_at`, `status` (`registered`·`active`·`offline`·`retired`), `last_seen_at`, `is_simulated`, `created_by`, timestamps.
- `sensor_calibration`: `id`, `device_id`, `metric`, `method` (`gravimetric_two_point`·`gravimetric_multi_point`·`factory`), `coefficients jsonb`, `soil_type`, `valid_from`, `valid_to`, `rmse`, `evidence_media_id`, `notes`, `is_active`, `created_by`, `created_at`.
- `sensor_reading`: `id bigint`, `device_id`, `metric` (`soil_moisture_raw`·`soil_temperature_c`·`battery_v`), `recorded_at`, `received_at`, `raw_value numeric(10,3)`, `calibrated_value numeric(8,3) null`, `calibration_id` null, `quality` (`ok`·`out_of_range`·`clock_skew`), `is_simulated`. Unique `(device_id, metric, recorded_at)`; index `(device_id, metric, recorded_at desc)`. Retention: raw readings older than 180 days are downsampled to hourly averages.
- `sensor_alert`: `id`, `device_id`, `alert_type` (`offline`·`out_of_range`·`moisture_threshold`), `opened_at`, `resolved_at`, `details jsonb`.

---

## 9. AI, news and communication

- `conversation`: `id`, `user_id`, `channel` (`web`·`whatsapp`), `title`, `created_at`, `last_message_at`.
- `message`: `id`, `conversation_id`, `role` (`user`·`assistant`·`tool`), `content`, `tool_name`, `tool_calls jsonb`, `citations jsonb` (documents, records, as-of times), `model`, `input_tokens`, `output_tokens`, `latency_ms`, `created_at`.
- `pending_ai_action`: `id`, `conversation_id`, `user_id`, `action_type`, `payload jsonb`, `summary`, `status` (`pending`·`confirmed`·`cancelled`·`expired`·`failed`), `expires_at`, `result_entity jsonb`, timestamps.
- `knowledge_document`: `id`, `title`, `publisher`, `source_url`, `published_on`, `licence`, `language`, `crop_ids int[]`, `state_ids smallint[]`, `media_asset_id`, `status` (`uploaded`·`processing`·`ready`·`failed`·`retired`), `chunk_count`, `uploaded_by`, timestamps.
- `knowledge_chunk`: `id bigint`, `document_id`, `chunk_index`, `content`, `token_count`, `embedding vector(1024)`, `tsv tsvector` (generated), `metadata jsonb`. HNSW index `embedding vector_cosine_ops`; GIN on `tsv`.
- `news_source`: `id`, `name`, `type` (`gnews`·`rss`), `url`, `is_active`, `last_fetched_at`.
- `news_article`: `id`, `source_id`, `url`, `url_hash unique`, `title`, `publisher`, `published_at`, `fetched_at`, `language`, `snippet`, `content_excerpt`, `title_fingerprint`, `duplicate_of_id` null.
- `news_insight`: `id`, `article_id`, `relevance`, `commodity_ids int[]`, `crop_ids int[]`, `raw_commodities text[]`, `state_ids`, `district_ids`, `event_type`, `supply_direction`, `demand_direction`, `price_direction` (`up`·`down`·`neutral`·`unclear`), `affected_from`, `affected_to`, `confidence`, `evidence_quote`, `model`, `prompt_version`, `created_at`. Unique `(article_id, prompt_version)`; GIN on arrays.
- `whatsapp_account_mapping`: `id`, `user_id`, `wa_id`, `phone_e164`, `display_name`, `verified_at`, `consent_opted_in_at`, `opted_out_at`, `last_inbound_at` (24-h window), `status` (`active`·`inactive`), timestamps. Partial unique `(wa_id) WHERE status='active'` and `(user_id) WHERE status='active'`.
- `whatsapp_link_code`: `id`, `user_id`, `code_hash`, `expires_at`, `attempts`, `used_at`.
- `whatsapp_webhook_event`: `id bigint`, `event_key unique`, `event_type` (`message`·`status`·`other`), `payload jsonb`, `received_at`, `processed_at`, `status` (`received`·`processed`·`ignored`·`failed`), `attempts`, `error`. Payloads purged after 30 days.
- `whatsapp_message`: `id`, `mapping_id` null, `wa_id`, `direction`, `wa_message_id unique` null, `conversation_id` null, `notification_delivery_id` null, `message_type` (`text`·`interactive`·`image`·`audio`·`template`·`reaction`·`other`), `template_name`, `body`, `payload jsonb`, `media_asset_id`, `status` (`received`·`queued`·`sent`·`delivered`·`read`·`failed`), `error_code`, `error_title`, `is_simulated`, `created_at`, `status_updated_at`.
- `whatsapp_conversation_state`: `mapping_id PK`, `flow` (`none`·`progress_update`·`counter_offer`·`price_query`), `step`, `context jsonb`, `expires_at`, `updated_at`.
- `tts_audio`: `id`, `text_hash`, `language`, `voice`, `provider`, `media_asset_id`, `duration_ms`, `created_at`; unique `(text_hash, language, voice, provider)`.

---

## 10. Transactions and concurrency

| Operation | Transaction boundary |
|---|---|
| Accept offer / counter-offer | Lock offer row → validate pending proposal → set statuses → create order + status event → notifications (outbox) → audit — one transaction |
| Confirm harvest | Create `produce_lot` → set cycle status → update linked orders to `harvest_confirmed` → notifications |
| Allocate lot to order | `SELECT … FOR UPDATE` on lot → check available → insert allocation → update reserved quantity |
| Import chunk | One transaction per 5,000 rows; job counters updated per chunk; resumable |
| WhatsApp event | Insert event (unique key) commits before processing; processing is its own transaction |

## 11. Backup and recovery

- Neon free plan: 6-hour instant restore window ([Neon](https://neon.com/docs/introduction/free-tier)).
- Nightly `pg_dump --format=custom` via GitHub Actions → encrypted (age) → R2 `backups/` (14-day retention).
- Quarterly (and before the final demo): restore drill into a Neon branch, run smoke tests.

## 12. Migrations

- Alembic, one revision per change, reviewed; `alembic check` in CI fails on model/migration drift.
- Alembic uses the **direct** (non-pooled) Neon URL; the app uses the **pooled** URL with psycopg `prepare_threshold=None` (PgBouncer transaction mode).
- Destructive changes require a two-step migration (add → backfill → drop in a later release).
