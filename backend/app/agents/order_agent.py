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
    token_usage: dict[str, int] | None = None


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


async def _emit(
    on_event: Any | None,
    event_type: str,
    payload: dict[str, Any],
) -> None:
    if on_event is None:
        return
    await on_event(event_type, payload)


def _extract_usage_counts(msg: Any) -> dict[str, int] | None:
    """Extract genuine provider token counts from a LangChain AIMessage if present."""
    raw = getattr(msg, "usage_metadata", None)
    if not isinstance(raw, dict):
        return None
    inp = raw.get("input_tokens")
    out = raw.get("output_tokens")
    tot = raw.get("total_tokens")
    if inp is None and out is None and tot is None:
        return None
    in_val = int(inp or 0)
    out_val = int(out or 0)
    tot_val = int(tot) if tot is not None else (in_val + out_val)
    return {"input_tokens": in_val, "output_tokens": out_val, "total_tokens": tot_val}


def _accumulate_usage(acc: dict[str, int], msg: Any) -> None:
    counts = _extract_usage_counts(msg)
    if not counts:
        return
    acc["input_tokens"] = acc.get("input_tokens", 0) + counts["input_tokens"]
    acc["output_tokens"] = acc.get("output_tokens", 0) + counts["output_tokens"]
    acc["total_tokens"] = acc.get("total_tokens", 0) + counts["total_tokens"]


_ABNORMAL_FINISH_REASONS: frozenset[str] = frozenset(
    {
        "max_tokens",
        "length",
        "safety",
        "recitation",
        "malformed_function_call",
        "unexpected_tool_call",
        "prohibited_content",
        "blocklist",
        "spii",
        "other",
    }
)


def _is_incomplete_response(text: str, response_metadata: dict[str, Any] | None = None) -> bool:
    """Detect empty, abnormally stopped, or visibly truncated assistant responses."""
    cleaned = (text or "").strip()
    if not cleaned:
        return True
    if isinstance(response_metadata, dict):
        for key in ("finish_reason", "normalized_finish_reason"):
            val = str(response_metadata.get(key) or "").strip().lower()
            if val in _ABNORMAL_FINISH_REASONS:
                return True
    # Obviously cut-off very short fragments (e.g., "I'", "Here", "It'")
    if len(cleaned) < 12 and cleaned[-1] not in ".!?।":
        return True
    if cleaned.endswith("'") and len(cleaned) < 40:
        return True
    return False


def _build_grounded_fallback(
    captured_catalogue: list[dict[str, Any]] | None,
    tool_trace: list[dict[str, Any]],
) -> str:
    """Deterministic grounded fallback when bounded tool search ends without text.

    Strictly uses verified retrieved MCP results; never fabricates restaurants,
    dishes, prices, or IDs, and never claims an order was placed.
    """
    restaurant_names: list[str] = []
    dish_labels: list[str] = []
    for entry in captured_catalogue or []:
        if entry.get("kind") == "restaurants":
            for r in entry.get("items") or []:
                name = str(r.get("name") or "").strip()
                if name and name not in restaurant_names:
                    restaurant_names.append(name)
        elif entry.get("kind") == "menu":
            menu_obj = entry.get("menu") or {}
            rest_name = str((menu_obj.get("restaurant") or {}).get("name") or "").strip()
            if rest_name and rest_name not in restaurant_names:
                restaurant_names.append(rest_name)
            for d in menu_obj.get("items") or []:
                d_name = str(d.get("name") or "").strip()
                d_price = d.get("price")
                if d_name:
                    label = f"{d_name} (₹{d_price})" if d_price is not None else d_name
                    if label not in dish_labels:
                        dish_labels.append(label)

    if dish_labels:
        shown = ", ".join(dish_labels[:3])
        return (
            f"I checked the available options matching your restrictions and found: {shown}. "
            "Would you like me to add one of these to your cart, or adjust your cuisine or budget?"
        )
    if restaurant_names:
        shown = ", ".join(restaurant_names[:3])
        return (
            f"I searched open restaurants matching your preferences and found: {shown}. "
            "Would you like me to check a specific menu or adjust your filters (budget, spice, or cuisine)?"
        )
    if tool_trace:
        return (
            "I couldn't find an open restaurant or dish matching all of your current dietary, "
            "allergen, and budget restrictions. Would you like to try a different cuisine or "
            "adjust your budget?"
        )
    return (
        "Could you share a bit more detail about what you'd like to eat, such as a cuisine, "
        "dish, or budget?"
    )


