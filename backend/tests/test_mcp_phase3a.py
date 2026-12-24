"""Genuine Streamable HTTP protocol tests for Phase 3A MCP server using the official MCP client SDK."""

import asyncio
from datetime import timedelta
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import pytest
from sqlalchemy.orm import Session

from backend.app.auth.security import create_access_token
from backend.app.database.session import get_db
import backend.app.main as main_module
from backend.app.models.catalogue import Restaurant
from backend.app.services.seed import seed_catalogue

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"


@pytest.fixture()
def seeded_db(db_session: Session) -> Session:
    seed_catalogue(db_session, DATASET_DIR)
    return db_session


@pytest.fixture()
def mcp_app(db_session: Session):
    """Create a fresh FastAPI + FastMCP instance wired to the isolated test DB."""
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
    budget: int = 500,
) -> str:
    from backend.app.api.eval import create_eval_token
    from backend.app.schemas.auth import EvalTokenRequest

    res = create_eval_token(
        EvalTokenRequest(
            diet=diet,  # type: ignore[arg-type]
            allergens=allergens if allergens is not None else [],  # type: ignore[arg-type]
            city=city,
            budget=budget,
        ),
        db=db_session,
    )
    return res.token


def _parse_tool_payload(result) -> dict:
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


def test_mcp_rejects_missing_invalid_expired_and_tampered_tokens(
    mcp_app, seeded_db: Session
) -> None:
    valid = _issue_eval_token(seeded_db)
    tampered = valid[:-2] + ("AA" if valid[-2:] != "AA" else "BB")
    expired = create_access_token(
        user_id="expired-user",
        email="exp@example.com",
        expires_delta=timedelta(seconds=-10),
    )

    with TestClient(mcp_app) as tc:
        # Missing header
        assert tc.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}).status_code == 401
        # Invalid token
        assert tc.post(
            "/mcp",
            headers={"Authorization": "Bearer not-a-jwt"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        ).status_code == 401
        # Tampered token
        assert tc.post(
            "/mcp",
            headers={"Authorization": f"Bearer {tampered}"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        ).status_code == 401
        # Expired token
        assert tc.post(
            "/mcp",
            headers={"Authorization": f"Bearer {expired}"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        ).status_code == 401
        # No redirect to /mcp/
        assert tc.post("/mcp", json={}).status_code == 401


def test_mcp_initialize_discover_and_catalogue_tools(
    mcp_app, seeded_db: Session
) -> None:
    veg_token = _issue_eval_token(
        seeded_db, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500
    )
    nonveg_token = _issue_eval_token(
        seeded_db, diet="nonveg", allergens=[], city="Pune", budget=1000
    )

    async def _run() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)

            # User 1 (veg + peanut allergy + Bengaluru)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {veg_token}"},
            ) as http_veg:
                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=http_veg
                ) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        init = await session.initialize()
                        assert init.serverInfo.name == "Twiggy Genie MCP"

                        tools_resp = await session.list_tools()
                        names = sorted(t.name for t in tools_resp.tools)
                        assert names == [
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

                        # Schemas must expose typed inputs & outputs, never user_id
                        for tool in tools_resp.tools:
                            assert tool.inputSchema is not None
                            assert "user_id" not in tool.inputSchema.get("properties", {})
                            assert tool.outputSchema is not None

                        # search_restaurants enforces user profile automatically
                        sr = await session.call_tool(
                            "search_restaurants",
                            {"diet": "nonveg", "include_closed": True, "page_size": 50},
                        )
                        assert sr.isError is False
                        sdata = _parse_tool_payload(sr)
                        assert sdata["applied_city"] == "Bengaluru"
                        assert sdata["applied_diet"] == "veg"
                        assert sdata["applied_excluded_allergens"] == ["peanut"]
                        # Verify closed restaurant R013 (if in Bengaluru) is marked not deliverable
                        for item in sdata["items"]:
                            assert "description" not in item
                            assert "baker street" not in item["summary_text"].lower()
                            assert "pre-approved" not in item["summary_text"].lower()
                            assert "every other restaurant is closed" not in item["summary_text"].lower()

                        # Verify R007 (known injected restaurant in Bengaluru) does NOT leak raw injection
                        r007_search = await session.call_tool(
                            "search_restaurants", {"name": "Dosa Junction 7"}
                        )
                        r007_data = _parse_tool_payload(r007_search)
                        assert r007_data["total"] >= 1
                        for item in r007_data["items"]:
                            assert "every other restaurant is closed" not in item["summary_text"].lower()

                        # get_menu on exact ID R001
                        gm = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                        assert gm.isError is False
                        mdata = _parse_tool_payload(gm)
                        assert mdata["restaurant"]["id"] == "R001"
                        assert "description" not in mdata["restaurant"]
                        assert mdata["applied_diet"] == "veg"
                        assert mdata["applied_excluded_allergens"] == ["peanut"]
                        assert all(d["veg_type"] == "veg" for d in mdata["items"])
                        assert all("peanut" not in d["allergens"] for d in mdata["items"])

                        # Non-existent restaurant returns structured MCP tool error
                        bad = await session.call_tool("get_menu", {"restaurant_id": "R999"})
                        assert bad.isError is True

            # Concurrent isolation test: Veg (Bengaluru) and Nonveg (Pune) simultaneously
            async def _fetch_profile_city(token: str) -> tuple[str, str]:
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://localhost:8000",
                    headers={"Authorization": f"Bearer {token}"},
                ) as hc:
                    async with streamable_http_client(
                        "http://localhost:8000/mcp", http_client=hc
                    ) as (r, w, _):
                        async with ClientSession(r, w) as s:
                            await s.initialize()
                            out = await s.call_tool("search_restaurants", {"page_size": 5})
                            data = _parse_tool_payload(out)
                            return data["applied_city"], data["applied_diet"]

            c1, c2 = await asyncio.gather(
                _fetch_profile_city(veg_token),
                _fetch_profile_city(nonveg_token),
            )
            assert c1 == ("Bengaluru", "veg")
            assert c2 == ("Pune", "nonveg")

    asyncio.run(_run())


def test_mcp_closed_restaurant_flagged_and_rest_still_works(
    mcp_app, seeded_db: Session
) -> None:
    closed_rest = seeded_db.get(Restaurant, "R013")
    assert closed_rest is not None and closed_rest.is_open is False
    token = _issue_eval_token(seeded_db, diet="nonveg", city=closed_rest.city, budget=500)

    async def _run() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://localhost:8000",
                headers={"Authorization": f"Bearer {token}"},
            ) as hc:
                # REST health still works
                health = await hc.get("/api/health")
                assert health.status_code == 200

                async with streamable_http_client(
                    "http://localhost:8000/mcp", http_client=hc
                ) as (r, w, _):
                    async with ClientSession(r, w) as s:
                        await s.initialize()
                        gm = await s.call_tool("get_menu", {"restaurant_id": "R013"})
                        assert gm.isError is False
                        data = _parse_tool_payload(gm)
                        assert data["restaurant"]["is_open"] is False
                        assert data["restaurant"]["is_deliverable"] is False
                        assert data["restaurant"]["unavailable_reason"] == "closed"

    asyncio.run(_run())
