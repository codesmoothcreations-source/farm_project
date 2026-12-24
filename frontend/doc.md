MASTER PROMPT — FarmConnect Frontend (Next.js)
Context
You are building the frontend data layer + routing scaffold for a production FarmConnect application. The backend is a FastAPI + SQLAlchemy + PostgreSQL service, already complete and stable, exposing REST endpoints under /api/v1 (plus webhooks without prefix).

This is a "no UI" task. You build the API client, types, hooks, auth flows, route protection, and page scaffolds. Another engineer will add the visual layer afterwards. Pages should be minimal — <div>Page Name — UI TBD</div> where a page exists, but every hook, every API function, every type, and every guard must be production-complete.

Stack (locked):

Next.js 14+ (App Router, src/app/)

TypeScript strict mode

TanStack Query (@tanstack/react-query) — polling, caching, optimistic updates (this is the "real-time" strategy — see below)

jose (JWT decode for role hints) — never verify tokens client-side, only decode

qrcode (QR display)

@zxing/browser OR html5-qrcode (QR scanning)

zod (runtime validation of API responses where critical)

date-fns (date formatting; Ghana is UTC, so no TZ conversion needed)

zustand (cart state only)

Native fetch (not axios — one less dependency, sufficient for this API)

Backend base URL: NEXT_PUBLIC_API_URL=http://localhost:8000

Critical facts about the backend
Read these before touching code. Most frontend bugs in this project will come from misunderstanding one of these.

1. There are NO WebSockets. Everything is REST + polling.
The backend does not expose any WebSocket endpoint. Do not attempt a WS connection. All "real-time" is polling — specific intervals are given per-feature below.

2. Webhooks are backend ↔ third-party. The frontend NEVER receives them.
Paystack and Cloudinary POST to /webhooks/paystack and /webhooks/cloudinary. The frontend never calls those endpoints and never receives webhook payloads. The frontend sees the effects via polling. Example: after redirecting a user back from Paystack's hosted checkout, poll GET /payments/me?order_id=X until status changes from initiated to success.

3. Auth model
Login → {access_token, refresh_token, token_type: "bearer", expires_in: 900}

access_token is a JWT, 15 minutes TTL

refresh_token is 30 days TTL, single-use with rotation

Refresh rotation is strict: presenting an already-used refresh token kills all sessions for that user (reuse detection). The frontend must never retry with an old refresh token. One refresh call per 401, then handle the new tokens, or log out.

password_change / password_reset bump token_version → all existing access tokens become invalid → 401 with message "Session expired - please log in again". Frontend must handle this cleanly (clear session, redirect to login).

JWT payload has: sub (user UUID as string), role (farmer|buyer|transporter|admin), tv (token_version), type ("access"), exp. Decode for UI hints, always verify via GET /users/me on mount — a suspended user still has a valid JWT but GET /users/me will 401.

4. Order lifecycle vs payment — DO NOT CONFLATE
Order.status reflects delivery lifecycle: pending → accepted → in_transit → delivered → completed (plus cancelled, disputed).
Order.paid_at is the payment gate. Separately, Payment.status tracks the actual payment transaction.

You cannot PATCH order.status. It is derived server-side from Shipment.status transitions. Buyer sees order.status change as transporters move shipments.

5. Shipment handoff — the money layer
Every shipment has two handoff codes (6-digit numeric, 5-minute TTL, SHA-256 stored, single-use):

Pickup code: transporter generates → farmer confirms → shipment picked_up + farmer payout created

Delivery code: transporter generates → buyer confirms → shipment buyer_confirmed + transporter payout created

If buyer ghosts, 24h auto-confirm cron runs (shipment delivered → buyer_confirmed). Show a countdown.

Dispute window: buyer can dispute a delivered shipment within 24h of delivered_at. After 24h, auto-confirm fires.

6. Payouts are batched, not instant
Payouts are created at pickup/delivery confirm, but the actual transfer to momo runs on a daily cron at 6 PM UTC (18:00 Ghana time). Frontend shows pending → processing → paid over the following 24h. Do not display "you've been paid!" the moment confirm_pickup succeeds — display "Payout queued — arrives in the next daily batch."

7. Money is integer pesewas
Every amount is int pesewas. Divide by 100 for GHS display only. Never multiply. 5000 → "GHS 50.00".

8. Standard pagination envelope
All list endpoints return:

ts
{ items: T[], total: number, page: number, page_size: number }
page starts at 1. page_size default 20, max 100 (backend rejects >100 with 422).

9. Error envelope — three shapes to handle
Backend returns errors in three distinct shapes. The API client must normalize all of them:

ts
// Shape 1: AppError (custom domain errors from core.exceptions)
{ error: { code: "not_found" | "conflict" | "unauthorized" | "forbidden" | "validation", message: "..." } }

// Shape 2: FastAPI HTTPException (auto-raised by framework)
{ detail: "..." }

// Shape 3: Pydantic validation error (422 from request body validation)
{ detail: [{ loc: ["body", "field"], msg: "...", type: "..." }] }
10. Route map (full API surface)
Under /api/v1:

