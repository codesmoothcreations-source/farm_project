# 🚜 FarmConnect: Master Build Blueprint

This document is the definitive step-by-step guide for the engineering team to build FarmConnect. 
**Architecture:** Domain-Driven (Feature-Based)
**Tech Stack:** FastAPI, PostgreSQL, SQLAlchemy, Alembic, Redis (for rate limiting/caching), Cloudinary, Paystack.

---

## 🏗️ Phase 0: Foundation & Core Infrastructure
*Goal: Set up the shared skeleton. No business logic here, just the engine that runs the app.*

### Step 1: Project Initialization & Config
- **Files:** `src/core/config.py`, `main.py`, `pyproject.toml`
- **Tasks:**
  - Initialize FastAPI application.
  - Setup Pydantic `BaseSettings` for environment variables (`DATABASE_URL`, `JWT_SECRET`, `CLOUDINARY_URL`, `PAYSTACK_SECRET`).
  - Define environment states (`DEBUG=True/False`).

### Step 2: Database Connection & Base
- **Files:** `src/core/database.py`
- **Tasks:**
  - Initialize SQLAlchemy `create_engine` and `SessionLocal`.
  - Create declarative `Base` class.
  - Set up FastAPI dependency `get_db()` to yield database sessions.
  - Set up Alembic for migrations.

### Step 3: Shared Enums & Exceptions
- **Files:** `src/core/enums.py`, `src/core/exceptions.py`
- **Tasks:**
  - Define all Python Enums (`UserRole`, `OrderStatus`, `VerificationStatus`, etc.) matching the DB.
  - Create custom exception classes (e.g., `NotFoundException`, `PermissionDenied`, `BadRequest`) and add global FastAPI exception handlers.

### Step 4: Security & Hashing Utilities
- **Files:** `src/core/security.py`
- **Tasks:**
  - Implement password hashing (using `passlib` with Argon2 or bcrypt).
  - Implement JWT generation (Access token: 15m, Refresh token: 7 days).
  - Implement token verification (extract payload, check `token_version`).

---

## 🔐 Phase 1: Authentication & Identity (The Gateway)
*Goal: Users can register, verify email, login, and manage their credentials.*

### Step 5: Auth Models & Migrations
- **Files:** `src/shared/models.py` (Users, Regions), `src/auth/models.py` (Credentials, Tokens, OTP)
- **Tasks:**
  - Define SQLAlchemy models: `users`, `user_credentials`, `user_phones`, `otp_codes`, `password_reset_tokens`, `refresh_tokens`.
  - Import all models into `src/core/registry.py` so Alembic can detect them.
  - Run `alembic revision --autogenerate` and apply the first migration.

### Step 6: Auth Schemas (Validation)
- **Files:** `src/auth/schemas.py`
- **Tasks:**
  - `UserRegister`: email, password, full_name, role, region_id.
  - `LoginRequest`: email, password.
  - `OTPVerify`: email, code.
  - `ResetPasswordRequest`: new_password, token.
  - `TokenResponse`: access_token, refresh_token, token_type.

### Step 7: Auth Services (Business Logic)
- **Files:** `src/auth/service.py`, `src/shared/services/email.py`
- **Tasks:**
  - **Email Service:** Setup SendGrid/Mailgun for sending OTPs and Reset Links.
  - **Register:** Check if email exists, hash password, create `User` and `UserCredentials` in one transaction. Send OTP.
  - **Login:** Verify email/password, check `locked_until`, generate JWT and save hashed refresh token to DB.
  - **Token Rotation:** Logic to rotate refresh tokens and detect token reuse (security).
  - **Password Reset:** Generate 32-byte token, hash it, save to DB, email the URL to user.

### Step 8: Auth Dependencies & Routes
- **Files:** `src/auth/dependencies.py`, `src/auth/router.py`
- **Tasks:**
  - `get_current_user`: Extracts Bearer token, validates JWT, checks if user status is active.
  - `require_role(role)`: Dependency factory for RBAC.
  - **Endpoints:**
    - `POST /auth/register`
    - `POST /auth/verify-otp`
    - `POST /auth/login`
    - `POST /auth/refresh`
    - `POST /auth/forgot-password`
    - `POST /auth/reset-password`

---

## 👤 Phase 2: User Profiles & Role Setup
*Goal: Users can manage their phone numbers and complete their specific role profiles.*

### Step 9: User Profile Management
- **Files:** `src/users/models.py` (if separated), `src/users/schemas.py`, `src/users/service.py`, `src/users/router.py`
- **Tasks:**
  - Add logic for managing `user_phones` (primary, secondary, momo_payout).
  - Validate E.164 phone format.
  - Endpoints: `GET /users/me`, `PATCH /users/me`, `POST /users/me/phones`.

### Step 10: Role-Specific Profiles
- **Files:** `src/farmers/...`, `src/buyers/...`, `src/transporters/...`
- **Tasks:**
  - Create models extending the `User` (1:1).
  - **Farmer:** Upload Ghana Card to Cloudinary (save secure URL), set farm details, momo network.
  - **Buyer:** Set buyer type, default delivery address.
  - **Transporter:** Set vehicle type, capacity, operating regions.
  - Endpoints: `PUT /farmers/profile`, `GET /buyers/profile`, etc.

---

## 🌾 Phase 3: Supply & Discovery (Listings)
*Goal: Farmers can create listings, Buyers can search for them.*

