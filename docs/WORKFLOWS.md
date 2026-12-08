# KrishiTech — Workflows, State Machines and Transaction Rules

Status: Phase 1, revision 2.1 (8 Dec 2026) — approved; implementation reference. This document is the single reference for lifecycle and status rules. [DATABASE_SCHEMA.md](../DATABASE_SCHEMA.md) holds the columns and constraints, [API_SPECIFICATION.md](../API_SPECIFICATION.md) the endpoints; where wording differs, this document's rules apply and the others must be corrected.

Contents: 1 Crop cycle lifecycle · 2 Harvest events and produce lots · 3 Procurement order status rules · 4 End-to-end procurement · 5 Forgotten password and reset · 6 Market-data import review · 7 Invariants tested in CI

---

## 1. Crop cycle lifecycle

There are three lifecycle **behaviours**. Which behaviour a crop uses is configuration: each crop has an admin-editable default and a list of allowed behaviours; the farmer picks one (pre-filled with the default) when creating a crop cycle, and it is then fixed for that cycle. Banana, for example, defaults to perennial (ratoon practice) but a farmer growing a single crop without ratoon can choose single harvest. Services never decide behaviour from a crop's name.

| Lifecycle type | Meaning | Seed default for (admin-editable; other types may be allowed per crop) |
|---|---|---|
| `annual_single_harvest` | One harvest ends the crop | Paddy, Onion, Potato, Cabbage, Cauliflower, Sweet Potato |
| `annual_multi_harvest` | Repeated pickings within one season | Tomato, Brinjal, Okra, Green Chilli, Dry Chilli |
| `perennial` | One planting harvested across many seasons (trees, vines, ratoon crops) | Coconut, Cashew Nut, Arecanut, Mango, Jackfruit, Banana, Pineapple, Grapes, Pomegranate |

```mermaid
stateDiagram-v2
  direction LR
  state "Annual — single harvest" as S {
    state "planned" as planned_s
    state "active" as active_s
    state "completed" as completed_s
    state "abandoned" as abandoned_s
    [*] --> planned_s: create
    planned_s --> active_s: sowing date reached / farmer starts
    active_s --> completed_s: harvest event (final by default)
    planned_s --> abandoned_s: abandon
    active_s --> abandoned_s: abandon
  }
  state "Annual — multiple pickings" as M {
    state "planned" as planned_m
    state "active" as active_m
    state "in_harvest" as in_harvest_m
    state "completed" as completed_m
    state "abandoned" as abandoned_m
    [*] --> planned_m: create
    planned_m --> active_m: sowing date reached / farmer starts
    active_m --> in_harvest_m: first harvest event (not final)
    active_m --> completed_m: harvest event marked final
    in_harvest_m --> in_harvest_m: further harvest events
    in_harvest_m --> completed_m: final harvest event, or farmer "close cycle"
    active_m --> abandoned_m: abandon
    in_harvest_m --> abandoned_m: abandon
  }
  state "Perennial" as P {
    state "planned" as planned_p
    state "active" as active_p
    state "in_production" as in_production_p
    state "retired" as retired_p
    state "abandoned" as abandoned_p
    [*] --> planned_p: create
    planned_p --> active_p: planting recorded (establishing, not yet bearing)
    active_p --> in_production_p: first harvest event or farmer "start season"
    in_production_p --> in_production_p: harvest events, any season
    in_production_p --> retired_p: retire planting (only exit)
    active_p --> retired_p: retire
    active_p --> abandoned_p: abandon
  }
```

Rules:

