"""Deterministic tests for Phase 5D2: Asia/Kolkata time-based meal recommendations."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import pytest
from langchain_core.messages import AIMessage

from backend.app.agents.confirmation import PendingConfirmationStore
from backend.app.agents.meal_context import format_meal_context_block, get_meal_context
from backend.app.agents.order_agent import run_order_agent_turn

IST = timezone(timedelta(hours=5, minutes=30))


@pytest.mark.parametrize(
    "hour,minute,expected_key,expected_label",
    [
        (5, 59, "late_night", "Late-night meals"),
        (6, 0, "breakfast", "Breakfast"),
        (10, 59, "breakfast", "Breakfast"),
        (11, 0, "lunch", "Lunch"),
        (15, 59, "lunch", "Lunch"),
        (16, 0, "evening_snacks", "Evening snacks"),
        (18, 59, "evening_snacks", "Evening snacks"),
        (19, 0, "dinner", "Dinner"),
        (22, 59, "dinner", "Dinner"),
        (23, 0, "late_night", "Late-night meals"),
        (0, 0, "late_night", "Late-night meals"),
    ],
)
def test_meal_context_boundaries_ist(hour, minute, expected_key, expected_label):
    ist_dt = datetime(2026, 12, 25, hour, minute, tzinfo=IST)
    # Pass UTC equivalent to confirm timezone conversion to Asia/Kolkata works
    utc_dt = ist_dt.astimezone(timezone.utc)
    ctx = get_meal_context(utc_dt)
    assert ctx.key == expected_key
    assert ctx.label == expected_label
    assert ctx.local_time == f"{hour:02d}:{minute:02d}"

    block = format_meal_context_block(ctx)
    assert "ASIA/KOLKATA" in block
    assert expected_label in block
    assert "ALWAYS override time-based defaults" in block
    assert "real MCP tool outputs" in block


@pytest.mark.anyio
async def test_agent_injects_meal_context_and_preserves_explicit_budget():
    captured_messages = []

    class _FakeMCP:
        async def discover_tools(self, _token):
            return [
                SimpleNamespace(
                    name="search_restaurants",
                    description="Search restaurants",
                    input_schema={"type": "object", "properties": {}},
                )
            ]

        async def call_tool(self, _token, name, args):
            return {"items": [], "tool": name, "args": args}

    class _FakeLLM:
        def bind_tools(self, _tools):
            return self

        async def ainvoke(self, messages):
            captured_messages.extend(messages)
            return AIMessage(content="Here are great options matching your budget.")

    res = await run_order_agent_turn(
        user_id="u-meal",
        conversation_id="c-meal",
        bearer_token="tok",
        user_message="What should I eat under 400?",
        mcp_client=_FakeMCP(),
        llm=_FakeLLM(),
        confirmation_store=PendingConfirmationStore(),
        persist_conversation=False,
    )
    assert res.status == "ok"
    assert res.enforced_budget == 400.0
    sys_texts = [m.content for m in captured_messages if getattr(m, "type", "") == "system"]
    assert any("SERVER MEAL CONTEXT" in t and "ASIA/KOLKATA" in t for t in sys_texts)
    assert any("TIME-AWARE RECOMMENDATIONS" in t for t in sys_texts)
