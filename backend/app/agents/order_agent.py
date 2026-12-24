"""Phase 4B2 Genie order agent: preview, multi-stage confirmation, placement, track & cancel.

Architecture:
- The LLM can call the 10 allowlisted tools in ``ALLOWED_PHASE_4B2_LLM_TOOLS``
  (catalogue, cart, ``preview_order``, ``track_order``, ``cancel_order``).
- ``place_order`` is NEVER exposed to the LLM.
- Only deterministic Python code outside the LLM calls MCP ``place_order`` after:
    1. A valid server-side ``PendingConfirmation`` exists for ``(user_id, conversation_id)``.
    2. It has not expired.
    3. The human user's message is deterministically classified as explicit approval.
    4. The confirmation is atomically popped via ``PendingConfirmationStore.claim()``.
- Raw ``confirmation_id`` tokens and ``bearer_token`` JWTs are NEVER sent to the
  LLM, logged in traces, or echoed to users.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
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

from backend.app.agents.confirmation import (
    PendingConfirmation,
    PendingConfirmationStore,
    classify_confirmation_reply,
    format_placed_order,
    format_preview_prompt,
    format_stage_prompt,
)
from backend.app.agents.constraints import (
    ALLOWED_PHASE_4B2_LLM_TOOLS,
    MUTATING_CART_TOOLS,
    enforce_budget_on_tool_args,
    extract_explicit_budget,
)
from backend.app.agents.conversational import _extract_text, _invoke_llm_safely, _is_rate_limit_error
from backend.app.agents.llm import build_chat_model
from backend.app.agents.mcp_client import AuthenticatedMCPClient, MCPClientError
from backend.app.agents.prompts import GENIE_SYSTEM_PROMPT


class OrderAgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    user_id: str
    conversation_id: str
    bearer_token: str  # runtime-only; never passed to LLM
    user_explicit_budget: float | None
    tool_trace: list[dict[str, Any]]
    iteration_count: int
    max_iterations: int
    awaiting_confirmation: bool
    preview_response: str | None
    error: str | None


@dataclass(frozen=True)
class OrderAgentTurnResult:
    response_text: str
    status: str  # "ok" | "awaiting_confirmation" | "order_placed" | "cancelled_checkout" | "error"
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    iterations: int = 0
    enforced_budget: float | None = None
    awaiting_confirmation: bool = False
    confirmation_stage: str | None = None
    order: dict[str, Any] | None = None
    error: str | None = None
    messages: list[BaseMessage] = field(default_factory=list)


def _parse_dt(raw: str | datetime | None) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str) and raw.strip():
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def _strip_secrets(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove raw confirmation tokens before returning summaries or traces."""
    return {k: v for k, v in payload.items() if k != "confirmation_id"}