1. **A perennial cycle is never completed by a harvest.** `is_final_harvest` is always `false` for perennial harvest events; the cycle stays `in_production` across seasons until the farmer explicitly retires the planting.
2. **A multi-harvest cycle is never completed by guesswork.** It ends only on a harvest event the farmer marks final, or the farmer's "close cycle". After the estimated window ends, the farmer gets a reminder asking whether picking is over.
3. **A single-harvest cycle** completes on its harvest event. If the farmer unticks "final" (for example, a second cut of fodder), the cycle behaves like a multi-harvest cycle from then on; the cycle's `lifecycle_type` itself does not change.
4. **Seasons (perennials).** `current_season_label` (for example `2026-27`) groups progress updates, harvest estimates, availability and harvest events by season. "Start season" sets it; the seasonal stages (vegetative → flowering → fruiting → maturity → harvesting) repeat each season. The calendar for a perennial uses `anchor = annual_season`, so stage offsets restart from `season_start_month/day` each year.
5. **Completing, retiring or abandoning a cycle never edits existing lots or orders.** Open orders keep their status; the farmer is warned if any order on the cycle is not fully allocated.
6. Voiding the **final** harvest event re-opens a cycle to `in_harvest` (multi) or `active` (single), provided none of its lots is allocated.

## 2. Harvest events and produce lots

```mermaid
flowchart LR
  CC[CropCycle] -->|1..n| HE[HarvestEvent<br/>date · season · sequence · final?]
  HE -->|1..n| PL[ProduceLot<br/>actual quantity · grade]
  PL -->|0..n| LA[LotAllocation<br/>reserved · dispatched · released]
  LA -->|n..1| PO[ProcurementOrder]
```

