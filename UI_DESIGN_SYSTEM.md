# KrishiTech — UI Design System

Status: Phase 1, revision 2 (8 Dec 2026) — awaiting approval. Visual direction: **hybrid** — a premium SaaS dashboard structure with a nature-inspired AgriTech identity. Screen designs are in the KrishiTech design canvas (pages: Design system, Sign-in & onboarding, Farmer, Buyer, WhatsApp, Admin — 17 artboards); PNG and standalone HTML copies are in `docs/design/png/` and `docs/design/standalone/`.

Stack: Next.js · TypeScript · Tailwind CSS · shadcn/ui (themed) · Framer Motion · Recharts · React Hook Form + Zod · lucide-react icons · next-intl.

---

## 1. Principles

1. **Farmer first.** Large touch targets (≥48 px), one primary action per screen, plain words ("Add crop", "Update progress"), guided steps instead of long forms, mobile layout designed first.
2. **Honest data.** Every price, forecast, weather value and sensor reading shows where it came from and how old it is. Estimates look different from confirmed facts. Simulated data is always labelled.
3. **Role-specific, not re-skinned.** Farmer, Buyer and Admin each get pages built around their own jobs.
4. **Calm motion.** Short (150–300 ms), purposeful, off when the user prefers reduced motion.
5. **Accessible.** WCAG 2.2 AA contrast, full keyboard support, visible focus, labels on every input, screen-reader text for charts.

---

## 2. Colour tokens

| Token | Hex | Use | Contrast note |
|---|---|---|---|
| `forest-950` | `#0B2A20` | Sidebar background, hero panels | White text ≥ 14:1 |
| `forest-800` | `#14503A` | Primary button hover, headings on light | |
| `forest-700` | `#1B5E43` | **Primary** buttons, active nav, links | White text ≈ 7.6:1 |
| `leaf-600` | `#3E8E3A` | Success icons, positive deltas, progress fill | Use ≥18 px text or icons on white |
| `leaf-500` | `#5BAA4A` | Chart series 2, highlights | Not for body text |
| `soft-100` | `#E6F2E0` | Selected rows, success backgrounds, stage chips | |
| `soft-50` | `#F2F8EE` | Subtle section backgrounds | |
| `offwhite` | `#FAF8F3` | App background | |
| `surface` | `#FFFFFF` | Cards, dialogs, inputs | |
| `charcoal-900` | `#1E2420` | Body text | ≈ 15:1 on offwhite |
| `charcoal-600` | `#56605A` | Secondary text | ≈ 6:1 on white |
| `line` | `#E3E6DF` | Borders, dividers | |
| `gold-500` | `#D9A21B` | **Harvest accent**: harvest window, highlights, featured badges, chart series 3 | Never as text on white |
| `gold-100` | `#FBF1D6` | Harvest/estimate backgrounds | `gold-800` text on it |
| `gold-800` | `#7A5A0E` | Text on gold backgrounds | ≈ 6.5:1 on gold-100 |
| `warning-700` / `warning-50` | `#B54708` / `#FEF4E6` | Stale data, overdue | Distinct hue from harvest gold |
| `danger-700` / `danger-50` | `#B42318` / `#FDECEA` | Errors, rejected, failed | |
| `info-700` / `info-50` | `#1D5FA8` / `#EAF2FB` | Information, links in tables | |
| `sim-700` / `sim-50` | `#6B4FA0` / `#F1ECF8` | **Simulated / demo data** badge only | Unique hue so it is never confused |

Charts: modal line `forest-700`; min–max band `leaf-500` at 18% opacity; comparison markets `forest-700`, `gold-500`, `info-700`, `charcoal-600`; forecasts dashed with a shaded interval.

Dark mode: tokens are defined as CSS variables so a dark theme can be added later; v1 ships light only.

## 3. Typography

- Font: **Inter** (variable, via `next/font`), fallback `system-ui`; **Noto Sans Devanagari** loaded for `kok`, `mr`, `hi` locales.
- Numbers: `font-variant-numeric: tabular-nums` in prices, quantities, tables.

