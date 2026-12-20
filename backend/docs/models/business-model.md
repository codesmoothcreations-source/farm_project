# FarmConnect — Business Model Design (v1.0)

## 1. Platform Thesis
Ghana's agricultural supply chain is fragmented: farmers don't reach
buyers, buyers don't trust quality, transporters are idle. FarmConnect
connects them with verified identity, transparent pricing, verified
handoff, and reliable logistics. Every transaction compounds trust.

## 2. Actors
- FARMER       — sells produce from a pinned farm location
- BUYER        — individual / restaurant / trader / processor / retailer
- TRANSPORTER  — carries shipments from farmer → buyer
- ADMIN        — moderates, verifies, resolves disputes (audit-logged)

## 3. Trust Pillars
1. VERIFICATION        — verified farmers get a badge on every listing
2. REVIEWS             — real ratings from completed shipments
3. LIVESTREAMS         — farmers stream the farm; buyer sees reality
4. ESCROW              — money released only on buyer-confirmed delivery
5. HANDOFF VERIFICATION — QR handshake at pickup AND delivery, both sides
6. RECEIPTS            — numbered PDF emailed on every payment, forever
7. STATEMENTS          — weekly earnings statements for farmer/transporter
8. AUDIT TRAIL         — every admin action logged, non-negotiable
9. TRACKING            — transporter updates ETA; buyer knows where it is

## 4. Core Flows

### Farmer
1. Register farm + pin exact lat/lng
2. Submit verification (Ghana Card doc)
3. Create listings: crop, qty, price, grade, freshness dates,
   delivery_options[], optional max_delivery_distance_km (null = open)
4. When buyer orders → shipment notification
5. Transporter arrives → **farmer scans pickup QR** → handoff logged
6. Receive escrow payout when buyer confirms delivery

### Buyer (individual mother / restaurant / trader — same flow)
1. Register + delivery address (geocoded)
2. Browse listings — distance as sort/filter, no hard limit
3. Add to cart (multi-farmer supported)
4. Checkout → system groups cart by farmer → **1 Order + N Shipments**
5. Pay escrow. Delivery fee = sum of N shipment fees
6. Pick specific transporter OR leave blank → gig marketplace
7. Transporter arrives → **buyer scans delivery QR** → confirm receipt
   (or auto-confirm 24h after delivery if no dispute)
8. Rate each shipment

### Transporter
1. Register vehicle, capacity, operating regions, base lat/lng, radius
2. Toggle status: available / busy / offline
3. Gig feed filtered by region + weight + distance from base
4. Accept gig → status flips to busy
5. **Show pickup QR → farmer scans → status picked_up**
6. Update in_transit + ETA manually
7. **Show delivery QR → buyer scans → status delivered**
8. Payout released on buyer confirmation → status back to available
9. Return-trip hint: "going to B? Return gigs to A?"

### Admin
1. Verify/reject farmer verification requests
2. Moderate listings, livestreams, comments
3. Resolve disputes (refund / cancel / override)
4. Every action → audit_logs row (including views of PII)
5. Cannot silently alter data — all logged

## 5. The Shipment Model (KEY)
One order can span multiple farmers. Each farmer gets its OWN shipment.

  Order
   ├── Shipment A (farmer A) → Transporter A
   ├── Shipment B (farmer B) → Transporter B
   └── Shipment C (farmer C) → Transporter C

- 1 Payment per Order
- N Shipment fees per Order
- N Payouts per Order (1 per farmer + 1 per transporter)
- Order status derived from shipment statuses

Shipment lifecycle:
  created → awaiting_transporter → transporter_assigned
    → picked_up (farmer confirmed via QR)
    → in_transit (transporter updates + ETA)
    → delivered (transporter marks)
    → buyer_confirmed (buyer scans delivery QR) → escrow releases
    → completed (all payouts sent)
  disputed → cancelled (any stage)

State clarifications:
- `picked_up` and "transporter has departed the farm" are the same event.
  There is NO separate `departed` state. `shipment.pickup_confirmed_at`
  is the source of truth for "when goods left the farm."
- Transit time = delivery_confirmed_at − pickup_confirmed_at.
  No new column needed.
