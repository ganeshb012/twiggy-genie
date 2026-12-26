"""FastAPI application entry point for Twiggy Genie."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route

from backend.app.api.auth import router as auth_router
from backend.app.api.cart import router as cart_router
from backend.app.api.checkout import router as checkout_router
from backend.app.api.chat import router as chat_router
from backend.app.api.conversations import router as conversations_router
from backend.app.api.eval import router as eval_router
from backend.app.api.groups import router as groups_router
from backend.app.api.health import router as health_router
from backend.app.api.orders import router as orders_router
from backend.app.api.order_stream import router as order_stream_router
from backend.app.api.profile import router as profile_router
from backend.app.api.restaurants import router as restaurants_router
from backend.app.api.voice import router as voice_router
from backend.app.config import get_settings
from backend.app.database.session import get_db
from backend.app.mcp import build_protected_mcp_asgi_app, create_mcp_server
from backend.app.simulator import OrderSimulatorRunner


def create_app() -> FastAPI:
    settings = get_settings()
    mcp_server = create_mcp_server()
    app: FastAPI  # bound before first request
    protected_mcp_app, _raw_mcp_app = build_protected_mcp_asgi_app(
        mcp_server,
        db_provider_getter=lambda: app.dependency_overrides.get(get_db, get_db),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        runner: OrderSimulatorRunner | None = None
        async with mcp_server.session_manager.run():
            if settings.database_url and settings.confirmation_encryption_key:
                try:
                    from backend.app.agents.db_confirmation_store import (
                        build_default_confirmation_store,
                    )

                    await build_default_confirmation_store().reconcile_interrupted()
                except Exception:
                    # Do not block startup if DB is not yet migrated in isolated environments.
                    pass
            if settings.simulator_enabled and settings.database_url:
                runner = OrderSimulatorRunner(settings.simulator_poll_interval_seconds)
                runner.start()
            try:
                yield
            finally:
                if runner is not None:
                    await runner.stop()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Twiggy Genie Commerce API & Remote MCP Server: authentication, profiles, "
            "evaluation tokens, restaurant/menu search, deterministic guardrails, "
            "versioned cart, snapshot-bound order confirmation, lifecycle simulator, "
            "cancellation, and Streamable HTTP /mcp endpoint."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id", "Last-Event-ID"],
    )

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(profile_router)
    app.include_router(eval_router)
    app.include_router(restaurants_router)
    app.include_router(cart_router)
    app.include_router(checkout_router)
    app.include_router(orders_router)
    app.include_router(order_stream_router)
    app.include_router(conversations_router)
    app.include_router(chat_router)
    app.include_router(voice_router)
    app.include_router(groups_router)

    # Mount the official MCP Streamable HTTP endpoint at exact path /mcp (no redirect, no /mcp/mcp).
    app.router.routes.append(
        Route(
            "/mcp",
            endpoint=protected_mcp_app,
            methods=["GET", "POST", "DELETE"],
            include_in_schema=False,
        )
    )
    app.state.mcp_server = mcp_server

    return app


app = create_app()