| Style | Size / line height | Weight | Use |
|---|---|---|---|
| Display | 32 / 40 | 600 | Dashboard greeting, key figures |
| H1 | 24 / 32 | 600 | Page titles |
| H2 | 20 / 28 | 600 | Section titles |
| H3 | 16 / 24 | 600 | Card titles |
| Body | 16 / 24 | 400 | Default (farmer screens never go smaller for content) |
| Small | 14 / 20 | 400–500 | Tables, secondary text (buyer/admin) |
| Caption | 12 / 16 | 500 | Source lines, timestamps, badges |

## 4. Layout, spacing, shape

- 4 px base grid; common gaps 8 / 12 / 16 / 24 / 32.
- Content width: max 1280 px; forms max 640 px.
- Breakpoints: `sm 640`, `md 768`, `lg 1024`, `xl 1280`.
- Radius: inputs/badges 8 px (pills 999 px), buttons 12 px, cards 16 px, hero panels 24 px.
- Shadows: `card` `0 1px 2px rgba(17,59,44,.06), 0 4px 12px rgba(17,59,44,.04)`; `raised` (popovers, dialogs) `0 12px 32px rgba(17,59,44,.12)`.
- Touch targets: ≥48 × 48 px on farmer screens, ≥40 px elsewhere.

## 5. Motion

| Token | Duration | Easing | Use |
|---|---|---|---|
| `micro` | 150 ms | `cubic-bezier(.2,0,0,1)` | Button hover/press (`scale .98`), toggles, chips |
| `enter` | 200 ms | same | Card fade-up (8 px), list items, toasts |
| `panel` | 250 ms | same | Sidebar collapse, sheets, tabs indicator |
| `page` | 300 ms | same | Route transition (fade + 6 px), dialogs (scale .97 → 1) |
| `number` | 300 ms | ease-out | Stat number transitions |
| `stagger` | 40 ms, max 6 items | — | Dashboard card entrance |
| `timeline` | 300 ms per segment | ease-out | Crop stage progress fill |

- `prefers-reduced-motion: reduce` → no transforms or stagger; opacity fades ≤150 ms; charts render without animation.
- Skeletons use a subtle shimmer (1.2 s) that stops under reduced motion.
- Only `transform` and `opacity` are animated (no layout thrash).

## 6. Components

### Primitives (shadcn/ui, themed)
Button (primary, secondary, outline, ghost, destructive; sizes sm/md/lg/xl-farmer), Input, Textarea, Select, Combobox, DatePicker, Checkbox, RadioGroup, Switch, Tabs, Dialog, Sheet, Drawer (mobile), DropdownMenu, Tooltip, Popover, Toast (Sonner), Badge, Avatar, Table, Pagination, Skeleton, Progress, Separator, Command (search), Breadcrumb, Alert.

