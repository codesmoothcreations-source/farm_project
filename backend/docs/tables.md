# FarmConnect — Database Schema (v3)

**Version:** 3.0 (multi-farmer + shipments + handoff + receipts)
**Status:** Final — Alembic baseline ready
**Companion docs:** `docs/farmconnect-design.md`

---

## Changes from v2 → v3

- **`shipment_status` enum extended** — added `buyer_confirmed` (escrow release trigger)
  and `completed` (all payouts sent). Renamed `assigned` → `transporter_assigned`
  for clarity.
- **`shipments` confirmed-at/by columns** — replaced `picked_up_at` / `delivered_at`
  with `pickup_confirmed_at` / `pickup_confirmed_by` and `delivery_confirmed_at` /
  `delivery_confirmed_by`. Now we know *when* AND *who* for dispute evidence.
- **NEW table `shipment_handoff_codes`** — the QR / 6-digit proof layer.
  HMAC-signed tokens, SHA-256 stored, 5-minute expiry, single-use via
  `consumed_at`. This is the fraud-prevention foundation of escrow.
- **`receipts.parent_receipt_id`** — self-referential FK for refund receipts.
  Original receipts never edited; refunds are new documents that reference originals.

---

## The escrow rule (crown jewel — do not violate)

> **`delivered` ≠ `buyer_confirmed`.**
>
> - `delivered` = transporter marks "I dropped it off"
> - `buyer_confirmed` = buyer scans QR "I have it in my hands"
>
> **Escrow releases on `buyer_confirmed`, NEVER on `delivered`.**
> If escrow released on `delivered`, any transporter could pick up goods,
> drive past the buyer's house, mark "delivered", and get paid without
> delivering. The QR handoff exists to prevent exactly this.

---

## SQL — Alembic baseline migration