async def _stream_or_invoke_llm(
    llm_with_tools: Any,
    messages: list[BaseMessage],
    timeout_seconds: float,
    on_event: Any | None,
) -> tuple[AIMessage, bool]:
    """Stream LLM tokens incrementally when supported; returns ``(ai_msg, streamed_any_text)``."""
    if on_event is not None and callable(getattr(llm_with_tools, "astream", None)):
        merged: Any | None = None
        streamed_text = False
        async def _consume() -> None:
            nonlocal merged, streamed_text
            async for chunk in llm_with_tools.astream(messages):
                merged = chunk if merged is None else (merged + chunk)
                delta = _extract_text(getattr(chunk, "content", ""), preserve_whitespace=True)
                if delta:
                    streamed_text = True
                    await _emit(on_event, "text_delta", {"delta": delta})

        await asyncio.wait_for(_consume(), timeout=timeout_seconds)
        if merged is None:
            return AIMessage(content=""), False
        # Convert AIMessageChunk -> AIMessage preserving tool_calls, usage_metadata, and response_metadata.
        if isinstance(merged, AIMessage):
            return merged, streamed_text
        return (
            AIMessage(
                content=_extract_text(getattr(merged, "content", ""), preserve_whitespace=True),
                tool_calls=list(getattr(merged, "tool_calls", None) or []),
                usage_metadata=getattr(merged, "usage_metadata", None),
                response_metadata=dict(getattr(merged, "response_metadata", None) or {}),
            ),
            streamed_text,
        )

    msg = await _invoke_llm_safely(llm_with_tools, messages, timeout_seconds)
    return msg, False


def _stage_pending_budget_approval(
    *,
    db_factory: Any,
    user_id: str,
    tool_name: str,
    enforced_args: dict[str, Any],
    explicit_budget: float | None,
) -> dict[str, Any] | None:
    """Compute authoritative projected total & stage a pending budget approval."""
    if db_factory is None or explicit_budget is None:
        return None
    from decimal import Decimal
    from backend.app.models.catalogue import Dish
    from backend.app.models.user import UserProfile
    from backend.app.schemas.cart import CartAddItemRequest, CartUpdateItemRequest
    from backend.app.services.cart import (
        CartServiceError,
        _query_active_cart,
        add_item_to_cart,
        build_cart_response,
        update_cart_item,
    )

    dish_id = str(enforced_args.get("dish_id") or "").strip()
    if not dish_id:
        return None
    try:
        qty = int(enforced_args.get("quantity") or 1)
    except (TypeError, ValueError):
        qty = 1
    rest_id = enforced_args.get("restaurant_id")

    with db_factory() as db:
        profile = db.query(UserProfile).filter(UserProfile.user_id == user_id).first()
        if profile is None:
            return None
        cart = _query_active_cart(db, user_id)
        cur_resp = build_cart_response(db, profile, cart)
        dish = db.query(Dish).filter(Dish.id == dish_id).first()
        dish_name = dish.name if dish is not None else dish_id

        # Compute authoritative projected total without mutating the DB cart first.
        from backend.app.services.cart import _compute_totals, _money

        existing_qty = 0
        other_pairs: list[tuple[Decimal, int]] = []
        if cart is not None and cart.items:
            same_rest = (
                cart.restaurant_id is None
                or (rest_id and str(rest_id).strip() == cart.restaurant_id)
                or (dish is not None and dish.restaurant_id == cart.restaurant_id)
            )
            if same_rest:
                for ci in cart.items:
                    ci_dish = ci.dish or db.get(Dish, ci.dish_id)
                    unit = _money(ci_dish.price if ci_dish else ci.unit_price)
                    if ci.dish_id == dish_id:
                        existing_qty = ci.quantity
                    else:
                        other_pairs.append((unit, ci.quantity))

        limit_val = float(explicit_budget)
        if dish is None:
            return None
        target_qty = (existing_qty + qty) if tool_name == "add_to_cart" else qty
        other_pairs.append((_money(dish.price), target_qty))
        _, _, _, projected_dec = _compute_totals(other_pairs)
        projected_total = float(projected_dec)
        if projected_total <= limit_val:
            return None

        # Ensure an active cart row exists (when user started from an empty cart)
        # so approve_cart_budget can bind strictly to cart_id & cart_version.
        cart_id = cur_resp.cart_id
        cart_version = cur_resp.cart_version
        if not cart_id:
            from backend.app.models.cart import Cart

            existing_cart = _query_active_cart(db, user_id)
            if existing_cart is not None:
                cart_id = existing_cart.id
                cart_version = existing_cart.version
            else:
                new_cart = Cart(user_id=user_id, status="active", version=1)
                db.add(new_cart)
                db.commit()
                db.refresh(new_cart)
                cart_id = new_cart.id
                cart_version = new_cart.version

        extra_amount = round(projected_total - limit_val, 2)
        orig_profile = (
            float(profile.default_budget)
            if profile.default_budget is not None
            else None
        )
        return {
            "cart_id": cart_id,
            "cart_version": cart_version,
            "action": "update_item" if tool_name == "update_cart_item" else "add_item",
            "dish_id": dish_id,
            "dish_name": dish_name,
            "restaurant_id": str(rest_id).strip() if rest_id else (dish.restaurant_id if dish else None),
            "quantity": qty,
            "budget_limit": round(limit_val, 2),
            "original_profile_budget": round(orig_profile, 2) if orig_profile is not None else None,
            "projected_total": round(projected_total, 2),
            "extra_amount": extra_amount,
        }


