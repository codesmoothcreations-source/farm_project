# 🚜 FarmConnect — Master Build Blueprint v2

**What this rewrite fixes:** your original roadmap assumed *sync SQLAlchemy*, *passlib*, *per-listing orders*, *per-farmer payouts*, and *no shipments/receipts*. Every one of those contradicts the locked design. This v2 aligns the roadmap to what we actually decided.

---

## Stack (locked)

| Layer | Choice |
|---|---|
| API | **FastAPI (async)** |
| ORM | **SQLAlchemy 2.0 async** + asyncpg |
| Migrations | Alembic (async env) |
| DB | PostgreSQL 16 |
| Cache / rate-limit | Redis |
| Passwords | **bcrypt** (off-loop via `asyncio.to_thread`) |
| Tokens | **JWT** for access, **SHA-256 hashed opaque** for refresh/reset/OTP |
| Payments | Paystack (escrow model) |
| Storage | Cloudinary (images + livestream + PDFs) |
| PDF | WeasyPrint |
| Email | SMTP |
| Deployment | Docker on DigitalOcean |

---

## 🏗️ Phase 0 — Foundation ✅ DONE (mostly)

- [x] `core/config.py` — `_ENV_FILE` anchored, `NoDecode` origins ✅
- [x] `core/database.py` — async engine, `AsyncSessionLocal`, `Base`, `pg_enum` helper ✅
- [x] `core/security.py` — bcrypt off-loop, JWT create/verify, SHA-256 token helpers ✅
- [x] `core/enums.py` — all 26 enums (20 original + 4 new: shipment_status, transporter_availability, payee_type, statement_status; +2 subtype enums)
- [x] `core/exceptions.py` — `AppError` tree + handler ✅
- [x] `core/deps.py` — `get_db`, `CurrentUser`, `require_roles` ✅
- [x] `core/registry.py` — imports UserPhone ✅
- [ ] `main.py` — FastAPI app, CORS, exception handlers, router mounts **(do at the end of Phase 9)**

🔴 **Parked blocker:** Postgres password auth fails. Fix `.env` before Phase 1 baseline migration.

---

## 🔐 Phase 1 — Auth models only (models-first pass)

**Goal:** Get all auth tables written; do the *features* later in Phase 1.5.

### Step 1: Auth models
- `auth/models.py` → `UserCredential` (relocated from shared), `RefreshToken`, `OTPCode`, `PasswordResetToken`
- Add to `core/registry.py`

### Step 2: Alembic baseline
- Generate first migration from `Base.metadata` (all models currently in registry)
- Includes: all enums, sequences (`order_number_seq`, `receipt_number_seq`, `statement_number_seq`), all tables currently modelled
- 🔴 **Blocked by parked Postgres password fix**

### Step 3: Auth feature (Phase 1.5)
- `auth/schemas.py` — register, login, refresh, OTP, password reset
- `auth/service.py` — bcrypt hashing, JWT issue, refresh rotation, lockout logic, OTP verify
- `auth/router.py` — `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/verify-otp`, `/auth/forgot-password`, `/auth/reset-password`
- All endpoints are `async def`
- **Refresh token lifecycle:** opaque token (32-byte URL-safe) → **SHA-256 hash** stored in DB → rotation on use → detection of reuse (revoked token presented = kill family)

---

## 👤 Phase 2 — Profiles (models + service)

### Step 4: User phones + profile
- `users/models.py` ✅ done
- `users/schemas.py` — `PhoneCreate`, `PhoneUpdate`, `MeResponse`
- `users/service.py` — add phone, verify, change primary, change momo_payout
- `users/router.py` — `/users/me`, `/users/me/phones`

### Step 5: Farmer profile + farms
- `farmers/models.py` — `FarmerProfile`, `Farm`
- `farmers/service.py` — submit verification (upload Ghana Card to Cloudinary → store key), manage farms (geocode lat/lng)
- `farmers/router.py` — `/farmers/profile`, `/farms`

### Step 6: Buyer profile
- `buyers/models.py` — `BuyerProfile`, `SavedListing`
- `buyers/service.py` — set buyer type, geocode delivery address, toggle saved listings
- `buyers/router.py` — `/buyers/profile`, `/saved-listings`