Module	Endpoints
auth	POST /auth/register, /login, /refresh, /logout, /verify-otp, /resend-otp, /forgot-password, /reset-password, /change-password
users	GET/PATCH /users/me, GET/POST /users/me/phones, PATCH/DELETE /users/me/phones/{id}, POST /users/me/phones/{id}/primary
farmers	GET/POST/PATCH /farmers/profile, POST /farmers/verification, GET/POST /farmers/farms, GET/PATCH/DELETE /farmers/farms/{id}
buyers	GET/POST/PATCH /buyers/profile, PUT /buyers/profile/delivery-address
saved	GET /saved-listings, POST/DELETE /saved-listings/{listing_id}
transporters	GET/POST/PATCH /transporters/profile, PUT /transporters/availability
listings	GET/POST /listings, GET/PATCH/DELETE /listings/{id}, POST/DELETE /listings/{id}/images
enquiries	POST/GET /enquiries, GET/PATCH /enquiries/{id}, POST/GET /enquiries/{id}/messages, PATCH /enquiries/{id}/status
orders	POST /orders/checkout, GET /orders, GET /orders/{id}, POST /orders/{id}/cancel
shipments	GET /shipments/gigs, POST /shipments/{id}/accept, PATCH /shipments/{id}/status, PATCH /shipments/{id}/eta, GET /shipments, GET /shipments/{id}, POST /shipments/{id}/handoff/{pickup|delivery}/confirm, POST /shipments/{id}/handoff/{code_type}/generate, POST /shipments/{id}/dispute
payments	POST /payments/init, GET /payments/me
payouts	GET /payouts/me
receipts	GET /receipts/me, GET /receipts/{id}, GET /receipts/{id}/download
statements	GET /statements/me, GET /statements/{id}, GET /statements/{id}/download
reviews	POST /reviews, GET /reviews/me, GET /reviews/user/{user_id} (public)
admin	GET /reports/admin/financial?date=, GET /reports/admin/disputes, GET /reports/admin/export/csv?date_from=&date_to=, GET /reports/admin/receipts/missing-pdf, POST /reports/admin/receipts/{id}/regenerate
No API prefix (root-level): GET /health, GET /, POST /webhooks/paystack, POST /webhooks/cloudinary.

11. Known backend gaps you must work around
No GET /regions or GET /crops endpoint. Region IDs are 1–16 (16 Ghana regions), crop IDs are 1–32 (seeded). Frontend must hardcode these constants in lib/constants/regions.ts and lib/constants/crops.ts with a comment: // TODO: replace with GET /regions, GET /crops when backend adds them.

Listing images return storage_key, not a full URL. The storage_key is a Cloudinary public ID. Frontend must construct the URL: https://res.cloudinary.com/{NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME}/image/upload/{storage_key}. Document this in lib/utils/cloudinary.ts.

Client uploads images directly to Cloudinary. There is no backend file-upload endpoint. Frontend uploads via unsigned upload preset → gets public_id → sends public_id as storage_key to POST /listings/{id}/images.

Payment redirect callback URL is http://localhost:3000/payment-complete. Frontend must have this exact route.

12. Auth storage — recommended pattern
The backend returns refresh_token in the JSON body (not a cookie). For production-grade security:

Recommended: Next.js Route Handlers proxy auth. POST /api/auth/login (Next route) calls backend, sets refresh_token in an httpOnly, SameSite=Strict, Secure cookie, returns access_token to the client (stored in memory or sessionStorage). All subsequent requests go through a Next proxy that reads the access token and auto-refreshes on 401 using the refresh cookie.

Simpler alternative (acceptable for early launch): store both tokens in localStorage, attach Authorization: Bearer <access> via fetch wrapper, use refresh token for rotation on 401. Document the XSS tradeoff. Add strict CSP in next.config.js.

Pick one and be consistent. Do not mix strategies.

13. Payment callback flow (this one trips people up)
The Paystack callback URL is fixed. When Paystack redirects back, it appends ?reference=xxx&trxref=xxx to http://localhost:3000/payment-complete. The frontend does not know order_id from the URL — Paystack doesn't include it.

Required pattern:

Before redirecting to Paystack's authorization_url, save {order_id, reference} to sessionStorage.

On /payment-complete, read sessionStorage. If present, use that order_id.

