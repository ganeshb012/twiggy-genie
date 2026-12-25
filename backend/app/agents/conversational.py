"""Phase 4B1 conversational LangGraph tool-calling agent for Twiggy Genie.

Capabilities:
- Genuine multi-step LangGraph tool-calling loop over the 7 allowlisted Phase 4B1
  MCP tools: ``search_restaurants``, ``get_menu``, ``add_to_cart``, ``view_cart``,
  ``update_cart_item``, ``remove_from_cart``, ``clear_cart``.
- Deterministic code-level enforcement of explicit natural-language budget caps
  (English, Hindi, Hinglish, Marathi).
- Bounded iterations, per-call timeouts, safe rate-limit backoff on read-only LLM
  generation ONLY (never blindly retries mutating cart tools).
- Untrusted tool-data wrapping so catalogue text cannot inject instructions.
- Never sends JWTs, API keys, or internal credentials to the LLM.
- Order placement, confirmation, tracking, and cancellation are blocked in Phase 4B1.
"""

import asyncio
from dataclasses import dataclass, field
import json
from typing import Annotated, Any, TypedDict

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from backend.app.agents.constraints import (
    ALLOWED_PHASE_4B1_TOOLS,
    MUTATING_CART_TOOLS,
    enforce_budget_on_tool_args,
    extract_explicit_budget,
)
from backend.app.agents.llm import build_chat_model
from backend.app.agents.mcp_client import AuthenticatedMCPClient, MCPClientError
from backend.app.agents.prompts import GENIE_SYSTEM_PROMPT


class ConversationalGenieState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    bearer_token: str  # runtime-only; never passed to LLM or returned in traces
    user_explicit_budget: float | None
    tool_trace: list[dict[str, Any]]
    iteration_count: int
    max_iterations: int
    error: str | None


@dataclass(frozen=True)
class AgentTurnResult:
    response_text: str
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    iterations: int = 0
    enforced_budget: float | None = None
    error: str | None = None
    messages: list[BaseMessage] = field(default_factory=list)


def _extract_text(content: Any, *, preserve_whitespace: bool = False) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            elif isinstance(item, str):
                parts.append(item)
        if preserve_whitespace:
            return "".join(parts)
        return "\n".join(parts).strip()
    text = str(content or "")
    return text if preserve_whitespace else text.strip()


def _is_rate_limit_error(exc: Exception) -> bool:
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    return "ratelimit" in name or "resourceexhausted" in name or "429" in msg or "quota" in msg


async def _invoke_llm_safely(llm_with_tools: Any, messages: list[BaseMessage], timeout_seconds: float) -> AIMessage:
    """Invoke LLM with timeout and a single safe retry on transient 429 rate limits."""
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            response = await asyncio.wait_for(
                llm_with_tools.ainvoke(messages),
                timeout=timeout_seconds,
            )
            return response
        except Exception as exc:
            last_exc = exc
            if _is_rate_limit_error(exc) and attempt == 0:
                await asyncio.sleep(1.0)
                continue
            raise
    assert last_exc is not None
    raise last_exc