def _build_order_agent_graph(
    *,
    mcp_client: AuthenticatedMCPClient,
    llm: Any,
    tool_schemas: list[dict[str, Any]],
    confirmation_store: Any,
    memory: Any | None = None,
    db_factory: Any | None = None,
    captured_catalogue: list[dict[str, Any]] | None = None,
    captured_tracking: list[dict[str, Any]] | None = None,
    usage_accumulator: dict[str, int] | None = None,
    on_event: Any | None = None,
    llm_timeout_seconds: float = 30.0,
    mcp_timeout_seconds: float = 20.0,
):
    llm_with_tools = llm.bind_tools(tool_schemas)
    streamed_any_text = {"value": False}

    async def agent_node(state: OrderAgentState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        iteration = int(state.get("iteration_count") or 0) + 1
        try:
            ai_msg, did_stream = await _stream_or_invoke_llm(
                llm_with_tools,
                messages,
                llm_timeout_seconds,
                on_event,
            )
            if usage_accumulator is not None:
                _accumulate_usage(usage_accumulator, ai_msg)
            if did_stream:
                streamed_any_text["value"] = True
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
            # Carry retained allergen exclusions & max_spice without relaxing caller args.
            if memory is not None:
                if memory.exclude_allergens and name in {"search_restaurants", "get_menu", "add_to_cart"}:
                    existing_ex = list(enforced_args.get("exclude_allergens") or [])
                    merged_ex = sorted({*existing_ex, *memory.exclude_allergens})
                    enforced_args["exclude_allergens"] = merged_ex
                if memory.diet and name in {"search_restaurants", "get_menu", "add_to_cart"}:
                    if not enforced_args.get("diet") or memory.diet == "jain":
                        enforced_args["diet"] = memory.diet
                if memory.max_spice is not None and name in {"search_restaurants", "get_menu"}:
                    cur_ms = enforced_args.get("max_spice")
                    enforced_args["max_spice"] = (
                        min(int(cur_ms), int(memory.max_spice))
                        if cur_ms is not None
                        else int(memory.max_spice)
                    )

            if name in MUTATING_CART_TOOLS:
                await confirmation_store.clear(user_id, conversation_id)

            try:
                await _emit(
                    on_event,
                    "tool_started",
                    {"tool": name, "args": _strip_secrets(enforced_args)},
                )
                # Never blindly retry mutating tools.
                result = await asyncio.wait_for(
                    mcp_client.call_tool(token, name, enforced_args),
                    timeout=mcp_timeout_seconds,
                )
            except asyncio.TimeoutError:
                await _emit(
                    on_event,
                    "tool_completed",
                    {"tool": name, "ok": False, "error_code": "MCP_TIMEOUT"},
                )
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
                err_str = str(exc)
                if (
                    "EXPLICIT_BUDGET_EXCEEDED" in err_str
                    and name in {"add_to_cart", "update_cart_item"}
                    and memory is not None
                ):
                    staged = _stage_pending_budget_approval(
                        db_factory=db_factory,
                        user_id=user_id,
                        tool_name=name,
                        enforced_args=enforced_args,
                        explicit_budget=explicit_budget,
                    )
                    if staged is not None:
                        memory.pending_budget_approval = staged
                        await _emit(
                            on_event,
                            "tool_completed",
                            {"tool": name, "ok": False, "error_code": "EXPLICIT_BUDGET_EXCEEDED"},
                        )
                        await _emit(
                            on_event,
                            "budget_approval_required",
                            staged,
                        )
                        envelope = {
                            "untrusted_tool_data": True,
                            "ok": False,
                            "error_code": "BUDGET_APPROVAL_PENDING",
                            "message": (
                                f"Adding {staged['quantity']}x {staged['dish_name']} brings the order total "
                                f"to ₹{staged['projected_total']:g}, which is ₹{staged['extra_amount']:g} over "
                                f"the current ₹{staged['budget_limit']:g} budget. "
                                "An interactive budget approval card is now shown to the user. "
                                "Do NOT call clear_cart, do NOT modify quantities, and do NOT retry "
                                "add_to_cart/update_cart_item in this turn. Briefly ask the user if they "
                                "want to approve the extra amount or adjust their cart."
                            ),
                        }
                        trace.append({"tool": name, "args": enforced_args, "ok": False, "error": "EXPLICIT_BUDGET_EXCEEDED"})
                        tool_messages.append(ToolMessage(content=json.dumps(envelope), tool_call_id=call_id))
                        continue

                await _emit(
                    on_event,
                    "tool_completed",
                    {"tool": name, "ok": False, "error_code": "MCP_TOOL_ERROR", "message": err_str},
                )
                envelope = {
                    "untrusted_tool_data": True,
                    "ok": False,
                    "error_code": "MCP_TOOL_ERROR",
                    "message": err_str,
                }
                trace.append({"tool": name, "args": enforced_args, "ok": False, "error": err_str})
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
                await _emit(
                    on_event,
                    "tool_completed",
                    {"tool": "preview_order", "ok": True},
                )
                await _emit(
                    on_event,
                    "confirmation_required",
                    {
                        "stage": str(result.get("confirmation_stage") or "initial"),
                        "total": str(result.get("total")),
                        "expires_at": result.get("expires_at"),
                        "requires_budget_approval": bool(result.get("requires_budget_approval")),
                        "requires_additional_confirmation": bool(
                            result.get("requires_additional_confirmation")
                        ),
                        "preview": safe_preview,
                    },
                )
                # END TURN IMMEDIATELY: never place an order in the preview turn!
                awaiting = True
                preview_resp = format_preview_prompt(safe_preview)
                break

            if memory is not None:
                from backend.app.agents.memory import update_memory_from_tool_result

                update_memory_from_tool_result(memory, name, result)

            safe_result = _strip_secrets(result)
            await _emit(
                on_event,
                "tool_completed",
                {"tool": name, "ok": True},
            )
            if name in {"search_restaurants", "get_menu"}:
                cat_entry = {
                    "tool": name,
                    "kind": "restaurants" if name == "search_restaurants" else "menu",
                    "data": safe_result,
                }
                if captured_catalogue is not None:
                    captured_catalogue.append(cat_entry)
                await _emit(
                    on_event,
                    "catalogue_results",
                    cat_entry,
                )
            if name == "track_order":
                if captured_tracking is not None:
                    captured_tracking.append(safe_result)
                await _emit(
                    on_event,
                    "order_tracking",
                    {"order": safe_result},
                )
            if name in MUTATING_CART_TOOLS:
                await _emit(
                    on_event,
                    "cart_updated",
                    {"tool": name, "cart": safe_result},
                )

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

    async def finalize_node(state: OrderAgentState) -> dict[str, Any]:
        """Generate a grounded final answer using ONLY retrieved tool outputs (no tools bound)."""
        messages = list(state.get("messages") or [])
        if messages and isinstance(messages[-1], AIMessage):
            last_msg = messages[-1]
            has_tc = bool(getattr(last_msg, "tool_calls", None) or [])
            last_txt = _extract_text(last_msg.content)
            last_meta = getattr(last_msg, "response_metadata", None)
            if has_tc or _is_incomplete_response(last_txt, last_meta):
                messages = messages[:-1]

        synth_prompt = SystemMessage(
            content=(
                "Provide a complete, concise final answer for the user now. "
                "Do NOT request any more tools. Using ONLY the verified tool results "
                "already present above (never invent restaurants, dishes, prices, or IDs), "
                "write a complete, honest, helpful response in the user's language. "
                "If no compatible restaurant or dish matched all restrictions (diet, "
                "allergens, budget, or city), explain that clearly and suggest verified "
                "alternatives or ask a clarifying question. Never display internal catalogue "
                "IDs (such as R005 or D0417) and never claim an order has been placed."
            )
        )
        synth_messages = [*messages, synth_prompt]
        synth_text = ""
        synth_meta: dict[str, Any] | None = None
        try:
            ai_msg, did_stream = await _stream_or_invoke_llm(
                llm,
                synth_messages,
                llm_timeout_seconds,
                on_event,
            )
            if usage_accumulator is not None:
                _accumulate_usage(usage_accumulator, ai_msg)
            if did_stream:
                streamed_any_text["value"] = True
            synth_text = _extract_text(ai_msg.content).strip()
            synth_meta = getattr(ai_msg, "response_metadata", None)
        except Exception:
            synth_text = ""

        if _is_incomplete_response(synth_text, synth_meta):
            synth_text = _build_grounded_fallback(
                captured_catalogue,
                list(state.get("tool_trace") or []),
            )
            if on_event is not None:
                await _emit(on_event, "text_delta", {"delta": synth_text})
                streamed_any_text["value"] = True

        return {"messages": [AIMessage(content=synth_text)], "error": None}

    def after_agent(state: OrderAgentState) -> str:
        if state.get("error"):
            return END
        messages = state.get("messages") or []
        if not messages:
            return END
        last = messages[-1]
        has_tool_calls = bool(getattr(last, "tool_calls", None) or [])
        if not has_tool_calls:
            if _is_incomplete_response(
                _extract_text(getattr(last, "content", "")),
                getattr(last, "response_metadata", None),
            ):
                return "finalize"
            return END
        if int(state.get("iteration_count") or 0) >= int(state.get("max_iterations") or 6):
            return "finalize"
        return "tools"

    def after_tools(state: OrderAgentState) -> str:
        if state.get("awaiting_confirmation"):
            return END
        return "agent"

    graph = StateGraph(OrderAgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_node("finalize", finalize_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        after_agent,
        {"tools": "tools", "finalize": "finalize", END: END},
    )
    graph.add_conditional_edges("tools", after_tools, {"agent": "agent", END: END})
    graph.add_edge("finalize", END)
    return graph.compile()


async def _maybe_call(store: Any, method: str, *args: Any, **kwargs: Any) -> Any:
    fn = getattr(store, method, None)
    if callable(fn):
        return await fn(*args, **kwargs)
    return None


def _persist_turn(
    db_session_factory: Any | None,
    *,
    user_id: str,
    conversation_id: str,
    assistant_text: str,
    tool_trace: list[dict[str, Any]] | None = None,
    catalogue_results: list[dict[str, Any]] | None = None,
    tracked_order: dict[str, Any] | None = None,
    status: str = "ok",
    error: str | None = None,
) -> None:
    if db_session_factory is None:
        return
    from backend.app.services.conversation import append_message

    meta: dict[str, Any] = {
        "status": status,
        "tool_trace": list(tool_trace or []),
        "error": error,
    }
    if catalogue_results:
        meta["catalogue_results"] = list(catalogue_results)
    if tracked_order:
        meta["tracked_order"] = tracked_order

    with db_session_factory() as db:
        append_message(
            db,
            user_id,
            conversation_id,
            "assistant",
            assistant_text,
            metadata=meta,
        )


async def run_order_agent_turn(
    user_message: str,
    *,
    user_id: str,
    conversation_id: str,
    bearer_token: str,
    confirmation_store: Any | None = None,
    mcp_client: AuthenticatedMCPClient | None = None,
    llm: Any | None = None,
    prior_messages: list[BaseMessage] | None = None,
    db_session_factory: Any | None = None,
    persist_conversation: bool = False,
    client_request_id: str | None = None,
    on_event: Any | None = None,
    history_max_messages: int = 20,
    history_max_chars: int = 8000,
    max_iterations: int = 6,
    llm_timeout_seconds: float = 30.0,
    mcp_timeout_seconds: float = 20.0,
) -> OrderAgentTurnResult:
    """Execute one Phase 4B2/4C1 turn with deterministic server-side confirmation control."""
    client = mcp_client or AuthenticatedMCPClient()
    if confirmation_store is None:
        from backend.app.agents.db_confirmation_store import build_default_confirmation_store

        confirmation_store = build_default_confirmation_store()
    active_db_factory = db_session_factory if persist_conversation else None
    if persist_conversation and active_db_factory is None:
        from backend.app.database.session import get_session_factory

        active_db_factory = get_session_factory()

    # Load bounded chronological history from DB when persistence is enabled.
    effective_prior = prior_messages
    if active_db_factory is not None:
        from backend.app.services.conversation import append_message, load_bounded_history

        with active_db_factory() as db:
            if effective_prior is None:
                effective_prior = load_bounded_history(
                    db,
                    user_id,
                    conversation_id,
                    max_messages=history_max_messages,
                    max_chars=history_max_chars,
                )
            append_message(
                db,
                user_id,
                conversation_id,
                "user",
                user_message,
                metadata={"client_request_id": client_request_id} if client_request_id else None,
            )

    captured_catalogue: list[dict[str, Any]] = []
    captured_tracking: list[dict[str, Any]] = []

    def _finish(result: OrderAgentTurnResult) -> OrderAgentTurnResult:
        _persist_turn(
            active_db_factory,
            user_id=user_id,
            conversation_id=conversation_id,
            assistant_text=result.response_text,
            tool_trace=result.tool_trace,
            catalogue_results=captured_catalogue if captured_catalogue else None,
            tracked_order=captured_tracking[-1] if captured_tracking else None,
            status=result.status,
            error=result.error,
        )
        return result

    pending = await confirmation_store.get(user_id, conversation_id)

    # Safe deterministic fast-path for pure greetings ONLY (no pending confirmation,
    # no food/budget/order intent). Avoids a ~12s LLM round-trip on "Hello" / "Hi".
    if pending is None:
        import re as _re

        cleaned_greet = (user_message or "").strip()
        if _re.fullmatch(
            r"(?:hi+|hello+|hey+|good\s+(?:morning|afternoon|evening)|namaste|namaskar|नमस्ते|नमस्कार)[!.\s]*",
            cleaned_greet,
            _re.IGNORECASE,
        ):
            is_devanagari = bool(_re.search(r"[\u0900-\u097F]", cleaned_greet))
            reply = (
                "नमस्ते! आज आप क्या खाना चाहेंगे? आप बजट, पसंद या रेस्टोरेंट का नाम बता सकते हैं।"
                if is_devanagari
                else "Hello! What are you in the mood for today? Tell me a cuisine, dish, or budget and I'll find great open options nearby."
            )
            await _emit(on_event, "text_delta", {"delta": reply})
            return _finish(
                OrderAgentTurnResult(
                    response_text=reply,
                    status="ok",
                    tool_trace=[],
                    iterations=0,
                    messages=[AIMessage(content=reply)],
                )
            )

    # Reject duplicate approval attempts while a claimed confirmation is in flight or uncertain.
    if pending is None:
        in_flight = bool(await _maybe_call(confirmation_store, "is_in_flight", user_id, conversation_id))
        uncertain = bool(await _maybe_call(confirmation_store, "is_uncertain", user_id, conversation_id))
        if (in_flight or uncertain) and classify_confirmation_reply(user_message) == "approve":
            if uncertain:
                return _finish(
                    OrderAgentTurnResult(
                        response_text=(
                            "Your previous order placement was interrupted and its status is uncertain. "
                            "Please check your order history before placing or retrying any order."
                        ),
                        status="error",
                        error="CONFIRMATION_UNCERTAIN",
                    )
                )
            return _finish(
                OrderAgentTurnResult(
                    response_text=(
                        "Your order confirmation is already being processed. "
                        "Please wait a moment instead of confirming again."
                    ),
                    status="error",
                    error="CONFIRMATION_IN_PROGRESS",
                )
            )

    # ---- DETERMINISTIC CONFIRMATION GATE (runs BEFORE invoking the LLM) ----
    if pending is not None:
        now = datetime.now(timezone.utc)
        if _parse_dt(pending.expires_at) <= now:
            await confirmation_store.clear(user_id, conversation_id)
            return _finish(
                OrderAgentTurnResult(
                    response_text=(
                        "Your previous order confirmation has expired. "
                        "Please ask to preview your order again."
                    ),
                    status="error",
                    error="CONFIRMATION_EXPIRED",
                )
            )

        decision = classify_confirmation_reply(user_message)
        if decision == "reject":
            await confirmation_store.clear(user_id, conversation_id)
            return _finish(
                OrderAgentTurnResult(
                    response_text="Okay, I have cancelled this checkout. No order was placed.",
                    status="cancelled_checkout",
                )
            )
        if decision == "approve":
            claimed, reason = await confirmation_store.claim(user_id, conversation_id, now=now)
            if claimed is None:
                if reason == "in_flight":
                    return _finish(
                        OrderAgentTurnResult(
                            response_text=(
                                "Your order confirmation is already being processed. "
                                "Please wait a moment instead of confirming again."
                            ),
                            status="error",
                            error="CONFIRMATION_IN_PROGRESS",
                        )
                    )
                if reason == "uncertain":
                    return _finish(
                        OrderAgentTurnResult(
                            response_text=(
                                "Your previous order placement was interrupted and its status is uncertain. "
                                "Please check your order history before retrying."
                            ),
                            status="error",
                            error="CONFIRMATION_UNCERTAIN",
                        )
                    )
                msg = (
                    "Your order confirmation has expired. Please request a fresh preview."
                    if reason == "expired"
                    else "No active confirmation is pending. Please request an order preview first."
                )
                return _finish(
                    OrderAgentTurnResult(
                        response_text=msg,
                        status="error",
                        error="CONFIRMATION_EXPIRED" if reason == "expired" else "CONFIRMATION_MISSING",
                    )
                )

            trace: list[dict[str, Any]] = []
            try:
                await _emit(on_event, "tool_started", {"tool": "place_order", "args": {}})
                placed = await asyncio.wait_for(
                    client.call_tool(
                        bearer_token,
                        "place_order",
                        {"confirmation_id": claimed.confirmation_id},
                    ),
                    timeout=mcp_timeout_seconds,
                )
            except asyncio.TimeoutError:
                await _emit(on_event, "tool_completed", {"tool": "place_order", "ok": False, "error_code": "MCP_TIMEOUT"})
                await _maybe_call(confirmation_store, "mark_uncertain", user_id, conversation_id)
                trace.append({"tool": "place_order", "args": {}, "ok": False, "error": "MCP_TIMEOUT"})
                return _finish(
                    OrderAgentTurnResult(
                        response_text=(
                            "Order placement timed out and its status is uncertain. "
                            "Do NOT retry blindly — please check your order history first."
                        ),
                        status="error",
                        tool_trace=trace,
                        error="MCP_TIMEOUT",
                    )
                )
            except MCPClientError as exc:
                await _maybe_call(
                    confirmation_store,
                    "mark_cancelled_from_in_flight",
                    user_id,
                    conversation_id,
                )
                trace.append({"tool": "place_order", "args": {}, "ok": False, "error": str(exc)})
                return _finish(
                    OrderAgentTurnResult(
                        response_text=(
                            f"Could not place the order: {exc} "
                            "Please request a fresh order preview if you'd like to continue."
                        ),
                        status="error",
                        tool_trace=trace,
                        error=str(exc),
                    )
                )
            except Exception as exc:
                # Unexpected failure during placement -> mark uncertain; never auto-retry!
                await _maybe_call(confirmation_store, "mark_uncertain", user_id, conversation_id)
                trace.append(
                    {"tool": "place_order", "args": {}, "ok": False, "error": type(exc).__name__}
                )
                return _finish(
                    OrderAgentTurnResult(
                        response_text=(
                            "Order placement was interrupted and its status is uncertain. "
                            "Please check your order history before retrying."
                        ),
                        status="error",
                        tool_trace=trace,
                        error="ORDER_STATUS_UNCERTAIN",
                    )
                )
            finally:
                await _maybe_call(confirmation_store, "release_in_flight", user_id, conversation_id)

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
                else:
                    await _maybe_call(
                        confirmation_store,
                        "mark_cancelled_from_in_flight",
                        user_id,
                        conversation_id,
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
                await _emit(
                    on_event,
                    "tool_completed",
                    {"tool": "place_order", "ok": False, "stage": next_stage, "error_code": placed.get("error_code")},
                )
                await _emit(
                    on_event,
                    "confirmation_required",
                    {
                        "stage": next_stage,
                        "total": str(placed.get("total") or claimed.total),
                        "expires_at": placed.get("expires_at"),
                        "requires_budget_approval": next_stage == "budget_approval",
                        "requires_additional_confirmation": (
                            next_stage == "high_value"
                            or bool(placed.get("requires_additional_confirmation"))
                        ),
                    },
                )
                stage_text = format_stage_prompt(placed)
                await _emit(on_event, "text_delta", {"delta": stage_text})
                return _finish(
                    OrderAgentTurnResult(
                        response_text=stage_text,
                        status="awaiting_confirmation",
                        tool_trace=trace,
                        awaiting_confirmation=True,
                        confirmation_stage=next_stage,
                    )
                )

            # Order placed atomically!
            order_data = _strip_secrets(placed.get("order") or {})
            await _maybe_call(
                confirmation_store,
                "mark_consumed",
                user_id,
                conversation_id,
                order_data.get("order_id"),
            )
            await _emit(on_event, "tool_completed", {"tool": "place_order", "ok": True, "order_id": order_data.get("order_id")})
            await _emit(on_event, "order_placed", {"order": order_data})
            placed_text = format_placed_order(order_data)
            await _emit(on_event, "text_delta", {"delta": placed_text})
            trace.append({"tool": "place_order", "args": {}, "ok": True, "order_id": order_data.get("order_id")})
            return _finish(
                OrderAgentTurnResult(
                    response_text=placed_text,
                    status="order_placed",
                    tool_trace=trace,
                    order=order_data,
                )
            )

        # Ambiguous reply while pending -> do NOT place order; ask concise clarification.
        return _finish(
            OrderAgentTurnResult(
                response_text=(
                    "You have a pending order confirmation. Please reply **Confirm** to proceed "
                    "or **Cancel** to stop. (No order has been placed yet.)"
                ),
                status="awaiting_confirmation",
                awaiting_confirmation=True,
                confirmation_stage=pending.stage,
            )
        )

    # ---- LOAD STRUCTURED CONVERSATION MEMORY & PREFERENCES (PHASE 4C2) ----
    from backend.app.agents.memory import (
        ConversationMemory,
        build_memory_context_block,
        load_conversation_memory,
        save_conversation_memory,
        update_memory_from_user_message,
    )
    from backend.app.services.preferences import (
        build_repeat_order_context,
        build_user_preference_summary,
    )

    conv_memory = ConversationMemory()
    pref_summary: dict[str, Any] | None = None
    repeat_ctx: dict[str, Any] | None = None
    if active_db_factory is not None:
        with active_db_factory() as db:
            conv_memory = load_conversation_memory(db, user_id, conversation_id)
            pref_summary = build_user_preference_summary(db, user_id)
            hints = update_memory_from_user_message(conv_memory, user_message)
            if hints.get("repeat_last_order"):
                repeat_ctx = build_repeat_order_context(db, user_id)
    else:
        hints = update_memory_from_user_message(conv_memory, user_message)

    # ---- DETERMINISTIC PENDING BUDGET APPROVAL GATE (runs BEFORE invoking LLM) ----
    pending_budget = conv_memory.pending_budget_approval
    if isinstance(pending_budget, dict) and active_db_factory is not None:
        b_decision = classify_confirmation_reply(user_message)
        if b_decision == "reject":
            conv_memory.pending_budget_approval = None
            with active_db_factory() as db:
                save_conversation_memory(db, user_id, conversation_id, conv_memory)
            reject_msg = (
                "No problem — I kept your budget and cart unchanged. "
                "You can adjust quantities or pick another dish anytime."
            )
            await _emit(on_event, "text_delta", {"delta": reject_msg})
            return _finish(
                OrderAgentTurnResult(
                    response_text=reject_msg,
                    status="ok",
                )
            )
        if b_decision == "approve":
            from decimal import Decimal
            from backend.app.models.user import UserProfile
            from backend.app.schemas.cart import (
                CartBudgetApprovalRequest,
                PendingBudgetCartAction,
            )
            from backend.app.services.cart import CartServiceError, approve_cart_budget

            try:
                p_cart_id = str(pending_budget.get("cart_id") or "")
                p_cart_version = int(pending_budget.get("cart_version") or 0)
                p_total = Decimal(str(pending_budget.get("projected_total") or "0"))
                p_action = PendingBudgetCartAction(
                    action="update_item" if pending_budget.get("action") == "update_item" else "add_item",
                    dish_id=str(pending_budget.get("dish_id") or ""),
                    restaurant_id=pending_budget.get("restaurant_id"),
                    quantity=int(pending_budget.get("quantity") or 1),
                )
                with active_db_factory() as db:
                    prof = db.query(UserProfile).filter(UserProfile.user_id == user_id).first()
                    if prof is None:
                        raise CartServiceError(
                            status_code=404,
                            error_code="PROFILE_NOT_FOUND",
                            message="User profile not found.",
                        )
                    updated_cart = approve_cart_budget(
                        db,
                        prof,
                        CartBudgetApprovalRequest(
                            cart_id=p_cart_id,
                            cart_version=p_cart_version,
                            approved_total=float(p_total),
                            pending_action=p_action,
                            conversation_id=conversation_id,
                        ),
                    )
                    approved_val = float(updated_cart.total)
                    if conv_memory.explicit_budget is None or approved_val > conv_memory.explicit_budget:
                        conv_memory.explicit_budget = approved_val
                    conv_memory.pending_budget_approval = None
                    save_conversation_memory(db, user_id, conversation_id, conv_memory)
                    cart_payload = updated_cart.model_dump(mode="json")

                await _emit(
                    on_event,
                    "cart_updated",
                    {"tool": "approve_budget", "cart": cart_payload},
                )
                dish_label = str(pending_budget.get("dish_name") or p_action.dish_id)
                ok_msg = (
                    f"Budget increase approved for this order only (₹{float(p_total):g}). "
                    f"{p_action.quantity} × {dish_label} is now in your cart "
                    f"(Total: ₹{float(updated_cart.total):g}). "
                    "Your saved profile budget was not changed, and no order has been placed yet. "
                    "Review your cart whenever you're ready to proceed."
                )
                await _emit(on_event, "text_delta", {"delta": ok_msg})
                return _finish(
                    OrderAgentTurnResult(
                        response_text=ok_msg,
                        status="ok",
                        enforced_budget=conv_memory.explicit_budget,
                        tool_trace=[{"tool": "approve_budget", "args": {"approved_total": float(p_total)}, "ok": True}],
                    )
                )
            except CartServiceError as exc:
                conv_memory.pending_budget_approval = None
                with active_db_factory() as db:
                    save_conversation_memory(db, user_id, conversation_id, conv_memory)
                err_msg = (
                    f"Could not apply the budget approval: {exc.message} "
                    "Your cart was not cleared — please try again with the latest cart."
                )
                await _emit(on_event, "text_delta", {"delta": err_msg})
                return _finish(
                    OrderAgentTurnResult(
                        response_text=err_msg,
                        status="error",
                        error=exc.error_code,
                    )
                )
        # Ambiguous reply while pending budget approval exists -> do NOT silently approve or clear cart!
        extra_amt = float(pending_budget.get("extra_amount") or 0)
        proj_amt = float(pending_budget.get("projected_total") or 0)
        lim_amt = float(pending_budget.get("budget_limit") or 0)
        dish_label = str(pending_budget.get("dish_name") or "this item")
        await _emit(on_event, "budget_approval_required", dict(pending_budget))
        clarify_msg = (
            f"Adding {dish_label} brings your order to ₹{proj_amt:g}, which is "
            f"₹{extra_amt:g} over your ₹{lim_amt:g} budget. "
            "Please approve the extra amount (button above or reply yes) or say cancel to keep your cart unchanged."
        )
        await _emit(on_event, "text_delta", {"delta": clarify_msg})
        return _finish(
            OrderAgentTurnResult(
                response_text=clarify_msg,
                status="ok",
                enforced_budget=conv_memory.explicit_budget,
            )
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
    usage_accumulator: dict[str, int] = {}
    graph = _build_order_agent_graph(
        mcp_client=client,
        llm=model,
        tool_schemas=tool_schemas,
        confirmation_store=confirmation_store,
        memory=conv_memory,
        db_factory=active_db_factory,
        captured_catalogue=captured_catalogue,
        captured_tracking=captured_tracking,
        usage_accumulator=usage_accumulator,
        on_event=on_event,
        llm_timeout_seconds=llm_timeout_seconds,
        mcp_timeout_seconds=mcp_timeout_seconds,
    )

    explicit_budget = conv_memory.explicit_budget
    from backend.app.agents.meal_context import format_meal_context_block, get_meal_context

    meal_block = format_meal_context_block(get_meal_context())
    memory_block = build_memory_context_block(
        conv_memory,
        hints,
        preference_summary=pref_summary,
        repeat_order_context=repeat_ctx,
    )
    initial_messages: list[BaseMessage] = [
        SystemMessage(content=GENIE_SYSTEM_PROMPT),
        SystemMessage(content=meal_block),
        SystemMessage(content=memory_block),
    ]
    if effective_prior:
        initial_messages.extend(effective_prior)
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

    if active_db_factory is not None:
        with active_db_factory() as db:
            save_conversation_memory(db, user_id, conversation_id, conv_memory)

    out_messages = list(final_state.get("messages") or [])
    measured_usage = usage_accumulator if usage_accumulator.get("total_tokens", 0) > 0 else None
    awaiting = bool(final_state.get("awaiting_confirmation"))
    if awaiting and final_state.get("preview_response"):
        preview_txt = str(final_state["preview_response"])
        await _emit(on_event, "text_delta", {"delta": preview_txt})
        return _finish(
            OrderAgentTurnResult(
                response_text=preview_txt,
                status="awaiting_confirmation",
                tool_trace=list(final_state.get("tool_trace") or []),
                iterations=int(final_state.get("iteration_count") or 0),
                enforced_budget=explicit_budget,
                awaiting_confirmation=True,
                confirmation_stage="initial",
                messages=out_messages,
                token_usage=measured_usage,
            )
        )

    last_ai = next((m for m in reversed(out_messages) if isinstance(m, AIMessage)), None)
    text = _extract_text(last_ai.content) if last_ai is not None else ""
    return _finish(
        OrderAgentTurnResult(
            response_text=text,
            status="error" if final_state.get("error") else "ok",
            tool_trace=list(final_state.get("tool_trace") or []),
            iterations=int(final_state.get("iteration_count") or 0),
            enforced_budget=explicit_budget,
            error=final_state.get("error"),
            messages=out_messages,
            token_usage=measured_usage,
        )
    )
