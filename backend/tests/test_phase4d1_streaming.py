"""Automated tests for Phase 4D1: SSE streaming chat, tool events & live cart updates."""

from datetime import datetime, timedelta, timezone
import json
import uuid

from cryptography.fernet import Fernet
from langchain_core.messages import AIMessage, AIMessageChunk
from sqlalchemy.orm import sessionmaker

from backend.app.agents.db_confirmation_store import DatabasePendingConfirmationStore
from backend.app.agents.mcp_client import DiscoveredMCPTool


def _new_user_token(client, *, city="Pune", diet="veg", budget=500):
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert prof.status_code == 200
    return token, prof.json()["user_id"]


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = None
        ev_data = None
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                ev_data = json.loads(line.split(":", 1)[1].strip())
        if ev_name is not None and ev_data is not None:
            events.append((ev_name, ev_data))
    return events


class _FakeStreamingMCP:
    def __init__(self, *, secret_conf_token: str = "raw_sse_secret_never_leak"):
        self.secret_conf_token = secret_conf_token
        self.place_calls = 0

    async def discover_tools(self, _token: str):
        return [
            DiscoveredMCPTool(
                name="add_to_cart",
                description="Add to cart",
                input_schema={"type": "object", "properties": {}},
                output_schema=None,
            ),
            DiscoveredMCPTool(
                name="preview_order",
                description="Preview order",
                input_schema={"type": "object", "properties": {}},
                output_schema=None,
            ),
            DiscoveredMCPTool(
                name="place_order",
                description="Place order",
                input_schema={"type": "object", "properties": {}},
                output_schema=None,
            ),
        ]

    async def call_tool(self, _token: str, tool_name: str, _args: dict):
        if tool_name == "add_to_cart":
            return {
                "cart_id": "cart-sse-1",
                "cart_version": 1,
                "restaurant_id": "R001",
                "items": [{"dish_id": "D0001", "dish_name": "Dosa", "quantity": 1, "unit_price": "150.00"}],
                "total": "150.00",
            }
        if tool_name == "preview_order":
            return {
                "confirmation_id": self.secret_conf_token,
                "confirmation_stage": "initial",
                "cart_id": "cart-sse-1",
                "cart_version": 1,
                "restaurant_id": "R001",
                "restaurant_name": "Spice Hub",
                "items": [{"dish_id": "D0001", "dish_name": "Dosa", "quantity": 1, "unit_price": "150.00", "line_total": "150.00"}],
                "subtotal": "150.00",
                "delivery_fee": "0.00",
                "tax": "0.00",
                "total": "150.00",
                "estimated_eta_minutes": 20,
                "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
                "requires_budget_approval": False,
                "requires_additional_confirmation": False,
            }
        if tool_name == "place_order":
            self.place_calls += 1
            return {
                "order_placed": True,
                "order": {
                    "order_id": "ORD-SSE-1",
                    "status": "PLACED",
                    "total": "150.00",
                    "estimated_eta_minutes": 20,
                },
            }
        raise AssertionError(f"Unexpected tool: {tool_name}")


class _StreamingScriptedLLM:
    def __init__(self, turns):
        self._turns = list(turns)

    def bind_tools(self, _schemas):
        return self

    async def astream(self, _messages):
        step = self._turns.pop(0)
        for chunk in step:
            yield chunk


