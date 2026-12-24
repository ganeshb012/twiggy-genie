"""Automated tests for Phase 4C2: Multi-turn memory, references & personalized preferences."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from cryptography.fernet import Fernet
from langchain_core.messages import AIMessage
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.agents.db_confirmation_store import DatabasePendingConfirmationStore
from backend.app.agents.mcp_client import DiscoveredMCPTool
from backend.app.agents.memory import (
    ConversationMemory,
    load_conversation_memory,
    save_conversation_memory,
    update_memory_from_tool_result,
    update_memory_from_user_message,
)
from backend.app.agents.order_agent import run_order_agent_turn
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.order import Order, OrderItem
from backend.app.services.conversation import create_conversation, load_bounded_history
from backend.app.services.preferences import (
    build_repeat_order_context,
    build_user_preference_summary,
)


def _new_user_token(client, *, city="Pune", diet="veg", allergens=None, budget=500):
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert prof.status_code == 200
    return token, prof.json()["user_id"]


def test_multilingual_references_budget_and_spice_retention():
    mem = ConversationMemory()
    # Turn 1: explicit budget + allergen + diet
    h1 = update_memory_from_user_message(mem, "Show veg peanut-free food under 400")
    assert mem.explicit_budget == 400.0
    assert mem.diet == "veg"
    assert "peanut" in mem.exclude_allergens

    # Simulate verified MCP get_menu output
    update_memory_from_tool_result(
        mem,
        "get_menu",
        {
            "restaurant_id": "R001",
            "items": [
                {"dish_id": "D0001", "name": "Masala Dosa", "price": "180.00", "veg_type": "veg", "spice_level": 3},
                {"dish_id": "D0002", "name": "Idli Sambhar", "price": "120.00", "veg_type": "veg", "spice_level": 2},
            ],
        },
    )

    # Turn 2: ordinal reference in English ("second one")
    h2 = update_memory_from_user_message(mem, "Add the second one please")
    assert h2["resolved_menu_item"]["dish_id"] == "D0002"
    assert mem.explicit_budget == 400.0  # retained!

    # Turn 3: ordinal reference in Hinglish ("doosra")
    h3 = update_memory_from_user_message(mem, "doosra wala dikhao")
    assert h3["resolved_menu_item"]["dish_id"] == "D0002"

    # Turn 4: ordinal reference in Marathi ("दुसरा")
    h4 = update_memory_from_user_message(mem, "दुसरा जोडा")
    assert h4["resolved_menu_item"]["dish_id"] == "D0002"

    # Turn 5: "make it two" resolves against last_referenced_dish
    h5 = update_memory_from_user_message(mem, "make it two")
    assert h5["requested_quantity"] == 2
    assert h5["target_dish"]["dish_id"] == "D0002"

    # Turn 6: "less spicy" tightens max_spice below dish spice=2
    h6 = update_memory_from_user_message(mem, "kam teekha option dikhao")
    assert h6["less_spicy"] is True
    assert mem.max_spice == 1

    # Turn 7: mentioning a higher number WITHOUT explicit relax does NOT silently raise hard budget
    update_memory_from_user_message(mem, "maybe something under 900?")
    assert mem.explicit_budget == 400.0

    # Turn 8: explicit raise updates budget
    update_memory_from_user_message(mem, "raise my budget to 750")
    assert mem.explicit_budget == 750.0
    # Allergen exclusion is NEVER dropped
    assert "peanut" in mem.exclude_allergens

    # Turn 9: repeat order cue in Hindi
    h9 = update_memory_from_user_message(mem, "पिछला ऑर्डर दोहराओ")
    assert h9["repeat_last_order"] is True


def test_ambiguous_quantity_target_flagged():
    mem = ConversationMemory()
    update_memory_from_tool_result(
        mem,
        "view_cart",
        {
            "restaurant_id": "R001",
            "items": [
                {"dish_id": "D0001", "dish_name": "Dosa", "quantity": 1, "unit_price": "180.00"},
                {"dish_id": "D0002", "dish_name": "Idli", "quantity": 1, "unit_price": "120.00"},
            ],
        },
    )
    hints = update_memory_from_user_message(mem, "make it two")
    assert hints.get("ambiguous_target") is True


def test_memory_persistence_restart_isolation_and_preferences(client, db_session):
    _tok_a, uid_a = _new_user_token(client, city="Pune", diet="veg", allergens=["peanut"], budget=600)
    _tok_b, uid_b = _new_user_token(client, city="Pune", diet="nonveg", budget=900)

    conv_a = create_conversation(db_session, uid_a, title="Memory Test")
    conv_b = create_conversation(db_session, uid_b, title="Other User")

    mem = ConversationMemory(
        explicit_budget=350.0,
        diet="veg",
        exclude_allergens=["peanut", "dairy"],
        max_spice=2,
    )
    save_conversation_memory(db_session, uid_a, conv_a.id, mem)

    # Restart recovery: fresh load retrieves exact persisted constraints
    recovered = load_conversation_memory(db_session, uid_a, conv_a.id)
    assert recovered.explicit_budget == 350.0
    assert recovered.exclude_allergens == ["peanut", "dairy"]
    assert recovered.max_spice == 2

    # Memory snapshots do NOT pollute user/assistant history for LLM
    assert load_bounded_history(db_session, uid_a, conv_a.id) == []

    # Cross-user isolation: user B cannot load user A's conversation memory
    with pytest.raises(LookupError):
        load_conversation_memory(db_session, uid_b, conv_a.id)

    # Seed a restaurant + dish + verified order for user A
    rest = Restaurant(
        id="R901",
        name="Dosa Corner",
        city="Pune",
        cuisine="South Indian",
        description="Safe test restaurant",
        lat=Decimal("18.520400"),
        lng=Decimal("73.856700"),
        rating=Decimal("4.50"),
        open_hours="09:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish = Dish(
        id="D9001",
        restaurant_id="R901",
        name="Masala Dosa",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=Decimal("180.00"),
        prep_minutes=15,
        rating=Decimal("4.60"),
    )
    db_session.add_all([rest, dish])
    db_session.flush()
    now = datetime.now(timezone.utc)
    order_ok = Order(
        id=str(uuid.uuid4()),
        user_id=uid_a,
        restaurant_id=rest.id,
        status="DELIVERED",
        subtotal=dish.price,
        delivery_fee=Decimal("0.00"),
        tax=Decimal("0.00"),
        total=dish.price,
        delivery_city="Pune",
        delivery_address="Pune Center",
        delivery_lat=Decimal("18.520400"),
        delivery_lng=Decimal("73.856700"),
        estimated_eta_minutes=25,
        status_updated_at=now,
        created_at=now,
    )
    order_cancelled = Order(
        id=str(uuid.uuid4()),
        user_id=uid_a,
        restaurant_id=rest.id,
        status="CANCELLED",
        subtotal=dish.price,
        delivery_fee=Decimal("0.00"),
        tax=Decimal("0.00"),
        total=dish.price,
        delivery_city="Pune",
        delivery_address="Pune Center",
        delivery_lat=Decimal("18.520400"),
        delivery_lng=Decimal("73.856700"),
        estimated_eta_minutes=25,
        status_updated_at=now + timedelta(seconds=10),
        created_at=now + timedelta(seconds=10),
    )
    db_session.add_all([order_ok, order_cancelled])
    db_session.flush()
    db_session.add(
        OrderItem(
            order_id=order_ok.id,
            dish_id=dish.id,
            dish_name_snapshot=dish.name,
            quantity=2,
            unit_price=dish.price,
            line_total=dish.price * 2,
        )
    )
    db_session.commit()

    # User A preference summary includes delivered order, excludes cancelled, keeps allergy safety note
    pref_a = build_user_preference_summary(db_session, uid_a)
    assert pref_a["profile_constraints"]["allergens"] == ["peanut"]
    assert pref_a["inferred_preferences"]["past_order_count"] == 1
    assert rest.cuisine in pref_a["inferred_preferences"]["top_cuisines"]
    assert "NEVER inferred" in pref_a["safety_note"]

    # Repeat-order context returns the delivered order (ignores newer cancelled order)
    rep_a = build_repeat_order_context(db_session, uid_a)
    assert rep_a is not None
    assert rep_a["order_id"] == order_ok.id
    assert rep_a["items"][0]["dish_id"] == dish.id

    # User B sees zero orders and none of user A's preferences
    pref_b = build_user_preference_summary(db_session, uid_b)
    assert pref_b["inferred_preferences"]["past_order_count"] == 0
    assert build_repeat_order_context(db_session, uid_b) is None


def test_agent_enforces_retained_budget_allergens_and_spice_across_turns(client, db_session):
    session_factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    tok, uid = _new_user_token(client, city="Pune", diet="veg", budget=800)
    conv = create_conversation(db_session, uid, title="Multi-turn Enforcement")
    enc_key = Fernet.generate_key().decode("utf-8")
    store = DatabasePendingConfirmationStore(
        session_factory, enc_key, jwt_secret="jwt-secret-different"
    )

    captured_calls: list[tuple[str, dict]] = []

    class _CapturingMCP:
        async def discover_tools(self, _token: str):
            return [
                DiscoveredMCPTool(
                    name="search_restaurants",
                    description="Search",
                    input_schema={"type": "object", "properties": {}},
                    output_schema=None,
                )
            ]

        async def call_tool(self, _token: str, tool_name: str, args: dict):
            captured_calls.append((tool_name, dict(args)))
            return {"items": [{"id": "R001", "name": "Test Rest", "cuisine": "South Indian"}]}

    class _ScriptedLLM:
        def __init__(self, responses):
            self._responses = list(responses)

        def bind_tools(self, _schemas):
            return self

        async def ainvoke(self, _messages):
            return self._responses.pop(0)

    mcp = _CapturingMCP()

    async def _run():
        # Turn 1: user sets hard budget 300, dairy-free, less spicy
        await run_order_agent_turn(
            "Find dairy-free food under 300 and less spicy",
            user_id=uid,
            conversation_id=conv.id,
            bearer_token=tok,
            confirmation_store=store,
            mcp_client=mcp,
            llm=_ScriptedLLM(
                [
                    AIMessage(content="", tool_calls=[{"id": "s1", "name": "search_restaurants", "args": {"max_price": 600}}]),
                    AIMessage(content="Found Test Rest."),
                ]
            ),
            db_session_factory=session_factory,
            persist_conversation=True,
        )
        # Turn 2: follow-up omits budget/allergens/spice — retained memory MUST enforce them!
        await run_order_agent_turn(
            "Show me more options",
            user_id=uid,
            conversation_id=conv.id,
            bearer_token=tok,
            confirmation_store=store,
            mcp_client=mcp,
            llm=_ScriptedLLM(
                [
                    AIMessage(content="", tool_calls=[{"id": "s2", "name": "search_restaurants", "args": {"max_price": 999}}]),
                    AIMessage(content="Here are more safe options."),
                ]
            ),
            db_session_factory=session_factory,
            persist_conversation=True,
        )

    asyncio.run(_run())
    assert len(captured_calls) == 2
    for _name, args in captured_calls:
        assert args["max_price"] == 300.0
        assert "dairy" in args["exclude_allergens"]
        assert args["max_spice"] == 2