If sessionStorage empty (e.g., opened in a new tab), fall back to GET /payments/me (no order_id → returns the user's latest payment).

Poll GET /payments/me?order_id={order_id} every 2s for up to 60s until status !== 'initiated'.

status === 'success' → redirect to /orders/{order_id}?paid=true.

status === 'failed' or timeout → /orders/{order_id}?payment_failed=true.

Traps — do not repeat these
Do not add WebSockets. There is no WS endpoint. All real-time is polling.

Do not call /webhooks/*. Those are third-party → backend only.

Do not PATCH order.status. Derive flows from shipment transitions; server updates order status automatically.

Do not retry a refresh token after it fails. Reuse detection kills all sessions. On refresh failure → clear auth state → /login.

Do not use pickup or farmer_delivery delivery methods at checkout. V1 only supports transporter. Backend returns 422 for the others.

Do not call POST /shipments/{id}/accept on unpaid orders. Backend returns 409. Gig feed filters unpaid orders, but user could navigate directly.

Do not resend OTP more than once per ~60s. Backend resets attempts per new code; frontend should throttle resend.

Do not call POST /reviews twice for same (shipment, reviewee). Returns 409 — surface gracefully as "already reviewed".

Do not call POST /orders/{id}/cancel on paid orders. Returns 409. Show "dispute" path instead.

Do not conflate order.status with order.paid_at. A pending order can be paid or unpaid. Show both.

Do not use localStorage for refresh token without CSP. If you must, add strict CSP in next.config.js.

Do not construct pdf_url yourself. The backend sets pdf_url to /api/v1/receipts/{id}/download. Use that string directly.

Do not decode JWT without jose. Never use atob alone (doesn't handle base64url padding).

Do not pass NEXT_PUBLIC_* values that are secret. API keys, secrets stay server-side only.

Do not poll aggressively. Payment poll max 60s total. Order poll 30s. Messages 5s. Comments 3s.

Do not send delivery_lat without delivery_lng. Backend model validator rejects — always send pairs.

Do not send phone_type: momo_payout without network. Backend rejects. network must be mtn | telecel | airteltigo.

Do not send network for non-momo phones. Backend rejects.

Do not use crop_id values without knowing the seed order. The 32 crops have specific IDs (1=Maize, 2=Rice, 3=Millet, etc.) — hardcode as constants.

Do not assume delivered_at is set. It's set only when transporter marks delivered. Before that, it's null.

Recommended file structure
text
src/
├── app/
│   ├── layout.tsx
│   ├── page.tsx                                  (landing → redirect by role)
│   ├── (auth)/
│   │   ├── login/page.tsx
│   │   ├── register/page.tsx
│   │   ├── verify-otp/page.tsx
│   │   ├── forgot-password/page.tsx
│   │   ├── reset-password/page.tsx
│   │   └── change-password/page.tsx
│   ├── (buyer)/
│   │   ├── marketplace/page.tsx
│   │   ├── listings/[id]/page.tsx
│   │   ├── cart/page.tsx
│   │   ├── checkout/page.tsx
│   │   ├── orders/page.tsx
│   │   ├── orders/[id]/page.tsx
│   │   ├── saved/page.tsx
│   │   ├── enquiries/page.tsx
│   │   ├── enquiries/[id]/page.tsx
│   │   ├── receipts/page.tsx
│   │   └── payouts/page.tsx
│   ├── (farmer)/
│   │   ├── dashboard/page.tsx
│   │   ├── profile/page.tsx
│   │   ├── farms/page.tsx
│   │   ├── farms/new/page.tsx
│   │   ├── farms/[id]/edit/page.tsx
│   │   ├── listings/page.tsx
│   │   ├── listings/new/page.tsx
│   │   ├── listings/[id]/edit/page.tsx
│   │   ├── enquiries/page.tsx
│   │   ├── shipments/page.tsx
│   │   ├── shipments/[id]/page.tsx
│   │   ├── livestreams/page.tsx
│   │   ├── livestreams/new/page.tsx
│   │   ├── livestreams/[id]/page.tsx
│   │   ├── payouts/page.tsx
│   │   └── statements/page.tsx
│   ├── (transporter)/
│   │   ├── dashboard/page.tsx
│   │   ├── profile/page.tsx
│   │   ├── gigs/page.tsx
│   │   ├── shipments/page.tsx
│   │   ├── shipments/[id]/page.tsx
│   │   └── payouts/page.tsx
│   ├── (admin)/
│   │   ├── dashboard/page.tsx
│   │   ├── disputes/page.tsx
│   │   ├── financial/page.tsx
│   │   └── receipts/page.tsx
│   ├── livestreams/page.tsx                      (public browse)
│   ├── livestreams/[id]/page.tsx                 (public detail)
│   ├── payment-complete/page.tsx
│   └── health-check/page.tsx                     (backend connectivity test)
│
├── lib/
│   ├── api/
│   │   ├── client.ts                             (fetch wrapper + auth + error normalization)
│   │   ├── auth.ts
│   │   ├── users.ts
│   │   ├── farmers.ts
│   │   ├── buyers.ts
│   │   ├── transporters.ts
│   │   ├── listings.ts
│   │   ├── enquiries.ts
│   │   ├── orders.ts
│   │   ├── shipments.ts
│   │   ├── payments.ts
│   │   ├── payouts.ts
│   │   ├── receipts.ts
│   │   ├── statements.ts
│   │   ├── reviews.ts
│   │   ├── livestreams.ts
│   │   └── admin.ts
│   ├── hooks/
│   │   ├── useAuth.ts                            (session state + login/logout/refresh)
│   │   ├── useRole.ts
│   │   ├── useListings.ts                        (browse, detail, mutations)
│   │   ├── useCart.ts                            (zustand)
│   │   ├── useEnquiries.ts                       (polled)
│   │   ├── useOrders.ts                          (polled on detail)
│   │   ├── useShipments.ts                       (polled)
│   │   ├── usePayments.ts
│   │   ├── useReviews.ts
│   │   ├── useLivestreams.ts
│   │   └── useAdminReports.ts
│   ├── types/
│   │   ├── api.ts                                (ApiError, PaginatedResponse, shared shapes)
│   │   ├── auth.ts
│   │   ├── users.ts
│   │   ├── farmers.ts
│   │   ├── buyers.ts
│   │   ├── transporters.ts
│   │   ├── listings.ts
│   │   ├── enquiries.ts
│   │   ├── orders.ts
│   │   ├── shipments.ts
│   │   ├── payments.ts
│   │   ├── receipts.ts
│   │   ├── statements.ts
│   │   ├── reviews.ts
│   │   ├── livestreams.ts
│   │   └── admin.ts
│   ├── constants/
│   │   ├── regions.ts                            (16 Ghana regions hardcoded)
│   │   ├── crops.ts                              (32 crops hardcoded)
│   │   └── enums.ts                              (all backend enum values, mirrored)
│   ├── utils/
│   │   ├── pesewas.ts                            (pesewasToGHS, ghsToPesewas, formatGHS)
│   │   ├── errors.ts                             (normalizeApiError)
│   │   ├── jwt.ts                                (decodeJWT via jose)
│   │   ├── cloudinary.ts                         (buildCloudinaryUrl from storage_key)
│   │   ├── qr.ts                                 (render QR, parse qr_payload)
│   │   └── dates.ts                              (formatRelative, formatDate)
│   └── config/
│       └── env.ts                                (validated env access)
│
├── middleware.ts                                 (role-based route protection)
└── .env.local                                    (gitignored)
    .env.example                                  (committed)
The 12 phases
Phase 1 — Foundation
Sub-steps:

npx create-next-app@latest farmconnect-frontend --typescript --app --src-dir --no-tailwind --eslint --import-alias "@/*"

Install: npm i @tanstack/react-query @tanstack/react-query-devtools jose qrcode @zxing/browser zod date-fns zustand

Dev deps: npm i -D @types/qrcode prettier prettier-plugin-tailwindcss (last one optional)

Create .env.example:

text
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME=your_cloud_name
NEXT_PUBLIC_CLOUDINARY_UPLOAD_PRESET=your_unsigned_preset
Create src/lib/config/env.ts — read process.env.NEXT_PUBLIC_*, throw at boot if missing.

Create src/app/layout.tsx — wrap with QueryClientProvider. Configure QueryClient with staleTime: 30_000, retry: 1, refetchOnWindowFocus: false.

Create src/app/page.tsx — placeholder <div>FarmConnect — UI TBD</div>.

Scaffold all route folders listed in the structure above with minimal pages:

tsx
export default function SomePage() {
  return <div>Some Page — UI TBD</div>;
}
Create src/app/health-check/page.tsx — client component that fetches {NEXT_PUBLIC_API_URL}/health and renders {status, env}. This is your smoke test.

Set up tsconfig.json strict mode, path alias @/*.

Set up next.config.js with output: 'standalone' if deploying to containers, plus security headers (CSP skeleton).

Deliverable: npm run dev boots, /health-check hits the backend and shows {"status": "ok", "env": "development"}.

Phase 2 — API client + types + error handling
Sub-steps:

src/lib/types/api.ts — shared types:

ts
export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export type ApiErrorCode =
  | "not_found" | "conflict" | "unauthorized" | "forbidden"
  | "validation" | "paystack_error" | "paystack_timeout"
  | "internal" | "network";

export class ApiError extends Error {
  code: ApiErrorCode;
  status: number;
  details?: unknown;
  constructor(code: ApiErrorCode, message: string, status: number, details?: unknown) {
    super(message);
    this.code = code; this.status = status; this.details = details;
  }
}
src/lib/types/*.ts — mirror every backend response schema. Do this manually — do not generate. Backend schemas are documented in the phases we built. Exact shapes matter:

auth.ts: TokenResponse, UserResponse, MessageResponse, all request shapes (RegisterRequest, LoginRequest, etc.)

users.ts: MeResponse, PhoneResponse, PhoneCreate, etc.

(etc. — one file per module)

Naming convention: backend UserResponse → frontend User; backend ListingSummaryResponse → frontend ListingSummary; backend OrderDetailResponse → frontend OrderDetail.

src/lib/api/client.ts — the fetch wrapper. This is the most important file:

ts
interface FetchOptions extends RequestInit {
  authenticated?: boolean;   // default true
  skipRefresh?: boolean;      // internal, for /auth/refresh
}

export async function apiFetch<T>(path: string, options: FetchOptions = {}): Promise<T> {
  const { authenticated = true, skipRefresh = false, ...init } = options;
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (authenticated) {
    const token = getAccessToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }

  let res: Response;
  try {
    res = await fetch(`${env.apiUrl}${path}`, { ...init, headers });
  } catch (err) {
    throw new ApiError("network", "Network error — check your connection", 0);
  }

  if (res.status === 401 && authenticated && !skipRefresh) {
    const refreshed = await tryRefresh();
    if (refreshed) return apiFetch(path, { ...options, skipRefresh: true });
    clearAuth();
    throw new ApiError("unauthorized", "Session expired — please log in again", 401);
  }

  if (!res.ok) throw await parseApiError(res);
  if (res.status === 204) return undefined as T;
  return res.json();
}
parseApiError(res) — normalizes all three error shapes into ApiError. Test it against:

{error: {code: "not_found", message: "Listing not found"}} (404)

{detail: "Order already paid"} (409)

{detail: [{loc: ["body", "rating"], msg: "Input should be less than or equal to 5", type: "less_than_equal"}]} (422)

tryRefresh() — calls POST /auth/refresh with the stored refresh token. Handles reuse-detection (401 with "reuse detected" → clear session → throw to trigger logout).

getAccessToken / setAccessToken / getRefreshToken / setRefreshToken / clearAuth — token storage. Implement one strategy (see Critical Fact #12). Default recommendation: Next.js proxy + httpOnly cookie for refresh.

src/lib/utils/errors.ts — normalizeApiError(err) → { code, message, fieldErrors? }. Pydantic 422 → maps loc to field paths.

Per-module API files (src/lib/api/auth.ts etc.) — each exports typed functions:

ts
export const authApi = {
  register: (p: RegisterRequest) => apiFetch<User>("/api/v1/auth/register", { method: "POST", body: JSON.stringify(p), authenticated: false }),
  login: (p: LoginRequest) => apiFetch<TokenResponse>("/api/v1/auth/login", { method: "POST", body: JSON.stringify(p), authenticated: false }),
  // etc.
};
Deliverable: All API functions exist with proper types. apiFetch handles auth + refresh + error normalization. Every module has a matching lib/api/*.ts.

Phase 3 — Auth flows
Sub-steps:

useAuth hook — session state. Exposes: user | null, status: "loading" | "authenticated" | "unauthenticated", login(email, password), logout(), register(payload), refresh(), verifyOtp(email, code), resendOtp(email), forgotPassword(email), resetPassword(token, newPassword), changePassword(current, new).

Login page — form with email/password. On submit → login() → store tokens → GET /users/me to get user + verify status → redirect by role (buyer → /marketplace, farmer → /farmer/dashboard, transporter → /transporter/dashboard, admin → /admin/dashboard).

Register page — form: email, password (min 8, max 72), full_name (min 2), role (farmer | buyer | transporter — no admin), preferred_lang, region_id. On success → auto-navigate to /verify-otp with the email in query. Show "Check your email for a 6-digit code."

Verify OTP page — 6-digit input. Read email from query string. Submit → verifyOtp → 200 → redirect to /login. Handle 401 "Invalid code" and "OTP expired" (→ show "resend code" button).

Resend OTP — button with 60s cooldown. Calls POST /auth/resend-otp.

Forgot password page — email input. Submit → always shows "If the email is registered, a reset link has been sent" (backend is silent to prevent enumeration — do not try to detect "email not found").

Reset password page — read token from query string (email link), form with new password. On success → redirect to /login with "Password reset — please log in."

Change password page (auth required) — current + new password. On success → backend bumps token_version, invalidates all access tokens → force logout → redirect to /login with message "Password changed — please log in again."

Logout — POST /auth/logout (send refresh token in body), clear auth state, redirect to /login. Handle the case where the endpoint returns 404 silently (unknown token — logout is idempotent).

Refresh token handling — the apiFetch wrapper handles it. Critical: on refresh failure due to reuse detection, must clear the session and redirect to /login with a message. Do not loop retries.

Deliverable: Full auth cycle works: register → verify → login → API call with token → refresh → logout. All error paths handled.

Phase 4 — Session, roles, route protection
Sub-steps:

src/lib/utils/jwt.ts — decode JWT via jose.decodeJwt():

ts
export function decodeAuthToken(token: string): { sub: string; role: UserRole; tv: number; type: "access"; exp: number } | null
Return null on any parse error. Do NOT verify signature (that's the backend's job).

useRole() — { role, isFarmer, isBuyer, isTransporter, isAdmin }. Derived from useAuth().user?.role (server-verified) with JWT hint fallback during initial load.

middleware.ts — Next.js middleware that runs on every request to protected paths. Logic:

Read access token from cookie/memory (depends on your strategy)

If no token → redirect to /login?redirect={original}

Decode JWT (client-safe, no verify) → check role

For /farmer/* → require role === "farmer", else redirect /403

For /buyer/*, /transporter/*, /admin/* → same pattern

For public routes (/marketplace, /listings/[id], /livestreams/*) → no gate

GET /users/me on app mount — useAuth calls this once on first authenticated render. Why: the JWT could be valid but the user could be suspended or their token_version bumped. GET /users/me is the truth source. On 401 → clear auth + redirect to login.

Session expiry UX — before the 15-min access token expires, the wrapper auto-refreshes on the next request (transparent). Optionally show a subtle indicator. On hard expiry (refresh also failed) → logout.

Redirect after login by role — helper getHomeRouteForRole(role): farmer → /farmer/dashboard, buyer → /marketplace, transporter → /transporter/dashboard, admin → /admin/dashboard.

<RoleGate> component (not UI — a logic wrapper) — <RoleGate allow={["farmer"]}>{children}</RoleGate>. Redirects if role not allowed. Use sparingly — middleware is the primary gate.

Deliverable: Unauthenticated user hitting /farmer/dashboard is redirected to /login. A farmer hitting /admin/dashboard sees /403. A logged-in user hitting /users/me on mount gets fresh user state. Token expiry is invisible (auto-refresh) unless the refresh also fails.

Phase 5 — Profiles and phones
Sub-steps:

users.ts API — getMe, updateMe, listPhones, addPhone, updatePhone, deletePhone, promotePhoneToPrimary. Note: addPhone must enforce the momo-network rule (momo_payout requires network, others must not have it) in the form — backend returns 422 otherwise.

User profile page (/farmer/profile for farmers, /buyer/profile for buyers, /transporter/profile for transporters) — call GET /users/me, then role-specific profile GET.

Phone form — fields: phone (E.164 — the input should start with +233), phone_type (dropdown), label, network (shown only when phone_type is momo_payout). Use lib/utils/phone.ts to pre-validate Ghana format client-side (+233 + 9 digits).

Farmer profile — create if not exists (POST on first visit), edit (PATCH). Verification submission: upload document → get Cloudinary URL/key → POST verification with ghana_card_doc_key.

Farmer farms — CRUD. Note region_id required. lat/lng optional but a farm with coordinates is required for transporter distance filtering.

Buyer profile — create + PATCH. PUT /buyers/profile/delivery-address with {delivery_address, lat, lng} — this is required before checkout if the buyer doesn't send lat/lng in the checkout payload.

Transporter profile — create requires vehicle_type (mandatory field). Edit fields: company_name, vehicle_plate, capacity_kg, operating_region_ids (multi-select from the 16 regions), base_lat, base_lng, radius_km. Availability toggle: PUT /transporters/availability with {status: available | busy | offline}.

lib/constants/regions.ts — hardcode the 16 Ghana regions with IDs. Comment: // TODO: replace with GET /regions when backend adds it.

Deliverable: Every role can create/update their profile. Phone add/edit/delete/promote works. Transporter can toggle availability.

Phase 6 — Listings and media
Sub-steps:

listings.ts API — search (with all filter params), get, create, update, delete (soft), addImage, deleteImage.

Marketplace browse (/buyer/marketplace) — filter controls: q (search), crop_id (dropdown from hardcoded crops), region_id (dropdown), min_price / max_price (in GHS, convert to pesewas before sending), delivery_method (only transporter supported in V1 — show only that or grey out others), is_organic, lat/lng/max_distance_km (from browser geolocation or user-entered), sort (newest, price_asc, price_desc, distance). Pagination.

Listing detail (/buyer/listings/[id]) — call GET /listings/{id} (view count auto-increments). Show images (via Cloudinary URL builder). "Add to cart" button. "Save" button (POST /saved-listings/{id}). "Message farmer" button → creates enquiry.

Save/unsave — POST /saved-listings/{id} (idempotent — returns existing row on re-save, no error) / DELETE /saved-listings/{id}.

Farmer listings (/farmer/listings) — list farmer's own listings (no endpoint for this! Use GET /listings?farmer_id={me} — actually there's no filter param for farmer_id. Gap: no ?farmer_id filter exists. Workaround: fetch all listings with a very large page_size? No. Frontend workaround: track farmer's listing IDs in a local state after creation — OR ask backend to add ?farmer_id filter. For now, hardcode a listing list per farmer using... hmm, actually the response on creation gives you the ID. Cache it in state. This is a known V1 limitation — document it.)

Create listing — form with all fields. farm_id (from /farmers/farms list — dropdown), crop_id (from hardcoded crops), title, description, variety, quality_grade (dropdown), is_organic, unit (dropdown from enum), unit_weight_kg, price_per_unit_pesewas (input in GHS → convert), price_negotiable, quantity_available, min_order_quantity, harvest_date, available_from, available_until, delivery_options (multi-select — transporter must be included for V1 checkout to work!), max_delivery_distance_km.

Edit listing — farm_id and crop_id are immutable after creation. All other fields editable via PATCH.

Draft → active — PATCH /listings/{id} with {status: "active"}. Backend checks quantity_available >= min_order_quantity; if not, returns 422. Frontend should pre-validate.

Image upload — client uploads directly to Cloudinary via unsigned upload preset:

ts
const form = new FormData();
form.append("file", file);
form.append("upload_preset", env.cloudinaryUploadPreset);
const res = await fetch(`https://api.cloudinary.com/v1_1/${env.cloudinaryCloudName}/image/upload`, { method: "POST", body: form });
const { public_id } = await res.json();
await listingsApi.addImage(listingId, { storage_key: public_id });
Note: storage_key is the Cloudinary public_id.

Image display — lib/utils/cloudinary.ts:

ts
export const cloudinaryUrl = (publicId: string) =>
  `https://res.cloudinary.com/${env.cloudinaryCloudName}/image/upload/${publicId}`;
Delete listing — DELETE /listings/{id} → sets status = "removed" (soft delete). Confirmation dialog.

View count on detail — happens server-side on every GET /listings/{id}. Do not add extra tracking.

Deliverable: Buyer browses/filters/saves. Farmer creates/edits/publishes listings with images. Both work end-to-end.

Phase 7 — Enquiries (chat)
Sub-steps:

enquiries.ts API — create, getInbox, get, sendMessage, listMessages, updateStatus.

Create enquiry (from listing detail) — POST /enquiries with {listing_id, quantity_requested, proposed_price_per_unit_pesewas, initial_message}. Buyer only. If duplicate (409 "already have an open enquiry"), redirect to the existing thread (fetch inbox, find by listing_id + buyer_id).

Inbox page (/farmer/enquiries and /buyer/enquiries) — GET /enquiries (returns {as_role, items, total}). Sort by last_activity_at (backend does this). Poll every 30s on list page.

Thread page (/farmer/enquiries/[id], /buyer/enquiries/[id]) — GET /enquiries/{id} (returns full messages). Poll every 5s while on thread. Auto-scroll to new messages.

Send message — POST /enquiries/{id}/messages with {body}. Optimistic append to local state.

Status update — farmer sees Accept/Decline buttons → PATCH /enquiries/{id}/status with {status: "accepted" | "declined"}. Both roles can Close ({status: "closed"}). Note: OPEN and REPLIED are system states — never send them from client.

Auto-status awareness — when farmer sends first message, backend flips OPEN → REPLIED. Reflect in UI without extra call (optimistic or next poll).

Closed enquiry — POST messages returns 409. Disable input.

Deliverable: Buyer starts thread, farmer replies, both see messages in near-real-time (5s poll). Accept/decline/close work.

Phase 8 — Cart, checkout, orders
Sub-steps:

useCart (zustand) — client-side only, no backend cart. State: items: { listing_id, quantity, listing: ListingSummary }[]. Actions: add, remove, updateQuantity, clear. Persist to localStorage (with version key).

Add to cart — from listing detail. Enforce min_order_quantity client-side (show error before adding if too low).

Cart page (/buyer/cart) — review items. Show computed subtotal (sum of listing.price_per_unit_pesewas * quantity). Note: delivery fee, platform fee are computed at checkout — do not compute them client-side (backend does).

Checkout page (/buyer/checkout) — form: delivery_address (pre-fill from buyer profile), delivery_lat / delivery_lng (from buyer profile or manual/geolocation), requested_delivery_date (optional), buyer_note (optional). items from cart.

Checkout submission — POST /orders/checkout. Returns OrderDetailResponse with shipments array (one per farmer). On success → clear cart → redirect to /payment-init?order_id={order.id} (see Phase 9).

Handle checkout errors:

404 listings not found — one of the items was removed/inactive. Show which.

422 min_order_quantity not met / not transporter-delivery — show per-item.

422 delivery location required — redirect to buyer profile to set address.

409 insufficient stock (race) — show error, refresh cart, prompt to retry.

Orders list (/buyer/orders) — GET /orders. Each row shows order_number, status, total, dates. Note: order status is derived — the row's status reflects the aggregate of shipments.

Order detail (/buyer/orders/[id]) — GET /orders/{id}. Shows all shipments with their individual statuses. Poll every 30s to catch transporter progress.

Cancel order — POST /orders/{id}/cancel. Only if paid_at === null. Show button conditionally. Handle 409 "Order is already paid" (in case of race).

Order → payment prompt — if paid_at === null and status !== 'cancelled', show "Pay now" button prominently.

Deliverable: Buyer builds cart → checks out → gets order → orders listed → can cancel if unpaid. Shipments per order visible.

Phase 9 — Payments, receipts, payouts
Sub-steps:

payments.ts API — init, getMy. receipts.ts — listMine, get, downloadUrl(id). payouts.ts — listMine.

Payment init flow — dedicated page /buyer/payment-init?order_id=X:

Call POST /payments/init with {order_id} → get {authorization_url, access_code, reference, amount_pesewas, order_id}

Save {order_id, reference} to sessionStorage

Redirect the browser: window.location.href = authorization_url

Paystack handles the checkout page

Callback page (/payment-complete) — see Critical Fact #13. Poll GET /payments/me?order_id=X every 2s for up to 60s. On status === "success" → redirect to /buyer/orders/{order_id}?paid=true. On status === "failed" or timeout → /buyer/orders/{order_id}?payment_failed=true (retry button visible).

Order detail page enhancement — show "Paid ✓" badge if paid_at !== null. If payment_failed=true in query → show retry prompt.

Retry payment — from order detail, allow re-init (POST /payments/init with same order_id — backend is idempotent, reuses reference if existing is initiated/pending).

Receipts page (/buyer/receipts) — GET /receipts/me. List with receipt_number, amount, date. Click → detail → download link to /api/v1/receipts/{id}/download (opens PDF).

Payouts page (/farmer/payouts, /transporter/payouts) — GET /payouts/me. Show status: pending (queued), processing (batch running), paid (in your momo), failed (retry needed), cancelled (dispute). Include a tooltip: "Payouts run daily at 6 PM Ghana time."

Handle payout timing UX — when farmer confirms pickup, payout.status = pending. When buyer confirms delivery, transporter payout pending. UI should say "Payout of GHS X queued — arrives in the next daily batch (6 PM Ghana)."

Deliverable: Full payment cycle: order → init → Paystack → return → poll → success. Receipts downloadable. Payouts visible with correct status.

Phase 10 — Shipments, handoff codes, disputes
This is the money layer. Most complex phase. Take your time.

Sub-steps:

shipments.ts API — listGigs, acceptGig, transitionStatus, updateEta, list, get, generateHandoffCode, confirmPickup, confirmDelivery, openDispute.

Transporter gig feed (/transporter/gigs) — GET /shipments/gigs?page=&page_size=&return_from_lat=&return_from_lng=. Show: pickup location, dropoff location, weight, distance to pickup, delivery_fee. Poll every 30s. Filter defaults: no return-gig, just distance sort.

Accept gig — POST /shipments/{id}/accept. On success → status becomes transporter_assigned. Transporter's availability auto-flips to busy.

Transporter's shipment view (/transporter/shipments/[id]) — shows: farmer pickup address, buyer dropoff, item list, current status, ETA. Actions available per state:

transporter_assigned → "Generate pickup code" (button) → shows 6-digit + QR

picked_up → "Mark in transit" → PATCH /status {status: "in_transit"}

in_transit → "Mark delivered" → PATCH /status {status: "delivered"} + "Generate delivery code" button

delivered → "Waiting for buyer confirmation" (24h countdown)

Handoff code generation (POST /shipments/{id}/handoff/{pickup|delivery}/generate):

Response: {code: "123456", expires_at, qr_payload: '{"t":"pickup","s":"...","c":"123456"}'}

Display the 6-digit code large and clear

Render QR from qr_payload via qrcode library (QRCode.toDataURL(qr_payload))

Show countdown (5-minute TTL). On expiry → "Regenerate" button

Cache the code in component state — do not re-request on every render (each generate call invalidates the old one)

Farmer pickup confirmation (/farmer/shipments/[id]) — when shipment is transporter_assigned:

Show "Confirm pickup" UI: either a QR scanner input OR a 6-digit code input

On submit → POST /shipments/{id}/handoff/pickup/confirm with {code}

Success → shipment picked_up + farmer payout created

Error handling:

401 "Invalid code" → "Wrong code, try again (N attempts left)"

401 "No active code" → "Ask transporter to generate a code"

401 "Too many failed attempts" → "Ask transporter for a new code"

Buyer delivery confirmation (/buyer/orders/[id] — per shipment) — when shipment is in_transit or delivered:

Same QR/code input pattern

POST /shipments/{id}/handoff/delivery/confirm → buyer_confirmed + transporter payout created

Auto-confirm countdown: if status === "delivered" and delivered_at is set, show "Auto-confirms in Xh Ym (from the 24h window)". Poll shipment every 60s to catch the transition.

Dispute — buyer, on delivered shipment within 24h of delivered_at:

"Open dispute" button → form with reason (5–500 chars)

POST /shipments/{id}/dispute → disputed + pending payouts cancelled

Show status change on both order and shipment

After 24h window: "Dispute window closed — contact support"

QR scanner integration — @zxing/browser:

ts
const codeReader = new BrowserQRCodeReader();
const result = await codeReader.decodeFromVideoDevice(undefined, videoEl, (result, err) => {
  if (result) {
    const payload = JSON.parse(result.getText()); // {t, s, c}
    // Send code to confirm endpoint
  }
});
Fallback: manual 6-digit input if camera fails.

Shipment polling — every shipment detail page polls GET /shipments/{id} every 30s. Shipment list pages poll every 60s.

Farmer shipment list (/farmer/shipments) — GET /shipments (auto-routes to farmer view based on role). Show shipments needing pickup confirmation prominently.

Buyer shipment visibility — from order detail, each shipment is clickable → /buyer/shipments/[id] (new route needed).

Deliverable: Transporter accepts gig → generates pickup code → farmer confirms → picked_up → transporter marks in_transit → delivered → buyer confirms via QR/code → buyer_confirmed. Both disputes and auto-confirm work. Polling surfaces state changes within ~30s.

Phase 11 — Reviews and livestreams
Sub-steps:

reviews.ts API — create, listWritten, listReceived. livestreams.ts API — create, list, get, update, start, end, cancel, addComment, listComments, deleteComment, recordViewer.

Review prompt — after shipment buyer_confirmed or completed, buyer sees "Rate farmer" and "Rate transporter" (if transporter_id present) CTAs on order detail.

One review per (shipment, reviewee_type)

Form: rating (1–5 stars), comment (optional, max 1000)

POST /reviews with {shipment_id, reviewee_type: "farmer" | "transporter", rating, comment}

Handle 409 "already reviewed" gracefully → show existing review

My reviews (/buyer/reviews) — GET /reviews/me. Shows reviews buyer has written.

Public user reviews (/farmers/[id] or profile pages) — GET /reviews/user/{user_id}?reviewee_type=farmer (public, no auth). Show average rating from FarmerProfile.rating_avg + individual reviews.

Farmer livestream creation (/farmer/livestreams/new) — form: title, description, farm_id (optional), listing_id (optional), scheduled_for (optional). POST /livestreams. Status becomes scheduled.

Start livestream — POST /livestreams/{id}/start → returns {provider_stream_id, rtmp_url, stream_key, playback_hls_url}. Show RTMP URL + stream key ONCE prominently — "Paste these into OBS to go live." Do not store (not returned again).

Status becomes live

Poll /livestreams/{id} to know when viewer count updates

End/cancel — POST /livestreams/{id}/end (live→ended), POST /livestreams/{id}/cancel (scheduled/live→cancelled).

Public livestreams browse (/livestreams) — public, no auth. GET /livestreams?status=live for "Live now" or default listing.

Public livestream detail (/livestreams/[id]) — public. Shows playback_url_hls (embed in a <video> or hls.js player). Comments visible. On mount → POST /livestreams/{id}/viewers (record viewer session, increments total_viewers).

Comments (live only) — POST /livestreams/{id}/comments with {body} (max 500). Poll GET /livestreams/{id}/comments every 3s while LIVE. Stops polling when status !== live. Comment author can delete own (DELETE /livestreams/comments/{comment_id}).

Ended livestream replay — playback_url_mp4 or playback_url_hls from detail. Comments read-only (still viewable).

Deliverable: Buyer reviews farmer + transporter after delivery. Farmer goes live (gets RTMP), viewers watch + comment. Public browse works.

Phase 12 — Admin console and production hardening
Sub-steps:

Admin financial dashboard (/admin/financial) — date picker (default today) → GET /reports/admin/financial?date=YYYY-MM-DD. Show: payments_received (count/total), payouts_sent (count/total + by_type), platform_revenue, order counts, shipment counts.

Admin dispute log (/admin/disputes) — GET /reports/admin/disputes. Paginated. Each row: order_number, buyer/farmer names, reason, amount_at_stake, opened_at. Click → shipment detail for resolution.

CSV export — button on /admin/financial (or dedicated page). Date range picker (max 90 days) → GET /reports/admin/export/csv?date_from=&date_to= → trigger browser download of the returned bytes.

Missing PDF list + regenerate (/admin/receipts) — GET /reports/admin/receipts/missing-pdf shows receipts without pdf_url. Each row has "Regenerate" button → POST /reports/admin/receipts/{id}/regenerate.

Production concerns:

Rate limits — assume the backend may add rate limiting later. Handle 429 responses gracefully: show "Too many requests — try again in a moment."

Retry strategy — 5xx → exponential backoff, max 3 retries. TanStack Query handles this via retry: (failureCount, error) => error.status >= 500 && failureCount < 3.

Loading states — TanStack Query isLoading / isFetching flags per hook. Do not block whole pages.

Error boundaries — app/error.tsx for route-level errors. ErrorBoundary component wrapping the app for critical errors.

Session timeout UX — before 15 min access token expires, show a subtle banner "Session will expire in X — refresh" or auto-refresh silently. Recommend silent auto-refresh on next request.

Offline detection — navigator.onLine + online/offline events. Show "You're offline" banner.

next.config.js:

CSP header (allow Cloudinary, Paystack, backend origin)

images.remotePatterns for res.cloudinary.com

reactStrictMode: true

poweredByHeader: false

Environment validation — lib/config/env.ts throws at module load if required env vars are missing.

Sentry / error tracking (optional) — wire @sentry/nextjs for production error visibility.

README — document: setup, env vars, dev run, build, deploy. Note the Cloudinary upload preset requirement, the /payment-complete route requirement, and any known backend gaps.

Test end-to-end — run through the full flow with a running backend: register → verify → login → browse → checkout → pay (Paystack sandbox) → webhook fires → order paid → transporter sees gig → accepts → generates pickup code → farmer confirms → transporter marks in_transit → delivered → buyer confirms delivery → payouts queued → daily batch (manual cron) → payouts paid → receipts + statements generated → reviews → dispute path → admin views.

Deliverable: Admin console works. Production hardening done. Full end-to-end flow tested. README complete.

Testing checklist (run after all 12 phases)
Aim to verify each of these manually against a running backend:

□ Register farmer → OTP email arrives → verify OTP → login → /farmer/dashboard renders
□ Register buyer → verify → login → /buyer/marketplace renders
□ Register transporter → verify → login → /transporter/dashboard renders
□ Farmer creates farm → creates listing → publishes (status: active)
□ Buyer browses listings → filter by crop/region → sees farmer's listing
□ Buyer clicks listing → image displays via Cloudinary URL builder
□ Buyer creates enquiry → farmer sees in inbox → replies (status → replied) → buyer sees reply within 5s poll
□ Buyer adds to cart → checkout with lat/lng → order created with 1 shipment
□ Buyer initiates payment → redirected to Paystack → sandbox payment → returns to /payment-complete → polls → status success → order paid
□ Transporter's gig feed shows the paid shipment (only paid!)
□ Transporter accepts gig → status transporter_assigned
□ Transporter generates pickup code → farmer sees code → farmer confirms → picked_up + farmer payout created
□ Transporter marks in_transit → marks delivered → delivered_at set
□ Buyer sees "Confirm delivery" with countdown → enters code → buyer_confirmed + transporter payout created
□ Order status flows: pending → accepted → in_transit → delivered (via shipment status changes visible within poll window)
□ Buyer sees receipt in /receipts → downloads PDF
□ Farmer sees payout queued; transporter sees payout queued
□ (Manual cron) Daily payout batch runs → payouts pending → processing → paid
□ Farmer downloads payout statement
□ Buyer opens dispute within 24h of delivered_at → shipment disputed → payouts cancelled
□ Buyer reviews farmer (after buyer_confirmed) → farmer's rating_avg updates
□ Buyer tries to review same farmer again → 409 handled
□ Farmer creates livestream → starts → gets RTMP URL + stream key (shown once)
□ Viewer watches stream → comments poll every 3s → new comments appear
□ Admin views /admin/financial?date=today → sees aggregate
□ Admin exports CSV → downloads file
□ Session expires after 15 min → next request auto-refreshes → user stays logged in
□ Refresh token reuse (kill first refresh, replay) → all sessions cleared → forced logout
□ Change password → old access token → 401 "Session expired" → logout → login with new password works
What "done" looks like
When all 12 phases are complete:

Every backend endpoint has a typed frontend client and a React hook

Every authenticated route is protected by role-appropriate middleware

Every polling strategy has a defined interval and cleanup on unmount

The payment flow (init → redirect → callback → poll → paid) is fully wired

The handoff flow (generate → display QR/code → confirm) is fully wired for both pickup and delivery

All three error shapes are normalized and surfaced consistently

The .env.example documents every required env var

The README has: setup, env, run, test, deploy

Every route exists as a scaffold — even TODO: Add UI pages — so the UI engineer has a place to work

Handoff to the UI engineer: They add visual components and styling on top of what you've built. Your data layer should not need to change. If it does, it's a sign your layers weren't cleanly separated.

Final instruction to the AI building this
Follow the phases in order. Do not skip ahead. Each phase builds on the last. Phase 3 (auth) is a blocker for everything else — get it fully working against the backend before Phase 4. Phase 6 (listings) is a blocker for Phase 7+. Phase 9 (payments) is a blocker for Phase 10 (shipments) — you can't test gig acceptance without paid orders.

When you hit a gap (like the missing /regions endpoint), do NOT modify the backend. Document the gap in the README, hardcode a workaround, and move on. Gaps are tracked as V2 items.

When you're unsure about a backend behaviour, read the backend code. The backend is complete and stable. The spec above is 90% accurate; the code is 100% accurate. If the spec and code disagree, trust the code.

Test each phase against a running backend before moving on. A phase that "looks right" but hasn't been hit against the real API will fail in production. Every phase has a clear deliverable — verify it works.