- If real data later shows farmers holding transporters up after pickup,
  we add `departed_at` then — not before.

## 6. Handoff Verification (QR + OTP hybrid)
Per shipment: two one-time handshakes.
- Pickup: transporter shows code → farmer scans → status picked_up
- Delivery: transporter shows code → buyer scans → status delivered

Code properties:
- Signed HMAC token (not guessable, not forgeable)
- 5-minute expiry
- Single use (consumed_at set in same transaction)
- Stored as SHA-256 hash (never raw)

Failure modes handled:
- Screenshot reuse → blocked by single-use + expiry
- Buyer ghosting → auto-confirm 24h after delivered
- Transporter claims delivery falsely → escrow not released until confirmed
- Dispute → both handoff timestamps + GPS + photos = evidence

### Fallback when QR won't scan
Every handoff code has TWO presentation modes, same token:
  1. QR code (scan)                    ← primary
  2. 6-digit numeric code (typed in)   ← fallback
Transporter taps "Show as code" → buyer/farmer types 6 digits →
same backend validation → same single-use consume.

Security identical. UX better for cracked screens, bad lighting,
old phones. No compromise on token strength.

### What QR is NOT for
Deliberate scope limits — do not violate these later:

❌ General info-sharing between users  — already available in-app
   (names, masked phone, chat thread). QR here would blur the
   "QR = proof of handoff" rule.

❌ Name-as-verification  — names are labels, not proofs. A thief
   can say "I'm Kwame." Names are for display only (greeting,
   chat, ratings), never for confirming handoff.

❌ Persistent QR codes  — every handoff token is 5-minute,
   single-use, HMAC-signed. No static QR is ever used for handoff.

## 7. Delivery & Freshness Policy
- Default: farmer ships anywhere (max_delivery_distance_km null)
- Optional: farmer restricts per-listing (per listing, not per farmer —
  same farmer can sell dried maize nationwide AND tomatoes locally)
- Buyer always sees ETA + freshness warning; buyer decides
- Freshness score = harvest_date + transit time
- No hard blocking — transparency, not walls

## 8. Payment & Escrow (V1)
Buyer pays → Paystack holds → escrow
On buyer_confirmed → release:
  - payout farmer (their shipment subtotal − 5%)
  - payout transporter (delivery fee − 5%)
On disputed → admin resolves → refund receipt issued

Platform fee: 5% of subtotal + delivery fee (per shipment)
Business invoices and VAT: V2 after accountant review

## 9. Delivery Fee (V1 = simple)
Flat per region:
  - same-region:  GHS 15
  - cross-region: GHS 30
Transporter gets delivery fee minus 5% commission.
V2: base + per-km formula tuned to real data.
V3: transporter bid pricing.

## 10. Gig Marketplace
Two paths, same backend:
  Path A: buyer picks specific transporter at checkout
  Path B: buyer leaves blank → shipment opens as gig

Gig visibility rule:
  pickup_region ∈ transporter.operating_regions
  AND weight ≤ transporter.capacity_kg
  AND distance(pickup, transporter.base) ≤ transporter.radius_km
  AND shipment.status = 'awaiting_transporter'

Return-trip hint (V1):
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
### Receipts (per payment)
- Numbered sequentially (RCT-YYYY-NNNNNNN)
- Emailed immediately on payment success
- Immutable — refunds issue a SEPARATE receipt referencing original
- Contains: order #, items, subtotal, delivery fee, platform fee, total
- tax_breakdown field present even if empty in V1

### Payout statements (weekly)
- Numbered sequentially (STM-YYYY-NNNNNNN)
- For every active farmer / transporter
- Line items: shipment, date, gross, commission, net
- Immutable once marked 'paid'

### Refund receipts
- New document, references original receipt #
- Never edit original — audit trail

### Admin financial views
- Daily revenue summary (fees, payouts, refunds)
- Dispute log with amounts
- CSV export for accounting
- Every admin view of PII/financials → audit_logs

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
- Money held in escrow until buyer_confirmed OR 24h auto-confirm
- No hard delivery radius — farmer/buyer decide via info shown
- Handoff QR mandatory for both pickup and delivery
- Every admin action audited
- Receipts and statements are permanent, immutable records