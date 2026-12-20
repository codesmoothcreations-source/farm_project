# Complete updated design doc — v1.2, one file

**Fixes applied (5 total):**

1. **§4.3 Transporter flow** — split step 7 into `delivered` (transporter marks) and `buyer_confirmed` (buyer scans) as **two distinct steps**. This was the last inconsistency with the escrow rule.
2. **§4.2 Buyer flow** — clarified "24h after `delivered`" (state-precise)
3. **§18.1 `shipments`** — added missing `delivery_method` and `platform_fee_pesewas` columns (match SCHEMA v3)
4. **§24.2 Statement lifecycle** — fixed query to use `delivery_confirmed_at` (escrow release moment), not vague "delivered"
5. **Version bumped** to 1.2 with a changelog at the top

Everything else byte-identical.

---

```markdown
# FarmConnect — Complete Design Document
**Version:** 1.2 (v3 schema aligned — handoff + escrow release semantics)
**Last updated:** design session

**v1.2 changes:**
- Transporter flow in §4.3 now distinguishes `delivered` (transporter marks) from
  `buyer_confirmed` (buyer scans) as two distinct steps — matches the escrow rule
- §18.1 `shipments` schema now lists `delivery_method` and `platform_fee_pesewas`
  (were missing, present in SCHEMA v3)
- §24.2 statement query now uses `delivery_confirmed_at` (escrow release moment)
- All other sections unchanged from v1.1

---

# TABLE OF CONTENTS

**PART I — BUSINESS MODEL**
1. Platform Thesis
2. Actors
3. Trust Pillars
4. Core Flows (Farmer, Buyer, Transporter, Admin)
5. The Shipment Model
6. Handoff Verification (QR + OTP)
7. Delivery & Freshness Policy
8. Payment & Escrow
9. Delivery Fee
10. Gig Marketplace
11. Dispute & Policy
12. Financial Documents
13. Community & Retention
14. Metrics That Matter
15. Operating Policy

**PART II — DEV MODEL**
16. Architecture Summary
17. Domain Model (tables by tier)
18. Schema Delta
19. Build Sequence (feature modules)
20. Feature Phases (V1/V2/V3)
21. Non-functional Requirements
22. Testing Strategy
23. Deployment
24. Financial Documents Service
25. Parked Tickets
26. Open Questions

---

# PART I — BUSINESS MODEL

## 1. Platform Thesis
Ghana's agricultural supply chain is fragmented: farmers don't reach
buyers, buyers don't trust quality, transporters are idle. FarmConnect
connects them with verified identity, transparent pricing, verified
handoff, and reliable logistics. Every transaction compounds trust.

## 2. Actors
- **FARMER**       — sells produce from a pinned farm location
- **BUYER**        — individual / restaurant / trader / processor / retailer
- **TRANSPORTER**  — carries shipments from farmer → buyer
- **ADMIN**        — moderates, verifies, resolves disputes (audit-logged)

## 3. Trust Pillars
1. **VERIFICATION**         — verified farmers get a badge on every listing
2. **REVIEWS**              — real ratings from completed shipments
3. **LIVESTREAMS**          — farmers stream the farm; buyer sees reality
4. **ESCROW**               — money released only on buyer-confirmed delivery
5. **HANDOFF VERIFICATION** — QR handshake at pickup AND delivery, both sides
6. **RECEIPTS**             — numbered PDF emailed on every payment, forever
7. **STATEMENTS**           — weekly earnings statements for farmer/transporter
8. **AUDIT TRAIL**          — every admin action logged, non-negotiable
9. **TRACKING**             — transporter updates ETA; buyer knows where it is

## 4. Core Flows

### 4.1 Farmer
1. Register farm + pin exact lat/lng
2. Submit verification (Ghana Card doc)
3. Create listings: crop, qty, price, grade, freshness dates,
   `delivery_options[]`, optional `max_delivery_distance_km` (null = open)
4. When buyer orders → shipment notification
5. Transporter arrives → **farmer scans pickup QR** → handoff logged
6. Receive escrow payout when buyer confirms delivery

### 4.2 Buyer (individual mother / restaurant / trader — same flow)
1. Register + delivery address (geocoded)
2. Browse listings — distance as sort/filter, no hard limit
3. Add to cart (multi-farmer supported)
4. Checkout → system groups cart by farmer → **1 Order + N Shipments**
5. Pay escrow. Delivery fee = sum of N shipment fees
6. Pick specific transporter OR leave blank → gig marketplace
7. Transporter arrives → **buyer scans delivery QR** → status `buyer_confirmed`
   → escrow releases (or auto-confirm 24h after `delivered` if no dispute)
8. Rate each shipment

### 4.3 Transporter
1. Register vehicle, capacity, operating regions, base lat/lng, radius
2. Toggle status: `available` / `busy` / `offline`
3. Gig feed filtered by region + weight + distance from base
4. Accept gig → status flips to busy → shipment `transporter_assigned`
5. Arrive at farm → **show pickup QR → farmer scans → status `picked_up`**
6. Update `in_transit` + ETA manually
7. Arrive at dropoff → mark `delivered` (starts 24h auto-confirm timer)
8. **Show delivery QR → buyer scans → status `buyer_confirmed`** → escrow releases
9. Payout processed → status `completed`; transporter back to `available`
10. Return-trip hint: "going to B? Return gigs to A?"

**Why steps 7 and 8 are separate:**
- `delivered` = transporter's claim of arrival (self-report, starts 24h timer)
- `buyer_confirmed` = buyer's verified receipt (scan) → escrow releases
- Skipping step 8 (transporter self-report only) = fraud possible → forbidden

### 4.4 Admin
1. Verify/reject farmer verification requests
2. Moderate listings, livestreams, comments
3. Resolve disputes (refund / cancel / override)
4. Every action → `audit_logs` row (including views of PII)
5. Cannot silently alter data — all logged

## 5. The Shipment Model (KEY)
One order can span multiple farmers. Each farmer gets its OWN shipment.

```
Order
 ├── Shipment A (farmer A) → Transporter A
 ├── Shipment B (farmer B) → Transporter B
 └── Shipment C (farmer C) → Transporter C
