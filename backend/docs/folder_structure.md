farmconnect/backend/
│
├── alembic/                       # DB migrations
├── alembic.ini
├── .env                           # real secrets — GITIGNORED
├── .env.example                   # ⬅ NEW: committed with placeholder values
├── .gitignore                     # ⬅ NEW: must contain .env, __pycache__, .venv
├── pyproject.toml
├── run_app.py                     # local dev launcher — uvicorn.run("backend.main:app")
│
└── src/backend/                   # src-layout — package name = "backend"
    ├── __init__.py
    ├── main.py                    # ⬅ moved HERE (was backend/main.py — must be importable as backend.main)
    │
    ├── core/                      # ⚙️ INFRASTRUCTURE (no business logic)
    │   ├── config.py              # Settings (env-aware — _ENV_FILE anchored, NoDecode origins)
    │   ├── database.py            # async engine, AsyncSessionLocal, Base, pg_enum
    │   ├── security.py            # bcrypt (off-loop), JWT, SHA-256 token helpers
    │   ├── deps.py                # get_db, CurrentUser, require_roles — ALL role guards HERE
    │   ├── exceptions.py          # AppError + AuthError, NotFoundError, etc.
    │   ├── enums.py               # ALL Python enums — 21+ now (+ shipment_status,
    │   │                          #   transporter_availability, payee_type, statement_status,
    │   │                          #   handoff_code_type ⬅ v3)
    │   └── registry.py            # single import surface for Alembic + relationships
    │
    ├── shared/                    # 🧩 CROSS-CUTTING
    │   ├── models.py              # Region, Crop, User (identity only — UserCredential moves to auth)
    │   ├── schemas.py             # Pagination, base response shapes
    │   └── services/
    │       ├── email_service.py
    │       ├── cloudinary_service.py
    │       ├── paystack_service.py
    │       └── pdf_service.py     # ⬅ NEW: WeasyPrint wrapper (HTML → PDF)
    │
    ├── auth/                      # 🔐 AUTHENTICATION
    │   ├── models.py              # UserCredential (relocated here), RefreshToken,
    │   │                          #   OTPCode, PasswordResetToken
    │   ├── schemas.py
    │   ├── service.py             # register, verify OTP, login, refresh rotation, reset
    │   └── router.py              # /auth/{register,login,refresh,logout,reset}
    │
    ├── users/                     # 👤 PROFILE & PHONES
    │   ├── models.py              # UserPhone  ✅ done
    │   ├── schemas.py
    │   ├── service.py             # add/verify phone, change primary, me-update
    │   └── router.py              # /users/me, /users/me/phones
    │
    ├── farmers/                   # 🚜 FARMER DOMAIN
    │   ├── models.py              # FarmerProfile, Farm
    │   ├── schemas.py
    │   ├── service.py             # submit verification, manage farms, geo-pin
    │   └── router.py              # /farmers, /farms
    │
    ├── buyers/                    # 🛒 BUYER DOMAIN
    │   ├── models.py              # BuyerProfile, SavedListing
    │   ├── schemas.py             # (cart handled client-side in V1 — see notes)
    │   ├── service.py             # update buyer type, geocode address, toggle saved
    │   └── router.py              # /buyers, /saved-listings
    │
    ├── transporters/              # 🚚 TRANSPORTER DOMAIN
    │   ├── models.py              # TransporterProfile
    │   │                          #   + status (enum), base_lat, base_lng, radius_km ⬅ NEW cols
    │   ├── schemas.py             # VehicleUpdate, RegionUpdate, AvailabilityUpdate
    │   ├── service.py             # vehicle, regions, availability toggle, base location
    │   └── router.py              # /transporters, /transporters/availability
    │
    ├── listings/                  # 🌾 SUPPLY
    │   ├── models.py              # Listing (+ max_delivery_distance_km ⬅ NEW col), ListingImage
    │   ├── schemas.py             # ListingCreate, ListingResponse, GeoFilter
    │   ├── service.py             # search + distance sort, filter, stock updates, image upload
    │   └── router.py              # /listings, /listings/search
    │
    ├── livestreams/               # 📺 LIVE STREAMING
    │   ├── models.py              # Livestream, LivestreamRecording, LivestreamViewerSession,
    │   │                          #   LivestreamComment
    │   ├── schemas.py
    │   ├── service.py             # Cloudinary token, status transitions, moderation hooks
    │   └── router.py              # /livestreams, /webhooks/cloudinary
    │
    ├── enquiries/                 # 💬 CHAT & NEGOTIATION
    │   ├── models.py              # Enquiry, EnquiryMessage
    │   ├── schemas.py
    │   ├── service.py
    │   └── router.py              # /enquiries
    │
    ├── orders/                    # 📦 COMMERCE (checkout + cart→order grouping)
    │   ├── models.py              # Order, OrderStatusHistory
    │   ├── schemas.py             # CartItem, CheckoutRequest
    │   ├── service.py             # cart → group by farmer → 1 Order + N Shipments;
    │   │                          #   snapshot pattern; status derived from shipments
    │   └── router.py              # /orders, /orders/checkout
    │
    ├── shipments/                 # 🚚⬅ NEW — per-farmer shipments + gig marketplace + handoff
    │   ├── models.py              # Shipment, ShipmentItem, ShipmentStatusHistory,
    │   │                          #   ShipmentHandoffCode ⬅ v3
    │   ├── schemas.py             # ShipmentResponse, GigFeedItem, ShipmentStatusUpdate,
    │   │                          #   HandoffCodeGenerate/Confirm ⬅ v3
    │   ├── service.py             # assign transporter, status transitions, ETA update,
    │   │                          #   gig feed filter, split shipments from order,
    │   │                          #   handoff code generation/validation/consume ⬅ v3
    │   └── router.py              # /shipments, /shipments/gigs, /shipments/{id}/status,
    │                              #   /shipments/{id}/handoff/{pickup|delivery} ⬅ v3
    │
    ├── payments/                  # 💰 MONEY (Paystack + escrow + payouts)
    │   ├── models.py              # Payment, Payout (+ shipment_id, payee_type ⬅ NEW cols),
    │   │                          #   WebhookEvent
    │   ├── schemas.py             # PaymentInit, WebhookPayload, PayoutResponse
    │   ├── service.py             # init Paystack, handle webhooks (idempotent), trigger payouts
    │   └── router.py              # /payments, /webhooks/paystack
    │
    ├── reports/                   # 🧾⬅ NEW — receipts + payout statements
    │   ├── models.py              # Receipt (+ parent_receipt_id ⬅ v3 for refunds),
    │   │                          #   PayoutStatement
    │   ├── schemas.py             # ReceiptResponse, StatementResponse
    │   ├── service.py             # generate PDF (WeasyPrint), upload, email,
    │   │                          #   weekly statement aggregation
    │   ├── router.py              # /receipts, /statements, /reports/admin/financial
    │   └── templates/             # ⬅ NEW: HTML/CSS for PDF rendering
    │       ├── receipt.html
    │       └── statement.html
    │
    ├── reviews/                   # ⭐⬅ NEW — buyer reviews (feeds farmer rating)
    │   ├── models.py              # Review
    │   ├── schemas.py
    │   ├── service.py             # create review (1 per shipment), recalculate rating
    │   └── router.py              # /reviews
    │
    ├── notifications/             # 🔔⬅ NEW — in-app + email mirror
    │   ├── models.py              # Notification
    │   ├── schemas.py
    │   ├── service.py             # send, mark read, fan-out to channel
    │   └── router.py              # /notifications
    │
    └── admin/                     # 🛡️ BACKOFFICE
        ├── models.py              # AuditLog
        ├── schemas.py
        ├── service.py             # verify farmer, suspend user, moderate livestream/comment,
        │                          #   resolve disputes, financial reports — EVERY action audits
        └── router.py              # /admin/*