def test_sse_streaming_events_cart_confirmation_idempotency_and_redaction(client, db_session):
    tok_a, _uid_a = _new_user_token(client)
    tok_b, _uid_b = _new_user_token(client)
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    conv_id = client.post("/api/conversations", json={"title": "SSE Chat"}, headers=hdr_a).json()["id"]

    # Auth required
    r_unauth = client.post(
        "/api/chat/stream",
        json={"conversation_id": conv_id, "message": "hi", "client_request_id": f"req-{uuid.uuid4().hex}"},
    )
    assert r_unauth.status_code == 401

    # Cross-user isolation
    r_iso = client.post(
        "/api/chat/stream",
        json={"conversation_id": conv_id, "message": "hi", "client_request_id": f"req-{uuid.uuid4().hex}"},
        headers=hdr_b,
    )
    assert r_iso.status_code == 404

    # Wire fakes into app.state for isolated SSE testing
    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    enc_key = Fernet.generate_key().decode("utf-8")
    store = DatabasePendingConfirmationStore(sf, enc_key, jwt_secret="jwt-secret-different")
    mcp = _FakeStreamingMCP(secret_conf_token="raw_sse_secret_never_leak")

    client.app.state.chat_mcp_client = mcp
    client.app.state.chat_confirmation_store = store
    client.app.state.chat_db_factory = sf
    client.app.state.chat_llm = _StreamingScriptedLLM(
        [
            [AIMessageChunk(content="", tool_calls=[{"id": "c1", "name": "add_to_cart", "args": {"dish_id": "D0001"}}])],
            [AIMessageChunk(content="Added "), AIMessageChunk(content="Dosa to cart!")],
        ]
    )

    try:
        # Turn 1: incremental streaming + tool_started/completed + cart_updated
        req1_id = f"req-{uuid.uuid4().hex}"
        r1 = client.post(
            "/api/chat/stream",
            json={"conversation_id": conv_id, "message": "add dosa", "client_request_id": req1_id},
            headers=hdr_a,
        )
        assert r1.status_code == 200
        assert "text/event-stream" in r1.headers["content-type"]
        assert tok_a not in r1.text
        evs1 = _parse_sse(r1.text)
        names1 = [e[0] for e in evs1]
        assert names1[0] == "turn_started"
        assert "tool_started" in names1
        assert "tool_completed" in names1
        assert "cart_updated" in names1
        assert names1.count("text_delta") >= 2  # genuine incremental chunks!
        assert names1[-1] == "done"

        deltas = [d["delta"] for e, d in evs1 if e == "text_delta"]
        assert "".join(deltas) == "Added Dosa to cart!"

        # Duplicate client_request_id rejected cleanly
        r_dup = client.post(
            "/api/chat/stream",
            json={"conversation_id": conv_id, "message": "add dosa", "client_request_id": req1_id},
            headers=hdr_a,
        )
        assert r_dup.status_code == 409
        assert "DUPLICATE_REQUEST" in r_dup.text

        # Turn 2: preview emits confirmation_required WITHOUT leaking confirmation token
        client.app.state.chat_llm = _StreamingScriptedLLM(
            [[AIMessageChunk(content="", tool_calls=[{"id": "p1", "name": "preview_order", "args": {}}])]]
        )
        r2 = client.post(
            "/api/chat/stream",
            json={"conversation_id": conv_id, "message": "preview order", "client_request_id": f"req-{uuid.uuid4().hex}"},
            headers=hdr_a,
        )
        assert r2.status_code == 200
        assert "raw_sse_secret_never_leak" not in r2.text
        assert tok_a not in r2.text
        evs2 = _parse_sse(r2.text)
        assert any(e == "confirmation_required" for e, _ in evs2)
        assert mcp.place_calls == 0  # preview NEVER places order!

        # Turn 3: confirm emits order_placed & done
        r3 = client.post(
            "/api/chat/stream",
            json={"conversation_id": conv_id, "message": "yes confirm", "client_request_id": f"req-{uuid.uuid4().hex}"},
            headers=hdr_a,
        )
        assert r3.status_code == 200
        assert "raw_sse_secret_never_leak" not in r3.text
        evs3 = _parse_sse(r3.text)
        names3 = [e for e, _ in evs3]
        assert "tool_started" in names3
        assert "tool_completed" in names3
        assert "order_placed" in names3
        assert names3[-1] == "done"
        assert mcp.place_calls == 1
    finally:
        for attr in ("chat_mcp_client", "chat_llm", "chat_confirmation_store", "chat_db_factory"):
            if hasattr(client.app.state, attr):
                delattr(client.app.state, attr)


