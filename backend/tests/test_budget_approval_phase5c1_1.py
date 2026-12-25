"""Comprehensive tests for Phase 5C1.1: interactive budget approval & guardrails."""

from decimal import Decimal

from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.order import Order


def _auth_headers(client, *, city="Pune", diet="veg", allergens=None, budget=500):
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": list(allergens or []),
            "city": city,
            "budget": budget,
        },
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _seed_catalogue(db_session):
    rest = Restaurant(
        id="R_BGT",
        name="Saffron Courtyard",
        city="Pune",
        cuisine="North Indian",
        description="Authentic North Indian food",
        lat=Decimal("18.5116"),
        lng=Decimal("73.8745"),
        rating=Decimal("4.60"),
        open_hours="09:00-23:00",
        is_open=True,
        price_band=2,
    )
    jeera = Dish(
        id="D_JEERA",
        restaurant_id="R_BGT",
        name="Jeera Rice",
        veg_type="veg",
        jain_friendly=False,
        spice_level=1,
        allergens=["dairy"],
        price=Decimal("286.00"),
        prep_minutes=15,
        rating=Decimal("4.50"),
    )
    peanut_curry = Dish(
        id="D_PEANUT",
        restaurant_id="R_BGT",
        name="Peanut Curry",
        veg_type="veg",
        jain_friendly=False,
        spice_level=3,
        allergens=["peanut"],
        price=Decimal("200.00"),
        prep_minutes=18,
        rating=Decimal("4.20"),
    )
    platter = Dish(
        id="D_PLATTER",
        restaurant_id="R_BGT",
        name="Royal Feast Platter",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=Decimal("2100.00"),
        prep_minutes=25,
        rating=Decimal("4.80"),
    )
    db_session.add_all([rest, jeera, peanut_curry, platter])
    db_session.commit()