### Step 11: Crops & Farms (Reference Data)
- **Files:** `src/shared/models.py`
- **Tasks:**
  - Seed the `crops` table (Maize, Tomato, Cassava, etc.).
  - Seed the `regions` table (Greater Accra, Ashanti, etc.).
  - Farmers can create `farms` linked to their profile.

### Step 12: Listing Models & Schemas
- **Files:** `src/listings/models.py`, `src/listings/schemas.py`
- **Tasks:**
  - `Listing` model with snapshot pricing, quantity, units, quality grade.
  - `ListingImage` model (Cloudinary public IDs, ordered).
  - Generate `TSVECTOR` for search via SQLAlchemy event listeners.

### Step 13: Listing Services & Cloudinary Integration
- **Files:** `src/listings/service.py`
- **Tasks:**
  - Create listing (validate farm ownership).
  - Update stock (`quantity_available`).
  - **Cloudinary:** Endpoint to generate signed URLs for direct frontend image uploads.

### Step 14: Listing Routes & Search
- **Files:** `src/listings/router.py`
- **Tasks:**
  - `POST /listings` (Farmer only).
  - `GET /listings` (Public: pagination, filter by region, crop, price, search).
  - `GET /listings/{id}` (Increments view_count).

---

## 💬 Phase 4: Demand & Negotiation (Enquiries)
*Goal: Buyers can message farmers to negotiate.*

### Step 15: Enquiry Models & Services
- **Files:** `src/enquiries/models.py`, `src/enquiries/service.py`
- **Tasks:**
  - Create `Enquiry` (links buyer, farmer, listing).
  - Create `EnquiryMessage` (chat thread).
  - Implement WebSockets (or short polling) for real-time chat.

### Step 16: Enquiry Routes
- **Files:** `src/enquiries/router.py`
- **Tasks:**
  - `POST /enquiries` (Start a thread).
  - `POST /enquiries/{id}/messages` (Send message).
  - `GET /enquiries/inbox` (List active threads).

---

## 💰 Phase 5: Commerce & Money (Orders & Payments)
*Goal: Turn an enquiry into a paid order. Handle Paystack.*

### Step 17: Order Models & Snapshot Logic
- **Files:** `src/orders/models.py`, `src/orders/service.py`
- **Tasks:**
  - Create `Order` model. Ensure it snapshots listing title, crop name, unit price, etc. 
  - Calculate platform fees.
  - Handle `OrderStatusHistory` (audit every state change).

### Step 18: Order Routes
- **Files:** `src/orders/router.py`
- **Tasks:**
  - `POST /orders` (Buyer creates order).
  - `PATCH /orders/{id}/status` (Farmer accepts, marks in transit, marks delivered).
  - `GET /orders/my-orders` (Split by buyer/farmer role).

### Step 19: Payment Integration (Paystack)
- **Files:** `src/payments/models.py`, `src/payments/service.py`
- **Tasks:**
  - `Payment` model (tracking reference, status).
  - Initialize Paystack transaction (redirect to checkout).
  - **Paystack Webhook:** Create endpoint `/webhooks/paystack`. Verify signature, check `webhook_events` for idempotency, update `Payment` to success, transition `Order` to `accepted`.

### Step 20: Payouts (Money to Farmers)
- **Files:** `src/payments/service.py`
- **Tasks:**
  - `Payout` model.
  - Cron job or manual admin trigger to send money to farmer's `momo_payout` phone via Paystack Transfers API.

---

## 📺 Phase 6: Engagement (Livestream & Reviews)
*Goal: Build trust and community.*

### Step 21: Livestream Integration
- **Files:** `src/livestreams/models.py`, `src/livestreams/service.py`
- **Tasks:**
  - Models for `livestreams`, `livestream_comments`, `viewer_sessions`.
  - Generate Cloudinary live-streaming ingest credentials for farmers.
  - Webhook to catch Cloudinary `stream.ended` events and save recordings.

### Step 22: Reviews
- **Files:** `src/orders/models.py` (or separate `reviews` folder)
- **Tasks:**
  - Buyers can leave a review ONLY if order status is `completed`.
  - Update `farmer_profiles.rating_avg` and `rating_count` automatically via trigger or service.

---

## 🛡️ Phase 7: Operations & Admin
*Goal: Keep the platform safe and healthy.*

### Step 23: Notifications
- **Files:** `src/shared/services/notification.py`, `src/core/workers/`
- **Tasks:**
  - Create `Notification` model.
  - Setup background tasks (Celery or FastAPI BackgroundTasks) to send Emails (e.g., "Order Accepted", "New Enquiry").

### Step 24: Admin Dashboard & Audit
- **Files:** `src/admin/`
- **Tasks:**
  - Admin-only endpoints.
  - Approve/Reject farmer verifications (updates `verification_status`).
  - Suspend users (updates `user_status`, bumps `token_version` to force logout).
  - Write to `audit_logs` for every admin action.

---

## 🚀 Phase 8: Final Polish
- **Testing:** Write Pytest tests for the Auth and Order flows.
- **Rate Limiting:** Add Redis to limit OTP requests and Login attempts.
- **Deployment:** Setup Docker, configure CI/CD, and deploy API.

---

### 🧠 Team Workflow Rules:
1. **Never touch `alembic/versions` directly.** Generate migrations via CLI.
2. **All complex DB queries go in the `service.py` layer.** Keep routes thin.
3. **Always write a Pydantic schema for incoming data.** Never trust `dict`.
4. **Strictly follow the Enums.** Never pass raw strings for roles or statuses.