### KrishiTech components (`components/kt/`)
| Component | Purpose |
|---|---|
| `RoleShell` | Sidebar (desktop) + top bar + bottom nav (farmer mobile); page transition wrapper |
| `PageHeader` | Title, description, primary action, breadcrumbs |
| `StatCard` | Figure with label, delta, optional sparkline; animated number |
| `StageTimeline` | Nine crop stages; reported stage (solid) vs system-estimated stage (outlined marker) with legend |
| `HarvestWindowBar` | Date range bar in gold with "estimate" label and confidence basis; for perennials shows the current season |
| `LifecycleBadge` | "Single harvest" · "Multiple pickings" · "Perennial · season 2026-27" |
| `HarvestEventList` | Harvest events in sequence (date, quantity, final marker, lots created) with "Record harvest" action |
| `CropCycleCard` | Crop, plot, days since sowing, stage, next task, harvest window |
| `TaskItem` | Checkbox-style one-tap done, overdue state, source chip (calendar/weather/me) |
| `ProgressUpdateForm` | Stage picker (large chips), note, photos, observations; 3 taps minimum path |
| `PriceCard` | Modal price + min–max, unit (with "unconfirmed" when needed), market, **reported date**, source, stale badge |
| `SourceLine` | "Source: data.gov.in · reported 26 Nov 2026 · retrieved 20:41 IST" |
| `StaleBadge` | Warning chip with reason |
| `SimulatedBadge` | Purple "Demo data" chip; required on any simulated value |
| `EstimateTag` | Gold "Estimate" chip for expected quantities/windows |
| `PriceChart` | Recharts: min–max band + modal line; gaps shown as gaps, never interpolated |
| `MarketCompareChart` | Multi-market lines, same unit only, excluded markets listed |
| `MatchFactorList` | Each factor with status icon (meets/partial/fails/unknown), plain explanation, weight |
| `OfferThread` | Negotiation rounds as a timeline; whose turn it is; mandi reference snapshot |
| `OrderStatusStepper` | Order states with timestamps |
| `LotQuantityBar` | Actual vs reserved vs dispatched vs available |
| `OrderAllocationBar` | Agreed vs allocated vs dispatched vs received for an order; shortfall shown in warning colour |
| `QuarantineReasonChip` | Reason code in plain words (e.g. "All prices zero") with outcome: flagged · quarantined · rejected by rule |
| `QuantityInput` / `AreaInput` | Number + unit select (kg/quintal/tonne; acre/hectare/guntha) with conversion hint |
| `WeatherStrip` | 7-day forecast, rain alerts, source + time |
| `SensorChart` | Raw vs calibrated series, "uncalibrated" banner, device status |
| `AssistantPanel` | Chat with citations, tool-activity chips, confirm-action cards, Listen (TTS) button |
| `ConfirmActionCard` | AI-proposed write: summary, Confirm / Cancel |
| `EmptyState`, `ErrorState`, `LoadingState` | Consistent states (below) |
| `VerificationBanner` | Buyer verification status and next step |
| `WhatsAppLinkCard` | Link code, `wa.me` button, consent status |

### States (every data view has all four)
| State | Pattern |
|---|---|
| Loading | Skeleton matching the final layout (no spinners on full pages) |
| Empty | Illustration-free icon, one sentence, one action ("No crops yet — Add your first crop") |
| Error | What failed in plain words, Retry, `request_id` in a details toggle |
| Success | Toast for quick actions; inline confirmation panel for important ones (offer accepted, harvest recorded) |

### Forms
- React Hook Form + Zod; inline validation on blur, summary at top for long forms.
- Guided multi-step for: farmer registration, add farm, **add crop cycle** (3 steps: where → what & when → expectations), buyer registration, verification, new requirement, offer.
- Units always visible next to numbers; dates use a calendar picker with typed fallback.

### Tables (buyer/admin)
Sticky header, sortable columns, filters in a toolbar, row actions in a menu, 20 rows per page, responsive collapse to cards below 768 px.

---

## 7. Formatting conventions

| Type | Format | Example |
|---|---|---|
| Currency | `Intl.NumberFormat('en-IN', {style:'currency', currency:'INR'})` | ₹2,45,000.00 → shown ₹2,45,000 when whole |
| Price per unit | amount + "/" + unit | ₹2,100 / quintal |
| Quantity | Indian grouping + unit | 1,250 kg · 12.5 quintal |
| Date | `d MMM yyyy` | 26 Nov 2026 |
| Time | 24-h with IST label on data sources | 20:41 IST |
| Relative | for recency only, always with absolute on hover | "11 days ago" |
| Area | number + unit, hectares in brackets when converted | 2 acre (0.81 ha) |

---

## 8. Role navigation and page structure

### Farmer
Mobile bottom nav: **Home · Crops · Prices · Buyers · More**. Desktop sidebar:

