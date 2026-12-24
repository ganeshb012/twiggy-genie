"""Automated tests for Phase 4B1 conversational LangGraph agent and safety controls."""

import asyncio
from decimal import Decimal
import json
from pathlib import Path
from typing import Any

import httpx
from langchain_core.messages import AIMessage, BaseMessage
import pytest
from sqlalchemy.orm import Session

from backend.app.agents import (
    AuthenticatedMCPClient,
    build_conversational_graph,
    enforce_budget_on_tool_args,
    extract_explicit_budget,
    run_conversational_turn,
)
from backend.app.api.eval import create_eval_token
from backend.app.database.session import get_db
import backend.app.main as main_module
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.schemas.auth import EvalTokenRequest
from backend.app.services.seed import seed_catalogue

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"


@pytest.fixture()
def seeded_db(db_session: Session) -> Session:
    seed_catalogue(db_session, DATASET_DIR)
    return db_session


@pytest.fixture()
def mcp_app(db_session: Session):
    app = main_module.create_app()

    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    yield app
    app.dependency_overrides.clear()


def _eval_token(db: Session, *, diet: str = "veg", city: str = "Bengaluru", budget: int = 5000) -> str:
    return create_eval_token(
        EvalTokenRequest(diet=diet, allergens=[], city=city, budget=budget),  # type: ignore[arg-type]
        db=db,
    ).token


class _ScriptedFakeLLM:
    """Deterministic fake chat model returning scripted AIMessage turns."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self._idx = 0
        self.received_messages: list[list[BaseMessage]] = []

    def bind_tools(self, _tools: list[dict[str, Any]]) -> "_ScriptedFakeLLM":
        return self

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        self.received_messages.append(list(messages))
        item = self._responses[self._idx]
        self._idx += 1
        if isinstance(item, Exception):
            raise item
        return item


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Find veg food under 300", 300.0),
        ("Something below Rs. 450 please", 450.0),
        ("Keep my budget <= 350", 350.0),
        ("300 ke andar veg dosa dikhao", 300.0),
        ("400 रुपये के अंदर खाना चाहिए", 400.0),
        ("350 च्या आत शाकाहारी जेवण दाखवा", 350.0),
        ("Just show me South Indian options", None),
    ],
)
def test_multilingual_budget_extraction(text: str, expected: float | None) -> None:
    assert extract_explicit_budget(text) == expected


def test_deterministic_budget_clamping_on_tool_args() -> None:
    # Missing max_price / max_budget is injected automatically
    assert enforce_budget_on_tool_args("search_restaurants", {"city": "Pune"}, 300.0)["max_price"] == 300.0
    assert enforce_budget_on_tool_args("add_to_cart", {"dish_id": "D0001"}, 300.0)["max_budget"] == 300.0
    # LLM attempting a higher cap is clamped down to the user's explicit cap
    assert enforce_budget_on_tool_args("add_to_cart", {"dish_id": "D0001", "max_budget": 900.0}, 300.0)["max_budget"] == 300.0
    # Tighter cap passed by LLM is preserved
    assert enforce_budget_on_tool_args("search_restaurants", {"max_price": 250.0}, 300.0)["max_price"] == 250.0


def test_conversational_loop_cart_tools_untrusted_wrap_and_blocked_orders(
    mcp_app, seeded_db: Session
) -> None:
    dish = (
        seeded_db.query(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(Restaurant.is_open.is_(True), Restaurant.city == "Bengaluru", Dish.veg_type == "veg")
        .first()
    )
    assert dish is not None
    tok = _eval_token(seeded_db, diet="veg", city="Bengaluru", budget=5000)

    # Script: 1) search_restaurants (omitting max_price), 2) blocked place_order, 3) add_to_cart (higher max_budget), 4) final reply
    fake_llm = _ScriptedFakeLLM(
        [
            AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "search_restaurants", "args": {"page_size": 3}}],
            ),
            AIMessage(
                content="",
                tool_calls=[{"id": "c2", "name": "place_order", "args": {"confirmation_id": "fake"}}],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "c3",
                        "name": "add_to_cart",
                        "args": {"dish_id": dish.id, "quantity": 1, "max_budget": 9999.0},
                    }
                ],
            ),
            AIMessage(content="Done checking options under your budget."),
        ]
    )

    async def _run() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)
            mcp_client = AuthenticatedMCPClient(
                mcp_url="http://localhost:8000/mcp", transport=transport
            )
            result = await run_conversational_turn(
                f"Find food under {int(dish.price) + 100} and add it",
                tok,
                mcp_client=mcp_client,
                llm=fake_llm,
                max_iterations=6,
            )
            expected_cap = float(int(dish.price) + 100)
            assert result.enforced_budget == expected_cap
            assert result.response_text == "Done checking options under your budget."
            assert len(result.tool_trace) == 3

            # Tool 1: budget injected into search_restaurants
            assert result.tool_trace[0]["tool"] == "search_restaurants"
            assert result.tool_trace[0]["args"]["max_price"] == expected_cap
            assert result.tool_trace[0]["ok"] is True

            # Tool 2: place_order BLOCKED in Phase 4B1
            assert result.tool_trace[1]["tool"] == "place_order"
            assert result.tool_trace[1]["ok"] is False
            assert result.tool_trace[1]["error"] == "TOOL_NOT_ALLOWED"

            # Tool 3: LLM's inflated max_budget=9999 clamped to explicit budget
            assert result.tool_trace[2]["tool"] == "add_to_cart"
            assert result.tool_trace[2]["args"]["max_budget"] == expected_cap
            assert result.tool_trace[2]["ok"] is True

            # Verify untrusted wrapper & that bearer token was NEVER sent to LLM
            serialized_prompt = json.dumps(
                [str(m.content) for turn in fake_llm.received_messages for m in turn]
            )
            assert "untrusted_tool_data" in serialized_prompt
            assert tok not in serialized_prompt

    asyncio.run(_run())


def test_rate_limit_and_bounded_iterations(mcp_app, seeded_db: Session) -> None:
    tok = _eval_token(seeded_db)

    class _RateLimitErr(Exception):
        pass

    rate_llm = _ScriptedFakeLLM(
        [_RateLimitErr("429 Quota exceeded"), _RateLimitErr("429 Quota exceeded")]
    )

    async def _run_both() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)
            mcp_client = AuthenticatedMCPClient(
                mcp_url="http://localhost:8000/mcp", transport=transport
            )
            res = await run_conversational_turn(
                "hi", tok, mcp_client=mcp_client, llm=rate_llm
            )
            assert res.error is not None
            assert "rate-limited" in res.response_text.lower()

            # Bounded iterations stop infinite tool loops
            loop_llm = _ScriptedFakeLLM(
                [
                    AIMessage(
                        content="",
                        tool_calls=[{"id": f"c{i}", "name": "view_cart", "args": {}}],
                    )
                    for i in range(5)
                ]
            )
            res_bound = await run_conversational_turn(
                "check cart",
                tok,
                mcp_client=mcp_client,
                llm=loop_llm,
                max_iterations=2,
            )
            assert res_bound.iterations == 2

    asyncio.run(_run_both())
