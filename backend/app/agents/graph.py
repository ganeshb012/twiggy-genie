"""Minimal, modular LangGraph agent foundation for Twiggy Genie (Phase 4A).

Connects exclusively through ``AuthenticatedMCPClient`` to the existing ``/mcp``
Streamable HTTP server. Autonomous order placement is explicitly disabled in
Phase 4A — the smoke-test graph executes read-only catalogue tools only
(``search_restaurants`` / ``get_menu``).
"""

from typing import Any

from langgraph.graph import END, START, StateGraph

from backend.app.agents.llm import inspect_llm_config
from backend.app.agents.mcp_client import AuthenticatedMCPClient, MCPClientError
from backend.app.agents.state import GenieAgentState

READ_ONLY_TOOLS: frozenset[str] = frozenset({"search_restaurants", "get_menu"})


def build_foundation_graph(mcp_client: AuthenticatedMCPClient | None = None):
    """Compile the Phase 4A read-only LangGraph agent foundation."""
    client = mcp_client or AuthenticatedMCPClient()

    async def check_llm_config(state: GenieAgentState) -> dict[str, Any]:
        cfg = inspect_llm_config()
        return {
            "llm_provider": cfg.provider,
            "llm_model": cfg.model,
            "llm_configured": bool(cfg.provider and cfg.model and cfg.api_key_configured),
            "mcp_url": client.mcp_url,
        }

    async def discover_mcp_tools(state: GenieAgentState) -> dict[str, Any]:
        token = state.get("bearer_token", "")
        try:
            tools = await client.discover_tools(token)
        except MCPClientError as exc:
            return {"error": str(exc), "status": "mcp_error"}

        return {
            "discovered_tools": sorted(t.name for t in tools),
            "tool_schemas": {
                t.name: {
                    "input_schema": t.input_schema,
                    "output_schema": t.output_schema,
                }
                for t in tools
            },
            "error": None,
            "status": "tools_discovered",
        }

    async def run_read_only_smoke(state: GenieAgentState) -> dict[str, Any]:
        if state.get("error"):
            return {"status": "mcp_error"}

        token = state.get("bearer_token", "")
        available = set(state.get("discovered_tools") or [])
        if "search_restaurants" not in available:
            return {
                "error": "Required read-only tool 'search_restaurants' is not exposed by MCP.",
                "status": "mcp_error",
            }
        try:
            result = await client.call_tool(token, "search_restaurants", {"page_size": 5})
        except MCPClientError as exc:
            return {"error": str(exc), "status": "mcp_error"}

        return {
            "read_only_result": result,
            "status": "ready",
        }

    graph = StateGraph(GenieAgentState)
    graph.add_node("check_llm_config", check_llm_config)
    graph.add_node("discover_mcp_tools", discover_mcp_tools)
    graph.add_node("run_read_only_smoke", run_read_only_smoke)

    graph.add_edge(START, "check_llm_config")
    graph.add_edge("check_llm_config", "discover_mcp_tools")
    graph.add_edge("discover_mcp_tools", "run_read_only_smoke")
    graph.add_edge("run_read_only_smoke", END)

    return graph.compile()