### Step 7: Transporter profile (extended)
- `transporters/models.py` — `TransporterProfile` (+ `status`, `base_lat`, `base_lng`, `radius_km`, `rating_avg`, `rating_count`)
- `transporters/service.py` — set vehicle, set operating regions, set base location, toggle availability
- `transporters/router.py` — `/transporters/profile`, `/transporters/availability`

---

## 🌾 Phase 3 — Supply & Discovery

### Step 8: Reference data seed
- Seed `regions` (16 Ghana regions), `crops` (maize, tomato, cassava, yam, etc.)
- Pure data migration (no models needed — `Region`, `Crop` already in `shared/models.py`)

### Step 9: Listings
- `listings/models.py` — `Listing` (+ `max_delivery_distance_km`), `ListingImage`
- `listings/schemas.py` — `ListingCreate`, `ListingUpdate`, `ListingResponse`, `GeoFilter`
- `listings/service.py` — create, update stock (optimistic lock), search + **distance sort** (Haversine via SQL), image upload signing
- `listings/router.py` — `POST /listings`, `GET /listings` (with `lat`, `lng`, `max_km` query params), `GET /listings/{id}`

---

## 💬 Phase 4 — Chat & Livestream

### Step 10: Enquiries
- `enquiries/models.py` — `Enquiry`, `EnquiryMessage`
- `enquiries/service.py` — create thread, send message, update status, ETA updates on last_activity
- `enquiries/router.py` — `/enquiries`, `/enquiries/{id}/messages`, `/enquiries/inbox`

### Step 11: Livestreams (Cloudinary)
- `livestreams/models.py` — `Livestream`, `LivestreamRecording`, `LivestreamViewerSession`, `LivestreamComment`
- `livestreams/service.py` — issue Cloudinary ingest token, handle `stream.ended` webhook → save recording, moderate comments
- `livestreams/router.py` — `/livestreams`, `/livestreams/{id}/comments`, `/webhooks/cloudinary`

---

## 📦 Phase 5 — Commerce core (the big one)

### Step 12: Orders (multi-farmer envelope)
- `orders/models.py` — `Order` (with totals + delivery destination + derived status), `OrderStatusHistory`
- `orders/schemas.py` — `CartItem`, `CheckoutRequest`, `OrderResponse`
- `orders/service.py` —
  - checkout: `cart → group by farmer → 1 Order + N Shipments`
  - calculate fees per shipment (flat region-based V1)
  - create order + shipments + shipment_items in one transaction
  - optimistic stock decrement per listing
  - derive order status from shipments
- `orders/router.py` — `POST /orders/checkout`, `GET /orders`, `GET /orders/{id}`

### Step 13: Shipments (fulfillment unit)
- `shipments/models.py` — `Shipment`, `ShipmentItem`, `ShipmentStatusHistory`
- `shipments/schemas.py` — `ShipmentResponse`, `GigFeedItem`, `ShipmentStatusUpdate`
- `shipments/service.py` —
  - **gig feed**: filter by region, weight ≤ capacity, distance ≤ radius, status = `awaiting_transporter`
  - assign transporter (buyer picks upfront OR transporter accepts gig)
  - transitions: `awaiting_transporter → assigned → picked_up → in_transit → delivered`
  - update ETA (transporter-manual)
  - roll up to order status
  - emit `shipment.delivered` event → triggers payout + receipt
- `shipments/router.py` — `GET /shipments`, `GET /shipments/gigs`, `POST /shipments/{id}/accept`, `PATCH /shipments/{id}/status`, `PATCH /shipments/{id}/eta`

---
<!-- with payment i think we are to decide on that for ux we make one payment to buyer and we just divid it to the farmer and trasporter -->
## 💰 Phase 6 — Money (Paystack escrow)

### Step 14: Payments (buyer → platform)
- `payments/models.py` — `Payment`, `Payout`, `WebhookEvent`
- `payments/service.py` —
  - init Paystack transaction on order
  - `/webhooks/paystack` — **idempotent** via `webhook_events` unique constraint
  - on `payment.success` → payment → success, order → `accepted`, emit `order.paid` event
- `payments/router.py` — `POST /payments/init`, `POST /webhooks/paystack`

### Step 15: Payouts (platform → farmer + transporter)
- on `shipment.delivered` → create **2 payout rows** (farmer + transporter) per shipment
- Paystack Transfers API to momo_payout phone
- idempotent via `provider_reference UNIQUE`
- admin can manually retry failed payouts
- `payments/router.py` — `GET /payouts/me`

