"""Tests for Phase 4A: LangGraph agent foundation, LLM config adapter, and authenticated MCP client."""

import asyncio
from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import Session

from backend.app.agents import (
    AuthenticatedMCPClient,
    LLMConfigurationError,
    MCPClientError,
    build_foundation_graph,
    inspect_llm_config,
    validate_llm_config,
)
from backend.app.api.eval import create_eval_token
from backend.app.config import Settings
from backend.app.database.session import get_db
import backend.app.main as main_module
from backend.app.schemas.auth import EvalTokenRequest
from backend.app.services.seed import seed_catalogue

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"
ALL_ELEVEN_TOOLS = [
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


def _eval_token(db: Session, *, diet: str, allergens: list[str], city: str) -> str:
    return create_eval_token(
        EvalTokenRequest(diet=diet, allergens=allergens, city=city, budget=500),  # type: ignore[arg-type]
        db=db,
    ).token


def test_llm_config_validation_and_secret_redaction() -> None:
    # Missing provider
    with pytest.raises(LLMConfigurationError, match="LLM_PROVIDER"):
        validate_llm_config(Settings(llm_provider="", llm_model="", llm_api_key=""))

    # Unsupported provider
    with pytest.raises(LLMConfigurationError, match="Unsupported LLM_PROVIDER"):
        validate_llm_config(
            Settings(llm_provider="unknown_llm", llm_model="m1", llm_api_key="dummy-key")
        )

    # Missing API key
    with pytest.raises(LLMConfigurationError, match="LLM_API_KEY"):
        validate_llm_config(
            Settings(llm_provider="gemini", llm_model="gemini-2.5-flash", llm_api_key="")
        )

    # Missing model
    with pytest.raises(LLMConfigurationError, match="LLM_MODEL"):
        validate_llm_config(
            Settings(llm_provider="gemini", llm_model="", llm_api_key="dummy-key")
        )

    # Valid config returns safe metadata without exposing raw key
    cfg = inspect_llm_config(
        Settings(
            llm_provider="gemini",
            llm_model="gemini-2.5-flash",
            llm_api_key="super-secret-value-do-not-expose",
        )
    )
    assert cfg.provider == "gemini"
    assert cfg.api_key_configured is True
    assert "super-secret-value" not in repr(cfg)


def test_agent_mcp_connectivity_discovery_isolation_and_read_only_smoke(
    mcp_app, seeded_db: Session
) -> None:
    tok_a = _eval_token(seeded_db, diet="veg", allergens=["peanut"], city="Bengaluru")
    tok_b = _eval_token(seeded_db, diet="nonveg", allergens=[], city="Pune")

    async def _run() -> None:
        async with mcp_app.router.lifespan_context(mcp_app):
            transport = httpx.ASGITransport(app=mcp_app)
            client = AuthenticatedMCPClient(
                mcp_url="http://localhost:8000/mcp",
                transport=transport,
            )

            # 1. Discover all 11 tools and typed schemas
            tools = await client.discover_tools(tok_a)
            assert sorted(t.name for t in tools) == ALL_ELEVEN_TOOLS
            for t in tools:
                assert isinstance(t.input_schema, dict)
                assert t.output_schema is not None
                assert "user_id" not in t.input_schema.get("properties", {})

            # 2. LangGraph read-only smoke test for User A and User B concurrently
            graph = build_foundation_graph(mcp_client=client)
            res_a, res_b = await asyncio.gather(
                graph.ainvoke({"user_query": "find food", "bearer_token": tok_a}),
                graph.ainvoke({"user_query": "find food", "bearer_token": tok_b}),
            )

            assert res_a["status"] == "ready"
            assert res_a["discovered_tools"] == ALL_ELEVEN_TOOLS
            assert res_a["read_only_result"]["applied_city"] == "Bengaluru"
            assert res_a["read_only_result"]["applied_diet"] == "veg"
            assert res_a["read_only_result"]["applied_excluded_allergens"] == ["peanut"]

            assert res_b["status"] == "ready"
            assert res_b["read_only_result"]["applied_city"] == "Pune"
            assert res_b["read_only_result"]["applied_diet"] == "nonveg"
            assert res_b["read_only_result"]["applied_excluded_allergens"] == []

            # 3. Invalid bearer token rejected cleanly by MCP client & graph
            bad_res = await graph.ainvoke(
                {"user_query": "find food", "bearer_token": "not-a-valid-jwt"}
            )
            assert bad_res["status"] == "mcp_error"
            assert bad_res["error"]

            # 4. Empty token rejected before network call
            with pytest.raises(MCPClientError, match="non-empty"):
                await client.discover_tools("   ")

            # 5. Unreachable server handled gracefully
            dead_client = AuthenticatedMCPClient(
                mcp_url="http://127.0.0.1:1/mcp",
                timeout_seconds=1.0,
            )
            with pytest.raises(MCPClientError):
                await dead_client.discover_tools(tok_a)

    asyncio.run(_run())