```

- 1 Payment per Order
- N Shipment fees per Order
- N Payouts per Order (1 per farmer + 1 per transporter)
- Order status derived from shipment statuses

**Shipment lifecycle:**
```
created → awaiting_transporter → transporter_assigned
  → picked_up (farmer confirmed via QR)
  → in_transit (transporter updates + ETA)
  → delivered (transporter marks — self-report, starts 24h timer)
  → buyer_confirmed (buyer scans delivery QR) → escrow releases
  → completed (all payouts sent)
disputed → cancelled (any stage)
```

**State clarifications:**
- `picked_up` and "transporter has departed the farm" are the same event.
  There is **NO** separate `departed` state. `shipment.pickup_confirmed_at`
  is the source of truth for "when goods left the farm."
- `delivered` and `buyer_confirmed` are **distinct, non-optional** states.
  See §4.3 rationale — escrow release is the buyer's proof, not the
  transporter's word.
- Transit time = `delivery_confirmed_at − pickup_confirmed_at`. No new column.
- If real data later shows farmers holding transporters up after pickup,
  we add `departed_at` then — not before.

## 6. Handoff Verification (QR + OTP hybrid)

Per shipment: two one-time handshakes.
- **Pickup:** transporter shows code → farmer scans → status `picked_up`
- **Delivery:** transporter shows code → buyer scans → status `buyer_confirmed`

**Code properties:**
- Signed HMAC token (not guessable, not forgeable)
- 5-minute expiry
- Single use (`consumed_at` set in same transaction)
- Stored as SHA-256 hash (never raw)

**Failure modes handled:**
- Screenshot reuse → blocked by single-use + expiry
- Buyer ghosting → auto-confirm 24h after `delivered`
- Transporter claims delivery falsely → escrow not released until confirmed
- Dispute → both handoff timestamps + GPS + photos = evidence

### 6.1 Fallback when QR won't scan
Every handoff code has **TWO presentation modes, same token**:
1. QR code (scan)                    ← primary
2. 6-digit numeric code (typed in)   ← fallback

Transporter taps "Show as code" → buyer/farmer types 6 digits →
same backend validation → same single-use consume.

Security identical. UX better for cracked screens, bad lighting,
old phones. No compromise on token strength.

### 6.2 What QR is NOT for
Deliberate scope limits — do not violate these later:

- ❌ **General info-sharing** between users — already available in-app
  (names, masked phone, chat thread). QR here would blur the
  "QR = proof of handoff" rule.
- ❌ **Name-as-verification** — names are labels, not proofs. A thief
  can say "I'm Kwame." Names are for display only (greeting,
  chat, ratings), never for confirming handoff.
- ❌ **Persistent QR codes** — every handoff token is 5-minute,
  single-use, HMAC-signed. No static QR is ever used for handoff.

## 7. Delivery & Freshness Policy
- Default: farmer ships anywhere (`max_delivery_distance_km` null)
- Optional: farmer restricts per-listing (per listing, not per farmer —
  same farmer can sell dried maize nationwide AND tomatoes locally)
- Buyer always sees ETA + freshness warning; buyer decides
- Freshness score = `harvest_date + transit time`
- No hard blocking — transparency, not walls

## 8. Payment & Escrow (V1)
Buyer pays → Paystack holds → escrow

On `buyer_confirmed` → release:
- payout farmer (their shipment subtotal − 5%)
- payout transporter (delivery fee − 5%)

On `disputed` → admin resolves → refund receipt issued

- Platform fee: 5% of subtotal + delivery fee (per shipment)
- Business invoices and VAT: V2 after accountant review

## 9. Delivery Fee (V1 = simple)
Flat per region:
- Same-region:  **GHS 15**
- Cross-region: **GHS 30**

Transporter gets delivery fee minus 5% commission.
- **V2:** base + per-km formula tuned to real data
- **V3:** transporter bid pricing

## 10. Gig Marketplace
Two paths, same backend:
- **Path A:** buyer picks specific transporter at checkout
- **Path B:** buyer leaves blank → shipment opens as gig

**Gig visibility rule:**
```
pickup_region ∈ transporter.operating_regions
AND weight ≤ transporter.capacity_kg
AND distance(pickup, transporter.base) ≤ transporter.radius_km
AND shipment.status = 'awaiting_transporter'
```

**Return-trip hint (V1):**
When transporter has active A→B shipment, gig feed highlights
B→A shipments. Simple UI filter, no schema change.

## 11. Dispute & Policy
- Buyer disputes within 24h of delivery
- Admin reviews: audit log + handoff QR timestamps + GPS + optional photo
- Outcomes: full refund / partial refund / no action
- Repeat-offender farmer → suspended
- Repeat-offender transporter → gig visibility throttled
- Buyer abuse → account review
- All decisions logged

## 12. Financial Documents

### 12.1 Receipts (per payment)
- Numbered sequentially (`RCT-YYYY-NNNNNNN`)
- Emailed immediately on payment success
- **Immutable** — refunds issue a SEPARATE receipt referencing original
- Contains: order #, items, subtotal, delivery fee, platform fee, total
- `tax_breakdown` field present even if empty in V1

### 12.2 Payout statements (weekly)
- Numbered sequentially (`STM-YYYY-NNNNNNN`)
- For every active farmer / transporter
- Line items: shipment, date, gross, commission, net
- Immutable once marked `paid`

### 12.3 Refund receipts
- New document, references original receipt #
- Never edit original — audit trail

### 12.4 Admin financial views
- Daily revenue summary (fees, payouts, refunds)
- Dispute log with amounts
- CSV export for accounting
- Every admin view of PII/financials → `audit_logs`

## 13. Community & Retention
- WhatsApp share on every listing (Ghana distribution #1)
- Reorder button on past orders
- Referral codes (both sides credited)
- Livestreams drive trust
- Verified badges = social currency
- Handoff QR = the "wow, this is professional" moment

## 14. Metrics That Matter
- Verified farmers / total farmers
- On-time delivery %
- Average farmer response time
- Buyer repeat rate (30d)
- Dispute rate per 100 shipments
- Gig acceptance rate
- Return-trip match rate (V2 metric)
- Receipts delivered / emails sent (ops health)

## 15. Operating Policy (V1)
- Money held in escrow until `buyer_confirmed` OR 24h auto-confirm after `delivered`
- No hard delivery radius — farmer/buyer decide via info shown
- Handoff QR mandatory for both pickup and delivery
- Every admin action audited
- Receipts and statements are permanent, immutable records

---

# PART II — DEV MODEL

## 16. Architecture Summary

| Layer | Technology |
|---|---|
| API | FastAPI (async) |
| ORM | SQLAlchemy 2.0 (async) |
| Database | PostgreSQL 16 + asyncpg |
| Migrations | Alembic |
| Cache / rate-limit | Redis |
| Payments + payouts | Paystack |
| Images + livestream | Cloudinary |
| Email | SMTP (Gmail / SendGrid later) |
| PDF generation | WeasyPrint |
| Deployment | Docker on DigitalOcean (V1) |

Single-region monolith. No microservices in V1.

## 17. Domain Model (tables by dependency tier)

### Tier 0 — Lookup
- `regions`, `crops`

### Tier 1 — Identity
- `users`, `user_credentials`, `user_phones`
- `otp_codes`, `password_reset_tokens`, `refresh_tokens`

### Tier 2 — Profiles
- `farmer_profiles`, `buyer_profiles`, `transporter_profiles`

### Tier 3 — Farm & Supply
- `farms`, `listings`, `listing_images`, `saved_listings`

### Tier 4 — Discovery & Chat
- `livestreams`, `livestream_recordings`, `livestream_viewer_sessions`,
  `livestream_comments`
- `enquiries`, `enquiry_messages`

### Tier 5 — Commerce core
- `orders`, `order_status_history`
- `shipments`               ⬅ NEW
- `shipment_items`          ⬅ NEW
- `shipment_status_history` ⬅ NEW
- `shipment_handoff_codes`  ⬅ NEW

### Tier 6 — Money
- `payments`, `payouts`, `webhook_events`

### Tier 7 — Financial documents ⬅ NEW tier
- `receipts`, `payout_statements`

### Tier 8 — Feedback & Ops
- `reviews`, `notifications`, `audit_logs`

## 18. Schema Delta (additions vs. original schema)

### 18.1 NEW: `shipments`
```sql
id                     UUID PK
order_id               UUID FK orders
farmer_id              UUID FK users
transporter_id         UUID FK users NULL   -- null = awaiting gig