---

## 🧾 Phase 7 — Financial documents (NEW)

### Step 16: Receipts
- `reports/models.py` — `Receipt`, `PayoutStatement`
- `reports/service.py` — generate PDF (WeasyPrint) in background task, upload to Cloudinary, email buyer
- `reports/templates/receipt.html` — HTML template
- `reports/router.py` — `GET /receipts/me`, `GET /receipts/{id}` (admin)

### Step 17: Payout statements
- weekly cron: aggregate `delivered` shipments per payee → statement
- generate PDF, upload, email
- `reports/router.py` — `GET /statements/me`

### Step 18: Admin financial reports
- daily revenue summary
- dispute log with amounts
- CSV export
- `reports/router.py` — `GET /reports/admin/financial`

---

## ⭐ Phase 8 — Reviews

### Step 19: Per-shipment reviews
- `reviews/models.py` — `Review`
- `reviews/service.py` —
  - create review (only if shipment `delivered`, one per shipment per reviewee)
  - recalculate `farmer_profiles.rating_avg` / `transporter_profiles.rating_avg` on each insert
- `reviews/router.py` — `POST /reviews`, `GET /reviews/me`

---

## 🔔 Phase 9 — Notifications & Admin

### Step 20: Notifications
- `notifications/models.py` — `Notification`
- `notifications/service.py` — send, fan-out to channel (in-app + email in V1)
- `notifications/router.py` — `GET /notifications`, `PATCH /notifications/{id}/read`

### Step 21: Admin backoffice
- `admin/models.py` — `AuditLog`
- `admin/service.py` —
  - verify/reject farmer
  - suspend/reactivate user (bumps `token_version` to force logout everywhere)
  - remove/restore listing
  - **ban/kill livestream** + delete inappropriate comment
  - resolve disputes (refund via Paystack refund API)
  - override payout (retry failed, manual release)
  - **every action writes `audit_logs`**
- `admin/router.py` — `/admin/users`, `/admin/farmers`, `/admin/listings`, `/admin/livestreams`, `/admin/disputes`, `/admin/payouts`, `/admin/audit`

### Step 22: `main.py` + `run_app.py`
- Wire all routers under `/api/v1`
- CORS from `settings.ALLOWED_ORIGINS`
- Register exception handlers
- `run_app.py` → `uvicorn.run(app="backend.main:app", host="localhost", port=8000, reload=True)`

---

## 🚀 Phase 10 — Polish

- [ ] Pytest: full auth flow, full checkout → shipments → payout flow
- [ ] Pytest: concurrent stock decrement (two buyers, last kg)
- [ ] Pytest: webhook idempotency (same event twice = 1 receipt)
- [ ] Redis rate limiting (OTP request, login attempts)
- [ ] Dockerfile + docker-compose (local + prod parity)
- [ ] GitHub Actions: test → build → deploy
- [ ] DigitalOcean droplet + managed Postgres
- [ ] `.env.example` + docs (`README.md`, `docs/business-model.md`, `docs/dev-model.md`)

---

## 📋 Feature-tier sequence (what ships when)

### V1 — CORE MARKETPLACE
- Auth (register, OTP, login, refresh, reset)
- User + phone management
- Farmer profile + farms + verification submit
- Buyer profile
- Transporter profile + availability
- Listings + images + distance-filtered search
- Cart → checkout → **Order + N Shipments**
- Buyer picks transporter OR gig marketplace
- Escrow payment (Paystack)
- Transporter status updates + ETA
- **Receipts on payment**
- **Payouts per shipment on delivery**
- **Weekly statements**
- Reviews (farmer + transporter, per shipment)
- Admin: verify farmer, suspend user, moderate listings

### V2 — TRUST & SCALE
- Livestreams
- Enquiries (chat)
- Disputes (refund flow, admin UI)
- Livestream comment moderation
- Business invoices (tax-ready)
- Refund receipts
- Admin financial dashboards + CSV export

### V3 — EXPERIENCE
- Per-km delivery pricing
- Transporter bidding
- WhatsApp share + referral codes
- Reorder button
- Analytics dashboards
- Live GPS tracking

---

## 🛡️ Team Workflow Rules (updated)

