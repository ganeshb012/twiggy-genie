"""Regression tests for Phase 6 bounded-search finalization and token usage tracking."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

from langchain_core.messages import AIMessage, HumanMessage

from backend.app.agents.order_agent import (
    _build_grounded_fallback,
    _build_order_agent_graph,
    _extract_usage_counts,
)


class _FakeToolSchema:
    name = "search_restaurants"
    description = "Search restaurants"
    input_schema = {"type": "object", "properties": {}}


class _FakeLoopingLLM:
    """Always requests another tool call when tools are bound; synthesizes when unbound."""

    def __init__(self, final_text: str = "Here are safe options found.", fail_final: bool = False):
        self.final_text = final_text
        self.fail_final = fail_final
        self.bound_calls = 0
        self.unbound_calls = 0
        self.unbound_messages_seen: list = []

    def bind_tools(self, _schemas):
        parent = self

        class _Bound:
            async def ainvoke(self, _messages):
                parent.bound_calls += 1
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": f"tc-{parent.bound_calls}",
                            "name": "search_restaurants",
                            "args": {"city": "Pune"},
                        }
                    ],
                    usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
                )

        return _Bound()

    async def ainvoke(self, messages):
        self.unbound_calls += 1
        self.unbound_messages_seen = list(messages)
        if self.fail_final:
            raise RuntimeError("transient final synthesis failure")
        return AIMessage(
            content=self.final_text,
            usage_metadata={"input_tokens": 150, "output_tokens": 40, "total_tokens": 190},
        )


def test_finalize_node_synthesizes_grounded_response_and_tracks_tokens():
    fake_mcp = MagicMock()

    async def _call_tool(_token, _name, _args):
        return {
            "restaurants": [
                {"id": "R017", "name": "Masala Kitchen 17", "cuisine": "North Indian"}
            ]
        }

    fake_mcp.call_tool = _call_tool
    fake_llm = _FakeLoopingLLM(
        final_text="I checked open options at Masala Kitchen 17. Would you like to see their menu?"
    )
    usage: dict[str, int] = {}
    captured: list[dict] = []

    graph = _build_order_agent_graph(
        mcp_client=fake_mcp,
        llm=fake_llm,
        tool_schemas=[{"type": "function", "function": {"name": "search_restaurants", "description": "", "parameters": {}}}],
        confirmation_store=MagicMock(),
        captured_catalogue=captured,
        usage_accumulator=usage,
    )

    state = asyncio.run(
        graph.ainvoke(
            {
                "messages": [HumanMessage(content="a dessert under 150")],
                "user_id": "u1",
                "conversation_id": "c1",
                "bearer_token": "tok",
                "user_explicit_budget": None,
                "tool_trace": [],
                "iteration_count": 0,
                "max_iterations": 2,
                "awaiting_confirmation": False,
                "preview_response": None,
                "error": None,
            }
        )
    )

    # Agent hit max_iterations=2, dropped dangling tool_call, and ran unbound finalize node
    assert fake_llm.bound_calls == 2
    assert fake_llm.unbound_calls == 1
    assert not any(
        isinstance(m, AIMessage) and getattr(m, "tool_calls", None)
        for m in fake_llm.unbound_messages_seen[-2:]
    )
    last_ai = next(m for m in reversed(state["messages"]) if isinstance(m, AIMessage))
    assert "Masala Kitchen 17" in last_ai.content
    assert usage == {"input_tokens": 350, "output_tokens": 80, "total_tokens": 430}


def test_finalize_node_uses_deterministic_fallback_when_synthesis_fails():
    fake_mcp = MagicMock()

    async def _call_tool(_token, _name, _args):
        return {"restaurants": []}

    fake_mcp.call_tool = _call_tool
    fake_llm = _FakeLoopingLLM(fail_final=True)
    captured: list[dict] = []

    graph = _build_order_agent_graph(
        mcp_client=fake_mcp,
        llm=fake_llm,
        tool_schemas=[{"type": "function", "function": {"name": "search_restaurants", "description": "", "parameters": {}}}],
        confirmation_store=MagicMock(),
        captured_catalogue=captured,
    )

    state = asyncio.run(
        graph.ainvoke(
            {
                "messages": [HumanMessage(content="a dessert under 150")],
                "user_id": "u1",
                "conversation_id": "c1",
                "bearer_token": "tok",
                "user_explicit_budget": None,
                "tool_trace": [],
                "iteration_count": 0,
                "max_iterations": 2,
                "awaiting_confirmation": False,
                "preview_response": None,
                "error": None,
            }
        )
    )

    last_ai = next(m for m in reversed(state["messages"]) if isinstance(m, AIMessage))
    assert last_ai.content.strip() != ""
    assert "couldn't find" in last_ai.content.lower()


def test_grounded_fallback_and_usage_extractor():
    fb_empty = _build_grounded_fallback([], [{"tool": "search_restaurants", "ok": True}])
    assert "couldn't find" in fb_empty.lower()

    fb_rest = _build_grounded_fallback(
        [{"kind": "restaurants", "items": [{"name": "Sweet Corner 85"}]}],
        [{"tool": "search_restaurants", "ok": True}],
    )
    assert "Sweet Corner 85" in fb_rest

    msg = AIMessage(content="ok", usage_metadata={"input_tokens": 12, "output_tokens": 8, "total_tokens": 20})
    assert _extract_usage_counts(msg) == {"input_tokens": 12, "output_tokens": 8, "total_tokens": 20}
    assert _extract_usage_counts(AIMessage(content="ok")) is None


def test_is_incomplete_response_detects_truncation_and_abnormal_finish_reasons():
    from backend.app.agents.order_agent import _is_incomplete_response

    assert _is_incomplete_response("") is True
    assert _is_incomplete_response("   ") is True
    assert _is_incomplete_response("I'") is True
    assert _is_incomplete_response("Here") is True
    assert _is_incomplete_response("Sure, I can help", {"finish_reason": "MAX_TOKENS"}) is True
    assert _is_incomplete_response("Blocked content.", {"normalized_finish_reason": "safety"}) is True
    # Normal complete responses must NOT be falsely flagged
    assert _is_incomplete_response("Hello!") is False
    assert _is_incomplete_response("Done.") is False
    assert _is_incomplete_response(
        "Here are great soy-free options in Chennai.", {"finish_reason": "STOP"}
    ) is False


def test_truncated_fragment_routes_to_finalize_and_recovers():
    class _TruncatingLLM:
        def __init__(self):
            self.bound_calls = 0
            self.unbound_calls = 0

        def bind_tools(self, _schemas):
            parent = self

            class _Bound:
                async def ainvoke(self, _messages):
                    parent.bound_calls += 1
                    return AIMessage(content="I'", response_metadata={"finish_reason": "STOP"})

            return _Bound()

        async def ainvoke(self, _messages):
            self.unbound_calls += 1
            # Even if synthesis returns a truncated fragment, deterministic fallback takes over!
            return AIMessage(content="I'", response_metadata={"finish_reason": "MAX_TOKENS"})

    fake_mcp = MagicMock()
    llm = _TruncatingLLM()
    captured: list[dict] = []

    graph = _build_order_agent_graph(
        mcp_client=fake_mcp,
        llm=llm,
        tool_schemas=[{"type": "function", "function": {"name": "search_restaurants", "description": "", "parameters": {}}}],
        confirmation_store=MagicMock(),
        captured_catalogue=captured,
    )

    state = asyncio.run(
        graph.ainvoke(
            {
                "messages": [HumanMessage(content="chinese food, I am allergic to soy")],
                "user_id": "u1",
                "conversation_id": "c1",
                "bearer_token": "tok",
                "user_explicit_budget": None,
                "tool_trace": [{"tool": "search_restaurants", "ok": True}],
                "iteration_count": 0,
                "max_iterations": 6,
                "awaiting_confirmation": False,
                "preview_response": None,
                "error": None,
            }
        )
    )

    assert llm.bound_calls == 1
    assert llm.unbound_calls == 1
    last_ai = next(m for m in reversed(state["messages"]) if isinstance(m, AIMessage))
    assert last_ai.content != "I'"
    assert len(last_ai.content) > 20
    assert "couldn't find" in last_ai.content.lower()