```sql
-- ═══════════════════════════════════════════════════════════════════════
-- FARMCONNECT — SCHEMA v3 (multi-farmer + shipments + handoff + receipts)
-- ═══════════════════════════════════════════════════════════════════════
-- v3 changes from v2:
--   • shipment_status: added buyer_confirmed + completed; renamed assigned
--     → transporter_assigned
--   • shipments: replaced picked_up_at/delivered_at with pickup_confirmed_at/by
--     and delivery_confirmed_at/by (who + when, for dispute evidence)
--   • NEW shipment_handoff_codes table (QR / 6-digit proof layer)
--   • receipts: added parent_receipt_id for refund lineage
-- ═══════════════════════════════════════════════════════════════════════

-- ── ENUMS — must exist before any table references them ────────────────

-- Identity
CREATE TYPE user_role              AS ENUM ('farmer', 'buyer', 'transporter', 'admin');
CREATE TYPE user_status            AS ENUM ('active', 'suspended', 'deactivated');
CREATE TYPE verification_status    AS ENUM ('unverified', 'pending', 'verified', 'rejected');

-- Phones & payments
CREATE TYPE phone_type             AS ENUM ('primary', 'secondary', 'momo_payout');
CREATE TYPE momo_network           AS ENUM ('mtn', 'telecel', 'airteltigo');

-- Buyer profile
CREATE TYPE buyer_type             AS ENUM ('individual', 'trader', 'restaurant', 'processor', 'retailer', 'other');

-- Transporter profile
CREATE TYPE vehicle_type           AS ENUM (
  'motorbike', 'tricycle', 'pickup',
  'small_truck', 'medium_truck', 'large_truck', 'refrigerated_truck'
);
CREATE TYPE transporter_availability AS ENUM ('available', 'busy', 'offline');

-- Crops & produce
CREATE TYPE crop_category          AS ENUM (
  'cereal', 'legume', 'tuber', 'vegetable', 'fruit',
  'cash_crop', 'spice', 'livestock', 'poultry', 'other'
);
CREATE TYPE quality_grade          AS ENUM ('ungraded', 'grade_a', 'grade_b', 'grade_c', 'mixed');
CREATE TYPE quantity_unit          AS ENUM ('kg', 'g', 'tonne', 'bag_50kg', 'bag_100kg', 'crate', 'basket', 'piece', 'bundle', 'bunch');
CREATE TYPE delivery_method        AS ENUM ('pickup', 'farmer_delivery', 'transporter');

-- Listing lifecycle
CREATE TYPE listing_status         AS ENUM ('draft', 'active', 'paused', 'sold_out', 'expired', 'removed');

-- Enquiry lifecycle
CREATE TYPE enquiry_status         AS ENUM ('open', 'replied', 'accepted', 'declined', 'closed');

-- Order lifecycle
CREATE TYPE order_status           AS ENUM (
  'pending', 'accepted', 'rejected',
  'in_transit', 'delivered', 'completed',
  'cancelled', 'disputed'
);

-- Shipment lifecycle (v3)
-- Full happy path:
--   awaiting_transporter → transporter_assigned → picked_up → in_transit
--     → delivered → buyer_confirmed → completed
-- ESCROW RELEASES ON buyer_confirmed — never on delivered.
CREATE TYPE shipment_status        AS ENUM (
  'awaiting_transporter',
  'transporter_assigned',
  'picked_up',
  'in_transit',
  'delivered',
  'buyer_confirmed',
  'completed',
  'disputed',
  'cancelled'
);

-- Handoff code type (v3 NEW)
CREATE TYPE handoff_code_type      AS ENUM ('pickup', 'delivery');

-- Money
CREATE TYPE payment_status         AS ENUM ('initiated', 'pending', 'success', 'failed', 'refunded');
CREATE TYPE payout_status          AS ENUM ('pending', 'processing', 'paid', 'failed', 'cancelled');
CREATE TYPE payee_type             AS ENUM ('farmer', 'transporter');
CREATE TYPE statement_status       AS ENUM ('draft', 'final', 'paid');

-- Notifications
CREATE TYPE notification_channel   AS ENUM ('in_app', 'email', 'sms', 'push');

-- OTP
CREATE TYPE otp_purpose            AS ENUM ('verify_email', 'verify_phone', 'two_factor');

-- Livestream
CREATE TYPE livestream_status      AS ENUM ('scheduled', 'live', 'ended', 'cancelled', 'failed');


-- ── SEQUENCES — must exist before any table default references them ────
CREATE SEQUENCE order_number_seq     START 1;
CREATE SEQUENCE receipt_number_seq   START 1;
CREATE SEQUENCE statement_number_seq START 1;


-- ═══════════════════════════════════════════════════════════════════════
-- REGIONS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE regions (
  id          SMALLSERIAL PRIMARY KEY,
  name        TEXT NOT NULL UNIQUE,
  slug        TEXT NOT NULL UNIQUE,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ═══════════════════════════════════════════════════════════════════════
-- CROPS — canonical crop list
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE crops (
  id          SMALLSERIAL PRIMARY KEY,
  slug        TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  category    crop_category NOT NULL,
  is_active   BOOLEAN NOT NULL DEFAULT TRUE,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX crops_category_active_idx ON crops (category) WHERE is_active = TRUE;


-- ═══════════════════════════════════════════════════════════════════════
-- USERS — identity only
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE users (
  id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  role               user_role NOT NULL,
  full_name          TEXT NOT NULL,
  email              TEXT NOT NULL,
  email_verified_at  TIMESTAMPTZ,
  status             user_status NOT NULL DEFAULT 'active',
  preferred_lang     TEXT NOT NULL DEFAULT 'en',
  region_id          SMALLINT REFERENCES regions(id) ON DELETE SET NULL,
  avatar_url         TEXT,
  last_login_at      TIMESTAMPTZ,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX users_email_lower_uniq ON users (lower(email));
CREATE INDEX users_role_status_idx ON users (role, status);
CREATE INDEX users_region_idx      ON users (region_id) WHERE region_id IS NOT NULL;


-- ═══════════════════════════════════════════════════════════════════════
-- USER_CREDENTIALS — password + token versioning
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE user_credentials (
  user_id               UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  password_hash         TEXT NOT NULL,
  password_changed_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  token_version         INTEGER NOT NULL DEFAULT 0,
  failed_login_count    SMALLINT NOT NULL DEFAULT 0,
  last_failed_login_at  TIMESTAMPTZ,
  locked_until          TIMESTAMPTZ,
  created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ═══════════════════════════════════════════════════════════════════════
-- USER_PHONES
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE user_phones (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  phone        TEXT NOT NULL,
  phone_type   phone_type NOT NULL,
  label        TEXT,
  network      momo_network,
  verified_at  TIMESTAMPTZ,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),

  CONSTRAINT phone_e164 CHECK (phone ~ '^\+[1-9][0-9]{7,14}$'),
  CONSTRAINT momo_network_required CHECK (
    (phone_type =  'momo_payout' AND network IS NOT NULL) OR
    (phone_type <> 'momo_payout' AND network IS NULL)
  )
);

CREATE UNIQUE INDEX user_phones_phone_uniq      ON user_phones (phone);
CREATE UNIQUE INDEX user_phones_one_primary     ON user_phones (user_id) WHERE phone_type = 'primary';
CREATE UNIQUE INDEX user_phones_one_momo_payout ON user_phones (user_id) WHERE phone_type = 'momo_payout';
CREATE INDEX        user_phones_user_idx        ON user_phones (user_id);


-- ═══════════════════════════════════════════════════════════════════════
-- OTP_CODES
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE otp_codes (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  email         TEXT NOT NULL,
  code_hash     TEXT NOT NULL,
  purpose       otp_purpose NOT NULL,
  attempts      SMALLINT NOT NULL DEFAULT 0,
  max_attempts  SMALLINT NOT NULL DEFAULT 5,
  expires_at    TIMESTAMPTZ NOT NULL,
  consumed_at   TIMESTAMPTZ,
  requested_ip  INET,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX otp_codes_active_idx  ON otp_codes (email, purpose) WHERE consumed_at IS NULL;
CREATE INDEX otp_codes_cleanup_idx ON otp_codes (expires_at)     WHERE consumed_at IS NULL;


-- ═══════════════════════════════════════════════════════════════════════
-- PASSWORD_RESET_TOKENS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE password_reset_tokens (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash    TEXT NOT NULL UNIQUE,
  expires_at    TIMESTAMPTZ NOT NULL,
  consumed_at   TIMESTAMPTZ,
  requested_ip  INET,
  user_agent    TEXT,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX password_reset_tokens_user_idx    ON password_reset_tokens (user_id)    WHERE consumed_at IS NULL;
CREATE INDEX password_reset_tokens_cleanup_idx ON password_reset_tokens (expires_at) WHERE consumed_at IS NULL;


-- ═══════════════════════════════════════════════════════════════════════
-- REFRESH_TOKENS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE refresh_tokens (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash   TEXT NOT NULL UNIQUE,
  expires_at   TIMESTAMPTZ NOT NULL,
  revoked_at   TIMESTAMPTZ,
  replaced_by  UUID REFERENCES refresh_tokens(id),
  user_agent   TEXT,
  ip           INET,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX refresh_tokens_user_active_idx ON refresh_tokens (user_id)     WHERE revoked_at IS NULL;
CREATE INDEX refresh_tokens_expires_idx     ON refresh_tokens (expires_at);
CREATE INDEX refresh_tokens_family_idx      ON refresh_tokens (replaced_by) WHERE replaced_by IS NOT NULL;


-- ═══════════════════════════════════════════════════════════════════════
-- FARMER_PROFILES
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE farmer_profiles (
  user_id              UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  business_name        TEXT,
  bio                  TEXT,
  years_farming        SMALLINT CHECK (years_farming >= 0),
  verification_status  verification_status NOT NULL DEFAULT 'unverified',
  verified_at          TIMESTAMPTZ,
  ghana_card_doc_key   TEXT,
  rating_avg           NUMERIC(3,2) NOT NULL DEFAULT 0 CHECK (rating_avg BETWEEN 0 AND 5),
  rating_count         INTEGER NOT NULL DEFAULT 0 CHECK (rating_count >= 0),
  created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX farmer_profiles_verified_idx ON farmer_profiles (verification_status) WHERE verification_status = 'verified';


-- ═══════════════════════════════════════════════════════════════════════
-- BUYER_PROFILES
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE buyer_profiles (
  user_id           UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  business_name     TEXT,
  buyer_type        buyer_type,
  delivery_address  TEXT,
  lat               NUMERIC(9,6) CHECK (lat BETWEEN -90 AND 90),
  lng               NUMERIC(9,6) CHECK (lng BETWEEN -180 AND 180),
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ═══════════════════════════════════════════════════════════════════════
-- TRANSPORTER_PROFILES — EXTENDED with availability + base + radius + ratings
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE transporter_profiles (
  user_id              UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  company_name         TEXT,
  vehicle_type         vehicle_type NOT NULL,
  vehicle_plate        TEXT,
  capacity_kg          INTEGER CHECK (capacity_kg > 0),
  operating_region_ids SMALLINT[] NOT NULL DEFAULT '{}',

  status               transporter_availability NOT NULL DEFAULT 'offline',
  base_lat             NUMERIC(9,6) CHECK (base_lat BETWEEN -90 AND 90),
  base_lng             NUMERIC(9,6) CHECK (base_lng BETWEEN -180 AND 180),
  radius_km            NUMERIC(6,2) NOT NULL DEFAULT 50 CHECK (radius_km > 0),

  rating_avg           NUMERIC(3,2) NOT NULL DEFAULT 0 CHECK (rating_avg BETWEEN 0 AND 5),
  rating_count         INTEGER NOT NULL DEFAULT 0 CHECK (rating_count >= 0),

  verification_status  verification_status NOT NULL DEFAULT 'unverified',
  verified_at          TIMESTAMPTZ,
  created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX transporter_profiles_regions_gin   ON transporter_profiles USING GIN (operating_region_ids);
CREATE INDEX transporter_profiles_available_idx ON transporter_profiles (status)
  WHERE status = 'available' AND verification_status = 'verified';


-- ═══════════════════════════════════════════════════════════════════════
-- FARMS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE farms (
  id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name             TEXT NOT NULL,
  region_id        SMALLINT NOT NULL REFERENCES regions(id),
  district         TEXT,
  town             TEXT,
  address_text     TEXT,
  lat              NUMERIC(9,6) CHECK (lat BETWEEN -90 AND 90),
  lng              NUMERIC(9,6) CHECK (lng BETWEEN -180 AND 180),
  google_place_id  TEXT,
  size_acres       NUMERIC(10,2) CHECK (size_acres > 0),
  is_active        BOOLEAN NOT NULL DEFAULT TRUE,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX farms_owner_idx  ON farms (owner_id)  WHERE is_active = TRUE;
CREATE INDEX farms_region_idx ON farms (region_id) WHERE is_active = TRUE;


-- ═══════════════════════════════════════════════════════════════════════
-- LISTINGS — EXTENDED with max_delivery_distance_km
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE listings (
  id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  farmer_id                UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  farm_id                  UUID NOT NULL REFERENCES farms(id) ON DELETE RESTRICT,
  crop_id                  SMALLINT NOT NULL REFERENCES crops(id),
  region_id                SMALLINT NOT NULL REFERENCES regions(id),
  title                    TEXT NOT NULL,
  description              TEXT,
  variety                  TEXT,
  quality_grade            quality_grade NOT NULL DEFAULT 'ungraded',
  is_organic               BOOLEAN NOT NULL DEFAULT FALSE,
  unit                     quantity_unit NOT NULL,
  unit_weight_kg           NUMERIC(8,2) CHECK (unit_weight_kg > 0),
  price_per_unit_pesewas   BIGINT NOT NULL CHECK (price_per_unit_pesewas > 0),
  price_negotiable         BOOLEAN NOT NULL DEFAULT TRUE,
  quantity_available       NUMERIC(12,2) NOT NULL CHECK (quantity_available >= 0),
  min_order_quantity       NUMERIC(12,2) NOT NULL DEFAULT 1 CHECK (min_order_quantity > 0),
  harvest_date             DATE,
  available_from           DATE,
  available_until          DATE,
  delivery_options         delivery_method[] NOT NULL DEFAULT '{pickup}',

  max_delivery_distance_km NUMERIC(6,2) CHECK (max_delivery_distance_km > 0),

  status                   listing_status NOT NULL DEFAULT 'draft',
  view_count               INTEGER NOT NULL DEFAULT 0,
  search_vector            TSVECTOR,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT min_le_available CHECK (
    min_order_quantity <= quantity_available
    OR status IN ('draft','sold_out','expired','removed')
  )
);

CREATE INDEX listings_farmer_idx     ON listings (farmer_id, status);
CREATE INDEX listings_browse_idx     ON listings (status, region_id, crop_id, created_at DESC) WHERE status = 'active';
CREATE INDEX listings_crop_idx       ON listings (crop_id)   WHERE status = 'active';
CREATE INDEX listings_region_idx     ON listings (region_id) WHERE status = 'active';
CREATE INDEX listings_search_gin     ON listings USING GIN (search_vector)   WHERE status = 'active';
CREATE INDEX listings_delivery_gin   ON listings USING GIN (delivery_options) WHERE status = 'active';


-- ═══════════════════════════════════════════════════════════════════════
-- LISTING_IMAGES
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE listing_images (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  listing_id  UUID NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  storage_key TEXT NOT NULL,
  position    SMALLINT NOT NULL DEFAULT 0,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX listing_images_listing_idx ON listing_images (listing_id, position);


-- ═══════════════════════════════════════════════════════════════════════
-- SAVED_LISTINGS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE saved_listings (
  user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  listing_id UUID NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, listing_id)
);

CREATE INDEX saved_listings_listing_idx ON saved_listings (listing_id);


-- ═══════════════════════════════════════════════════════════════════════
-- LIVESTREAMS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE livestreams (
  id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  farmer_id           UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  farm_id             UUID REFERENCES farms(id)    ON DELETE SET NULL,
  listing_id          UUID REFERENCES listings(id) ON DELETE SET NULL,
  title               TEXT NOT NULL,
  description         TEXT,
  scheduled_for       TIMESTAMPTZ,
  started_at          TIMESTAMPTZ,
  ended_at            TIMESTAMPTZ,
  status              livestream_status NOT NULL DEFAULT 'scheduled',
  provider            TEXT NOT NULL DEFAULT 'cloudinary',
  provider_stream_id  TEXT,
  playback_url_hls    TEXT,
  playback_url_mp4    TEXT,
  thumbnail_url       TEXT,
  peak_viewers        INTEGER NOT NULL DEFAULT 0,
  total_viewers       INTEGER NOT NULL DEFAULT 0,
  total_watch_seconds BIGINT  NOT NULL DEFAULT 0,
  duration_seconds    INTEGER,
  cancelled_reason    TEXT,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX livestreams_farmer_idx  ON livestreams (farmer_id, status);
CREATE INDEX livestreams_status_idx  ON livestreams (status, scheduled_for);
CREATE INDEX livestreams_listing_idx ON livestreams (listing_id) WHERE listing_id IS NOT NULL;
CREATE INDEX livestreams_live_idx    ON livestreams (started_at DESC) WHERE status = 'live';


-- ═══════════════════════════════════════════════════════════════════════
-- LIVESTREAM_RECORDINGS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE livestream_recordings (
  id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  livestream_id      UUID NOT NULL REFERENCES livestreams(id) ON DELETE CASCADE,
  provider_public_id TEXT NOT NULL,
  format             TEXT NOT NULL,
  resolution         TEXT,
  size_bytes         BIGINT NOT NULL DEFAULT 0,
  duration_seconds   INTEGER,
  storage_url        TEXT NOT NULL,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX livestream_recordings_stream_idx ON livestream_recordings (livestream_id);


-- ═══════════════════════════════════════════════════════════════════════
-- LIVESTREAM_VIEWER_SESSIONS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE livestream_viewer_sessions (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  livestream_id  UUID NOT NULL REFERENCES livestreams(id) ON DELETE CASCADE,
  user_id        UUID REFERENCES users(id) ON DELETE SET NULL,
  session_token  TEXT,
  joined_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  left_at        TIMESTAMPTZ,
  watch_seconds  INTEGER NOT NULL DEFAULT 0,
  ip             INET,
  user_agent     TEXT,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX livestream_viewer_stream_idx ON livestream_viewer_sessions (livestream_id);
CREATE INDEX livestream_viewer_user_idx   ON livestream_viewer_sessions (user_id) WHERE user_id IS NOT NULL;


-- ═══════════════════════════════════════════════════════════════════════
-- LIVESTREAM_COMMENTS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE livestream_comments (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  livestream_id  UUID NOT NULL REFERENCES livestreams(id) ON DELETE CASCADE,
  sender_id      UUID REFERENCES users(id) ON DELETE SET NULL,
  body           TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 500),
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX livestream_comments_stream_idx ON livestream_comments (livestream_id, created_at);


-- ═══════════════════════════════════════════════════════════════════════
-- ENQUIRIES
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE enquiries (
  id                              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  listing_id                      UUID NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  buyer_id                        UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  farmer_id                       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  quantity_requested              NUMERIC(12,2) CHECK (quantity_requested > 0),
  proposed_price_per_unit_pesewas BIGINT CHECK (proposed_price_per_unit_pesewas > 0),
  status                          enquiry_status NOT NULL DEFAULT 'open',
  last_activity_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
  created_at                      TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at                      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX enquiries_buyer_idx   ON enquiries (buyer_id, last_activity_at DESC);
CREATE INDEX enquiries_farmer_idx  ON enquiries (farmer_id, last_activity_at DESC);
CREATE INDEX enquiries_listing_idx ON enquiries (listing_id);
CREATE INDEX enquiries_open_idx    ON enquiries (farmer_id) WHERE status = 'open';


-- ═══════════════════════════════════════════════════════════════════════
-- ENQUIRY_MESSAGES
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE enquiry_messages (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  enquiry_id  UUID NOT NULL REFERENCES enquiries(id) ON DELETE CASCADE,
  sender_id   UUID NOT NULL REFERENCES users(id),
  body        TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 2000),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX enquiry_messages_thread_idx ON enquiry_messages (enquiry_id, created_at);


-- ═══════════════════════════════════════════════════════════════════════
-- ORDERS — payment envelope, multi-farmer capable
-- ═══════════════════════════════════════════════════════════════════════
-- One order = one payment transaction (Paystack).
-- Line items and per-farmer grouping live in shipments + shipment_items.
-- Order status is DERIVED by the service layer from shipment statuses.
-- Totals = sums of shipment-level totals.
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE orders (
  id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  order_number            TEXT NOT NULL UNIQUE
    DEFAULT ('ORD-' || lpad(nextval('order_number_seq')::text, 7, '0')),
  buyer_id                UUID NOT NULL REFERENCES users(id),

  subtotal_pesewas        BIGINT NOT NULL CHECK (subtotal_pesewas >= 0),
  delivery_fee_pesewas    BIGINT NOT NULL DEFAULT 0 CHECK (delivery_fee_pesewas >= 0),
  platform_fee_pesewas    BIGINT NOT NULL DEFAULT 0 CHECK (platform_fee_pesewas >= 0),
  total_pesewas           BIGINT NOT NULL CHECK (total_pesewas >= 0),

  delivery_address        TEXT,
  delivery_lat            NUMERIC(9,6) CHECK (delivery_lat BETWEEN -90 AND 90),
  delivery_lng            NUMERIC(9,6) CHECK (delivery_lng BETWEEN -180 AND 180),
  requested_delivery_date DATE,
  buyer_note              TEXT,

  status                  order_status NOT NULL DEFAULT 'pending',
  accepted_at             TIMESTAMPTZ,
  completed_at            TIMESTAMPTZ,
  cancelled_reason        TEXT,
  created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),

  CONSTRAINT total_matches CHECK (
    total_pesewas = subtotal_pesewas + delivery_fee_pesewas + platform_fee_pesewas
  )
);

CREATE INDEX orders_buyer_idx  ON orders (buyer_id, created_at DESC);
CREATE INDEX orders_status_idx ON orders (status, created_at DESC);


-- ═══════════════════════════════════════════════════════════════════════
-- ORDER_STATUS_HISTORY — append-only
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE order_status_history (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id    UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  from_status order_status,
  to_status   order_status NOT NULL,
  actor_id    UUID REFERENCES users(id),
  note        TEXT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX order_status_history_order_idx ON order_status_history (order_id, created_at);


-- ═══════════════════════════════════════════════════════════════════════
-- SHIPMENTS — one per farmer per order
-- ═══════════════════════════════════════════════════════════════════════
-- Each order → N shipments (one per farmer in the cart).
-- A shipment carries all of that farmer's items from one pickup to one dropoff.
-- Transporter may be assigned upfront (buyer picks) OR filled later (gig).
--
-- ESCROW RULE (v3):
--   delivered        = transporter marked "dropped off"
--   buyer_confirmed  = buyer scanned delivery QR and confirmed receipt
--   Escrow releases on buyer_confirmed, NEVER on delivered.
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE shipments (
  id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id               UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  farmer_id              UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  transporter_id         UUID REFERENCES users(id) ON DELETE SET NULL,

  subtotal_pesewas       BIGINT NOT NULL CHECK (subtotal_pesewas >= 0),
  delivery_fee_pesewas   BIGINT NOT NULL DEFAULT 0 CHECK (delivery_fee_pesewas >= 0),
  platform_fee_pesewas   BIGINT NOT NULL DEFAULT 0 CHECK (platform_fee_pesewas >= 0),

  delivery_method        delivery_method NOT NULL,
  pickup_lat             NUMERIC(9,6) CHECK (pickup_lat BETWEEN -90 AND 90),
  pickup_lng             NUMERIC(9,6) CHECK (pickup_lng BETWEEN -180 AND 180),
  pickup_address_text    TEXT,
  dropoff_lat            NUMERIC(9,6) CHECK (dropoff_lat BETWEEN -90 AND 90),
  dropoff_lng            NUMERIC(9,6) CHECK (dropoff_lng BETWEEN -180 AND 180),
  dropoff_address_text   TEXT,
  distance_km            NUMERIC(6,2) CHECK (distance_km >= 0),
  weight_kg              NUMERIC(10,2) CHECK (weight_kg >= 0),
  eta_minutes            INTEGER CHECK (eta_minutes >= 0),

  status                 shipment_status NOT NULL DEFAULT 'awaiting_transporter',
  accepted_at            TIMESTAMPTZ,

  -- Handoff proof (v3)
  pickup_confirmed_at    TIMESTAMPTZ,          -- farmer scanned QR ("took off")
  pickup_confirmed_by    UUID REFERENCES users(id),
  delivery_confirmed_at  TIMESTAMPTZ,          -- buyer scanned QR (escrow release)
  delivery_confirmed_by  UUID REFERENCES users(id),

  cancelled_reason       TEXT,
  created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX shipments_order_idx        ON shipments (order_id);
CREATE INDEX shipments_farmer_idx       ON shipments (farmer_id, status, created_at DESC);
CREATE INDEX shipments_transporter_idx  ON shipments (transporter_id, status, created_at DESC) WHERE transporter_id IS NOT NULL;
CREATE INDEX shipments_gig_feed_idx     ON shipments (created_at DESC)
  WHERE status = 'awaiting_transporter' AND delivery_method = 'transporter';


-- ═══════════════════════════════════════════════════════════════════════
-- SHIPMENT_ITEMS — actual products in a shipment (snapshotted at checkout)
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE shipment_items (
  id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shipment_id        UUID NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
  listing_id         UUID NOT NULL REFERENCES listings(id) ON DELETE RESTRICT,

  crop_name          TEXT NOT NULL,
  listing_title      TEXT NOT NULL,
  unit               quantity_unit NOT NULL,
  quantity           NUMERIC(12,2) NOT NULL CHECK (quantity > 0),
  unit_price_pesewas BIGINT NOT NULL CHECK (unit_price_pesewas > 0),
  line_total_pesewas BIGINT NOT NULL CHECK (line_total_pesewas >= 0),

  created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX shipment_items_shipment_idx ON shipment_items (shipment_id);
CREATE INDEX shipment_items_listing_idx  ON shipment_items (listing_id);


-- ═══════════════════════════════════════════════════════════════════════
-- SHIPMENT_STATUS_HISTORY — append-only
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE shipment_status_history (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shipment_id UUID NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
  from_status shipment_status,
  to_status   shipment_status NOT NULL,
  actor_id    UUID REFERENCES users(id),
  note        TEXT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX shipment_status_history_shipment_idx ON shipment_status_history (shipment_id, created_at);


-- ═══════════════════════════════════════════════════════════════════════
-- SHIPMENT_HANDOFF_CODES — v3 NEW — QR / 6-digit proof layer
-- ═══════════════════════════════════════════════════════════════════════
-- Each shipment gets TWO one-time codes, one per handshake:
--   pickup   — transporter shows, farmer scans → status picked_up
--   delivery — transporter shows, buyer scans  → status buyer_confirmed
--                                                     → escrow releases
--
-- Token properties:
--   • HMAC-signed (raw token signed at generation, verified at scan)
--   • Stored as SHA-256 hash — raw token never persisted
--   • 5-minute expiry
--   • Single-use: consumed_at set inside the same transaction that
--     transitions the shipment. Second scan finds consumed_at != NULL
--     → 409 Conflict, no state change.
--
-- Both QR and 6-digit typed fallback use the SAME row / token.
-- Presentation mode is a UI concern, not a schema concern.
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE shipment_handoff_codes (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shipment_id   UUID NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
  code_type     handoff_code_type NOT NULL,
  code_hash     TEXT NOT NULL,
  expires_at    TIMESTAMPTZ NOT NULL,
  consumed_at   TIMESTAMPTZ,
  consumed_by   UUID REFERENCES users(id),
  generated_by  UUID NOT NULL REFERENCES users(id),
  generated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX handoff_codes_active_idx
  ON shipment_handoff_codes (shipment_id, code_type)
  WHERE consumed_at IS NULL;

CREATE INDEX handoff_codes_expiry_idx
  ON shipment_handoff_codes (expires_at)
  WHERE consumed_at IS NULL;


-- ═══════════════════════════════════════════════════════════════════════
-- PAYMENTS — incoming from buyer (one per order)
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE payments (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id          UUID NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
  provider          TEXT NOT NULL DEFAULT 'paystack',
  reference         TEXT NOT NULL UNIQUE,
  amount_pesewas    BIGINT NOT NULL CHECK (amount_pesewas > 0),
  currency          CHAR(3) NOT NULL DEFAULT 'GHS',
  channel           TEXT,
  status            payment_status NOT NULL DEFAULT 'initiated',
  provider_payload  JSONB,
  paid_at           TIMESTAMPTZ,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX payments_order_idx  ON payments (order_id);
CREATE INDEX payments_status_idx ON payments (status) WHERE status IN ('initiated','pending');


-- ═══════════════════════════════════════════════════════════════════════
-- PAYOUTS — one per payee per shipment
-- ═══════════════════════════════════════════════════════════════════════
-- Two payouts per shipment: one to the farmer, one to the transporter.
-- pickup / farmer_delivery methods have only a farmer payout.
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE payouts (
  id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shipment_id        UUID NOT NULL REFERENCES shipments(id) ON DELETE RESTRICT,
  payee_id           UUID NOT NULL REFERENCES users(id),
  payee_type         payee_type NOT NULL,
  amount_pesewas     BIGINT NOT NULL CHECK (amount_pesewas > 0),
  status             payout_status NOT NULL DEFAULT 'pending',
  provider_reference TEXT UNIQUE,
  provider_payload   JSONB,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),

  UNIQUE (shipment_id, payee_type)
);

CREATE INDEX payouts_payee_idx    ON payouts (payee_id, created_at DESC);
CREATE INDEX payouts_shipment_idx ON payouts (shipment_id);
CREATE INDEX payouts_status_idx   ON payouts (status) WHERE status IN ('pending','processing');


-- ═══════════════════════════════════════════════════════════════════════
-- RECEIPTS — immutable, one per successful payment (+ refund lineage)
-- ═══════════════════════════════════════════════════════════════════════
-- Original receipt: parent_receipt_id IS NULL, never edited after issuance.
-- Refund receipt:   parent_receipt_id = original.id, new row — original
--                   receipt is NEVER modified. Audit trail preserved.
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE receipts (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  receipt_number    TEXT NOT NULL UNIQUE
    DEFAULT ('RCT-' || lpad(nextval('receipt_number_seq')::text, 7, '0')),
  parent_receipt_id UUID REFERENCES receipts(id),
  order_id          UUID NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
  payment_id        UUID NOT NULL REFERENCES payments(id) ON DELETE RESTRICT,
  issued_to_email   TEXT NOT NULL,
  amount_pesewas    BIGINT NOT NULL CHECK (amount_pesewas > 0),
  currency          CHAR(3) NOT NULL DEFAULT 'GHS',
  line_items        JSONB NOT NULL DEFAULT '[]',
  tax_breakdown     JSONB NOT NULL DEFAULT '{}',
  pdf_url           TEXT,
  issued_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX receipts_order_idx        ON receipts (order_id);
CREATE INDEX receipts_payment_idx      ON receipts (payment_id);
CREATE INDEX receipts_parent_idx       ON receipts (parent_receipt_id) WHERE parent_receipt_id IS NOT NULL;


-- ═══════════════════════════════════════════════════════════════════════
-- PAYOUT_STATEMENTS — weekly per-payee earnings summary
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE payout_statements (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  statement_number  TEXT NOT NULL UNIQUE
    DEFAULT ('STM-' || lpad(nextval('statement_number_seq')::text, 7, '0')),
  payee_id          UUID NOT NULL REFERENCES users(id),
  payee_type        payee_type NOT NULL,
  period_start      DATE NOT NULL,
  period_end        DATE NOT NULL,
  gross_pesewas     BIGINT NOT NULL CHECK (gross_pesewas >= 0),
  fee_pesewas       BIGINT NOT NULL CHECK (fee_pesewas >= 0),
  net_pesewas       BIGINT NOT NULL CHECK (net_pesewas >= 0),
  line_items        JSONB NOT NULL DEFAULT '[]',
  status            statement_status NOT NULL DEFAULT 'draft',
  pdf_url           TEXT,
  generated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

  CONSTRAINT net_matches  CHECK (net_pesewas = gross_pesewas - fee_pesewas),
  CONSTRAINT period_valid CHECK (period_end >= period_start)
);

CREATE INDEX payout_statements_payee_idx ON payout_statements (payee_id, payee_type, period_end DESC);


-- ═══════════════════════════════════════════════════════════════════════
-- WEBHOOK_EVENTS — idempotency guard
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE webhook_events (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  provider      TEXT NOT NULL,
  event_id      TEXT NOT NULL,
  payload       JSONB NOT NULL,
  processed_at  TIMESTAMPTZ,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (provider, event_id)
);

CREATE INDEX webhook_events_unprocessed_idx ON webhook_events (provider) WHERE processed_at IS NULL;


-- ═══════════════════════════════════════════════════════════════════════
-- REVIEWS — per-shipment, per-reviewee
-- ═══════════════════════════════════════════════════════════════════════
-- Buyer can rate the farmer AND the transporter (separately) for a shipment.
-- A single review row is one rating about one payee.
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE reviews (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shipment_id    UUID NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
  reviewer_id    UUID NOT NULL REFERENCES users(id),
  reviewee_id    UUID NOT NULL REFERENCES users(id),
  reviewee_type  payee_type NOT NULL,
  rating         SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
  comment        TEXT CHECK (length(comment) <= 1000),
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),

  UNIQUE (shipment_id, reviewee_id)
);

CREATE INDEX reviews_reviewee_idx ON reviews (reviewee_id, reviewee_type, created_at DESC);
CREATE INDEX reviews_shipment_idx ON reviews (shipment_id);


-- ═══════════════════════════════════════════════════════════════════════
-- NOTIFICATIONS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE notifications (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel    notification_channel NOT NULL DEFAULT 'in_app',
  type       TEXT NOT NULL,
  title      TEXT NOT NULL,
  body       TEXT,
  data       JSONB NOT NULL DEFAULT '{}',
  read_at    TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX notifications_user_unread_idx ON notifications (user_id, created_at DESC) WHERE read_at IS NULL;
CREATE INDEX notifications_user_idx        ON notifications (user_id, created_at DESC);


-- ═══════════════════════════════════════════════════════════════════════
-- AUDIT_LOGS
-- ═══════════════════════════════════════════════════════════════════════
CREATE TABLE audit_logs (
  id           BIGSERIAL PRIMARY KEY,
  actor_id     UUID REFERENCES users(id),
  action       TEXT NOT NULL,
  entity_type  TEXT NOT NULL,
  entity_id    TEXT NOT NULL,
  meta         JSONB NOT NULL DEFAULT '{}',
  ip           INET,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX audit_logs_entity_idx ON audit_logs (entity_type, entity_id, created_at DESC);
CREATE INDEX audit_logs_actor_idx  ON audit_logs (actor_id, created_at DESC) WHERE actor_id IS NOT NULL;