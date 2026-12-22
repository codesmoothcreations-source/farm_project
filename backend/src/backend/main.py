"""
FarmConnect — FastAPI application entry point.

Responsibilities:
    - Create the FastAPI app with metadata
    - Attach CORS middleware (reads ALLOWED_ORIGINS from settings)
    - Attach exception handlers (AppError → consistent JSON error shape)
    - Mount all feature routers under API_V1_PREFIX
    - Expose a /health endpoint for monitoring / readiness probes
    - Lifespan: sanity-check DB connectivity on startup
"""


from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .core.config import settings
from backend.core.database import engine
from backend.core.exceptions import register_exception_handlers

from backend.auth.router import router as auth_router
from backend.users.router import router as users_router
from backend.farmers.router import router as farmers_router
from backend.buyers.router import (
    router as buyers_router,
    saved_router as saved_listings_router
)
from backend.listings.router import router as listings_router
from backend.transporters.router import router as transporters_router
from backend.enquiries.router import router as enquiries_router
from backend.livestreams.router import router as livestreams_router
from backend.livestreams.webhooks import webhook_router
from backend.orders.router import router as orders_router
from backend.shipments.router import router as shipments_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    startup + shutdown hooks.

    startup: verufy if the database is reachable. Fail fast if not -- 
    better to crush on boot than: server broken request.
    """
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        print(f"[startup] DB OK -- {settings.ENV}")
        pass
    except Exception as exc:
        # Don't kill the app on startup if the DB is breafly unavailable -- 
        # Just log. In production you may want to fail fast instead
        print(f"[startup] DB check failed: {exc}")

    yield # app serves traffic here

    # shutdown: dispose the async engin cleanly
    await engine.dispose()
    print("[shutdown] engine disposed")


def create_app() -> FastAPI:
    """Build and configure the Fastapi application."""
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
        # Change this to use a list from our env file
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


    # register the exception next befor routes
    register_exception_handlers(app)


    # Add more routers here as features land:
    app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
    app.include_router(users_router, prefix=settings.API_V1_PREFIX)
    app.include_router(farmers_router, prefix=settings.API_V1_PREFIX)
    app.include_router(buyers_router, prefix=settings.API_V1_PREFIX)
    app.include_router(listings_router, prefix=settings.API_V1_PREFIX)
    app.include_router(saved_listings_router, prefix=settings.API_V1_PREFIX)
    app.include_router(transporters_router, prefix=settings.API_V1_PREFIX)
    app.include_router(enquiries_router, prefix=settings.API_V1_PREFIX)
    app.include_router(livestreams_router, prefix=settings.API_V1_PREFIX)
    # NOTE: webhooks get NO api prefix — Cloudinary hits the exact URL
    app.include_router(webhook_router)
    app.include_router(orders_router, prefix=settings.API_V1_PREFIX)
    app.include_router(shipments_router, prefix=settings.API_V1_PREFIX)


    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status" : "ok", "env" : settings.ENV}


    @app.get("/", tags=["meta"])
    async def root() -> dict[str, str]:
        return {
            "name" : settings.APP_NAME,
            "docs" : '/docs'if settings.DEBUG else "disabled",
            "api" : settings.API_V1_PREFIX,
        }


    return app

# The importable ASGI object. uvicorn / gunicorn reference this.
app = create_app()