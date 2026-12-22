"""Request-scoped Bearer JWT authentication middleware for the MCP ASGI endpoint.

Protects the mounted Streamable HTTP transport directly so no unauthenticated
request can reach MCP initialize, tool discovery, or tool execution.
Never stores user identity or tokens in shared global state.
"""

from collections.abc import Awaitable, Callable
from contextvars import ContextVar
import json
from typing import Any

import jwt

from backend.app.auth.security import decode_access_token
from backend.app.database.session import get_db
from backend.app.models.user import User

ASGIApp = Callable[
    [dict[str, Any], Callable[[], Awaitable[dict[str, Any]]], Callable[[dict[str, Any]], Awaitable[None]]],
    Awaitable[None],
]

# Request-scoped authenticated user ID and DB override lookup (isolated per async task).
_current_mcp_user_id: ContextVar[str | None] = ContextVar(
    "current_mcp_user_id", default=None
)
_current_db_provider: ContextVar[Callable[[], Any] | None] = ContextVar(
    "current_mcp_db_provider", default=None
)


def get_current_mcp_user_id() -> str:
    """Return the authenticated user ID for the active MCP request."""
    user_id = _current_mcp_user_id.get()
    if not user_id:
        raise PermissionError("Unauthenticated MCP request context.")
    return user_id


def get_current_mcp_db_provider() -> Callable[[], Any]:
    """Return the DB session generator dependency for the active MCP request."""
    return _current_db_provider.get() or get_db


async def _send_json_error(
    send: Callable[[dict[str, Any]], Awaitable[None]],
    status_code: int,
    detail: str,
) -> None:
    body = json.dumps({"error": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"www-authenticate", b"Bearer"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _extract_bearer_token(scope: dict[str, Any]) -> str | None:
    for name, value in scope.get("headers", []):
        if name.lower() == b"authorization":
            decoded = value.decode("latin-1").strip()
            parts = decoded.split(" ", 1)
            if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
                return parts[1].strip()
            return None
    return None


def _verify_user_active(user_id: str, db_provider: Callable[[], Any]) -> bool:
    """Verify the authenticated user exists and is active using the app's DB provider."""
    gen = db_provider()
    try:
        db = next(gen)
        row = db.query(User.id, User.is_active).filter(User.id == user_id).first()
        return row is not None and bool(row[1])
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


class MCPBearerAuthMiddleware:
    """ASGI middleware enforcing per-request Bearer JWT auth on ``/mcp``."""

    def __init__(
        self,
        app: ASGIApp,
        db_provider_getter: Callable[[], Callable[[], Any]] | None = None,
    ) -> None:
        self._app = app
        self._db_provider_getter = db_provider_getter

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return

        token = _extract_bearer_token(scope)
        if not token:
            await _send_json_error(
                send, 401, "Missing or invalid Authorization Bearer header."
            )
            return

        try:
            payload = decode_access_token(token)
        except jwt.ExpiredSignatureError:
            await _send_json_error(send, 401, "Token has expired.")
            return
        except jwt.InvalidTokenError:
            await _send_json_error(send, 401, "Invalid authentication token.")
            return

        user_id = payload.get("sub")
        if not isinstance(user_id, str) or not user_id:
            await _send_json_error(send, 401, "Invalid token subject.")
            return

        db_provider = (
            self._db_provider_getter()
            if self._db_provider_getter is not None
            else get_db
        )
        if not _verify_user_active(user_id, db_provider):
            await _send_json_error(send, 401, "User account not found or inactive.")
            return

        user_ctx = _current_mcp_user_id.set(user_id)
        db_ctx = _current_db_provider.set(db_provider)
        try:
            await self._app(scope, receive, send)
        finally:
            _current_db_provider.reset(db_ctx)
            _current_mcp_user_id.reset(user_ctx)