| Rule | Detail |
|---|---|
| Stock exists only as lots | Expected quantities (estimates, availability) are never stock. A lot exists only because a farmer recorded a harvest event. |
| One event, several lots | A picking can be split into lots, typically one per grade. Totals are summed only in base units: each lot stores `quantity_base` (kg or pieces), and `harvest_event.total_quantity_base` = sum of its lots. Lots in one event may use different units of the **same kind** (quintal + kg); mass and count cannot be mixed (422 `incompatible_units`). Mass ↔ count is never converted automatically. Full rules: [DATABASE_SCHEMA §1.1](../DATABASE_SCHEMA.md#11-unit-compatibility-and-normalisation-harvests-lots-orders). |
| Sequence | `sequence_no` increases per cycle; dates may repeat (two pickings in one day) but sequence cannot. |
| Corrections | Lots can be regraded or have notes edited; quantity changes on an allocated lot are refused (release first). An event can be voided only while none of its lots is allocated; voided events and their lots stay in the database, marked void. |
| Notification, not status | Recording an event notifies buyers whose open orders on that cycle are not fully allocated ("New harvest recorded: 4 q Grade A available"). **It never changes any order's status.** |
| Lot ownership | `produce_lot.harvest_event_id` is NOT NULL; the composite FK `(crop_cycle_id, harvest_event_id)` guarantees a lot belongs to its event's cycle. |

## 3. Procurement order status rules

An order is created when an offer is accepted. **Its status changes only for one of four reasons: its own allocations changed, a party took a permitted manual step, an order change request was accepted, or it was cancelled/disputed.** Harvest events, cycle completion and availability changes never move it.

```mermaid
stateDiagram-v2
  [*] --> confirmed: offer accepted
  confirmed --> partially_allocated: allocation added, 0 < allocated < agreed
  confirmed --> allocated: allocation added, allocated = agreed
  partially_allocated --> partially_allocated: more allocated, still < agreed
  partially_allocated --> allocated: allocated = agreed (incl. after accepted quantity reduction)
  partially_allocated --> confirmed: all allocations released
  allocated --> partially_allocated: allocation released
  allocated --> ready_for_pickup: farmer marks ready
  ready_for_pickup --> in_transit: farmer marks dispatched (allocations → dispatched)
  in_transit --> delivered: buyer confirms receipt (received quantity)
  delivered --> completed: buyer completes, or auto after 7 days without dispute
  confirmed --> cancelled: either party, reason
  partially_allocated --> cancelled: either party, reason (allocations released)
  allocated --> cancelled: either party, reason (allocations released)
  ready_for_pickup --> cancelled: either party, reason (allocations released)
  in_transit --> disputed: either party
  delivered --> disputed: buyer, within 7 days
  disputed --> completed: admin resolves
  disputed --> cancelled: admin resolves
```

| Status | Entered when | Who / what | Quantity condition |
|---|---|---|---|
| `confirmed` | Offer accepted; or every allocation released | System | `allocated_quantity = 0` |
| `partially_allocated` | An allocation is added or released | System, from allocation totals | `0 < allocated_quantity < agreed_quantity` |
| `allocated` | Allocations reach the agreed quantity, or an accepted change request lowers `agreed_quantity` to what is already allocated | System | `allocated_quantity = agreed_quantity` |
| `ready_for_pickup` | Farmer action | Farmer | Requires `allocated` |
| `in_transit` | Farmer marks dispatched | Farmer | All reserved allocations become `dispatched`; `dispatched_quantity = allocated_quantity` |
| `delivered` | Buyer confirms receipt | Buyer | `received_quantity` recorded; a difference from `dispatched_quantity` is shown, and the buyer may raise a dispute |
| `completed` | Buyer completes, or 7 days after `delivered` without a dispute (`system`) | Buyer / system | — |
| `cancelled` | Either party before dispatch; admin when resolving a dispute | Party / admin | All non-dispatched allocations released, lots freed |
| `disputed` | Either party after dispatch | Party | — |

**Allocation rules** (one transaction; lot row locked first, then the order row):
1. Lot and order belong to the same farmer and the same crop, and their units are of the same kind (mass or count); the lot's grade meets the order's grade requirement when one is set.
2. Compared in base units: `quantity_base ≤ lot available base` and `order allocated base + quantity_base ≤ order agreed base` (both enforced; over-allocation is refused with 409).
3. A lot from a different cycle of the same crop (for example last season's stored coconuts) is allowed only if the buyer accepts it; the acceptance is recorded in the audit entry.
4. Allowed only while the order is `confirmed`, `partially_allocated` or `allocated` (to swap lots). Releasing after dispatch is refused.
5. The new status is computed from the order's totals after the change, and an `order_status_event` with `trigger = allocation_changed` is written.

**Shortfall.** If the farmer records a final harvest (or retires/closes the cycle) and an order on it is still `partially_allocated`, both parties are notified and the order shows `shortfall_quantity`. The order does **not** change by itself. It is resolved by an accepted `order_change_request` (`reduce_quantity` → may become `allocated`; `extend_delivery_window`; `cancel_remaining` → quantity reduced to what is allocated) or by cancellation.

## 4. End-to-end procurement

```mermaid
sequenceDiagram
  participant F as Farmer
  participant S as KrishiTech services
  participant B as Buyer
  F->>S: Crop cycle (Okra, multi-harvest) + availability published
  B->>S: Requirement (Okra 10 q, 5–28 Feb)
  S-->>B: Match with factor explanation
  B->>S: Offer 10 q @ ₹2,700/q
  F->>S: Counter ₹2,850/q
  B->>S: Accept → order KT-2027-000123 status confirmed
  F->>S: Harvest event #1 (6 Feb): lot A 4 q Grade A
  S-->>B: Notification: harvest recorded (order unchanged: confirmed)
  F->>S: Allocate lot A 4 q → order partially_allocated (4/10)
  F->>S: Harvest event #2 (13 Feb): lot B 6 q Grade A
  F->>S: Allocate lot B 6 q → order allocated (10/10)
  F->>S: Ready for pickup → in transit
  B->>S: Delivered (received 10 q) → completed
```

## 5. Forgotten password and reset

```mermaid
sequenceDiagram
  participant U as User (signed out)
  participant W as Web app
  participant A as API
  participant C as Channel (email / WhatsApp)
  U->>W: Forgot password → email or phone
  W->>A: POST /api/v1/auth/password/forgot {identifier}
  A->>A: rate-limit, look up account silently
  alt account with verified email
    A->>C: email link with token (30 min)
  else phone linked to opted-in WhatsApp + approved auth template
    A->>C: 6-digit code (10 min)
  else no usable channel
    A->>A: nothing sent (page suggests contacting an admin)
  end
  A-->>W: 202 same generic message in every case
  U->>W: opens link / enters code + new password
  W->>A: POST /api/v1/auth/password/reset/verify, then /reset
  A->>A: check hash, expiry, attempts (≤5), unused
  A->>A: set argon2id hash · mark token used · revoke all sessions · audit
  A-->>W: 204 → user signs in again
```

| Rule | Value |
|---|---|
| Response | Always 202 with the same body; timing padded so existence cannot be inferred |
| Token | 256-bit random (link) or 6-digit code; only a SHA-256 hash stored; single use; a new request revokes older unused tokens |
| Expiry | Email link 30 min · WhatsApp code 10 min · admin link 24 h |
| Limits | 3 requests per identifier per hour · 10 per IP per hour · 5 wrong code attempts locks the token |
| After reset | Same password policy as registration; all sessions revoked; confirmation notification on every available channel; audit entry |
| Admin route | Admin issues a one-time link for a user who cannot receive email or WhatsApp (common for farmers); link shown once, audited. Admin never sees or sets the password |
| Availability by phase | Phase 2: admin link + `EMAIL_MODE=console` for development. Real email when an SMTP provider is chosen and tested. WhatsApp code after an authentication template is approved (Phase 8, charged per message — needs cost approval) |

## 6. Market-data import review

```mermaid
stateDiagram-v2
  direction LR
  [*] --> uploaded
  uploaded --> profiling
  profiling --> profiled
  profiled --> importing: admin commits
  profiled --> cancelled
  importing --> completed: no quarantined rows
  importing --> completed_with_quarantine: some rows quarantined or rejected by rule
  importing --> failed
```

```mermaid
stateDiagram-v2
  direction LR
  [*] --> pending_review: row unusable as a price
  [*] --> rejected_by_rule: matches an APPROVED import_rule
  pending_review --> released: admin releases (observation + flag 16)
  pending_review --> rejected_by_admin: admin rejects with note
  rejected_by_admin --> released: admin reverses (audited)
  rejected_by_rule --> released: rule retired / admin override (audited)
```

| Row outcome | Rule |
|---|---|
| Imported | Valid row |
| Imported, flagged | Usable but unusual (modal outside range, outlier, bag-size/unit conflict, conflicting sources, partial zeros). Kept and shown with a marker; outliers excluded from forecasts/averages by default; **never deleted** |
| Quarantined (`pending_review`) | Cannot be stored as a price without guessing: all prices zero, unparseable date, non-numeric or negative price, missing market/commodity, min > max, unmapped unit. Raw row kept |
| Rejected by rule | Only when an **approved**, documented, source-specific `import_rule` matches. Raw row still kept |

Import-rule life cycle: `proposed` (admin writes condition, action and evidence) → `approved` (a different admin when two or more exist; audited) → `retired`. Each job records which rule versions it applied. No rules are approved at launch.

## 7. Invariants tested in CI

| # | Invariant |
|---|---|
| I1 | Recording, voiding or finalising a harvest event leaves every order's status unchanged |
| I2 | A perennial cycle with any number of harvest events across seasons stays `in_production` until retired |
| I3 | A multi-harvest cycle reaches `completed` only through a final event or "close cycle" |
| I4 | For every order: `allocated_quantity` = sum of its reserved + dispatched allocations ≤ `agreed_quantity`, and status matches the table in §3 |
| I5 | For every lot: `reserved + dispatched ≤ actual`; every lot has a non-void harvest event, or is itself void |
| I11 | Every harvest event's `total_quantity_base` equals the sum of its lots' `quantity_base`, and all its lots share one `base_kind`; no total is ever computed from mixed kinds |
| I12 | No service branches on a crop name; changing a crop's default lifecycle type affects only cycles created afterwards |
| I6 | Concurrent allocations of the same lot never over-allocate (parallel test) |
| I7 | No price row is deleted by an import; every input row is accounted for: imported + provenance-only + duplicates-in-file + quarantined + rejected-by-rule = rows read |
| I8 | Without an approved rule, `rows_rejected_by_rule = 0` |
| I9 | `price_observation.variety_id`, `grade_id`, `unit_id` are NOT NULL (migration test) |
| I10 | Forgot-password responses are identical for existing and non-existing accounts |
