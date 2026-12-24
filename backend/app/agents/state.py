"""Typed state schema for the Twiggy Genie LangGraph agent."""

from typing import Any, TypedDict


class GenieAgentState(TypedDict, total=False):
    """Per-invocation LangGraph state (no shared global auth or user data)."""

    user_query: str
    bearer_token: str  # runtime-only; never persist, log, or serialize externally
    mcp_url: str
    discovered_tools: list[str]
    tool_schemas: dict[str, dict[str, Any]]
    llm_provider: str
    llm_model: str
    llm_configured: bool
    read_only_result: dict[str, Any]
    error: str | None
    status: str
