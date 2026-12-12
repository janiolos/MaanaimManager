"""App FastAPI principal."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.auth.routers import router as auth_router
from app.config import settings
from app.core.routers import router as core_router
from app.db.session import async_session_factory
from app.finance.routers import router as finance_router
from app.inventory.routers import router as inventory_router
from app.lodging.routers import router as lodging_router
from app.middleware.audit import AuditLogMiddleware
from app.middleware.request_logging import RequestLoggingMiddleware
from app.pos.routers import router as pos_router
from app.volunteers.routers import router as volunteers_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("maanaim")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version="0.1.0",
        description="Backend Maanaim Manager - FastAPI",
        docs_url="/docs" if settings.is_dev else None,
        redoc_url="/redoc" if settings.is_dev else None,
        openapi_url="/openapi.json" if settings.is_dev else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Evento-Id", "Accept", "Origin"],
        expose_headers=["X-Evento-Id", "X-Request-Id", "Content-Disposition"],
    )
    app.add_middleware(AuditLogMiddleware)
    app.add_middleware(RequestLoggingMiddleware)

    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(core_router, prefix="/api/v1")
    app.include_router(finance_router, prefix="/api/v1")
    app.include_router(inventory_router, prefix="/api/v1")
    app.include_router(lodging_router, prefix="/api/v1")
    app.include_router(pos_router, prefix="/api/v1")
    app.include_router(volunteers_router, prefix="/api/v1")

    @app.get("/api/v1/health", tags=["health"], response_model=None)
    async def health() -> dict[str, str] | JSONResponse:
        try:
            async with async_session_factory() as session:
                await session.execute(text("SELECT 1"))
            return {
                "status": "ok",
                "db": "ok",
                "project": settings.PROJECT_NAME,
                "environment": settings.ENVIRONMENT,
            }
        except Exception:
            logger.exception("Healthcheck falhou ao verificar conectividade com PostgreSQL")
            return JSONResponse(
                status_code=503,
                content={
                    "status": "degraded",
                    "db": "error",
                    "project": settings.PROJECT_NAME,
                    "environment": settings.ENVIRONMENT,
                },
            )

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {"name": settings.PROJECT_NAME, "docs": "/docs" if settings.is_dev else "disabled"}

    return app


app = create_app()
