"""Regression tests for conversational budget approval (voice & typed ordering)."""

from decimal import Decimal
from types import SimpleNamespace
import pytest

from langchain_core.messages import AIMessage
from sqlalchemy.orm import sessionmaker

from backend.app.agents.confirmation import PendingConfirmationStore, classify_confirmation_reply
from backend.app.agents.mcp_client import MCPClientError
from backend.app.agents.memory import load_conversation_memory, save_conversation_memory
from backend.app.agents.order_agent import run_order_agent_turn
from backend.app.models.catalogue import Dish, Restaurant


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("Haan bhai, kar do.", "approve"),
        ("haan kar do", "approve"),
        ("Ho, kara.", "approve"),
        ("हो, करा", "approve"),
        ("Yes, approve it.", "approve"),
        ("approve extra", "approve"),
        ("nahi mat karo", "reject"),
        ("nako", "reject"),
        ("cancel", "reject"),
        ("Haan bhai, kar do?", "ambiguous"),
        ("yes but change quantity", "ambiguous"),
    ],
)
def test_verbal_budget_approval_phrases(phrase, expected):
    assert classify_confirmation_reply(phrase) == expected


class _FakeMCP:
    def __init__(self):
        self.calls = []

    async def discover_tools(self, _token):
        return [
            SimpleNamespace(
                name="add_to_cart",
                description="Add dish",
                input_schema={"type": "object", "properties": {}},
            ),
            SimpleNamespace(
                name="clear_cart",
                description="Clear cart",
                input_schema={"type": "object", "properties": {}},
            ),
        ]

    async def call_tool(self, _token, name, args):
        self.calls.append((name, dict(args)))
        if name == "add_to_cart":
            raise MCPClientError(
                "EXPLICIT_BUDGET_EXCEEDED: Projected cart total (Rs 1360.00) exceeds explicit max_budget (Rs 500.00)."
            )
        return {}


class _FakeLLM:
    def __init__(self, responses):
        self._responses = list(responses)

    def bind_tools(self, _tools):
        return self

    async def ainvoke(self, _messages):
        return self._responses.pop(0)


@pytest.mark.anyio
async def test_conversational_budget_approval_5_masala_dosas(client, db_session):
    rest = Restaurant(
        id="R_DOSA",
        name="Udupi House",
        city="Pune",
        cuisine="South Indian",
        description="Authentic dosas",
        lat=Decimal("18.5116"),
        lng=Decimal("73.8745"),
        rating=Decimal("4.70"),
        open_hours="08:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish = Dish(
        id="D_DOSA_5",
        restaurant_id="R_DOSA",
        name="Masala Dosa",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=Decimal("272.00"),  # 5 * 272 = 1360.00
        prep_minutes=15,
        rating=Decimal("4.80"),
    )
    db_session.add_all([rest, dish])
    db_session.commit()

    auth = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 500},
    ).json()
    token = auth["token"]
    hdr = {"Authorization": f"Bearer {token}"}
    user_id = client.get("/api/profile", headers=hdr).json()["user_id"]

    conv_id = client.post(
        "/api/conversations", json={"title": "Voice Budget Test"}, headers=hdr
    ).json()["id"]

    # Persist initial explicit budget of Rs 500 in conversation memory
    mem = load_conversation_memory(db_session, user_id, conv_id)
    mem.explicit_budget = 500.0
    save_conversation_memory(db_session, user_id, conv_id, mem)

    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    store = PendingConfirmationStore()
    mcp = _FakeMCP()
    events = []

    async def capture(ev_type, payload):
        events.append((ev_type, payload))

    # Turn 1: User asks for 5 Masala Dosas (Rs 1360) with Rs 500 budget
    llm1 = _FakeLLM(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc1",
                        "name": "add_to_cart",
                        "args": {"dish_id": "D_DOSA_5", "restaurant_id": "R_DOSA", "quantity": 5},
                    }
                ],
            ),
            AIMessage(
                content="Adding 5 Masala Dosas brings the total to ₹1,360 (₹860 over your ₹500 budget). Should I approve the extra amount?"
            ),
        ]
    )
    res1 = await run_order_agent_turn(
        user_id=user_id,
        conversation_id=conv_id,
        bearer_token=token,
        user_message="Order 5 Masala Dosas under 500",
        mcp_client=mcp,
        llm=llm1,
        confirmation_store=store,
        db_session_factory=sf,
        persist_conversation=True,
        on_event=capture,
    )
    assert res1.status == "ok"
    assert not any(c[0] == "clear_cart" for c in mcp.calls)

    # budget_approval_required SSE event MUST be emitted with authoritative amounts
    approval_events = [p for t, p in events if t == "budget_approval_required"]
    assert len(approval_events) == 1
    ev = approval_events[0]
    assert ev["projected_total"] == 1360.0
    assert ev["budget_limit"] == 500.0
    assert ev["extra_amount"] == 860.0
    assert ev["quantity"] == 5

    # Turn 2: User verbally approves ("Haan bhai, kar do.") -> applies EXACTLY ONCE, raises conv budget only!
    events.clear()
    res2 = await run_order_agent_turn(
        user_id=user_id,
        conversation_id=conv_id,
        bearer_token=token,
        user_message="Haan bhai, kar do.",
        mcp_client=mcp,
        llm=_FakeLLM([]),
        confirmation_store=store,
        db_session_factory=sf,
        persist_conversation=True,
        on_event=capture,
    )
    assert res2.status == "ok"
    assert res2.order is None  # NEVER places an order automatically!
    assert "₹1360" in res2.response_text
    assert any(t == "cart_updated" for t, _ in events)

    # Cart contains exactly 5 Masala Dosas totaling Rs 1360
    cart = client.get(f"/api/cart?conversation_id={conv_id}", headers=hdr).json()
    assert len(cart["items"]) == 1
    assert cart["items"][0]["dish_id"] == "D_DOSA_5"
    assert cart["items"][0]["quantity"] == 5
    assert Decimal(cart["total"]) == Decimal("1360.00")

    # Saved profile budget remains UNCHANGED at Rs 500!
    prof = client.get("/api/profile", headers=hdr).json()
    assert Decimal(prof["default_budget"]) == Decimal("500.00")

    # Conversation memory explicit budget updated to 1360 and pending approval cleared
    db_session.expire_all()
    mem_after = load_conversation_memory(db_session, user_id, conv_id)
    assert mem_after.explicit_budget == 1360.0
    assert mem_after.pending_budget_approval is None
