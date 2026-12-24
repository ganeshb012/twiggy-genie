"""Genuine Streamable HTTP protocol tests for Phase 3C MCP tracking & cancellation tools."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import pytest
from sqlalchemy.orm import Session

from backend.app.api.eval import create_eval_token
from backend.app.database.session import get_db
import backend.app.main as main_module
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.order import Order, OrderStatusHistory
from backend.app.schemas.auth import EvalTokenRequest
from backend.app.services.order_lifecycle import transition_order_status
from backend.app.services.seed import seed_catalogue
from backend.app.simulator import SimulatorTimings, advance_order_if_due

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"
ALL_EIGHT_TOOLS = [
    "add_to_cart",
    "cancel_order",
    "clear_cart",
    "get_menu",
    "place_order",
    "preview_order",
    "remove_from_cart",
    "search_restaurants",
    "track_order",
    "update_cart_item",
    "view_cart",
]
TIMINGS = SimulatorTimings(
    placed_to_accepted_seconds=10,
    accepted_to_preparing_seconds=15,
    preparing_to_out_seconds=30,
    out_to_delivered_seconds=45,
)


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


def _eval_token(db: Session, *, diet: str = "nonveg", city: str = "Bengaluru") -> str:
    return create_eval_token(
        EvalTokenRequest(diet=diet, allergens=[], city=city, budget=5000),  # type: ignore[arg-type]
        db=db,
    ).token


def _parse(result) -> dict:
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


def _find_dish(db: Session) -> Dish:
    dish = (
        db.query(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(Restaurant.is_open.is_(True), Restaurant.city == "Bengaluru")
        .first()
    )
    assert dish is not None
    return dish


def test_mcp_phase3c_eight_tools_tracking_cancellation_and_simulator(
    mcp_app, seeded_db: Session
) -> None:
    tok_a = _eval_token(seeded_db)
    tok_b = _eval_token(seeded_db)
    dish = _find_dish(seeded_db)

    async def _run() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)

            # Unauthenticated request rejected
            async with httpx.AsyncClient(
                transport=transport, base_url="http://localhost:8000"
            ) as hc_unauth:
                r_unauth = await hc_unauth.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                )
                assert r_unauth.status_code == 401

            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {tok_a}"},
            ) as hc_a:
                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=hc_a
                ) as (ra, wa, _):
                    async with ClientSession(ra, wa) as sa:
                        await sa.initialize()

                        # 1. Exact 8 mandatory tools & schemas
                        tools = await sa.list_tools()
                        assert sorted(t.name for t in tools.tools) == ALL_EIGHT_TOOLS
                        for t in tools.tools:
                            assert t.inputSchema is not None
                            assert t.outputSchema is not None
                            assert "user_id" not in t.inputSchema.get("properties", {})

                        # 2. Unknown order ID returns safe error
                        bad_track = await sa.call_tool("track_order", {"order_id": "no-such-order"})
                        assert bad_track.isError is True
                        assert "ORDER_NOT_FOUND" in bad_track.content[0].text

                        # 3. Place Order 1 (eligible cancel in PLACED + idempotent repeat)
                        await sa.call_tool("add_to_cart", {"dish_id": dish.id, "quantity": 1})
                        p1 = _parse(await sa.call_tool("preview_order", {}))
                        o1 = _parse(await sa.call_tool("place_order", {"confirmation_id": p1["confirmation_id"]}))
                        oid1 = o1["order"]["order_id"]

                        tracked1 = _parse(await sa.call_tool("track_order", {"order_id": oid1}))
                        assert tracked1["status"] == "PLACED"
                        assert tracked1["can_cancel"] is True
                        assert [h["to_status"] for h in tracked1["status_history"]] == ["PLACED"]

                        # Cross-user track & cancel rejected
                        async with httpx.AsyncClient(
                            transport=transport,
                            base_url="http://localhost:8000",
                            headers={"Authorization": f"Bearer {tok_b}"},
                        ) as hc_b:
                            async with streamable_http_client(
                                "http://localhost:8000/mcp", http_client=hc_b
                            ) as (rb, wb, _):
                                async with ClientSession(rb, wb) as sb:
                                    await sb.initialize()
                                    assert (await sb.call_tool("track_order", {"order_id": oid1})).isError is True
                                    assert (await sb.call_tool("cancel_order", {"order_id": oid1})).isError is True

                        # Cancel Order 1 with reason
                        c1 = _parse(await sa.call_tool("cancel_order", {"order_id": oid1, "reason": "Ordered wrong item"}))
                        assert c1["cancelled"] is True
                        assert c1["status"] == "CANCELLED"
                        assert c1["cancellation_reason"] == "Ordered wrong item"
                        assert c1["cancelled_at"] is not None

                        # Repeat cancel is idempotent (no duplicate history)
                        c1_rep = _parse(await sa.call_tool("cancel_order", {"order_id": oid1}))
                        assert c1_rep["cancelled"] is True
                        hist1 = (
                            seeded_db.query(OrderStatusHistory)
                            .filter(OrderStatusHistory.order_id == oid1)
                            .all()
                        )
                        assert [h.to_status for h in hist1] == ["PLACED", "CANCELLED"]

                        # Cancelled orders remain terminal in simulator
                        assert advance_order_if_due(
                            seeded_db,
                            oid1,
                            now=datetime.now(timezone.utc) + timedelta(hours=3),
                            timings=TIMINGS,
                        ) == []

                        # 4. Place Order 2 -> advance via simulator -> verify tracking & cancel blocks
                        await sa.call_tool("add_to_cart", {"dish_id": dish.id, "quantity": 1})
                        p2 = _parse(await sa.call_tool("preview_order", {}))
                        o2 = _parse(await sa.call_tool("place_order", {"confirmation_id": p2["confirmation_id"]}))
                        oid2 = o2["order"]["order_id"]

                        row2 = seeded_db.get(Order, oid2)
                        assert row2 is not None
                        t0 = row2.status_updated_at
                        if t0.tzinfo is None:
                            t0 = t0.replace(tzinfo=timezone.utc)
                        assert advance_order_if_due(seeded_db, oid2, now=t0 + timedelta(seconds=26), timings=TIMINGS) == [
                            "ACCEPTED",
                            "PREPARING",
                        ]

                        t_prep = _parse(await sa.call_tool("track_order", {"order_id": oid2}))
                        assert t_prep["status"] == "PREPARING"
                        assert t_prep["can_cancel"] is False
                        assert [h["to_status"] for h in t_prep["status_history"]] == [
                            "PLACED",
                            "ACCEPTED",
                            "PREPARING",
                        ]

                        # Cancel during PREPARING rejected
                        c_prep = await sa.call_tool("cancel_order", {"order_id": oid2})
                        assert c_prep.isError is True
                        assert "ORDER_NOT_CANCELLABLE" in c_prep.content[0].text

                        # Advance to DELIVERED via simulator (monotonic timestamps) -> cancel rejected & history complete
                        assert advance_order_if_due(seeded_db, oid2, now=t0 + timedelta(seconds=120), timings=TIMINGS) == [
                            "OUT_FOR_DELIVERY",
                            "DELIVERED",
                        ]
                        t_deliv = _parse(await sa.call_tool("track_order", {"order_id": oid2}))
                        assert t_deliv["status"] == "DELIVERED"
                        assert t_deliv["can_cancel"] is False
                        assert [h["to_status"] for h in t_deliv["status_history"]] == [
                            "PLACED",
                            "ACCEPTED",
                            "PREPARING",
                            "OUT_FOR_DELIVERY",
                            "DELIVERED",
                        ]
                        c_deliv = await sa.call_tool("cancel_order", {"order_id": oid2})
                        assert c_deliv.isError is True
                        assert "ORDER_NOT_CANCELLABLE" in c_deliv.content[0].text

    asyncio.run(_run())
