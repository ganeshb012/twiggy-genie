"""Authenticated per-request Streamable HTTP MCP client using the official MCP SDK.

Never stores bearer tokens or user state globally. Each client call receives the
caller's bearer token explicitly and connects strictly to the remote ``/mcp``
endpoint over Streamable HTTP.
"""

from dataclasses import dataclass
import json
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.app.config import get_settings


class MCPClientError(RuntimeError):
    """Raised when connecting to, authenticating with, or calling the MCP server fails."""


@dataclass(frozen=True)
class DiscoveredMCPTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None


def _parse_tool_result(result: Any) -> dict[str, Any]:
    if getattr(result, "structuredContent", None) is not None:
        return dict(result.structuredContent)
    content = getattr(result, "content", None) or []
    if content and hasattr(content[0], "text"):
        text = content[0].text
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
            return {"value": parsed}
        except json.JSONDecodeError:
            return {"text": text}
    return {}


def _validate_bearer_token(bearer_token: str) -> str:
    token = (bearer_token or "").strip()
    if not token:
        raise MCPClientError("A non-empty Bearer JWT token is required.")
    return token


def _unwrap_mcp_client_error(exc: BaseException) -> MCPClientError | None:
    """Extract a nested ``MCPClientError`` raised inside an anyio TaskGroup."""
    if isinstance(exc, MCPClientError):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        for sub in exc.exceptions:
            found = _unwrap_mcp_client_error(sub)
            if found is not None:
                return found
    return None


class AuthenticatedMCPClient:
    """Stateless per-user Streamable HTTP client for Twiggy Genie's ``/mcp`` server."""

    def __init__(
        self,
        mcp_url: str | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._mcp_url = (mcp_url or get_settings().mcp_server_url).strip()
        if not self._mcp_url:
            raise MCPClientError("MCP_SERVER_URL must not be empty.")
        self._transport = transport
        self._timeout_seconds = timeout_seconds

    @property
    def mcp_url(self) -> str:
        return self._mcp_url

    def _build_http_client(self, bearer_token: str) -> httpx.AsyncClient:
        token = _validate_bearer_token(bearer_token)
        kwargs: dict[str, Any] = {
            "timeout": self._timeout_seconds,
            "headers": {"Authorization": f"Bearer {token}"},
            "trust_env": False,
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
            kwargs["base_url"] = "http://localhost:8000"
        return httpx.AsyncClient(**kwargs)

    async def discover_tools(self, bearer_token: str) -> list[DiscoveredMCPTool]:
        """Connect with the user's Bearer JWT and discover all exposed MCP tools."""
        try:
            async with self._build_http_client(bearer_token) as http_client:
                async with streamable_http_client(
                    self._mcp_url, http_client=http_client
                ) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        response = await session.list_tools()
                        return [
                            DiscoveredMCPTool(
                                name=tool.name,
                                description=tool.description or "",
                                input_schema=dict(tool.inputSchema or {}),
                                output_schema=(
                                    dict(tool.outputSchema)
                                    if getattr(tool, "outputSchema", None) is not None
                                    else None
                                ),
                            )
                            for tool in response.tools
                        ]
        except MCPClientError:
            raise
        except Exception as exc:
            nested = _unwrap_mcp_client_error(exc)
            if nested is not None:
                raise nested from exc
            raise MCPClientError(
                f"Failed to connect or authenticate with MCP server at {self._mcp_url}: "
                f"{type(exc).__name__}"
            ) from exc

    async def call_tool(
        self,
        bearer_token: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke a single MCP tool strictly with the caller's Bearer JWT."""
        name = (tool_name or "").strip()
        if not name:
            raise MCPClientError("tool_name must not be empty.")
        try:
            async with self._build_http_client(bearer_token) as http_client:
                async with streamable_http_client(
                    self._mcp_url, http_client=http_client
                ) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        result = await session.call_tool(name, arguments or {})
                        if getattr(result, "isError", False):
                            payload = _parse_tool_result(result)
                            detail = payload.get("text") or str(payload)
                            raise MCPClientError(f"MCP tool '{name}' rejected call: {detail}")
                        return _parse_tool_result(result)
        except MCPClientError:
            raise
        except Exception as exc:
            nested = _unwrap_mcp_client_error(exc)
            if nested is not None:
                raise nested from exc
            raise MCPClientError(
                f"Failed to invoke MCP tool '{name}' at {self._mcp_url}: "
                f"{type(exc).__name__}"
            ) from exc