| Page | Route | Main content |
|---|---|---|
| Dashboard | `/farmer` | Greeting + weather strip; today's tasks; active crop cycles; new offers; price snapshot for my crops; alerts |
| My farms | `/farmer/farms`, `/farmer/farms/[id]` | Farms list; farm detail with plots, area, location |
| Plot details | `/farmer/plots/[id]` | Plot info, crop history, current cycle, sensors, weather |
| Crop cycles | `/farmer/crops`, `/farmer/crops/new`, `/farmer/crops/[id]` | List by status; 3-step add (planting date precision and plant count for perennials); cycle detail: LifecycleBadge, StageTimeline, harvest window, harvest events with lots, updates, tasks, availability; Close cycle (multi-harvest) / Retire planting (perennial) |
| Crop progress | `/farmer/crops/[id]/update` | Large-chip stage picker, photo, note |
| Tasks | `/farmer/tasks` | Today / Upcoming / Overdue / Done |
| Mandi prices | `/farmer/prices`, `/farmer/prices/[crop]` | My crops first; latest by market; trend chart; compare markets; alerts |
| Buyer opportunities | `/farmer/opportunities` | Matching requirements with factor explanations; publish availability CTA |
| Offers & enquiries | `/farmer/offers`, `/farmer/offers/[id]` | Received offers, whose turn, accept/counter/reject, mandi reference |
| Harvest & lots | `/farmer/crops/[id]/harvest/new`, `/farmer/harvest`, `/farmer/harvest/lots/[lot]` | Record harvest event (date, one or more lots by grade, final picking toggle where allowed); all harvest events and lots with quantities |
| Orders | `/farmer/orders/[id]` | Order stepper, OrderAllocationBar, allocate from lots, change requests |
| Assistant | `/farmer/assistant` | Chat with citations and Listen |
| Notifications | `/farmer/notifications` | All notifications |
| Profile | `/farmer/profile` | Details, language, **Link WhatsApp**, consent |

### Buyer
Sidebar: **Dashboard · Discover crops · Requirements · Matches · Enquiries & offers · Orders · Price benchmarks · Assistant · Business profile**.

| Page | Route | Main content |
|---|---|---|
| Dashboard | `/buyer` | Verification banner (if pending); open requirements; new matches; offers awaiting me; orders by status; benchmarks |
| Business profile | `/buyer/profile` | Business details, documents, verification status |
| Discover crops | `/buyer/discover` | Upcoming availability: filters (crop, district, window, quantity); cards with window bar, estimate tag, last confirmed |
| Requirements | `/buyer/requirements`, `/new`, `/[id]` | List; guided create; detail with matches |
| Matching opportunities | `/buyer/requirements/[id]/matches` | Ranked matches, MatchFactorList, Enquire / Make offer |
| Enquiries & offers | `/buyer/offers`, `/[id]` | Threads; OfferThread; mandi comparison |
| Orders | `/buyer/orders`, `/[id]` | Status stepper, OrderAllocationBar, lots allocated, delivery, change requests |
| Price benchmarks | `/buyer/prices` | Commodity × market comparison |
| Assistant | `/buyer/assistant` | Buyer tools |

### Admin
Sidebar groups: **Overview** (Dashboard, Reports) · **People** (Users, Buyer verification, Admin invites) · **Catalogue** (Crops & varieties, Calendars, Advisory rules) · **Market data** (Imports, Sync runs, Markets & aliases, Units, Conflicts, Forecast models) · **Operations** (Crop cycles, Procurement, Sensors, WhatsApp, News, Knowledge base) · **System** (Audit log, System status, Settings).