def _build_order_agent_graph(
    *,
    mcp_client: AuthenticatedMCPClient,
    llm: Any,
    tool_schemas: list[dict[str, Any]],
    confirmation_store: PendingConfirmationStore,
    llm_timeout_seconds: float = 30.0,
    mcp_timeout_seconds: float = 20.0,
):
    llm_with_tools = llm.bind_tools(tool_schemas)

    async def agent_node(state: OrderAgentState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        iteration = int(state.get("iteration_count") or 0) + 1
        try:
            ai_msg = await _invoke_llm_safely(llm_with_tools, messages, llm_timeout_seconds)
        except asyncio.TimeoutError:
            err = "LLM request timed out. Please try again."
            return {"messages": [AIMessage(content=err)], "iteration_count": iteration, "error": err}
        except Exception as exc:
            err = (
                "The AI service is temporarily rate-limited. Please try again in a moment."
                if _is_rate_limit_error(exc)
                else f"Unable to generate a response right now ({type(exc).__name__})."
            )
            return {"messages": [AIMessage(content=err)], "iteration_count": iteration, "error": err}

        return {"messages": [ai_msg], "iteration_count": iteration, "error": None}

    async def tools_node(state: OrderAgentState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        last = messages[-1] if messages else None
        tool_calls = getattr(last, "tool_calls", None) or []
        token = state.get("bearer_token", "")
        user_id = state.get("user_id", "")
        conversation_id = state.get("conversation_id", "")
        explicit_budget = state.get("user_explicit_budget")
        trace = list(state.get("tool_trace") or [])
        tool_messages: list[ToolMessage] = []
        awaiting = False
        preview_resp: str | None = None

        for tc in tool_calls:
            name = str(tc.get("name") or "")
            raw_args = dict(tc.get("args") or {})
            call_id = str(tc.get("id") or f"call-{len(trace) + 1}")

            # SECURITY: place_order and unknown tools are strictly blocked for the LLM!
            if name not in ALLOWED_PHASE_4B2_LLM_TOOLS:
                envelope = {
                    "untrusted_tool_data": True,
                    "ok": False,
                    "error_code": "TOOL_NOT_ALLOWED",
                    "message": (
                        "Direct order placement is not permitted. Use preview_order so the "
                        "server can obtain explicit human confirmation."
                    ),
                }
                trace.append({"tool": name, "args": raw_args, "ok": False, "error": "TOOL_NOT_ALLOWED"})
                tool_messages.append(ToolMessage(content=json.dumps(envelope), tool_call_id=call_id))
                continue

            enforced_args = enforce_budget_on_tool_args(name, raw_args, explicit_budget)

            if name in MUTATING_CART_TOOLS:
                await confirmation_store.clear(user_id, conversation_id)

            try:
                # Never blindly retry mutating tools.
                result = await asyncio.wait_for(
                    mcp_client.call_tool(token, name, enforced_args),
                    timeout=mcp_timeout_seconds,
                )
            except asyncio.TimeoutError:
                envelope = {
                    "untrusted_tool_data": True,
                    "ok": False,
                    "error_code": "MCP_TIMEOUT",
                    "message": f"Tool '{name}' timed out.",
                }
                trace.append({"tool": name, "args": enforced_args, "ok": False, "error": "MCP_TIMEOUT"})
                tool_messages.append(ToolMessage(content=json.dumps(envelope), tool_call_id=call_id))
                continue
            except MCPClientError as exc:
                envelope = {
                    "untrusted_tool_data": True,
                    "ok": False,
                    "error_code": "MCP_TOOL_ERROR",
                    "message": str(exc),
                }
                trace.append({"tool": name, "args": enforced_args, "ok": False, "error": str(exc)})
                tool_messages.append(ToolMessage(content=json.dumps(envelope), tool_call_id=call_id))
                continue

            if name == "preview_order":
                raw_conf_id = str(result.get("confirmation_id") or "")
                if not raw_conf_id:
                    envelope = {
                        "untrusted_tool_data": True,
                        "ok": False,
                        "error_code": "PREVIEW_ERROR",
                        "message": "Preview did not return a valid confirmation challenge.",
                    }
                    trace.append({"tool": name, "args": {}, "ok": False, "error": "PREVIEW_ERROR"})
                    tool_messages.append(ToolMessage(content=json.dumps(envelope), tool_call_id=call_id))
                    continue

                await confirmation_store.set(
                    PendingConfirmation(
                        user_id=user_id,
                        conversation_id=conversation_id,
                        confirmation_id=raw_conf_id,
                        stage=str(result.get("confirmation_stage") or "initial"),
                        cart_id=result.get("cart_id"),
                        cart_version=result.get("cart_version"),
                        total=str(result.get("total")),
                        expires_at=_parse_dt(result.get("expires_at")),
                        requires_budget_approval=bool(result.get("requires_budget_approval")),
                        requires_additional_confirmation=bool(
                            result.get("requires_additional_confirmation")
                        ),
                        preview_summary=_strip_secrets(result),
                    )
                )
                trace.append({"tool": "preview_order", "args": {}, "ok": True})
                safe_preview = _strip_secrets(result)
                tool_messages.append(
                    ToolMessage(
                        content=json.dumps(
                            {"untrusted_tool_data": True, "ok": True, "data": safe_preview},
                            default=str,
                        ),
                        tool_call_id=call_id,
                    )
                )
                # END TURN IMMEDIATELY: never place an order in the preview turn!
                awaiting = True
                preview_resp = format_preview_prompt(safe_preview)
                break

            trace.append({"tool": name, "args": enforced_args, "ok": True})
            tool_messages.append(
                ToolMessage(
                    content=json.dumps(
                        {"untrusted_tool_data": True, "ok": True, "tool": name, "data": _strip_secrets(result)},
                        default=str,
                    ),
                    tool_call_id=call_id,
                )
            )

        out: dict[str, Any] = {
            "messages": tool_messages,
            "tool_trace": trace,
            "awaiting_confirmation": awaiting,
        }
        if preview_resp is not None:
            out["preview_response"] = preview_resp
            out["messages"] = tool_messages + [AIMessage(content=preview_resp)]
        return out

    def after_agent(state: OrderAgentState) -> str:
        if state.get("error"):
            return END
        messages = state.get("messages") or []
        if not messages:
            return END
        last = messages[-1]
        if not (getattr(last, "tool_calls", None) or []):
            return END
        if int(state.get("iteration_count") or 0) >= int(state.get("max_iterations") or 6):
            return END
        return "tools"

    def after_tools(state: OrderAgentState) -> str:
        if state.get("awaiting_confirmation"):
            return END
        return "agent"

    graph = StateGraph(OrderAgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", after_agent, {"tools": "tools", END: END})
    graph.add_conditional_edges("tools", after_tools, {"agent": "agent", END: END})
    return graph.compile()


async def run_order_agent_turn(
    user_message: str,
    *,
    user_id: str,
    conversation_id: str,
    bearer_token: str,
    confirmation_store: PendingConfirmationStore,
    mcp_client: AuthenticatedMCPClient | None = None,
    llm: Any | None = None,
    prior_messages: list[BaseMessage] | None = None,
    max_iterations: int = 6,
    llm_timeout_seconds: float = 30.0,
    mcp_timeout_seconds: float = 20.0,
) -> OrderAgentTurnResult:
    """Execute one Phase 4B2 turn with deterministic server-side confirmation control."""
    client = mcp_client or AuthenticatedMCPClient()
    pending = await confirmation_store.get(user_id, conversation_id)

    # Reject duplicate approval attempts while a claimed confirmation is in flight.
    if pending is None and await confirmation_store.is_in_flight(user_id, conversation_id):
        if classify_confirmation_reply(user_message) == "approve":
            return OrderAgentTurnResult(
                response_text=(
                    "Your order confirmation is already being processed. "
                    "Please wait a moment instead of confirming again."
                ),
                status="error",
                error="CONFIRMATION_IN_PROGRESS",
            )

    # ---- DETERMINISTIC CONFIRMATION GATE (runs BEFORE invoking the LLM) ----
    if pending is not None:
        now = datetime.now(timezone.utc)
        if _parse_dt(pending.expires_at) <= now:
            await confirmation_store.clear(user_id, conversation_id)
            return OrderAgentTurnResult(
                response_text=(
                    "Your previous order confirmation has expired. "
                    "Please ask to preview your order again."
                ),
                status="error",
                error="CONFIRMATION_EXPIRED",
            )

        decision = classify_confirmation_reply(user_message)
        if decision == "reject":
            await confirmation_store.clear(user_id, conversation_id)
            return OrderAgentTurnResult(
                response_text="Okay, I have cancelled this checkout. No order was placed.",
                status="cancelled_checkout",
            )
        if decision == "approve":
            claimed, reason = await confirmation_store.claim(user_id, conversation_id, now=now)
            if claimed is None:
                msg = (
                    "Your order confirmation has expired. Please request a fresh preview."
                    if reason == "expired"
                    else "No active confirmation is pending. Please request an order preview first."
                )
                return OrderAgentTurnResult(
                    response_text=msg,
                    status="error",
                    error="CONFIRMATION_EXPIRED" if reason == "expired" else "CONFIRMATION_MISSING",
                )

            trace: list[dict[str, Any]] = []
            try:
                placed = await asyncio.wait_for(
                    client.call_tool(
                        bearer_token,
                        "place_order",
                        {"confirmation_id": claimed.confirmation_id},
                    ),
                    timeout=mcp_timeout_seconds,
                )
            except asyncio.TimeoutError:
                trace.append({"tool": "place_order", "args": {}, "ok": False, "error": "MCP_TIMEOUT"})
                return OrderAgentTurnResult(
                    response_text="Order placement timed out. Please check your order history before retrying.",
                    status="error",
                    tool_trace=trace,
                    error="MCP_TIMEOUT",
                )
            except MCPClientError as exc:
                trace.append({"tool": "place_order", "args": {}, "ok": False, "error": str(exc)})
                return OrderAgentTurnResult(
                    response_text=(
                        f"Could not place the order: {exc} "
                        "Please request a fresh order preview if you'd like to continue."
                    ),
                    status="error",
                    tool_trace=trace,
                    error=str(exc),
                )
            finally:
                await confirmation_store.release_in_flight(user_id, conversation_id)

            # Intermediate approval stage -> store fresh stage token server-side & stop!
            if not placed.get("order_placed", False):
                next_conf_id = str(placed.get("confirmation_id") or "")
                next_stage = str(placed.get("confirmation_stage") or placed.get("error_code") or "")
                if next_conf_id:
                    await confirmation_store.set(
                        PendingConfirmation(
                            user_id=user_id,
                            conversation_id=conversation_id,
                            confirmation_id=next_conf_id,
                            stage=next_stage,
                            cart_id=claimed.cart_id,
                            cart_version=claimed.cart_version,
                            total=str(placed.get("total") or claimed.total),
                            expires_at=_parse_dt(placed.get("expires_at")),
                            requires_budget_approval=next_stage == "budget_approval",
                            requires_additional_confirmation=(
                                next_stage == "high_value"
                                or bool(placed.get("requires_additional_confirmation"))
                            ),
                            preview_summary=_strip_secrets(placed),
                        )
                    )
                trace.append(
                    {
                        "tool": "place_order",
                        "args": {},
                        "ok": False,
                        "stage": next_stage,
                        "error": placed.get("error_code"),
                    }
                )
                return OrderAgentTurnResult(
                    response_text=format_stage_prompt(placed),
                    status="awaiting_confirmation",
                    tool_trace=trace,
                    awaiting_confirmation=True,
                    confirmation_stage=next_stage,
                )

            # Order placed atomically!
            order_data = _strip_secrets(placed.get("order") or {})
            trace.append({"tool": "place_order", "args": {}, "ok": True, "order_id": order_data.get("order_id")})
            return OrderAgentTurnResult(
                response_text=format_placed_order(order_data),
                status="order_placed",
                tool_trace=trace,
                order=order_data,
            )

        # Ambiguous reply while pending -> do NOT place order; ask concise clarification.
        return OrderAgentTurnResult(
            response_text=(
                "You have a pending order confirmation. Please reply **Confirm** to proceed "
                "or **Cancel** to stop. (No order has been placed yet.)"
            ),
            status="awaiting_confirmation",
            awaiting_confirmation=True,
            confirmation_stage=pending.stage,
        )

    # ---- NORMAL LANGGRAPH TURN (LLM NEVER RECEIVES place_order!) ----
    discovered = await client.discover_tools(bearer_token)
    llm_tools = [t for t in discovered if t.name in ALLOWED_PHASE_4B2_LLM_TOOLS]
    tool_schemas = [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.input_schema,
            },
        }
        for t in llm_tools
    ]
    model = llm if llm is not None else build_chat_model()
    graph = _build_order_agent_graph(
        mcp_client=client,
        llm=model,
        tool_schemas=tool_schemas,
        confirmation_store=confirmation_store,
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
            "user_id": user_id,
            "conversation_id": conversation_id,
            "bearer_token": bearer_token,
            "user_explicit_budget": explicit_budget,
            "tool_trace": [],
            "iteration_count": 0,
            "max_iterations": max(1, min(max_iterations, 10)),
            "awaiting_confirmation": False,
            "preview_response": None,
            "error": None,
        }
    )

    out_messages = list(final_state.get("messages") or [])
    awaiting = bool(final_state.get("awaiting_confirmation"))
    if awaiting and final_state.get("preview_response"):
        return OrderAgentTurnResult(
            response_text=str(final_state["preview_response"]),
            status="awaiting_confirmation",
            tool_trace=list(final_state.get("tool_trace") or []),
            iterations=int(final_state.get("iteration_count") or 0),
            enforced_budget=explicit_budget,
            awaiting_confirmation=True,
            confirmation_stage="initial",
            messages=out_messages,
        )

    last_ai = next((m for m in reversed(out_messages) if isinstance(m, AIMessage)), None)
    text = _extract_text(last_ai.content) if last_ai is not None else ""
    return OrderAgentTurnResult(
        response_text=text,
        status="error" if final_state.get("error") else "ok",
        tool_trace=list(final_state.get("tool_trace") or []),
        iterations=int(final_state.get("iteration_count") or 0),
        enforced_budget=explicit_budget,
        error=final_state.get("error"),
        messages=out_messages,
    )