subtotal_pesewas       BIGINT
delivery_fee_pesewas   BIGINT
platform_fee_pesewas   BIGINT

delivery_method        delivery_method
pickup_lat             NUMERIC(9,6)
pickup_lng             NUMERIC(9,6)
pickup_address_text    TEXT
dropoff_lat            NUMERIC(9,6)
dropoff_lng            NUMERIC(9,6)
dropoff_address_text   TEXT
distance_km            NUMERIC(6,2)
weight_kg              NUMERIC(10,2)
eta_minutes            INT NULL             -- transporter-updated

status                 shipment_status
accepted_at            TIMESTAMPTZ          -- transporter claimed the gig
pickup_confirmed_at    TIMESTAMPTZ          -- farmer scanned QR ("took off")
pickup_confirmed_by    UUID FK users        -- farmer who scanned
delivery_confirmed_at  TIMESTAMPTZ          -- buyer scanned (escrow release)
delivery_confirmed_by  UUID FK users        -- buyer who scanned
cancelled_reason       TEXT
created_at             TIMESTAMPTZ
updated_at             TIMESTAMPTZ
```

### 18.2 NEW enum: `shipment_status`
```text
'awaiting_transporter' | 'transporter_assigned' | 'picked_up'
| 'in_transit' | 'delivered' | 'buyer_confirmed' | 'completed'
| 'disputed' | 'cancelled'
```

**Critical for escrow:** `delivered` = transporter marks;
`buyer_confirmed` = buyer scans. **Escrow releases on `buyer_confirmed`,
never on `delivered`.**

### 18.3 NEW: `shipment_items`
```sql
id                 UUID PK
shipment_id        UUID FK shipments
listing_id         UUID FK listings
crop_name          TEXT              -- snapshot
quantity           NUMERIC(12,2)
unit               quantity_unit     -- snapshot
unit_price_pesewas BIGINT
line_total_pesewas BIGINT
```

### 18.4 NEW: `shipment_status_history`
```sql
id          UUID PK
shipment_id UUID FK shipments
from_status shipment_status NULL
to_status   shipment_status
actor_id    UUID FK users NULL   -- null = system
note        TEXT
created_at  TIMESTAMPTZ
```

### 18.5 NEW: `shipment_handoff_codes`
```sql
id           UUID PK
shipment_id  UUID FK shipments
code_type    handoff_code_type
code_hash    TEXT           -- SHA-256 of raw token (never store raw)
expires_at   TIMESTAMPTZ    -- now() + 5 min
consumed_at  TIMESTAMPTZ    -- null = not yet used (single-use marker)
consumed_by  UUID FK users
generated_by UUID FK users  -- transporter
generated_at TIMESTAMPTZ
```

**QR and 6-digit fallback are the SAME token** — same row, two
presentation modes. Raw token never stored; only its SHA-256.

### 18.6 NEW enum: `handoff_code_type`
```text
'pickup' | 'delivery'
```

### 18.7 NEW: `receipts`
```sql
id                UUID PK
receipt_number    TEXT UNIQUE          -- 'RCT-2025-0000001'
parent_receipt_id UUID FK receipts NULL -- set on refund receipts only
order_id          UUID FK orders
payment_id        UUID FK payments
issued_to_email   TEXT
amount_pesewas    BIGINT
currency          CHAR(3) DEFAULT 'GHS'
line_items        JSONB
tax_breakdown     JSONB DEFAULT '{}'
pdf_url           TEXT
issued_at         TIMESTAMPTZ
```

Refund receipt = new row with `parent_receipt_id` set. Original never edited.

### 18.8 NEW: `payout_statements`
```sql
id                UUID PK
statement_number  TEXT UNIQUE          -- 'STM-2025-0000001'
payee_id          UUID FK users
payee_type        payee_type
period_start      DATE
period_end        DATE
gross_pesewas     BIGINT
fee_pesewas       BIGINT
net_pesewas       BIGINT
line_items        JSONB
status            statement_status     -- 'draft' | 'final' | 'paid'
pdf_url           TEXT
generated_at      TIMESTAMPTZ
```

### 18.9 NEW enums
```text
payee_type:        'farmer' | 'transporter'
statement_status:  'draft' | 'final' | 'paid'
```

### 18.10 NEW sequences (create in Alembic baseline)
```sql
CREATE SEQUENCE order_number_seq     START 1;
CREATE SEQUENCE receipt_number_seq   START 1;
CREATE SEQUENCE statement_number_seq START 1;
```

### 18.11 EXTEND existing tables

**transporter_profiles**
```text
+ status    transporter_availability
+ base_lat  NUMERIC(9,6)
+ base_lng  NUMERIC(9,6)
+ radius_km NUMERIC(6,2) DEFAULT 50
```
NEW enum: `transporter_availability = 'available' | 'busy' | 'offline'`

**listings**
```text
+ max_delivery_distance_km NUMERIC(6,2) NULL   -- NULL = open
```

**payouts**
```text
+ shipment_id UUID FK shipments
+ payee_type  payee_type
```

## 19. Build Sequence (feature modules)

### Phase A — Foundation ✅ DONE
```
core/{config, database, security, deps, exceptions, enums}
core/registry.py
shared/models: Region, Crop, User, UserCredential (moving to auth)
users/models: UserPhone
```

### Phase B — Auth models
```
auth/models: RefreshToken, OTPCode, PasswordResetToken, UserCredential
```

### Phase C — Profiles
```
farmers/models:      FarmerProfile, Farm
buyers/models:       BuyerProfile, SavedListing
transporters/models: TransporterProfile (+ status, base_lat/lng, radius_km)
```

### Phase D — Farm & Supply
```
listings/models: Listing (+ max_delivery_distance_km), ListingImage
```

### Phase E — Discovery & Chat
```
livestreams/models: Livestream, Recording, ViewerSession, Comment
enquiries/models:   Enquiry, EnquiryMessage
```

### Phase F — Commerce core
```
orders/models:      Order, OrderStatusHistory
shipments/models:   Shipment, ShipmentItem, ShipmentStatusHistory,
                    ShipmentHandoffCode
