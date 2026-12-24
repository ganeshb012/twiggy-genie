"""Streamable HTTP protocol tests for Phase 3D supplementary cart-editing MCP tools."""

import asyncio
from decimal import Decimal
import json
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import pytest
from sqlalchemy.orm import Session

from backend.app.api.eval import create_eval_token
from backend.app.database.session import get_db
import backend.app.main as main_module
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.schemas.auth import EvalTokenRequest
from backend.app.services.seed import seed_catalogue

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"
MANDATORY_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
SUPPLEMENTARY_TOOLS = {"update_cart_item", "remove_from_cart", "clear_cart"}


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


def _eval_token(db: Session, *, diet: str = "veg", budget: int = 5000) -> str:
    return create_eval_token(
        EvalTokenRequest(diet=diet, allergens=[], city="Bengaluru", budget=budget),  # type: ignore[arg-type]
        db=db,
    ).token


def _parse(result) -> dict:
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


def test_mcp_phase3d_multiturn_cart_edits_and_stale_confirmation(
    mcp_app, seeded_db: Session
) -> None:
    veg_dishes = (
        seeded_db.query(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(
            Restaurant.is_open.is_(True),
            Restaurant.city == "Bengaluru",
            Dish.veg_type == "veg",
        )
        .all()
    )
    d1 = veg_dishes[0]
    d2 = next(d for d in veg_dishes if d.restaurant_id == d1.restaurant_id and d.id != d1.id)

    tok_a = _eval_token(seeded_db, diet="veg", budget=5000)
    tok_b = _eval_token(seeded_db, diet="veg", budget=5000)

    async def _run() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {tok_a}"},
            ) as hc_a:
                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=hc_a
                ) as (ra, wa, _):
                    async with ClientSession(ra, wa) as s:
                        await s.initialize()
                        discovered = {t.name for t in (await s.list_tools()).tools}
                        assert MANDATORY_TOOLS.issubset(discovered)
                        assert SUPPLEMENTARY_TOOLS.issubset(discovered)

                        # 1. Add one dish, then make it two via update_cart_item (absolute qty)
                        c1 = _parse(await s.call_tool("add_to_cart", {"dish_id": d1.id, "quantity": 1}))
                        assert c1["items"][0]["quantity"] == 1
                        v1 = c1["cart_version"]

                        c2 = _parse(await s.call_tool("update_cart_item", {"dish_id": d1.id, "quantity": 2}))
                        assert c2["items"][0]["quantity"] == 2
                        assert c2["cart_version"] > v1
                        assert Decimal(str(c2["total"])) == d1.price * 2

                        # Invalid quantity rejected
                        bad_q = await s.call_tool("update_cart_item", {"dish_id": d1.id, "quantity": 0})
                        assert bad_q.isError is True

                        # 2. Preview -> edit cart -> old confirmation must be stale
                        prev1 = _parse(await s.call_tool("preview_order", {}))
                        c3 = _parse(await s.call_tool("add_to_cart", {"dish_id": d2.id, "quantity": 1}))
                        assert len(c3["items"]) == 2
                        stale = await s.call_tool("place_order", {"confirmation_id": prev1["confirmation_id"]})
                        assert stale.isError is True
                        assert "CONFIRMATION_STALE" in stale.content[0].text

                        # 3. Remove d1 -> d2 MUST remain intact (never silently drop unrelated items)
                        c4 = _parse(await s.call_tool("remove_from_cart", {"dish_id": d1.id}))
                        assert [i["dish_id"] for i in c4["items"]] == [d2.id]

                        # 4. Cross-user clear_cart does NOT clear User A's cart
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
                                    cleared_b = _parse(await sb.call_tool("clear_cart", {}))
                                    assert cleared_b["items"] == []

                        still_a = _parse(await s.call_tool("view_cart", {}))
                        assert [i["dish_id"] for i in still_a["items"]] == [d2.id]

                        # 5. Clear User A's cart explicitly
                        cleared_a = _parse(await s.call_tool("clear_cart", {}))
                        assert cleared_a["items"] == []
                        assert Decimal(str(cleared_a["total"])) == Decimal("0.00")

    asyncio.run(_run())