def build_conversational_graph(
    *,
    mcp_client: AuthenticatedMCPClient,
    llm: Any,
    tool_schemas: list[dict[str, Any]],
    llm_timeout_seconds: float = 30.0,
    mcp_timeout_seconds: float = 20.0,
):
    """Compile the Phase 4B1 LangGraph conversational tool-calling loop."""
    llm_with_tools = llm.bind_tools(tool_schemas)

    async def agent_node(state: ConversationalGenieState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        iteration = int(state.get("iteration_count") or 0) + 1
        try:
            ai_msg = await _invoke_llm_safely(llm_with_tools, messages, llm_timeout_seconds)
        except asyncio.TimeoutError:
            err = "LLM request timed out. Please try again."
            return {
                "messages": [AIMessage(content=err)],
                "iteration_count": iteration,
                "error": err,
            }
        except Exception as exc:
            if _is_rate_limit_error(exc):
                err = "The AI service is temporarily rate-limited. Please try again in a moment."
            else:
                err = f"Unable to generate a response right now ({type(exc).__name__})."
            return {
                "messages": [AIMessage(content=err)],
                "iteration_count": iteration,
                "error": err,
            }

        return {
            "messages": [ai_msg],
            "iteration_count": iteration,
            "error": None,
        }

    async def tools_node(state: ConversationalGenieState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        last = messages[-1] if messages else None
        tool_calls = getattr(last, "tool_calls", None) or []
        token = state.get("bearer_token", "")
        explicit_budget = state.get("user_explicit_budget")
        trace = list(state.get("tool_trace") or [])
        tool_messages: list[ToolMessage] = []

        for tc in tool_calls:
            name = str(tc.get("name") or "")
            raw_args = dict(tc.get("args") or {})
            call_id = str(tc.get("id") or f"call-{len(trace) + 1}")

            if name not in ALLOWED_PHASE_4B1_TOOLS:
                envelope = {
                    "untrusted_tool_data": True,
                    "ok": False,
                    "error_code": "TOOL_NOT_ALLOWED",
                    "message": (
                        f"Tool '{name}' is not enabled in Phase 4B1. "
                        "Order preview, placement, tracking, and cancellation are not available yet."
                    ),
                }
                trace.append({"tool": name, "args": raw_args, "ok": False, "error": "TOOL_NOT_ALLOWED"})
                tool_messages.append(
                    ToolMessage(content=json.dumps(envelope), tool_call_id=call_id)
                )
                continue

            enforced_args = enforce_budget_on_tool_args(name, raw_args, explicit_budget)
            is_mutation = name in MUTATING_CART_TOOLS

            try:
                # Never blindly retry mutating cart tools.
                result = await asyncio.wait_for(
                    mcp_client.call_tool(token, name, enforced_args),
                    timeout=mcp_timeout_seconds,
                )
                envelope = {
                    "untrusted_tool_data": True,
                    "ok": True,
                    "tool": name,
                    "data": result,
                }
                trace.append(
                    {
                        "tool": name,
                        "args": enforced_args,
                        "ok": True,
                        "is_mutation": is_mutation,
                    }
                )
            except asyncio.TimeoutError:
                err_msg = f"Tool '{name}' timed out."
                envelope = {
                    "untrusted_tool_data": True,
                    "ok": False,
                    "error_code": "MCP_TIMEOUT",
                    "message": err_msg,
                }
                trace.append(
                    {"tool": name, "args": enforced_args, "ok": False, "error": "MCP_TIMEOUT"}
                )
            except MCPClientError as exc:
                envelope = {
                    "untrusted_tool_data": True,
                    "ok": False,
                    "error_code": "MCP_TOOL_ERROR",
                    "message": str(exc),
                }
                trace.append(
                    {"tool": name, "args": enforced_args, "ok": False, "error": str(exc)}
                )

            tool_messages.append(
                ToolMessage(content=json.dumps(envelope, default=str), tool_call_id=call_id)
            )

        return {"messages": tool_messages, "tool_trace": trace}

    def should_continue(state: ConversationalGenieState) -> str:
        if state.get("error"):
            return END
        messages = state.get("messages") or []
        if not messages:
            return END
        last = messages[-1]
        tool_calls = getattr(last, "tool_calls", None) or []
        if not tool_calls:
            return END
        if int(state.get("iteration_count") or 0) >= int(state.get("max_iterations") or 6):
            return END
        return "tools"

    graph = StateGraph(ConversationalGenieState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", "agent")
    return graph.compile()


async def run_conversational_turn(
    user_message: str,
    bearer_token: str,
    *,
    mcp_client: AuthenticatedMCPClient | None = None,
    llm: Any | None = None,
    prior_messages: list[BaseMessage] | None = None,
    max_iterations: int = 6,
    llm_timeout_seconds: float = 30.0,
    mcp_timeout_seconds: float = 20.0,
) -> AgentTurnResult:
    """Execute one conversational turn using the live MCP tool registry and LLM."""
    client = mcp_client or AuthenticatedMCPClient()
    discovered = await client.discover_tools(bearer_token)
    allowed_tools = [t for t in discovered if t.name in ALLOWED_PHASE_4B1_TOOLS]
    tool_schemas = [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.input_schema,
            },
        }
        for t in allowed_tools
    ]

    model = llm if llm is not None else build_chat_model()
    graph = build_conversational_graph(
        mcp_client=client,
        llm=model,
        tool_schemas=tool_schemas,
        llm_timeout_seconds=llm_timeout_seconds,
        mcp_timeout_seconds=mcp_timeout_seconds,
    )

    explicit_budget = extract_explicit_budget(user_message)
    initial_messages: list[BaseMessage] = [SystemMessage(content=GENIE_SYSTEM_PROMPT)]
    if prior_messages:
        initial_messages.extend(prior_messages)
    initial_messages.append(HumanMessage(content=user_message))

    final_state = await graph.ainvoke(
        {
            "messages": initial_messages,
            "bearer_token": bearer_token,
            "user_explicit_budget": explicit_budget,
            "tool_trace": [],
            "iteration_count": 0,
            "max_iterations": max(1, min(max_iterations, 10)),
            "error": None,
        }
    )
    out_messages = list(final_state.get("messages") or [])
    last_ai = next(
        (m for m in reversed(out_messages) if isinstance(m, AIMessage)),
        None,
    )
    text = _extract_text(last_ai.content) if last_ai is not None else ""
    return AgentTurnResult(
        response_text=text,
        tool_trace=list(final_state.get("tool_trace") or []),
        iterations=int(final_state.get("iteration_count") or 0),
        enforced_budget=explicit_budget,
        error=final_state.get("error"),
        messages=out_messages,
    )