def test_default_budget_exceeded_approval_reset_on_increase_and_no_auto_order(client, db_session):
    _seed_catalogue(db_session)
    hdr = _auth_headers(client, city="Pune", diet="veg", budget=500)

    # 1. Add 1 Jeera Rice (Rs 286) -> within Rs 500 budget
    r1 = client.post("/api/cart/items", json={"dish_id": "D_JEERA", "quantity": 1}, headers=hdr)
    assert r1.status_code == 200
    c1 = r1.json()
    assert c1["budget"]["budget_compliant"] is True
    assert c1["budget"]["requires_budget_override_approval"] is False

    # 2. Update to 2 Jeera Rice (Rs 572) -> exceeds default Rs 500 budget
    r2 = client.patch("/api/cart/items/D_JEERA", json={"quantity": 2}, headers=hdr)
    assert r2.status_code == 200
    c2 = r2.json()
    assert Decimal(str(c2["total"])) == Decimal("572.00")
    assert c2["budget"]["budget_compliant"] is False
    assert c2["budget"]["requires_budget_override_approval"] is True

    # 3. Tampered approved_total rejected
    bad_amt = client.post(
        "/api/cart/budget-approval",
        json={
            "cart_id": c2["cart_id"],
            "cart_version": c2["cart_version"],
            "approved_total": 500.00,
        },
        headers=hdr,
    )
    assert bad_amt.status_code == 409
    assert bad_amt.json()["detail"]["error_code"] == "BUDGET_AMOUNT_MISMATCH"

    # 4. Approve exact Rs 572
    ok_app = client.post(
        "/api/cart/budget-approval",
        json={
            "cart_id": c2["cart_id"],
            "cart_version": c2["cart_version"],
            "approved_total": 572.00,
        },
        headers=hdr,
    )
    assert ok_app.status_code == 200
    c3 = ok_app.json()
    assert c3["budget"]["budget_override_approved"] is True
    assert c3["budget"]["budget_compliant"] is True
    assert c3["cart_version"] > c2["cart_version"]

    # 5. Stale approval with previous cart_version rejected
    stale = client.post(
        "/api/cart/budget-approval",
        json={
            "cart_id": c2["cart_id"],
            "cart_version": c2["cart_version"],
            "approved_total": 572.00,
        },
        headers=hdr,
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["error_code"] == "STALE_CART_VERSION"

    # 6. Saved profile budget remains UNCHANGED at Rs 500
    prof = client.get("/api/profile", headers=hdr).json()
    assert Decimal(str(prof["default_budget"])) == Decimal("500.00")

    # 7. No automatic order placement occurred
    assert db_session.query(Order).count() == 0

    # 8. Further quantity increase to 3 (Rs 858) resets approval and requires fresh approval
    r4 = client.patch("/api/cart/items/D_JEERA", json={"quantity": 3}, headers=hdr)
    assert r4.status_code == 200
    c4 = r4.json()
    assert Decimal(str(c4["total"])) == Decimal("858.00")
    assert c4["budget"]["budget_override_approved"] is False
    assert c4["budget"]["requires_budget_override_approval"] is True


def test_explicit_budget_staged_approval_isolation_allergens_and_high_value(client, db_session):
    _seed_catalogue(db_session)
    hdr_a = _auth_headers(client, city="Pune", diet="veg", allergens=["peanut"], budget=500)
    hdr_b = _auth_headers(client, city="Pune", diet="veg", budget=500)

    # 1. Add 1 Jeera Rice with explicit hard budget Rs 500
    r1 = client.post(
        "/api/cart/items",
        json={"dish_id": "D_JEERA", "quantity": 1, "max_budget": 500},
        headers=hdr_a,
    )
    assert r1.status_code == 200
    c1 = r1.json()

    # 2. Attempting qty 2 (Rs 572) fails with 422 EXPLICIT_BUDGET_EXCEEDED + authoritative details
    r2 = client.patch("/api/cart/items/D_JEERA", json={"quantity": 2}, headers=hdr_a)
    assert r2.status_code == 422
    detail = r2.json()["detail"]
    assert detail["error_code"] == "EXPLICIT_BUDGET_EXCEEDED"
    assert Decimal(str(detail["details"]["projected_total"])) == Decimal("572.00")
    assert Decimal(str(detail["details"]["explicit_max_budget"])) == Decimal("500.00")

    # 3. Cross-user approval attempt rejected
    cross = client.post(
        "/api/cart/budget-approval",
        json={
            "cart_id": c1["cart_id"],
            "cart_version": c1["cart_version"],
            "approved_total": 572.00,
            "pending_action": {"action": "update_item", "dish_id": "D_JEERA", "quantity": 2},
        },
        headers=hdr_b,
    )
    assert cross.status_code == 409

    # 4. Budget approval CANNOT bypass peanut allergen exclusion
    allergen_try = client.post(
        "/api/cart/budget-approval",
        json={
            "cart_id": c1["cart_id"],
            "cart_version": c1["cart_version"],
            "approved_total": 486.00,
            "pending_action": {"action": "add_item", "dish_id": "D_PEANUT", "quantity": 1},
        },
        headers=hdr_a,
    )
    assert allergen_try.status_code == 422
    assert allergen_try.json()["detail"]["error_code"] == "ALLERGEN_VIOLATION"

    # 5. Valid explicit approval applies staged qty=2 atomically & leaves profile budget unchanged
    approved = client.post(
        "/api/cart/budget-approval",
        json={
            "cart_id": c1["cart_id"],
            "cart_version": c1["cart_version"],
            "approved_total": 572.00,
            "pending_action": {"action": "update_item", "dish_id": "D_JEERA", "quantity": 2},
        },
        headers=hdr_a,
    )
    assert approved.status_code == 200
    c_app = approved.json()
    assert c_app["items"][0]["quantity"] == 2
    assert Decimal(str(c_app["total"])) == Decimal("572.00")
    assert c_app["budget"]["budget_override_approved"] is True
    assert Decimal(str(client.get("/api/profile", headers=hdr_a).json()["default_budget"])) == Decimal("500.00")

    # 6. High-value (> Rs 2000) additional confirmation flag still preserved
    hv = client.post(
        "/api/cart/items",
        json={"dish_id": "D_PLATTER", "quantity": 1},
        headers=hdr_b,
    )
    assert hv.status_code == 200
    assert hv.json()["requires_additional_confirmation"] is True


def test_conversation_budget_memory_enforced_and_synced_on_direct_cart_ops(client, db_session):
    """Exact browser scenario: profile budget Rs 1000, chat budget Rs 500, direct dish buttons."""
    from backend.app.agents.memory import (
        ConversationMemory,
        load_conversation_memory,
        save_conversation_memory,
    )

    _seed_catalogue(db_session)
    hdr_a = _auth_headers(client, city="Pune", diet="veg", budget=1000)
    hdr_b = _auth_headers(client, city="Pune", diet="veg", budget=1000)
    uid_a = client.get("/api/profile", headers=hdr_a).json()["user_id"]

    conv_id = client.post(
        "/api/conversations", json={"title": "Budget Rs 500"}, headers=hdr_a
    ).json()["id"]

    # Simulate conversation memory established by chat turn ("under 500")
    save_conversation_memory(
        db_session, uid_a, conv_id, ConversationMemory(explicit_budget=500.0)
    )

    # 1. Cross-user conversation_id rejected
    iso = client.get(f"/api/cart?conversation_id={conv_id}", headers=hdr_b)
    assert iso.status_code == 404

    # 2. Direct button add qty=1 (NO max_budget injected!) -> Rs 286 allowed
    r1 = client.post(
        "/api/cart/items",
        json={"dish_id": "D_JEERA", "quantity": 1, "conversation_id": conv_id},
        headers=hdr_a,
    )
    assert r1.status_code == 200, r1.text
    c1 = r1.json()
    assert Decimal(str(c1["total"])) == Decimal("286.00")

    # 3. Direct button update qty=2 (NO max_budget injected!) -> Rs 572 blocked with 422
    r2 = client.patch(
        "/api/cart/items/D_JEERA",
        json={"quantity": 2, "conversation_id": conv_id},
        headers=hdr_a,
    )
    assert r2.status_code == 422, r2.text
    det = r2.json()["detail"]
    assert det["error_code"] == "EXPLICIT_BUDGET_EXCEEDED"
    assert Decimal(str(det["details"]["projected_total"])) == Decimal("572.00")
    assert Decimal(str(det["details"]["explicit_max_budget"])) == Decimal("500.00")

    # 4. Approve Rs 72 extra -> updates BOTH cart and conversation memory, NOT profile
    app = client.post(
        "/api/cart/budget-approval",
        json={
            "cart_id": c1["cart_id"],
            "cart_version": c1["cart_version"],
            "approved_total": 572.00,
            "conversation_id": conv_id,
            "pending_action": {"action": "update_item", "dish_id": "D_JEERA", "quantity": 2},
        },
        headers=hdr_a,
    )
    assert app.status_code == 200, app.text
    c2 = app.json()
    assert c2["items"][0]["quantity"] == 2
    assert Decimal(str(c2["total"])) == Decimal("572.00")

    # Conversation memory now reflects approved Rs 572 for subsequent AI preview
    mem_after = load_conversation_memory(db_session, uid_a, conv_id)
    assert mem_after.explicit_budget == 572.0

    # Profile default budget remains UNCHANGED at Rs 1000
    prof_after = client.get("/api/profile", headers=hdr_a).json()
    assert Decimal(str(prof_after["default_budget"])) == Decimal("1000.00")

    # 5. Further increase to qty=3 (Rs 858) requires FRESH approval (> 572)
    r3 = client.patch(
        "/api/cart/items/D_JEERA",
        json={"quantity": 3, "conversation_id": conv_id},
        headers=hdr_a,
    )
    assert r3.status_code == 422
    assert r3.json()["detail"]["error_code"] == "EXPLICIT_BUDGET_EXCEEDED"
    assert Decimal(str(r3.json()["detail"]["details"]["explicit_max_budget"])) == Decimal("572.00")


def test_chat_stream_natural_language_budget_applies_to_direct_cart_ops(client, db_session):
    """Exact DevTools repro: POST /api/chat/stream with
    'My maximum total order budget is ₹500. Show me vegetarian restaurants in Pune.'
    followed by direct cart API calls WITHOUT manual memory population or max_budget.
    Tests BOTH profile_budget=None and profile_budget=1000.
    """
    import uuid
    import pytest
    from cryptography.fernet import Fernet
    from langchain_core.messages import AIMessageChunk
    from sqlalchemy.orm import sessionmaker

    from backend.app.agents.db_confirmation_store import DatabasePendingConfirmationStore
    from backend.app.agents.mcp_client import DiscoveredMCPTool

    class _NoopSearchMCP:
        async def discover_tools(self, _token: str):
            return [
                DiscoveredMCPTool(
                    name="search_restaurants",
                    description="Search restaurants",
                    input_schema={"type": "object", "properties": {}},
                    output_schema=None,
                )
            ]

        async def call_tool(self, _token: str, tool_name: str, _args: dict):
            return {"items": [], "total": 0, "page": 1, "page_size": 10, "total_pages": 0}

    class _OneTurnLLM:
        def bind_tools(self, _schemas):
            return self

        async def astream(self, _messages):
            yield AIMessageChunk(content="Here are vegetarian restaurants in Pune.")

    _seed_catalogue(db_session)
    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    enc_key = Fernet.generate_key().decode("utf-8")

    for profile_budget in (None, 1000):
        resp_tok = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Pune", "budget": profile_budget},
        )
        assert resp_tok.status_code == 200
        hdr = {"Authorization": f"Bearer {resp_tok.json()['token']}"}

        conv_id = client.post(
            "/api/conversations",
            json={"title": f"NL Budget {profile_budget}"},
            headers=hdr,
        ).json()["id"]

        client.app.state.chat_mcp_client = _NoopSearchMCP()
        client.app.state.chat_confirmation_store = DatabasePendingConfirmationStore(
            sf, enc_key, jwt_secret="jwt-secret-different"
        )
        client.app.state.chat_db_factory = sf
        client.app.state.chat_llm = _OneTurnLLM()

        try:
            # 1. Genuine POST /api/chat/stream with exact user phrasing
            stream_resp = client.post(
                "/api/chat/stream",
                json={
                    "conversation_id": conv_id,
                    "message": "My maximum total order budget is ₹500. Show me vegetarian restaurants in Pune.",
                    "client_request_id": f"req-nl-{uuid.uuid4().hex}",
                },
                headers=hdr,
            )
            assert stream_resp.status_code == 200, stream_resp.text

            # 2. Direct GET /api/cart?conversation_id=... must surface explicit_max_budget = 500.00
            cart_view = client.get(f"/api/cart?conversation_id={conv_id}", headers=hdr)
            assert cart_view.status_code == 200
            b = cart_view.json()["budget"]
            assert Decimal(str(b["explicit_max_budget"])) == Decimal("500.00"), b
            assert Decimal(str(b["applicable_budget"])) == Decimal("500.00"), b
            assert b["budget_source"] == "explicit", b

            # 3. Direct POST /api/cart/items (NO max_budget injected!) qty=1 -> Rs 286 allowed
            add_ok = client.post(
                "/api/cart/items",
                json={"dish_id": "D_JEERA", "quantity": 1, "conversation_id": conv_id},
                headers=hdr,
            )
            assert add_ok.status_code == 200, add_ok.text
            assert Decimal(str(add_ok.json()["budget"]["explicit_max_budget"])) == Decimal("500.00")

            # 4. Direct PATCH /api/cart/items/D_JEERA (NO max_budget injected!) qty=2 -> Rs 572 blocked!
            patch_blk = client.patch(
                "/api/cart/items/D_JEERA",
                json={"quantity": 2, "conversation_id": conv_id},
                headers=hdr,
            )
            assert patch_blk.status_code == 422, patch_blk.text
            det = patch_blk.json()["detail"]
            assert det["error_code"] == "EXPLICIT_BUDGET_EXCEEDED"
            assert Decimal(str(det["details"]["projected_total"])) == Decimal("572.00")
            assert Decimal(str(det["details"]["explicit_max_budget"])) == Decimal("500.00")
        finally:
            for attr in ("chat_mcp_client", "chat_llm", "chat_confirmation_store", "chat_db_factory"):
                if hasattr(client.app.state, attr):
                    delattr(client.app.state, attr)