class _FakeCatalogueMCP:
    async def discover_tools(self, _token: str):
        return [
            DiscoveredMCPTool(
                name="search_restaurants",
                description="Search restaurants",
                input_schema={"type": "object", "properties": {}},
                output_schema=None,
            ),
            DiscoveredMCPTool(
                name="get_menu",
                description="Get menu",
                input_schema={"type": "object", "properties": {}},
                output_schema=None,
            ),
        ]

    async def call_tool(self, _token: str, tool_name: str, _args: dict):
        if tool_name == "search_restaurants":
            return {
                "items": [
                    {
                        "id": "R001",
                        "name": "Spice Garden",
                        "city": "Pune",
                        "cuisine": "South Indian",
                        "rating": "4.5",
                        "open_hours": "09:00-22:00",
                        "is_open": True,
                        "is_deliverable": True,
                        "price_band": 2,
                        "distance_km": 2.4,
                        "travel_minutes": 8,
                        "estimated_eta_minutes": 26,
                        "min_matching_price": "180.00",
                        "matching_dish_count": 5,
                        "summary_text": "Open South Indian restaurant",
                    }
                ],
                "total": 1,
                "page": 1,
                "page_size": 10,
                "total_pages": 1,
                "applied_city": "Pune",
                "applied_diet": "veg",
                "applied_excluded_allergens": [],
                "include_closed": False,
            }
        if tool_name == "get_menu":
            return {
                "restaurant": {
                    "id": "R001",
                    "name": "Spice Garden",
                    "city": "Pune",
                    "cuisine": "South Indian",
                    "rating": "4.5",
                    "open_hours": "09:00-22:00",
                    "is_open": True,
                    "is_deliverable": True,
                    "price_band": 2,
                    "distance_km": 2.4,
                    "travel_minutes": 8,
                    "estimated_eta_minutes": 26,
                    "min_matching_price": "180.00",
                    "matching_dish_count": 1,
                    "summary_text": "Open South Indian restaurant",
                },
                "items": [
                    {
                        "id": "D0011",
                        "restaurant_id": "R001",
                        "name": "Masala Dosa",
                        "veg_type": "veg",
                        "jain_friendly": False,
                        "spice_level": 2,
                        "allergens": ["dairy"],
                        "price": "180.00",
                        "prep_minutes": 18,
                        "travel_minutes": 8,
                        "eta_minutes": 26,
                        "rating": "4.6",
                    }
                ],
                "total": 1,
                "page": 1,
                "page_size": 20,
                "total_pages": 1,
                "applied_diet": "veg",
                "applied_excluded_allergens": [],
            }
        raise AssertionError(f"Unexpected tool: {tool_name}")


def test_sse_emits_structured_catalogue_results(client, db_session):
    tok, _uid = _new_user_token(client, city="Pune", diet="veg", budget=500)
    hdr = {"Authorization": f"Bearer {tok}"}
    conv_id = client.post("/api/conversations", json={"title": "Catalogue SSE"}, headers=hdr).json()["id"]

    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    enc_key = Fernet.generate_key().decode("utf-8")
    store = DatabasePendingConfirmationStore(sf, enc_key, jwt_secret="jwt-secret-different")

    client.app.state.chat_mcp_client = _FakeCatalogueMCP()
    client.app.state.chat_confirmation_store = store
    client.app.state.chat_db_factory = sf
    client.app.state.chat_llm = _StreamingScriptedLLM(
        [
            [AIMessageChunk(content="", tool_calls=[{"id": "s1", "name": "search_restaurants", "args": {"city": "Pune"}}])],
            [AIMessageChunk(content="", tool_calls=[{"id": "m1", "name": "get_menu", "args": {"restaurant_id": "R001"}}])],
            [AIMessageChunk(content="Here is Spice Garden and Masala Dosa.")],
        ]
    )

    try:
        resp = client.post(
            "/api/chat/stream",
            json={
                "conversation_id": conv_id,
                "message": "Show veg restaurants in Pune and the menu",
                "client_request_id": f"req-{uuid.uuid4().hex}",
            },
            headers=hdr,
        )
        assert resp.status_code == 200
        assert tok not in resp.text
        evs = _parse_sse(resp.text)
        cat_events = [d for e, d in evs if e == "catalogue_results"]
        assert len(cat_events) == 2
        assert cat_events[0]["tool"] == "search_restaurants"
        assert cat_events[0]["kind"] == "restaurants"
        assert cat_events[0]["data"]["items"][0]["id"] == "R001"
        assert cat_events[1]["tool"] == "get_menu"
        assert cat_events[1]["kind"] == "menu"
        assert cat_events[1]["data"]["items"][0]["id"] == "D0011"
        # Verify sanitized catalogue_results persisted in assistant message metadata
        conv_detail = client.get(f"/api/conversations/{conv_id}", headers=hdr).json()
        assistant_msgs = [m for m in conv_detail["messages"] if m["role"] == "assistant"]
        assert assistant_msgs
        saved_cat = assistant_msgs[-1]["metadata"].get("catalogue_results") or []
        assert len(saved_cat) == 2
        assert saved_cat[0]["kind"] == "restaurants"
        assert saved_cat[1]["kind"] == "menu"
    finally:
        for attr in ("chat_mcp_client", "chat_llm", "chat_confirmation_store", "chat_db_factory"):
            if hasattr(client.app.state, attr):
                delattr(client.app.state, attr)