| Page | Route | Main content |
|---|---|---|
| Dashboard | `/admin` | KPIs (users by role, active cycles, open requirements, orders), pending verifications, import/sync health, delivery failures, sensor status |
| User management | `/admin/users` | Table, filters, suspend/reactivate, sessions, issue password-reset link |
| Buyer verification | `/admin/verification`, `/[id]` | Queue; document viewer; approve / reject / needs info with notes |
| Crop & variety management | `/admin/catalogue` | Crops, varieties with sourced durations, commodity links |
| Market data | `/admin/market-data/*` | Import wizard (upload → profile → review unmapped → commit), job detail with issues (flagged / quarantined / rejected by rule), **Quarantine** review queue, **Import rules** (propose / approve), sync runs (incl. `not_configured`), aliases, conflicts |
| Procurement monitoring | `/admin/procurement` | Requirements, availability, offers, orders tabs |
| Sensor management | `/admin/sensors` | Devices, plot assignment, token rotation, calibrations, simulator |
| News management | `/admin/news` | Sources, articles, insights review |
| Reports | `/admin/reports` | Report builder with CSV export |
| Settings | `/admin/settings` | Thresholds, match weights, providers status |

---

## 9. Key screen layouts (initial designs)

These describe the artboards in the design canvas.

1. **Farmer dashboard (mobile, 390 px):** forest header with greeting, today's weather and source line → "Today" task list with one-tap done → active crop cards with StageTimeline mini and gold harvest window → "New offer" card with Accept/View → "Prices for my crops" PriceCards with reported dates → bottom nav.
2. **Farmer dashboard (desktop, 1440 px):** sidebar; 3-column grid: tasks · crop cycles · offers; price snapshot row; weather strip.
3. **Crop cycle detail (desktop):** header (crop, plot, day 46 since sowing); StageTimeline with reported vs estimated markers; harvest window bar (estimate); progress history with photos; tasks panel; "Publish availability" card.
4. **Mandi prices (desktop):** commodity and market filters; latest-price table with reported date + source + stale chips; min–max/modal chart; market comparison; coverage note when data is thin.
5. **Buyer — requirement matches:** requirement summary; ranked match cards with MatchFactorList (meets/partial/unknown); actions Enquire / Make offer.
6. **Buyer — offer negotiation:** OfferThread with rounds, whose turn, mandi reference snapshot, accept/counter.
7. **Admin dashboard:** KPI row, verification queue, data import health, WhatsApp delivery and sensor status.
8. **Admin — data import job:** profile summary (rows, date range, states, units incl. unconfirmed), unmapped values to confirm, issue outcomes (flagged / quarantined / rejected by approved rule) with reasons, Commit button.

Added in revision 2:

9. **Login and role choice:** email/phone + password, "Forgot password?", and two clear paths to register (Farmer / Buyer); no admin option.
10. **Farmer onboarding (mobile, 3 steps):** account → farm and first plot → language and WhatsApp linking (skippable).
11. **Buyer registration:** business details, documents, then a pending-verification state explaining what is locked.
12. **Farmer dashboard (desktop):** sidebar; tasks · crop cycles (including a perennial and a multi-harvest crop) · offers and orders; price snapshot; weather strip.
13. **Buyer dashboard:** verification state, open requirements, new matches, offers awaiting response, orders with allocation progress, price benchmarks.
14. **Buyer — create procurement requirement:** crop, variety, quantity range, window, delivery point and radius, grade, price range, visibility.
15. **WhatsApp linking (web profile):** link code, `wa.me` button, status, consent, unlink.
16. **WhatsApp conversation (phone mock):** link → consent → menu → price query → progress update with confirmation → offer notification with buttons → counter-offer. Mock screens are labelled as design mocks.
17. **Farmer — record harvest (mobile):** picking number, date, one or more lots by grade, "last picking" toggle, and a note that orders are not changed until lots are allocated.

Static copies of every artboard (PNG and standalone HTML) are kept in `docs/design/png/` and `docs/design/standalone/` so the designs can be reviewed without the canvas tool.

---

## 10. Accessibility checklist

- Contrast AA for all text; never colour alone for status (icon + text).
- Keyboard: all actions reachable; focus ring `2px forest-700` + 2 px offset.
- Charts: `aria-label` summary + "View as table" toggle.
- Forms: visible labels, error text linked with `aria-describedby`.
- Live regions for toasts and assistant streaming.
- Language attribute switches with locale; Devanagari font loaded for `kok`/`mr`/`hi`.
- Axe checks in Playwright on every key page.
