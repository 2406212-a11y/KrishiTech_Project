"""FastAPI application factory. Every route lives under /api/v1 (API_SPECIFICATION.md §1, §16)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.modules.system.router import router as system_router

API_PREFIX = "/api/v1"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(self)",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    app = FastAPI(
        title="KrishiTech API",
        version="0.2.0",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs" if settings.app_env != "production" else None,
        swagger_ui_oauth2_redirect_url=f"{API_PREFIX}/docs/oauth2-redirect",
        redoc_url=None,
    )
    install_error_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request.state.request_id = incoming[:64] if incoming else uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if settings.session_cookie_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(system_router)
    _include_feature_routers(api)
    app.include_router(api)
    return app


def _include_feature_routers(api: APIRouter) -> None:
    """Feature routers, registered as each phase lands."""
    from app.jobs.router import router as jobs_router
    from app.modules.ai_news.router import router as ai_news_router
    from app.modules.crops.router import router as crops_router
    from app.modules.farms.router import router as farms_router
    from app.modules.identity.admin_router import router as identity_admin_router
    from app.modules.identity.router import router as identity_router
    from app.modules.market.router import router as market_router
    from app.modules.media.router import router as media_router
    from app.modules.notifications.router import router as notifications_router
    from app.modules.procurement.router import router as procurement_router
    from app.modules.reference.router import router as reference_router
    from app.modules.weather_iot.router import router as weather_iot_router
    from app.modules.whatsapp.router import router as whatsapp_router

    api.include_router(identity_router)
    api.include_router(identity_admin_router)
    api.include_router(reference_router)
    api.include_router(media_router)
    api.include_router(notifications_router)
    api.include_router(farms_router)
    api.include_router(crops_router)
    api.include_router(procurement_router)
    api.include_router(market_router)
    api.include_router(weather_iot_router)
    api.include_router(ai_news_router)
    api.include_router(whatsapp_router)
    api.include_router(jobs_router)


app = create_app()