def test_sse_greeting_fast_path_skips_llm(client, db_session):
    """Pure greetings respond deterministically without LLM latency or fake tool calls."""
    tok, _uid = _new_user_token(client, city="Pune", diet="veg", budget=500)
    hdr = {"Authorization": f"Bearer {tok}"}
    conv_id = client.post("/api/conversations", json={"title": "Greeting"}, headers=hdr).json()["id"]

    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    enc_key = Fernet.generate_key().decode("utf-8")
    client.app.state.chat_confirmation_store = DatabasePendingConfirmationStore(
        sf, enc_key, jwt_secret="jwt-secret-different"
    )
    client.app.state.chat_db_factory = sf

    class _MustNotCallLLM:
        def bind_tools(self, _schemas):
            raise AssertionError("LLM should not be called for pure greeting")

    client.app.state.chat_llm = _MustNotCallLLM()
    try:
        resp = client.post(
            "/api/chat/stream",
            json={
                "conversation_id": conv_id,
                "message": "Hello",
                "client_request_id": f"req-{uuid.uuid4().hex}",
            },
            headers=hdr,
        )
        assert resp.status_code == 200
        evs = _parse_sse(resp.text)
        assert any(e == "text_delta" for e, _ in evs)
        assert not any(e == "tool_started" for e, _ in evs)
        assert evs[-1][0] == "done"
    finally:
        for attr in ("chat_mcp_client", "chat_llm", "chat_confirmation_store", "chat_db_factory"):
            if hasattr(client.app.state, attr):
                delattr(client.app.state, attr)


def test_sse_preserves_whitespace_for_list_content_chunks(client, db_session):
    """Regression test: Gemini streams list-of-dict chunks with leading/trailing spaces."""
    tok, _uid = _new_user_token(client, city="Pune", diet="veg", budget=500)
    hdr = {"Authorization": f"Bearer {tok}"}
    conv_id = client.post("/api/conversations", json={"title": "Whitespace SSE"}, headers=hdr).json()["id"]

    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    enc_key = Fernet.generate_key().decode("utf-8")
    store = DatabasePendingConfirmationStore(sf, enc_key, jwt_secret="jwt-secret-different")

    client.app.state.chat_mcp_client = _FakeCatalogueMCP()
    client.app.state.chat_confirmation_store = store
    client.app.state.chat_db_factory = sf
    client.app.state.chat_llm = _StreamingScriptedLLM(
        [
            [
                AIMessageChunk(content=[{"type": "text", "text": "Here are open vegetarian"}]),
                AIMessageChunk(content=[{"type": "text", "text": " restaurants in Pune"}]),
                AIMessageChunk(content=[{"type": "text", "text": " — Coastal Point 47"}]),
                AIMessageChunk(content=[{"type": "text", "text": " (R047)."}]),
            ]
        ]
    )

    try:
        resp = client.post(
            "/api/chat/stream",
            json={
                "conversation_id": conv_id,
                "message": "Show veg restaurants",
                "client_request_id": f"req-{uuid.uuid4().hex}",
            },
            headers=hdr,
        )
        assert resp.status_code == 200
        evs = _parse_sse(resp.text)
        deltas = [d["delta"] for e, d in evs if e == "text_delta"]
        assert deltas == [
            "Here are open vegetarian",
            " restaurants in Pune",
            " — Coastal Point 47",
            " (R047).",
        ]
        assert "".join(deltas) == "Here are open vegetarian restaurants in Pune — Coastal Point 47 (R047)."
    finally:
        for attr in ("chat_mcp_client", "chat_llm", "chat_confirmation_store", "chat_db_factory"):
            if hasattr(client.app.state, attr):
                delattr(client.app.state, attr)
