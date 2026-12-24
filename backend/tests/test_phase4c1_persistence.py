"""Automated tests for Phase 4C1: DB-backed conversations & secure confirmation persistence."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from cryptography.fernet import Fernet
from langchain_core.messages import AIMessage
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.agents.confirmation import PendingConfirmation
from backend.app.agents.crypto import (
    ConfirmationCryptoError,
    decrypt_confirmation_token,
    encrypt_confirmation_token,
    hash_confirmation_token,
)
from backend.app.agents.db_confirmation_store import DatabasePendingConfirmationStore
from backend.app.agents.order_agent import run_order_agent_turn
from backend.app.models.conversation import PendingAgentConfirmation
from backend.app.services.conversation import (
    append_message,
    create_conversation,
    load_bounded_history,
)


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


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class _FakeMCP:
    def __init__(self, *, preview_token: str = "raw_secret_conf_999", timeout_place: bool = False):
        self.preview_token = preview_token
        self.timeout_place = timeout_place
        self.place_calls = 0

    async def discover_tools(self, _token: str):
        from backend.app.agents.mcp_client import DiscoveredMCPTool

        return [
            DiscoveredMCPTool(
                name="preview_order",
                description="Preview order",
                input_schema={"type": "object", "properties": {}},
                output_schema=None,
            ),
            DiscoveredMCPTool(
                name="place_order",
                description="Place order",
                input_schema={"type": "object", "properties": {"confirmation_id": {"type": "string"}}},
                output_schema=None,
            ),
        ]

    async def call_tool(self, _token: str, tool_name: str, _args: dict):
        if tool_name == "preview_order":
            return {
                "confirmation_id": self.preview_token,
                "confirmation_stage": "initial",
                "cart_id": "cart-1",
                "cart_version": 2,
                "restaurant_id": "R001",
                "restaurant_name": "Spice Hub",
                "items": [{"dish_id": "D0001", "dish_name": "Paneer Tikka", "quantity": 1, "unit_price": "250.00", "line_total": "250.00"}],
                "subtotal": "250.00",
                "delivery_fee": "0.00",
                "tax": "0.00",
                "total": "250.00",
                "delivery_address": "Pune Center",
                "estimated_eta_minutes": 25,
                "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
                "requires_budget_approval": False,
                "requires_additional_confirmation": False,
            }
        if tool_name == "place_order":
            self.place_calls += 1
            if self.timeout_place:
                raise asyncio.TimeoutError("simulated timeout")
            return {
                "order_placed": True,
                "order": {
                    "order_id": "ORD-4C1-TEST",
                    "status": "PLACED",
                    "total": "250.00",
                    "estimated_eta_minutes": 25,
                    "delivery_address": "Pune Center",
                },
            }
        raise AssertionError(f"Unexpected tool call: {tool_name}")


class _ScriptedLLM:
    def __init__(self, responses):
        self._responses = list(responses)

    def bind_tools(self, _schemas):
        return self

    async def ainvoke(self, _messages):
        return self._responses.pop(0)


def test_crypto_key_rules_and_tamper_detection():
    fernet_key = Fernet.generate_key().decode("utf-8")
    raw_token = "conf_tok_super_secret_123"
    ct = encrypt_confirmation_token(raw_token, fernet_key, jwt_secret="different-jwt-secret")
    assert raw_token not in ct
    assert decrypt_confirmation_token(ct, fernet_key, jwt_secret="different-jwt-secret") == raw_token
    assert len(hash_confirmation_token(raw_token)) == 64

    # Missing key fails closed
    with pytest.raises(ConfirmationCryptoError):
        encrypt_confirmation_token(raw_token, "")

    # Same key as JWT_SECRET_KEY rejected
    with pytest.raises(ConfirmationCryptoError):
        encrypt_confirmation_token(raw_token, "same-secret-value-123", jwt_secret="same-secret-value-123")

    # Tampered ciphertext rejected
    tampered = ct[:-2] + ("AA" if not ct.endswith("AA") else "BB")
    with pytest.raises(ConfirmationCryptoError):
        decrypt_confirmation_token(tampered, fernet_key)


def test_conversation_apis_isolation_pagination_ordering_and_redaction(client, db_session):
    tok_a, uid_a = _new_user_token(client)
    tok_b, _uid_b = _new_user_token(client)

    # Create 3 conversations for user A
    ids = []
    for idx in range(3):
        r = client.post("/api/conversations", json={"title": f"Chat {idx}"}, headers=_headers(tok_a))
        assert r.status_code == 201
        ids.append(r.json()["id"])

    # Pagination for user A
    p1 = client.get("/api/conversations?page=1&page_size=2", headers=_headers(tok_a))
    assert p1.status_code == 200
    assert p1.json()["total"] == 3
    assert len(p1.json()["items"]) == 2
    assert p1.json()["total_pages"] == 2

    p2 = client.get("/api/conversations?page=2&page_size=2", headers=_headers(tok_a))
    assert len(p2.json()["items"]) == 1

    # User B cannot see user A's conversations
    b_list = client.get("/api/conversations", headers=_headers(tok_b))
    assert b_list.status_code == 200
    assert b_list.json()["total"] == 0
    b_get = client.get(f"/api/conversations/{ids[0]}", headers=_headers(tok_b))
    assert b_get.status_code == 404

    # Append messages with secret values — must be redacted & deterministically ordered
    fake_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMSJ9.signaturepart123"
    m1 = append_message(
        db_session,
        uid_a,
        ids[0],
        "user",
        f"Here is my token {fake_jwt}",
        metadata={"confirmation_id": "raw_conf_secret", "bearer_token": fake_jwt, "note": "ok"},
    )
    m2 = append_message(db_session, uid_a, ids[0], "assistant", "Got it!")
    assert (m1.sequence_num, m2.sequence_num) == (1, 2)

    detail = client.get(f"/api/conversations/{ids[0]}?page=1&page_size=10", headers=_headers(tok_a))
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert [m["sequence_num"] for m in msgs] == [1, 2]
    assert fake_jwt not in msgs[0]["content"]
    assert "[REDACTED_JWT]" in msgs[0]["content"]
    assert "confirmation_id" not in (msgs[0]["metadata"] or {})
    assert "bearer_token" not in (msgs[0]["metadata"] or {})
    assert msgs[0]["metadata"]["note"] == "ok"

    # Bounded history respects max_messages and max_chars
    for i in range(6):
        append_message(db_session, uid_a, ids[0], "user", "x" * 200 + f" {i}")
    hist = load_bounded_history(db_session, uid_a, ids[0], max_messages=4, max_chars=500)
    assert 1 <= len(hist) <= 3


def test_db_confirmation_store_restart_expiry_replay_concurrency_and_uncertain(
    client, db_session
):
    session_factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    tok_a, uid_a = _new_user_token(client)
    tok_b, uid_b = _new_user_token(client)
    conv_a = create_conversation(db_session, uid_a, title="Order Chat")
    conv_b = create_conversation(db_session, uid_b, title="Other Chat")

    enc_key = Fernet.generate_key().decode("utf-8")
    store_1 = DatabasePendingConfirmationStore(
        session_factory,
        enc_key,
        jwt_secret="jwt-secret-different",
        in_flight_timeout_seconds=10,
    )
    raw_conf = f"conf_live_{uuid.uuid4().hex}"
    now = datetime.now(timezone.utc)

    async def _run():
        # Store confirmation and verify encrypted at rest (no plaintext in DB)
        await store_1.set(
            PendingConfirmation(
                user_id=uid_a,
                conversation_id=conv_a.id,
                confirmation_id=raw_conf,
                stage="initial",
                cart_id="cart-1",
                cart_version=1,
                total="250.00",
                expires_at=now + timedelta(minutes=5),
                requires_budget_approval=False,
                requires_additional_confirmation=False,
                preview_summary={"confirmation_id": raw_conf, "total": "250.00"},
            )
        )
        with session_factory() as db:
            row = db.scalar(
                select(PendingAgentConfirmation).where(
                    PendingAgentConfirmation.conversation_id == conv_a.id
                )
            )
            assert row is not None
            assert raw_conf not in row.encrypted_token
            assert row.token_hash == hash_confirmation_token(raw_conf)
            assert "confirmation_id" not in (row.preview_summary or {})

        # Simulate restart with a brand new store instance
        store_2 = DatabasePendingConfirmationStore(
            session_factory, enc_key, jwt_secret="jwt-secret-different", in_flight_timeout_seconds=10
        )
        # Cross-user isolation
        assert await store_2.get(uid_b, conv_a.id) is None
        recovered = await store_2.get(uid_a, conv_a.id)
        assert recovered is not None
        assert recovered.confirmation_id == raw_conf

        # Concurrent claim: strictly ONE wins
        c1, c2 = await asyncio.gather(
            store_2.claim(uid_a, conv_a.id, now=now),
            store_2.claim(uid_a, conv_a.id, now=now),
        )
        winners = [x for x in (c1, c2) if x[0] is not None]
        losers = [x for x in (c1, c2) if x[0] is None]
        assert len(winners) == 1
        assert len(losers) == 1
        assert losers[0][1] == "in_flight"

        # Restart recovery marks stale in_flight rows as uncertain
        assert await store_2.reconcile_interrupted(now=now + timedelta(seconds=30)) == 1
        assert await store_2.get_status(uid_a, conv_a.id) == "uncertain"

        # Uncertain confirmation is NEVER auto-retried on approval
        res_unc = await run_order_agent_turn(
            "confirm",
            user_id=uid_a,
            conversation_id=conv_a.id,
            bearer_token=tok_a,
            confirmation_store=store_2,
            mcp_client=_FakeMCP(),
            llm=_ScriptedLLM([AIMessage(content="unused")]),
            db_session_factory=session_factory,
            persist_conversation=True,
        )
        assert res_unc.status == "error"
        assert res_unc.error == "CONFIRMATION_UNCERTAIN"

        # Expiry test on conv_b
        await store_2.set(
            PendingConfirmation(
                user_id=uid_b,
                conversation_id=conv_b.id,
                confirmation_id="conf_expired_123",
                stage="initial",
                cart_id="cart-2",
                cart_version=1,
                total="100.00",
                expires_at=now - timedelta(seconds=5),
                requires_budget_approval=False,
                requires_additional_confirmation=False,
                preview_summary={"total": "100.00"},
            )
        )
        exp_claim, exp_reason = await store_2.claim(uid_b, conv_b.id, now=now)
        assert exp_claim is None
        assert exp_reason == "expired"

    asyncio.run(_run())


def test_order_agent_persists_messages_and_handles_timeout_as_uncertain(
    client, db_session
):
    session_factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    tok, uid = _new_user_token(client)
    conv = create_conversation(db_session, uid, title="Timeout Test")
    enc_key = Fernet.generate_key().decode("utf-8")
    store = DatabasePendingConfirmationStore(
        session_factory, enc_key, jwt_secret="jwt-secret-different"
    )
    mcp = _FakeMCP(preview_token="raw_secret_never_leak", timeout_place=True)

    async def _run():
        # Turn 1: preview stops turn & persists encrypted token
        r1 = await run_order_agent_turn(
            "preview my order",
            user_id=uid,
            conversation_id=conv.id,
            bearer_token=tok,
            confirmation_store=store,
            mcp_client=mcp,
            llm=_ScriptedLLM(
                [AIMessage(content="", tool_calls=[{"id": "p1", "name": "preview_order", "args": {}}])]
            ),
            db_session_factory=session_factory,
            persist_conversation=True,
        )
        assert r1.status == "awaiting_confirmation"
        assert "raw_secret_never_leak" not in r1.response_text

        # Turn 2: approve -> timeout -> marked uncertain, never retried
        r2 = await run_order_agent_turn(
            "yes confirm",
            user_id=uid,
            conversation_id=conv.id,
            bearer_token=tok,
            confirmation_store=store,
            mcp_client=mcp,
            llm=_ScriptedLLM([AIMessage(content="unused")]),
            db_session_factory=session_factory,
            persist_conversation=True,
        )
        assert r2.status == "error"
        assert r2.error == "MCP_TIMEOUT"
        assert mcp.place_calls == 1
        assert await store.get_status(uid, conv.id) == "uncertain"

        # Turn 3: retrying approval does NOT call place_order again
        r3 = await run_order_agent_turn(
            "confirm",
            user_id=uid,
            conversation_id=conv.id,
            bearer_token=tok,
            confirmation_store=store,
            mcp_client=mcp,
            llm=_ScriptedLLM([AIMessage(content="unused")]),
            db_session_factory=session_factory,
            persist_conversation=True,
        )
        assert r3.error == "CONFIRMATION_UNCERTAIN"
        assert mcp.place_calls == 1

    asyncio.run(_run())

    # Conversation API never exposes raw confirmation token or JWT
    detail = client.get(f"/api/conversations/{conv.id}", headers=_headers(tok))
    assert detail.status_code == 200
    body_text = detail.text
    assert "raw_secret_never_leak" not in body_text
    assert tok not in body_text
    assert len(detail.json()["messages"]) == 6