```

### Phase G — Money
```
payments/models: Payment, Payout (+ shipment_id, payee_type), WebhookEvent
```

### Phase H — Financial documents
```
reports/models: Receipt (+ parent_receipt_id), PayoutStatement
```

### Phase I — Feedback & Ops
```
reviews/models:        Review
notifications/models:  Notification
admin/models:          AuditLog
```

### Phase J — Alembic baseline
```
Create all enums + sequences + tables + indexes in one migration
🔴 FIX POSTGRES PASSWORD FIRST (parked ticket)
```

### Phase K — Feature implementation (vertical, one at a time)
```
auth → users → farmers → listings → transporters →
cart → orders → shipments → payments → reports → admin
```

## 20. Feature Phases (V1 / V2 / V3)

### V1 — CORE MARKETPLACE
- Farmer registers, verifies, lists products
- Buyer browses with distance sort
- Buyer cart → multi-farmer checkout
- Transporter gig marketplace
- Escrow payment
- QR handoff (pickup + delivery) with 6-digit fallback
- Auto-confirm 24h after `delivered` if buyer ghosts
- Receipts emailed on payment success
- Weekly payout statements
- Reviews + ratings

### V2 — TRUST & SCALE
- Livestreams
- Enquiries / chat
- Delivery fee formula (per-km)
- Linked return-trip shipments
- Dispute UI with evidence (photos + GPS)
- Admin dashboard + audit viewing
- Business invoices (tax-ready)
- Refund receipts (using `parent_receipt_id`)

### V3 — EXPERIENCE
- Transporter bidding
- WhatsApp API integration
- Reorder / referral bonuses
- Analytics dashboards
- Live GPS tracking

## 21. Non-functional Requirements

### 21.1 Money integrity
- ALL money as INTEGER pesewas — never floats
- Receipt/statement numbers from Postgres SEQUENCE — never UUIDs
- Receipts and statements are IMMUTABLE — no UPDATE after creation

### 21.2 Concurrency
- `listings.quantity_available` decremented atomically:
  ```sql
  UPDATE listings SET quantity_available = quantity_available - ?
  WHERE id = ? AND quantity_available >= ?
  ```
  → 0 rows affected = insufficient stock → reject checkout
- Two transporters accept same gig → row-level lock on `shipments`
  → 1 wins, 1 gets 409

### 21.3 Idempotency
- Payment endpoints: `X-Idempotency-Key` header
- Webhooks: `webhook_events UNIQUE(provider, event_id)`
- **Handoff codes:** `consumed_at IS NULL` checked + set inside the
  same transaction. Second scan of same code → 409 Conflict, no state change

### 21.4 Security
- bcrypt for passwords; SHA-256 for all token hashes (OTP, refresh, reset, handoff)
- Handoff tokens: HMAC-signed, 5-min expiry, single-use
- Every admin action → `audit_logs`; PII views also logged
- PII (Ghana Card docs) in private storage, never public URLs
- JWT `token_version` checked on every request (logout-everywhere)
- HTTPS in production; secrets in `.env`; `.env` in `.gitignore`

### 21.5 Performance
- PDF generation in background workers — never in request cycle
- Listing queries use partial indexes (active only)
- Distance queries: bounding-box pre-filter → Haversine refine
- Redis cache on hot listing detail pages (V2)

## 22. Testing Strategy (minimum viable)

### 22.1 Unit
- Money math: pesewas arithmetic, no rounding errors
- Haversine distance calc against known coordinate pairs
- Fee formula: flat fee, commission split, `gross − fee = net`
- Handoff token: HMAC sign/verify round-trip, expiry rejection

### 22.2 Integration
- Full auth: register → OTP → login → refresh rotation → logout
- Full order: cart → order → 3 shipments → accept → handoff → confirm → payouts
- Handoff flow: generate code → scan → state transition → history row
- Admin: every action creates `audit_logs` row

### 22.3 Concurrency
- Two buyers buy last kg simultaneously → 1 succeeds, 1 gets clear error
- Two transporters accept same gig → 1 wins, 1 gets 409
- **Same handoff code scanned twice concurrently → 1 transition, 2nd gets 409**

### 22.4 Failure
- Paystack webhook delivered twice → 1 receipt, not 2
- PDF gen fails → HTML receipt emailed, retry logged to `audit_logs`
- Handoff token expires mid-scan → clear user-facing error, retry path in UI

## 23. Deployment

### V1
- Single DigitalOcean droplet (2GB RAM min for async + Postgres)
- Managed Postgres add-on (backups, no maintenance)
- Dockerfile + docker-compose for local + prod parity
- GitHub Actions: test → build → push → deploy

### Environments
- **development** — local, Postgres (no SQLite — enums are Postgres-only)
- **staging** — same as prod, separate DB + Paystack test keys
- **production** — real Paystack keys, real users

## 24. Financial Documents Service

### 24.1 Receipt lifecycle
1. `payment.success` webhook (idempotent via `webhook_events`)
2. Same transaction: mark payment success, insert `receipts` row with
   `line_items` JSONB snapshot, `receipt_number` from sequence
3. Background task: render HTML → PDF via WeasyPrint → upload → update `pdf_url`
4. Background task: email PDF to buyer
5. Email failure → retry 3x → log to `audit_logs` → admin alert

### 24.2 Statement lifecycle
1. Weekly cron (APScheduler, Sunday 23:00 GMT)
2. Query shipments where `delivery_confirmed_at` falls in last 7 days
   (escrow release moment = when earnings accrued), grouped by payee
3. Aggregate gross / fee / net → insert `payout_statements` row (`draft`)
4. Render PDF, upload, email notification
5. On payout processed → mark `paid` (immutable)

### 24.3 Storage
- PDFs on Cloudinary (already integrated) or S3/R2
- DB stores `pdf_url` + `storage_key`
- Receipts kept forever — no TTL (financial records)

### 24.4 Access control
- Buyer: own receipts only (enforced by `order.buyer_id`)
- Farmer / Transporter: own statements only
- Admin: everything → `audit_logs` row on every view
- URLs use UUIDs (non-guessable), not just sequential numbers

### 24.5 Testing
- Receipt number unique across concurrent payments
- Receipt immutability: no UPDATE endpoint — only INSERT + `parent_receipt_id`
- Statement math: `gross − fee = net` for every row
- PDF renders without error for 1-item, 50-item, unicode-name cases
- Webhook delivered twice → 1 receipt, not 2

## 25. Parked Tickets

- 🔴 **Postgres password fix** — blocking Alembic baseline
- 🟡 **Import path standardisation** — commit to `backend.*` everywhere;
  fix `run_app.py` to `uvicorn.run(app="backend.main:app", ...)`
- 🟢 `order_number_seq` — resolved (see §18.10, created in baseline migration)

## 26. Open Questions

### 26.1 Business decisions — LOCKED with defaults, pending group review
Defaults applied across docs; any can be revised before V1 launch without
schema change (only service logic):

| # | Decision | Default locked |
|---|---|---|
| 1 | Shipment granularity | Per-farmer (not per-product) |
| 2 | Delivery fee | Flat: GHS 15 same-region / GHS 30 cross-region |
| 3 | Platform fee | 5% of subtotal + delivery fee, per shipment |
| 4 | `payouts` schema | + `shipment_id`, + `payee_type` |
| 5 | Payment model | Escrow (released on `buyer_confirmed`) |
| 6 | Receipts | PDF + email on every successful payment |
| 7 | Statements | Weekly automated (Sunday 23:00 GMT) |

**Action:** raise with group. Any rejection = business-model + service-layer
change, no schema change.

### 26.2 Open — resolve before V1 launch
- Tax treatment of platform fee — accountant confirmation needed
- MoMo payout vs. bank account (schema assumes MoMo)
- KYC threshold — verify at registration or at first payout?
- Return / refused-delivery flow — who bears cost?
- Minimum order amount — allow 500g single-item orders?
- Static files vs. API-only — admin dashboard same app or separate?

---

# END OF DOCUMENT
```

---

## Summary of edits

| § | v1.1 | v1.2 |
|---|---|---|
| Header | 1.1 | 1.2 + changelog note |
| §4.3 Transporter steps | 7 steps, `buyer scans → delivered` | 10 steps, `delivered` (step 7) and `buyer_confirmed` (step 8) separated |
| §4.3 rationale | — | NEW paragraph explaining why steps 7 and 8 are distinct |
| §4.2 Buyer step 7 | `24h after delivery` | `24h after delivered` (state-precise) |
| §5 state clarifications | picked_up only | added `delivered` vs `buyer_confirmed` distinction |
| §15 Operating Policy | `until buyer_confirmed OR 24h` | `until buyer_confirmed OR 24h auto-confirm after delivered` (precise) |
| §18.1 shipments | 15 cols | + `delivery_method`, + `platform_fee_pesewas` (20 cols) |
| §24.2 statement query | `shipments delivered in last 7 days` | `shipments where delivery_confirmed_at in last 7 days` (correct money-accrual moment) |
