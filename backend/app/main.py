"""FastAPI application entry point for Twiggy Genie."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.auth import router as auth_router
from backend.app.api.cart import router as cart_router
from backend.app.api.eval import router as eval_router
from backend.app.api.health import router as health_router
from backend.app.api.orders import router as orders_router
from backend.app.api.profile import router as profile_router
from backend.app.api.restaurants import router as restaurants_router
from backend.app.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Phase 1 foundation API for Twiggy Genie: authentication, profiles, "
            "evaluation token issuance, and database schema."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(profile_router)
    app.include_router(eval_router)
    app.include_router(restaurants_router)
    app.include_router(cart_router)
    app.include_router(orders_router)

    return app


app = create_app()