1. **Async everywhere.** Every router / service / dep is `async def`. bcrypt goes through `asyncio.to_thread` — never call it directly.
2. **Never touch `alembic/versions` by hand.** Generate via CLI. Review before applying.
3. **Never use floats for money.** All money = `BIGINT` pesewas. Fee math uses integer arithmetic; rounding rules explicit at the service layer.
4. **Every listing mutation uses optimistic locking** (version check on `quantity_available`) to prevent oversell under concurrent checkouts.
5. **Every webhook handler is idempotent** — insert into `webhook_events` first, bail if duplicate.
6. **Every state transition is audited** — order → `order_status_history`, shipment → `shipment_status_history`, admin → `audit_logs`. Append-only. Never UPDATE history rows.
7. **All complex queries live in `service.py`.** Routers stay thin — validate, call service, return schema.
8. **Every request body has a Pydantic schema.** Never accept raw `dict`. `response_model=` on every endpoint.
9. **Follow the enums strictly.** No raw strings for roles, statuses, phone types. Import from `core/enums.py`.
10. **Receipts and statements are immutable.** No UPDATE after creation. Refunds create new documents referencing the original.
11. **`registry.py` is the single source of truth for model imports.** New model file? Add it there in the same commit.
12. **No `.env` in git.** Only `.env.example`. Secrets stay in `.env`.

---

## 🎫 Parked tickets (blocking / non-blocking)

| # | Ticket | Blocking? | Fix window |
|---|---|---|---|
| 1 | Postgres password auth fails | 🔴 blocks Alembic baseline | **Before Phase 1 Step 2** |
| 2 | `run_app.py` still points at `src.backend.main:app` | 🟡 blocks dev server | **Phase 9 Step 22** |
| 3 | Sequences missing from baseline if generated by autogenerate | 🟡 blocks order-number generation | **Manually verify Phase 1 Step 2** |
| 4 | `main.py` still empty | 🟡 blocks any endpoint testing | **Phase 9 Step 22** |
| 5 | 7 business decisions (fees, escrow flow, commission %) | 🟡 blocks Phase 5–7 feature code | **Before Phase 5** |

---

## What changed from v1 (for team reference)

| Original roadmap said | v2 says | Why |
|---|---|---|
| `create_engine` + `SessionLocal` | `create_async_engine` + `AsyncSessionLocal` | Async architecture |
| `passlib` Argon2 or bcrypt | **bcrypt only**, off-loop | We chose bcrypt; passlib is deprecated |
| Refresh token 7 days | **30 days**, rotating with reuse detection | Matches `config.py` |
| `auth/dependencies.py` | **`core/deps.py`** | Single role-guard location |
| Order = 1 listing snapshot | **Order = multi-farmer envelope**, line items live on shipments | Multi-farmer carts |
| No shipments phase | **Phase 5 Step 13** | Inserted between orders and payouts |
| Payout per-farmer per-order | **Payout per-payee per-shipment** | Per-shipment granularity |
| Review attached to order | **Review per-shipment per-reviewee** | Rate farmer AND transporter |
| No receipts/statements | **Phase 7** | Financial transparency |
| No geolocation | **Baked into listings, transporter profiles, shipments** | Both-end geolocation |
| No admin audit for livestreams | **Phase 9 audit covers livestream + comment moderation** | Trust + compliance |
| Missing sequences | **Explicit `CREATE SEQUENCE` in baseline** | `order_number_seq` was referenced but never created |

---

## 🔒 What's still locked (no renegotiation in this doc)

From `docs/business-model.md` §14 — **answer these 7 before Phase 5**:

1. Shipment granularity per-farmer ✅ (baked into schema)
2. Flat delivery fee amounts (GHS 15 / GHS 30 suggested)
3. Platform fee 5% (suggested)
4. `payouts.shipment_id` + `payee_type` ✅ (baked into schema)
5. Escrow flow (recommended: buyer pays → hold → release on delivered)
6. Receipts PDF + email ✅ (baked into schema)
7. Weekly statements ✅ (baked into schema)

**4 of 7 done. 3 remain (fees, commission %, escrow exact flow).**

---

## 🚦 Your immediate next step

**Phase 1 Step 1: open `auth/models.py`.**

Before that — the parked blocker (#1, Postgres password) is the only thing standing between us and a real working migration. But that's **Phase 1 Step 2**, not now.

**Right now: `auth/models.py`. TODO list on request.** 🚜