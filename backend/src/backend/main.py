"""
FarmConnect — FastAPI application entry point.

Responsibilities:
    - Create the FastAPI app with metadata
    - Attach CORS middleware (reads ALLOWED_ORIGINS from settings)
    - Attach exception handlers (AppError → consistent JSON error shape)
    - Mount all feature routers under API_V1_PREFIX
    - Mount third-party webhook routers WITHOUT a prefix
    - Expose /health for monitoring / readiness probes
    - Lifespan: sanity-check DB connectivity on startup
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from backend.core.config import settings
from backend.core.database import engine
from backend.core.exceptions import register_exception_handlers

# Feature routers — all under API_V1_PREFIX
from backend.auth.router import router as auth_router
from backend.users.router import router as users_router
from backend.farmers.router import router as farmers_router
from backend.buyers.router import (
    router as buyers_router,
    saved_router as saved_listings_router,
)
from backend.listings.router import router as listings_router
from backend.transporters.router import router as transporters_router
from backend.enquiries.router import router as enquiries_router
from backend.livestreams.router import router as livestreams_router
from backend.orders.router import router as orders_router
from backend.shipments.router import router as shipments_router
from backend.payments.router import (
    payouts_router as payouts_router,
    router as payments_router,
)
from backend.reports.router import (
    admin_reports_router,
    receipts_router,
    statements_router,
)
from backend.reviews.router import router as reviews_router

# Webhook routers — NO api prefix (third parties POST to the exact URL)
# Both modules export the name `webhook_router`, so alias them here.
from backend.livestreams.webhooks import (
    webhook_router as cloudinary_webhook_router,
)
from backend.payments.webhooks import (
    webhook_router as paystack_webhook_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup + shutdown hooks.

    Startup: verify the database is reachable. Fail fast (log loudly)
    rather than serving broken requests if Postgres is down. Note we
    still let the app boot — in production you may want to raise here
    so uvicorn restarts.
    """
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        print(f"[startup] DB OK — {settings.ENV}")
    except Exception as exc:
        # Don't kill the app on startup if the DB is briefly unavailable —
        # just log. In production you may want to fail fast instead.
        print(f"[startup] DB check failed: {exc}")

    yield  # app serves traffic here

    # Shutdown: dispose the async engine cleanly
    await engine.dispose()
    print("[shutdown] engine disposed")


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    app = FastAPI(
        title=settings.APP_NAME,
        debug=settings.DEBUG,
        docs_url="/docs" if settings.DEBUG else None,
        redoc_url="/redoc" if settings.DEBUG else None,
        openapi_url="/openapi.json" if settings.DEBUG else None,
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register exception handlers BEFORE routes.
    register_exception_handlers(app)

    # ------------------------------------------------------------------
    # API routers — all under API_V1_PREFIX
    # ------------------------------------------------------------------
    app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
    app.include_router(users_router, prefix=settings.API_V1_PREFIX)
    app.include_router(farmers_router, prefix=settings.API_V1_PREFIX)
    app.include_router(buyers_router, prefix=settings.API_V1_PREFIX)
    app.include_router(listings_router, prefix=settings.API_V1_PREFIX)
    app.include_router(saved_listings_router, prefix=settings.API_V1_PREFIX)
    app.include_router(transporters_router, prefix=settings.API_V1_PREFIX)
    app.include_router(enquiries_router, prefix=settings.API_V1_PREFIX)
    app.include_router(livestreams_router, prefix=settings.API_V1_PREFIX)
    app.include_router(orders_router, prefix=settings.API_V1_PREFIX)
    app.include_router(shipments_router, prefix=settings.API_V1_PREFIX)
    app.include_router(payments_router, prefix=settings.API_V1_PREFIX)
    app.include_router(payouts_router, prefix=settings.API_V1_PREFIX)
    app.include_router(receipts_router, prefix=settings.API_V1_PREFIX)
    app.include_router(statements_router, prefix=settings.API_V1_PREFIX)
    app.include_router(admin_reports_router, prefix=settings.API_V1_PREFIX)
    app.include_router(reviews_router, prefix=settings.API_V1_PREFIX)

    # ------------------------------------------------------------------
    # Webhook routers — NO api prefix.
    # Cloudinary → /webhooks/cloudinary
    # Paystack   → /webhooks/paystack
    # Both live under /webhooks but have distinct sub-paths, so no
    # collision. FastAPI merges routers with the same prefix fine.
    # ------------------------------------------------------------------
    app.include_router(cloudinary_webhook_router)
    app.include_router(paystack_webhook_router)

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "env": settings.ENV}

    @app.get("/", tags=["meta"])
    async def root() -> dict[str, str]:
        return {
            "name": settings.APP_NAME,
            "docs": "/docs" if settings.DEBUG else "disabled",
            "api": settings.API_V1_PREFIX,
        }

    return app


# The importable ASGI object. uvicorn / gunicorn reference this.
app = create_app()