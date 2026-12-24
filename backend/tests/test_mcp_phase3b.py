"""Genuine Streamable HTTP protocol tests for Phase 3B MCP cart and order tools."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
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
from backend.app.models.order import Order, OrderConfirmation
from backend.app.schemas.auth import EvalTokenRequest
from backend.app.services.seed import seed_catalogue

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"
EXPECTED_TOOLS = [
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


def _issue_eval_token(
    db_session: Session,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 5000,
) -> str:
    return create_eval_token(
        EvalTokenRequest(
            diet=diet,  # type: ignore[arg-type]
            allergens=allergens if allergens is not None else [],  # type: ignore[arg-type]
            city=city,
            budget=budget,
        ),
        db=db_session,
    ).token


def _parse(result) -> dict:
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


def _find_dish(
    db: Session,
    *,
    city: str = "Bengaluru",
    veg_type: str = "veg",
    has_allergen: str | None = None,
    no_allergens: bool = False,
) -> Dish:
    q = (
        db.query(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(
            Restaurant.is_open.is_(True),
            Restaurant.city == city,
            Dish.veg_type == veg_type,
        )
    )
    for d in q.all():
        algs = set(d.allergens or [])
        if has_allergen and has_allergen not in algs:
            continue
        if no_allergens and algs:
            continue
        return d
    raise AssertionError("No matching dish found")


def _sha256(val: str) -> str:
    return hashlib.sha256(val.encode("utf-8")).hexdigest()


def test_mcp_phase3b_discovery_cart_and_guardrails(mcp_app, seeded_db: Session) -> None:
    veg_token = _issue_eval_token(
        seeded_db, diet="veg", allergens=["peanut"], city="Bengaluru", budget=5000
    )
    other_token = _issue_eval_token(
        seeded_db, diet="nonveg", allergens=[], city="Bengaluru", budget=5000
    )
    safe_dish = _find_dish(seeded_db, veg_type="veg", no_allergens=True)
    peanut_dish = _find_dish(seeded_db, veg_type="veg", has_allergen="peanut")
    nonveg_dish = _find_dish(seeded_db, veg_type="nonveg")
    closed_dish = seeded_db.query(Dish).filter(Dish.restaurant_id == "R013").first()
    assert closed_dish is not None
    closed_rest = seeded_db.get(Restaurant, "R013")
    assert closed_rest is not None
    closed_token = _issue_eval_token(
        seeded_db, diet="nonveg", allergens=[], city=closed_rest.city, budget=5000
    )

    async def _run() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {veg_token}"},
            ) as hc:
                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=hc
                ) as (r, w, _):
                    async with ClientSession(r, w) as s:
                        await s.initialize()
                        tools = await s.list_tools()
                        assert sorted(t.name for t in tools.tools) == EXPECTED_TOOLS
                        for t in tools.tools:
                            props = t.inputSchema.get("properties", {})
                            assert "user_id" not in props
                            assert "price" not in props
                            assert "unit_price" not in props
                            assert "total" not in props
                            assert "confirmed" not in props
                            assert t.outputSchema is not None

                        # Empty cart
                        empty = _parse(await s.call_tool("view_cart", {}))
                        assert empty["items"] == []
                        assert Decimal(str(empty["total"])) == Decimal("0.00")

                        # Dietary violation rejected
                        bad_diet = await s.call_tool(
                            "add_to_cart",
                            {"dish_id": nonveg_dish.id, "requested_diet": "nonveg"},
                        )
                        assert bad_diet.isError is True
                        assert "DIET_VIOLATION" in bad_diet.content[0].text

                        # Allergen violation rejected
                        bad_alg = await s.call_tool(
                            "add_to_cart", {"dish_id": peanut_dish.id}
                        )
                        assert bad_alg.isError is True
                        assert "ALLERGEN_VIOLATION" in bad_alg.content[0].text

                        # Hard budget violation rejected
                        bad_bud = await s.call_tool(
                            "add_to_cart",
                            {"dish_id": safe_dish.id, "max_budget": 10.0},
                        )
                        assert bad_bud.isError is True
                        assert "EXPLICIT_BUDGET_EXCEEDED" in bad_bud.content[0].text

                        # Valid add & repeated add increments quantity
                        added1 = _parse(
                            await s.call_tool(
                                "add_to_cart", {"dish_id": safe_dish.id, "quantity": 1}
                            )
                        )
                        assert len(added1["items"]) == 1
                        assert added1["items"][0]["quantity"] == 1

                        added2 = _parse(
                            await s.call_tool(
                                "add_to_cart", {"dish_id": safe_dish.id, "quantity": 2}
                            )
                        )
                        assert len(added2["items"]) == 1
                        assert added2["items"][0]["quantity"] == 3
                        assert Decimal(str(added2["total"])) == safe_dish.price * 3

                        viewed = _parse(await s.call_tool("view_cart", {}))
                        assert viewed["cart_id"] == added2["cart_id"]
                        assert viewed["items"][0]["quantity"] == 3

            # Cross-user cart isolation: other user sees empty cart
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {other_token}"},
            ) as hc2:
                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=hc2
                ) as (r, w, _):
                    async with ClientSession(r, w) as s2:
                        await s2.initialize()
                        c2 = _parse(await s2.call_tool("view_cart", {}))
                        assert c2["items"] == []

            # Closed restaurant rejected
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {closed_token}"},
            ) as hcc:
                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=hcc
                ) as (r, w, _):
                    async with ClientSession(r, w) as sc:
                        await sc.initialize()
                        rc = await sc.call_tool(
                            "add_to_cart", {"dish_id": closed_dish.id}
                        )
                        assert rc.isError is True
                        assert "RESTAURANT_CLOSED" in rc.content[0].text

    asyncio.run(_run())


def test_mcp_phase3b_preview_confirmation_security_and_multistage(
    mcp_app, seeded_db: Session
) -> None:
    dish = _find_dish(seeded_db, veg_type="veg", no_allergens=True)
    dish.price = Decimal("1000.00")
    seeded_db.commit()

    tok_normal = _issue_eval_token(seeded_db, diet="veg", budget=5000)
    tok_other = _issue_eval_token(seeded_db, diet="veg", budget=5000)
    tok_both = _issue_eval_token(seeded_db, diet="veg", budget=500)

    async def _run() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)

            # Normal order flow + invalid/expired/cross-user/stale/replay checks
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {tok_normal}"},
            ) as hc:
                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=hc
                ) as (r, w, _):
                    async with ClientSession(r, w) as s:
                        await s.initialize()
                        # Empty confirmation rejected
                        miss = await s.call_tool("place_order", {"confirmation_id": ""})
                        assert miss.isError is True

                        # Unknown confirmation rejected
                        unk = await s.call_tool(
                            "place_order", {"confirmation_id": "x" * 40}
                        )
                        assert unk.isError is True
                        assert "CONFIRMATION_NOT_FOUND" in unk.content[0].text

                        await s.call_tool("add_to_cart", {"dish_id": dish.id, "quantity": 1})
                        prev1 = _parse(await s.call_tool("preview_order", {}))
                        assert prev1["confirmation_id"]
                        assert Decimal(str(prev1["total"])) == Decimal("1000.00")
                        assert seeded_db.query(Order).count() == 0

                        # Cross-user confirmation rejected
                        async with httpx.AsyncClient(
                            transport=transport,
                            base_url="http://localhost:8000",
                            headers={"Authorization": f"Bearer {tok_other}"},
                        ) as hc_other:
                            async with streamable_http_client(
                                "http://localhost:8000/mcp", http_client=hc_other
                            ) as (ro, wo, _):
                                async with ClientSession(ro, wo) as so:
                                    await so.initialize()
                                    cross = await so.call_tool(
                                        "place_order",
                                        {"confirmation_id": prev1["confirmation_id"]},
                                    )
                                    assert cross.isError is True
                                    assert "CONFIRMATION_FORBIDDEN" in cross.content[0].text

                        # Expire token -> rejected
                        c_row = (
                            seeded_db.query(OrderConfirmation)
                            .filter(
                                OrderConfirmation.token_hash
                                == _sha256(prev1["confirmation_id"])
                            )
                            .one()
                        )
                        c_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=2)
                        seeded_db.commit()
                        exp = await s.call_tool(
                            "place_order", {"confirmation_id": prev1["confirmation_id"]}
                        )
                        assert exp.isError is True
                        assert "CONFIRMATION_EXPIRED" in exp.content[0].text

                        # Stale confirmation after cart change
                        prev2 = _parse(await s.call_tool("preview_order", {}))
                        await s.call_tool("add_to_cart", {"dish_id": dish.id, "quantity": 1})
                        stale = await s.call_tool(
                            "place_order", {"confirmation_id": prev2["confirmation_id"]}
                        )
                        assert stale.isError is True
                        assert "CONFIRMATION_STALE" in stale.content[0].text

                        # Fresh preview (total = exactly Rs 2000) -> single confirmation places order
                        prev3 = _parse(await s.call_tool("preview_order", {}))
                        assert Decimal(str(prev3["total"])) == Decimal("2000.00")
                        assert prev3["requires_additional_confirmation"] is False
                        placed = _parse(
                            await s.call_tool(
                                "place_order", {"confirmation_id": prev3["confirmation_id"]}
                            )
                        )
                        assert placed["status"] == "PLACED"
                        assert placed["order_placed"] is True
                        assert placed["order"] is not None
                        assert seeded_db.query(Order).count() == 1

                        # Replay rejected (no duplicate order)
                        replay = await s.call_tool(
                            "place_order", {"confirmation_id": prev3["confirmation_id"]}
                        )
                        assert replay.isError is True
                        assert "CONFIRMATION_ALREADY_USED" in replay.content[0].text
                        assert seeded_db.query(Order).count() == 1

            # Combined default budget (Rs 500) + high-value (> Rs 2000) flow
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {tok_both}"},
            ) as hcb:
                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=hcb
                ) as (rb, wb, _):
                    async with ClientSession(rb, wb) as sb:
                        await sb.initialize()
                        await sb.call_tool(
                            "add_to_cart",
                            {"dish_id": dish.id, "quantity": 3, "max_budget": 5000.0},
                        )
                        pb = _parse(await sb.call_tool("preview_order", {}))
                        assert pb["requires_budget_approval"] is True
                        assert pb["requires_additional_confirmation"] is True

                        # Stage 1 -> BUDGET_APPROVAL_REQUIRED
                        s1 = _parse(
                            await sb.call_tool(
                                "place_order", {"confirmation_id": pb["confirmation_id"]}
                            )
                        )
                        assert s1["order_placed"] is False
                        assert s1["status"] == "BUDGET_APPROVAL_REQUIRED"
                        assert s1["error_code"] == "BUDGET_APPROVAL_REQUIRED"
                        assert s1["confirmation_id"]
                        assert seeded_db.query(Order).count() == 1

                        # Stage 2 -> ADDITIONAL_CONFIRMATION_REQUIRED
                        s2 = _parse(
                            await sb.call_tool(
                                "place_order", {"confirmation_id": s1["confirmation_id"]}
                            )
                        )
                        assert s2["order_placed"] is False
                        assert s2["status"] == "ADDITIONAL_CONFIRMATION_REQUIRED"
                        assert s2["error_code"] == "ADDITIONAL_CONFIRMATION_REQUIRED"
                        assert s2["confirmation_id"]
                        assert seeded_db.query(Order).count() == 1

                        # Stage 3 -> PLACED
                        s3 = _parse(
                            await sb.call_tool(
                                "place_order", {"confirmation_id": s2["confirmation_id"]}
                            )
                        )
                        assert s3["order_placed"] is True
                        assert s3["status"] == "PLACED"
                        assert Decimal(str(s3["order"]["total"])) == Decimal("3000.00")
                        assert seeded_db.query(Order).count() == 2

    asyncio.run(_run())
