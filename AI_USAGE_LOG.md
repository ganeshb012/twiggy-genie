# AI Usage Log — Twiggy Genie

This file records actual AI-assisted engineering work performed during development and the manual/automated verification carried out.

## Phase 1 — Foundation, Dataset Audit, Database & Authentication (2026-12-22)

### AI-Assisted Work
- **Environment inspection:** Checked installed versions of Python (`3.15.3`), Node.js (`v26.15.1`), npm (`11.11.1`), Git (`2.55.0.windows.5`), and existing repository state (single commit `79efa1b`).
- **Dataset audit:** Inspected all six official files inside `twiggy_genie_v1/` (`restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, `intents.json`, `README.md`). Documented counts, inconsistencies (`spice_level` 0–5 vs README's 1–5; `price_band` 1–3 vs 1–4; duplicate dish names within every restaurant), and 8 prompt-injected restaurant descriptions in `docs/DATASET_ANALYSIS.md`.
- **Project scaffolding:** Created modular backend layout (`api/`, `models/`, `schemas/`, `services/`, `auth/`, `database/`, `guardrails/`, `mcp/`, `agents/`, `simulator/`, `tests/`), minimal React/Vite/TS/Tailwind frontend scaffold, `scripts/seed_db.py`, `evals/`, `data/`, `.env.example`, and extended `.gitignore`.
- **Database & migrations:** Implemented 12 SQLAlchemy 2 ORM models with foreign keys, constraints, indexes, and accurate `Numeric` types, plus Alembic configuration and initial migration `0001_initial_schema`.
- **Authentication & eval endpoint:** Implemented salted `scrypt` password hashing, signed JWT creation/validation (`PyJWT`), `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/profile`, `PATCH /api/profile`, and exact-contract `POST /api/eval/token` with deterministic city-center coordinates.
- **Idempotent seeding:** Implemented `backend/app/services/seed.py` and CLI wrapper `scripts/seed_db.py` preserving exact IDs (`R001`–`R120`, `D0001`–`D3000`).
- **Testing & documentation:** Authored pytest tests covering dataset invariants, duplicate-free seeding, registration, login, invalid credentials, profile validation, JWT expiry/validation, eval token creation, and cross-user isolation. Updated `README.md` and `ARCHITECTURE.md`.

### Verification Status
- Automated tests executed against an isolated temporary SQLite database (results recorded in Phase 1 completion report).
- Live Neon PostgreSQL migration and seeding verified before Phase 2A (120 restaurants, 3,000 dishes).

## Phase 2A — Restaurant Search, Menu APIs & Delivery ETA (2026-12-22)

### AI-Assisted Work
- **ETA & config:** Added `DELIVERY_SPEED_KMH`, `DELIVERY_ROAD_FACTOR`, and `DELIVERY_MIN_TRAVEL_MINUTES` to `backend/app/config.py` and `.env.example`, and implemented deterministic Haversine ETA calculation in `backend/app/services/eta.py`.
- **Data safety guardrail:** Implemented `backend/app/guardrails/text_safety.py` to detect and strip embedded prompt-injection directives from restaurant descriptions without altering stored DB rows.
- **Reusable catalogue services:** Implemented `backend/app/services/catalogue.py` and typed schemas in `backend/app/schemas/catalogue.py` covering user-aware dietary/allergen merging, same-dish multi-filter evaluation, availability/deliverability checks, deterministic sorting, and pagination.
- **REST endpoints:** Implemented `GET /api/restaurants`, `GET /api/restaurants/{restaurant_id}`, and `GET /api/restaurants/{restaurant_id}/menu` in `backend/app/api/restaurants.py` and registered them in `backend/app/main.py`.
- **Tests:** Added `backend/tests/test_restaurants_and_menu.py` (9 test functions) covering all required search, diet, allergen, spice, ETA, availability, pagination, and prompt-injection cases.

### Verification Status
- Full pytest suite (isolated temp SQLite DB): **17 passed, 0 failed, 1 warning**.
- Non-destructive live Neon PostgreSQL smoke test: verified `restaurants=120`, `dishes=3000`, `closed=9`, search, `R007` injection sanitization, `R013` closed handling, and `R001` menu filtering.

## Phase 2B — Deterministic Dietary & Allergen Guardrail Engine (2026-12-22)

### AI-Assisted Work
- **Centralized guardrails package:** Added `backend/app/guardrails/schemas.py`, `allergens.py`, and `engine.py` implementing deterministic diet compatibility (`veg`, `jain`, `eggetarian`, `nonveg`), allergen alias normalization, ambiguous-term rejection, fail-closed metadata handling, restaurant availability checks, and full dish-for-user validation with machine-readable error codes.
- **Prompt-injection defense:** Enhanced `backend/app/guardrails/text_safety.py` with broader unseen-injection patterns and added allowlisted `build_safe_restaurant_summary()` that intentionally excludes raw `description` text for future MCP/LLM outputs.
- **Catalogue refactor:** Refactored `backend/app/services/catalogue.py` to delegate dietary, allergen, and availability validation directly to `backend/app/guardrails` with zero duplicated logic.
- **Tests:** Added `backend/tests/test_guardrails.py` testing all diets, all 7 official allergens, aliases, unknown/ambiguous allergens, conservative metadata failure, closed/out-of-city/missing IDs, all 8 known injected descriptions, and unseen injection payloads.

### Verification Status
- Automated pytest suite executed against isolated temporary SQLite databases (results recorded in Phase 2B completion report).

## Phase 2C — Cart Management & Budget Validation (2026-12-22)

### AI-Assisted Work
- **Schema & migration:** Extended `backend/app/models/cart.py` with `version`, `explicit_diet`, `extra_allergens`, `explicit_max_budget`, `budget_override_approved`, and partial unique index `uq_carts_one_active_per_user`. Added new Alembic migration `backend/alembic/versions/0002_cart_constraints.py` (revision ID shortened from `0002_cart_version_and_constraints` to fit PostgreSQL's `VARCHAR(32)` `alembic_version.version_num` limit) without modifying `0001_initial_schema.py`.
- **Cart service & API:** Created `backend/app/schemas/cart.py`, `backend/app/services/cart.py`, and `backend/app/api/cart.py` implementing all 5 authenticated cart endpoints, single-restaurant conflict handling (`409 CART_RESTAURANT_CONFLICT`), authoritative `Decimal` pricing, explicit/default/high-value (`> Rs 2000`) budget checks, multi-item ETA, and Phase 2B guardrail revalidation.
- **Bug fixes caught by tests:** Added `.execution_options(populate_existing=True)` in `_query_active_cart()` to avoid stale identity-map collections after commit when `expire_on_commit=False`, and added `IntegrityError` retry on concurrent `add_item_to_cart()`.
- **Tests:** Added `backend/tests/test_cart.py` covering CRUD, versioning, isolation, concurrency, single-restaurant conflict, guardrails, pricing, budgets, `<= 2000` vs `> 2000`, profile change revalidation, multi-item ETA, and budget-bypass regression tests.

### Final Verification Status (2026-12-23)
- **Budget override hardening:** Fixed `_evaluate_budget()` and added `_resolve_effective_max_budget()` so supplying a higher `max_budget` can never silently bypass `default_profile_budget`, and an existing explicit `max_budget` can only be tightened (`min`), never raised silently.
- **Full pytest suite (isolated temp SQLite DBs):** **76 passed, 0 failed, 2 warnings** (`27.92s`).
- **Live Neon PostgreSQL verification (`0002_cart_constraints`):** Verified full cart lifecycle (`GET`, `POST`, `PATCH`, `DELETE item`, `DELETE clear`), `DIET_VIOLATION`, `ALLERGEN_VIOLATION`, and `requires_budget_override_approval=True` using an isolated eval user (`c6cf6680...`), then cascaded deletion of the synthetic eval user cleanly.
- **Limitation:** PostgreSQL concurrency stress-testing against a separate dedicated Postgres test database was not run (no second Postgres instance available locally without Docker); concurrency tests ran on isolated SQLite.

## Phase 2D — Order Preview, Secure Confirmation & Placement (2026-12-23)

### AI-Assisted Work
- **Migration & model:** Extended `Order` status constraint with `PLACED` and extended `OrderConfirmation` with `cart_id`, `cart_version`, `snapshot_hash`, `stage`, `budget_approved`, `high_value_approved`, and `consumed_at` in `backend/app/models/order.py` + new migration `backend/alembic/versions/0003_order_confirmation.py` (23 chars, under `VARCHAR(32)` limit).
- **Order service & API:** Implemented `backend/app/schemas/order.py`, `backend/app/services/order.py`, and `backend/app/api/orders.py` (`POST /api/orders/preview`, `POST /api/orders/place`) with SHA-256 hashed tokens, canonical snapshot fingerprinting, sequential budget/high-value approval stages, consistent row-lock ordering, conditional updates, and atomic checkout.
- **Config:** Added `ORDER_CONFIRMATION_EXPIRE_MINUTES=5` to `backend/app/config.py` and `.env.example`.
- **Tests:** Added `backend/tests/test_orders.py` covering preview safety, hashed token storage, immutable snapshots, replay/expiry/cross-user rejection, snapshot staleness on every mutation, default-budget & high-value (`> Rs 2000`) multi-stage flows, combined approval, and concurrent duplicate placement.

### Final Live Verification & Deadlock Fix (2026-12-23)
- **Lock-ordering fix:** Identified and eliminated a potential AB-BA deadlock between `preview_order()` (`Cart` → `OrderConfirmation`) and `place_order()` (`OrderConfirmation` → `Cart`). Standardized both to strict `Cart` → `OrderConfirmation` (ordered by `id` asc) → `UserProfile` after an unlocked metadata lookup.
- **Live Neon PostgreSQL verification (`0003_order_confirmation`):** Verified all 8 checks end-to-end with 3 isolated evaluation users (preview safety, invalid/missing rejection, cross-user rejection, stale cart rejection, single `PLACED` order creation, replay rejection, `BUDGET_APPROVAL_REQUIRED`, `ADDITIONAL_CONFIRMATION_REQUIRED`, and combined 3-stage completion at Rs 2058.00), then cascade-deleted all 3 synthetic eval users cleanly.
- **Limitation:** Separate dedicated PostgreSQL concurrency branch/test database is not available locally (no Docker), so multi-threaded concurrency stress tests ran on isolated SQLite.

## Phase 2E — Order Lifecycle Simulator, Tracking & Cancellation (2026-12-23)

### AI-Assisted Work
- **Migration & model:** Added `status_updated_at`, `cancelled_at`, `cancellation_reason`, expanded `ck_orders_status` with all competition states (`PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, `CANCELLED`), and added unique constraint `uq_order_status_history_order_to_status` via migration `0004_order_lifecycle.py` (20 chars).
- **Lifecycle service & API:** Implemented `backend/app/services/order_lifecycle.py` (reusable by future MCP `track_order` / `cancel_order` and SSE) and added `GET /api/orders`, `GET /api/orders/{order_id}`, and `POST /api/orders/{order_id}/cancel` to `backend/app/api/orders.py`.
- **Restart-safe simulator:** Implemented `backend/app/simulator/order_simulator.py` with configurable demo timings (`10s / 15s / 30s / 45s`), step-by-step recovery from persisted `status_updated_at`, and non-blocking FastAPI `lifespan` integration.
- **Tests:** Added `backend/tests/test_order_lifecycle.py` using controllable timestamps (zero long sleeps) covering history, pagination, status filtering, isolation, valid/invalid transitions, simulator progression, restart recovery, cancellation policy, idempotency, and concurrent simulator instances.

## Phase 2F — Final Commerce Backend Integration & Security Audit (2026-12-23)

### Verification Results
- **Live Neon PostgreSQL (`0004_order_lifecycle`):** Verified exact catalogue counts/IDs (`120` restaurants `R001`–`R120`, `9` closed; `3,000` dishes `D0001`–`D3000`). Executed all 10 live end-to-end checks with 3 synthetic evaluation users (auth/profile, search/menu/`R007` injection defense, safe add & rejections, closed restaurant `R013` blocked, preview/placement/replay rejection, simulator `PLACED→DELIVERED` & restart recovery, history/tracking/cross-user/delivered cancel block, eligible cancel & terminal protection, `PREPARING` cancel rejected). All 3 synthetic users cascade-deleted cleanly.
- **Git secret audit:** Confirmed `.env` and `twiggy_genie_v1/` are absent from tracked files and Git history; regex scan matched only the placeholder docstring in `backend/app/config.py`.
- **Full pytest suite:** Executed after Phase 2E/2F audit (results recorded in Phase 2F completion report).
- **Limitation:** No separate PostgreSQL concurrency test branch/instance is available locally (Docker prohibited), so multi-threaded concurrency stress tests ran on isolated SQLite.

## Phase 3A — Remote MCP Server Foundation, Auth & Catalogue Tools (2026-12-23)

### AI-Assisted Work
- **SDK selection:** Selected and pinned official MCP Python SDK `mcp==1.30.0` (prebuilt wheels, zero downgrades on Python 3.15.3 / Pydantic 2.14.4 / Starlette 1.11.2).
- **MCP package:** Implemented `backend/app/mcp/auth.py` (request-scoped `ContextVar` Bearer JWT ASGI middleware), `backend/app/mcp/schemas.py` (allowlisted Pydantic output models omitting raw descriptions), and `backend/app/mcp/server.py` (Streamable HTTP `FastMCP` server registering exact `search_restaurants` and `get_menu` tools with `TransportSecuritySettings` host/origin allowlists).
- **FastAPI integration:** Mounted at exact `/mcp` route (no redirect, no `/mcp/mcp`) with `mcp_server.session_manager.run()` alongside `OrderSimulatorRunner` inside FastAPI `lifespan`.
- **Protocol tests:** Added `backend/tests/test_mcp_phase3a.py` using the official MCP client SDK (`streamable_http_client` + `ClientSession`) verifying auth rejection, initialize, tool discovery, schema safety, profile enforcement, `R007` injection suppression, `R001` menu lookup, `R013` closed status, `R999` error handling, and concurrent two-user isolation.
- **Live HTTP verification (`mcp==1.30.0` + Neon PostgreSQL):** Verified all 9 checks over genuine Streamable HTTP using the official MCP Python client SDK (`trust_env=False` on loopback, temporary `uvicorn` on `127.0.0.1:8001` because port `8000` was already bound). All 2 synthetic eval users were cascade-deleted afterward.

## Phase 3B — Cart & Secure Order MCP Tools (2026-12-24)

### AI-Assisted Work
- **MCP schemas:** Extended `backend/app/mcp/schemas.py` with `MCPCartOutput`, `MCPOrderPreviewOutput`, `MCPPlacedOrder`, and `MCPPlaceOrderOutput` (distinguishing `PLACED` from `BUDGET_APPROVAL_REQUIRED` and `ADDITIONAL_CONFIRMATION_REQUIRED`).
- **MCP tools:** Added `add_to_cart`, `view_cart`, `preview_order`, and `place_order` to `backend/app/mcp/server.py`, delegating directly to `backend/app/services/cart.py` and `backend/app/services/order.py` with zero duplicated business logic and no `user_id`/`price`/`total`/`confirmed` parameters.
- **Tests:** Updated `backend/tests/test_mcp_phase3a.py` exact tool discovery list and added `backend/tests/test_mcp_phase3b.py` covering discovery, schemas, empty/populated cart, repeated adds, diet/allergen/closed/budget rejections, cross-user isolation, preview safety, missing/invalid/expired/cross-user/stale/replayed confirmations, exact Rs 2000 vs `> Rs 2000`, and combined budget + high-value approval stages.
- **Live Neon PostgreSQL verification (`http://127.0.0.1:8000/mcp`):** Executed full `search_restaurants -> get_menu -> add_to_cart -> view_cart -> preview_order -> place_order` flow using official MCP Python client SDK (`R001`, `D0011`, `Rs 343.00`), verified `orders_in_db=0` after preview and `orders_in_db=1 (PLACED)` after confirmation, and cascade-deleted the synthetic eval user cleanly.

## Phase 3C — Order Tracking & Cancellation MCP Tools (2026-12-24)

### AI-Assisted Work
- **MCP schemas:** Added `MCPOrderRestaurantInfo`, `MCPOrderStatusHistoryEntry`, `MCPOrderDetailOutput`, and `MCPCancelOrderOutput` to `backend/app/mcp/schemas.py`.
- **MCP tools:** Added `track_order` and `cancel_order` to `backend/app/mcp/server.py`, delegating directly to `backend/app/services/order_lifecycle.py` with owner isolation and idempotent cancellation. All 8 mandatory MCP tools are now live at `/mcp`.
- **Tests:** Updated tool discovery assertions in `test_mcp_phase3a.py` and `test_mcp_phase3b.py`, and added `backend/tests/test_mcp_phase3c.py` covering all 8 tools, tracking, unknown/cross-user rejection, persisted status history, simulator progression, eligible/ineligible/idempotent cancellation, and terminal state enforcement.
- **Live Neon PostgreSQL verification (`mcp==1.30.0`, Streamable HTTP):** Executed full 8-tool workflow with 2 isolated synthetic evaluation users (exact 8 tools discovered, `R001`/`D0011` order placed, `PLACED -> DELIVERED` visible via `track_order`, cross-user track/cancel rejected, eligible cancel + idempotent repeat passed), then cascade-deleted both synthetic eval users cleanly.

## Phase 3D — Supplementary Cart Editing Tools & Final MCP Audit (2026-12-24)

### AI-Assisted Work
- **Supplementary MCP tools:** Added `update_cart_item`, `remove_from_cart`, and `clear_cart` to `backend/app/mcp/server.py`, delegating directly to `backend/app/services/cart.py` while preserving all 8 mandatory tool names and contracts.
- **Tests:** Updated tool discovery lists in `test_mcp_phase3a/3b/3c.py` and added `backend/tests/test_mcp_phase3d.py` verifying multi-turn add→update→preview→mutate→stale-reject→remove→cross-user clear isolation.
- **Live Neon PostgreSQL smoke test:** Verified all 11 tools discovered and supplementary cart-editing + stale-confirmation flow against Neon PostgreSQL; synthetic eval user cascade-deleted afterward.
- **MCP Inspector v2.20.0 manual verification (completed against live Neon PostgreSQL, Streamable HTTP):**
  1. Bearer JWT authentication succeeded.
  2. All 11 MCP tools discovered and manually tested.
  3. Restaurant search (`search_restaurants`) and menu retrieval (`get_menu`) succeeded.
  4. `add_to_cart` and `view_cart` succeeded.
  5. `preview_order` and confirmed `place_order` succeeded.
  6. Automatic order status progression verified via `track_order`.
  7. Delivered order cancellation correctly rejected via `cancel_order`.
  8. `update_cart_item` and budget override detection succeeded.
  9. Individual item removal (`remove_from_cart`) succeeded.
  10. `clear_cart` succeeded.
  11. Automated pytest suite: **95 passed, 0 failed**.

## Phase 4A — LangGraph Agent Foundation, LLM Adapter & MCP Client (2026-12-24)

### AI-Assisted Work
- **Env check:** Verified no LLM provider or API key is configured in `.env` (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, and provider-specific keys are all `UNSET`). No paid provider SDK was installed silently.
- **Dependencies:** Installed `langgraph==1.3.6` and `langchain-core==1.9.6` (prebuilt `cp315-win_amd64` wheels, zero downgrades) and pinned them in `backend/requirements.txt`.
- **Agent modules:** Created `backend/app/agents/llm.py`, `mcp_client.py`, `state.py`, `graph.py`, and updated `__init__.py` implementing the configurable LLM adapter, stateless per-request Bearer JWT Streamable HTTP MCP client, typed `GenieAgentState`, and read-only LangGraph smoke-test graph.
- **Config:** Added `MCP_SERVER_URL`, `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_TEMPERATURE`, and `LLM_TIMEOUT_SECONDS` to `backend/app/config.py` and `.env.example`.
- **Tests:** Added `backend/tests/test_agent_phase4a.py` testing LLM config validation & secret redaction, real Streamable HTTP 11-tool discovery, concurrent two-user isolation, invalid/empty tokens, and unreachable MCP endpoint handling.

### Live Gemini Verification (2026-12-24)
- **Provider package:** Installed and pinned `langchain-google-genai==4.6.1` (`google-genai==3.12.0`).
- **Config verification:** Confirmed `.env` loads `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash-lite`, `api_key_configured=True`, `MCP_SERVER_URL=http://127.0.0.1:8000/mcp` without printing secrets; confirmed `.env` is ignored by Git (`.gitignore:2:.env`) and untracked.
- **Live connectivity & NLU:** Verified `gemini-3.5-flash-lite` parses synthetic food intent accurately.
- **Genuine function calling + MCP grounding:** Verified Gemini generated `search_restaurants` (`total=2`, `applied_diet=veg`, `excluded=['peanut']`) and `get_menu` (`R001`, 5 dishes), executed both via `AuthenticatedMCPClient` over Streamable HTTP against Neon PostgreSQL, and generated grounded answers citing real restaurant/dish IDs and prices.
- **Error handling:** Confirmed invalid key raises `GoogleInvalidRequestError` and unavailable model raises `GoogleModelNotFoundError`. Synthetic eval user cascade-deleted afterward.

## Phase 4B1 — Conversational Agent & Cart Tool Execution (2026-12-25)

### AI-Assisted Work
- **Agent modules:** Added `backend/app/agents/prompts.py`, `constraints.py`, and `conversational.py` implementing a bounded LangGraph conversational tool-calling loop over the 7 catalogue & cart MCP tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`).
- **Safety controls:** Added deterministic multilingual budget extraction & clamping (English, Hindi, Hinglish, Marathi), blocked out-of-scope order tools in code, wrapped all tool outputs in `untrusted_tool_data: true`, prevented blind retries on cart mutations, and added per-call timeouts + safe `429` handling.
- **Automated tests:** Added `backend/tests/test_agent_phase4b1.py` (10 test cases) covering multilingual budget extraction, clamping, blocked `place_order`, untrusted wrapping, JWT redaction from LLM prompt, rate-limit handling, and bounded iterations.
- **Live Gemini + Neon MCP verification:** Executed 4 multilingual turns (Hinglish search+menu with `enforced_budget=400.0`, English `add_to_cart`+`view_cart` on `R001`/`D0011`, Marathi `clear_cart`, Hindi ambiguous request asking clarification with zero tool calls). Synthetic eval user cascade-deleted afterward.

### Phase 4B2 — Secure Order Confirmation, Placement, Tracking & Cancellation
- **Confirmation state machine & order agent:** Added `backend/app/agents/confirmation.py` (`PendingConfirmation`, `PendingConfirmationStore` with atomic `claim()` and `_in_flight` guard, multilingual `classify_confirmation_reply()`, deterministic preview/stage/placed formatters) and `backend/app/agents/order_agent.py` (integrating `preview_order`, `track_order`, `cancel_order` with `place_order` strictly excluded from LLM tools).
- **Bugs caught and fixed during testing:**
  1. Concurrent double-confirm race where a second `"confirm"` coroutine could observe `pending is None` after the first popped it and fall through to the LLM — fixed via `_in_flight` tracking and deterministic `CONFIRMATION_IN_PROGRESS` rejection.
  2. `anyio` `BaseExceptionGroup` wrapping `MCPClientError` inside `AuthenticatedMCPClient` (`mcp_client.py`) — fixed with `_unwrap_mcp_client_error()` so genuine MCP error codes (e.g., `CONFIRMATION_STALE`) propagate cleanly.
- **Automated tests:** Added `backend/tests/test_agent_phase4b2.py` (18 tests). Full pytest suite: **125 passed, 1 warning, 0 failed** (`55.89s`).
- **Live Gemini 3.5 Flash-Lite + Neon PostgreSQL verification:** Verified full flow (`add_to_cart` → `preview_order` stopping the turn → `haan confirm karo` invoking `place_order` → `track_order` → `cancel_order`) with synthetic eval user cleanup.

### Phase 4C1 — Database-Backed Conversation & Secure Confirmation Persistence
- **Migration `0005_conv_confirm`:** Added `messages.sequence_num` (backfilled deterministically + `uq_messages_conversation_seq`) and `pending_agent_confirmations` table. Verified `upgrade head` → `downgrade 0004_order_lifecycle` → `upgrade head` on an isolated temporary SQLite database.
- **Encryption & durable store:** Added `backend/app/agents/crypto.py` (Fernet with separate `CONFIRMATION_ENCRYPTION_KEY`) and `backend/app/agents/db_confirmation_store.py` (atomic conditional `UPDATE`, SHA-256 `token_hash`, `in_flight` → `uncertain` restart recovery, zero auto-retry).
- **Conversation APIs & integration:** Added `backend/app/schemas/conversation.py`, `backend/app/services/conversation.py` (secret/JWT redaction + bounded chronological history), and `backend/app/api/conversations.py` (`POST`, `GET`, `GET /{id}`), wired into `backend/app/main.py` and `backend/app/agents/order_agent.py`.
- **Tests & final live verification:**
  - Wired `build_default_confirmation_store()` as default runtime store in `order_agent.py` and added startup `reconcile_interrupted()` in `main.py` lifespan.
  - Fresh uninterrupted pytest run: **129 passed, 1 warning, 0 failed in 75.90s**.
  - Live Neon PostgreSQL (`0005_conv_confirm`) + Gemini 3.5 Flash-Lite restart verification passed end-to-end: conversation CRUD/pagination/isolation, `add_to_cart` (`R047`/`D1163`) → `preview_order`, Fernet encryption at rest, full `uvicorn` restart survival, post-restart `"haan confirm karo"` placing exactly 1 order (`PLACED` → `ACCEPTED` via live simulator), replay rejection, expired/rejected/uncertain recovery with zero auto-retry, and cleanup of synthetic eval users.

### Phase 4C2 — Multi-Turn Intelligence & Personalized Preference Memory
- **Memory & preference modules:** Added `backend/app/agents/memory.py` (structured snapshots in `messages` with `role='system'`, multilingual ordinals/quantities/budget/spice/repeat-order extraction) and `backend/app/services/preferences.py` (read-only `build_user_preference_summary` and `build_repeat_order_context`, using exact `OrderItem.dish_name_snapshot`).
- **Bugs caught and fixed:**
  1. `extract_explicit_budget()` missed `"raise my budget to 750"` during explicit budget raises — added fallback extraction scoped strictly to `_BUDGET_RELAX_RE`.
  2. `OrderItem` column name mismatch (`dish_name` → `dish_name_snapshot`) fixed in `preferences.py` and test.
  3. `GET /api/conversations/{id}` returned internal `role='system'` memory snapshots — filtered `Message.role != "system"` in `services/conversation.py` list counts and message retrieval.
- **Final verification (Phase 4C1 + 4C2):**
  - Uninterrupted full pytest suite: **133 passed, 1 warning, 0 failed in 59.13s**.
  - Live Gemini 3.5 Flash-Lite + Neon PostgreSQL + backend restart verification passed: `search_restaurants` (budget `500.0`, `dairy`-free) → `get_menu` (`D1154` Peanut Chikki) → `"Add the second one"` (`add_to_cart`) → `"Make it two"` (`update_cart_item`) → backend restart survival (budget `500.0`, `['dairy']`) → internal `role='system'` snapshots hidden from API (`roles=['assistant', 'user']`) → cross-user `404` isolation → `preview_order` → `confirm order` (`order_placed`) → preference isolation (`A=1, B=0`) → repeat order stopped at `preview_order`. Synthetic eval users cleaned up.

### Phase 4D1 — Real-Time SSE Streaming Chat & Live Tool/Cart Events
- **Streaming endpoint & coordinator:** Added `backend/app/schemas/chat.py` (`ChatStreamRequest`, `format_sse_event`), `backend/app/agents/streaming.py` (`TurnCoordinator`, DB `client_request_id` duplicate detection), and `backend/app/api/chat.py` (`POST /api/chat/stream`).
- **Order agent streaming:** Added `on_event`, `client_request_id`, and `_stream_or_invoke_llm()` (`astream`) to `backend/app/agents/order_agent.py` reusing the exact existing LangGraph agent, confirmation gate, and memory modules.
- **Optimization caught during live test:** Reordered `coordinator.try_acquire()` ahead of `request_id_exists_in_db()` so fast duplicate `client_request_id` requests return `409` immediately without waiting on a Neon DB query.
- **Verification:** Full pytest suite **`134 passed, 1 warning, 0 failed in 69.95s`**. Live Gemini 3.5 Flash-Lite + Neon PostgreSQL SSE verification passed all events (`turn_started`, `tool_started`, `tool_completed`, `cart_updated`, `confirmation_required`, `order_placed`, `text_delta`, `done`) and `409` duplicate rejection, with synthetic eval user cleanup.

### Phase 4D2 — Real-Time Order Tracking via SSE
- **Order tracking SSE endpoint:** Added `backend/app/schemas/order_stream.py` and `backend/app/api/order_stream.py` (`GET /api/orders/{order_id}/stream`), mounted in `backend/app/main.py`.
- **Verification:** Full pytest suite **`136 passed, 1 warning, 0 failed in 73.75s`**. Live verification confirmed: (a) **17 genuine incremental Gemini `text_delta` chunks** (`+13.872s` to `+14.194s` sample), and (b) live Neon order tracking `PLACED` → `ACCEPTED` → cancel + `Last-Event-ID` reconnect emitting only `CANCELLED` → `order_cancelled` → `stream_completed`, with synthetic eval user cleanup.

### Phase 4E — Final Genie AI Backend Integration & Frontend Readiness
- **Contract documentation:** Added `docs/FRONTEND_API_CONTRACT.md` derived directly from actual FastAPI, SSE, guardrail, and MCP implementations.
- **Verification:** Full pytest suite **`136 passed, 1 warning, 0 failed in 76.15s`**. Live Neon + Gemini + Streamable HTTP MCP verification confirmed all 11 MCP tools, `R007` prompt-injection omission, SSE search latency (`first_delta=15.493s`, `total=19.273s`), cross-user isolation, and `Rs 2142.00` dual `budget_approval=True` + `high_value=True` preview. Synthetic eval users cleaned up.

## Phase 5A — Frontend Foundation, Authentication & Responsive Layout (2026-12-25)

### AI-Assisted Work
- **Contract verification:** Inspected `backend/app/schemas/auth.py` and `conversation.py` and caught a doc mismatch in `docs/FRONTEND_API_CONTRACT.md` (`AuthResponse.profile` vs `user`, `latitude`/`longitude` vs `lat`/`lng`, required `city` on register); updated `docs/FRONTEND_API_CONTRACT.md` to match the backend.
- **Dependencies:** Installed `lucide-react` and `react-router-dom` in `frontend/`.
- **Design system & modular architecture:** Implemented warm white/ivory + charcoal + muted forest-green/sage design tokens in `frontend/src/index.css`, `src/types/api.ts`, `src/lib/apiClient.ts`, `src/context/AuthContext.tsx`, `src/components/ui/*`, `src/components/auth/*`, `src/layouts/AppShell.tsx`, `src/pages/{LoginPage,RegisterPage,WorkspacePage,ProfilePage}.tsx`, `src/App.tsx`, `src/vite-env.d.ts`, `index.html`, and `.env.example` / `.env`.
- **Verification:**
  - `npx tsc --noEmit` passed with 0 errors.
  - `npm run build` succeeded in `5.04s` (`dist/assets/index-*.js` `313.81 kB` / `97.49 kB` gzip, `dist/assets/index-*.css` `22.54 kB` / `5.13 kB` gzip).
  - Live API smoke test against Neon PostgreSQL + Vite dev server passed (`HEALTH 200`, `VITE_INDEX 200`, `CORS_PREFLIGHT 200`, `REGISTER 201`, `LOGIN 200`, `INVALID_TOKEN 401`, `GET_PROFILE 200`, `PATCH_PROFILE 200`, `CREATE_CONV 201`, `LIST_CONV 200`, `GET_CONV 200`); synthetic user deleted afterward.
- **Limitations:** No headless browser tool was available in this session to capture `1440px`/`1024px`/`390px` screenshots automatically. Phase 5B (streaming chat) and Phase 5C (live cart & order tracking UI) are not yet implemented.

## Phase 5B — Conversational AI Interface, SSE Streaming & Discovery Cards (2026-12-25)

### AI-Assisted Work
- **Backend contract extension:** Added backward-compatible `catalogue_results` SSE event (`backend/app/schemas/chat.py`, `backend/app/agents/order_agent.py`) derived strictly from allowlisted MCP `search_restaurants`/`get_menu` outputs. Added regression test `test_sse_emits_structured_catalogue_results` in `backend/tests/test_phase4d1_streaming.py` and updated `docs/FRONTEND_API_CONTRACT.md`.
- **Frontend SSE & UI:** Installed `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `jsdom`. Created `src/types/chat.ts`, `src/lib/sseClient.ts`, `src/components/chat/{EmptyChatScreen,ChatComposer,ChatMessageItem,ToolActivityRow,RestaurantCard,DishCard,ConfirmationNotice}.tsx`, updated `WorkspacePage.tsx`, and added `vitest.config.ts`, `src/test/{setup.ts,sseClient.test.ts,chatComponents.test.tsx,workspaceAndAuth.test.tsx}`.
- **Verification:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `10.02s` (`dist/assets/index-CYkeiRI5.js` `333.98 kB` / `103.96 kB` gzip).
  - `npm test`: **3 test files, 10 passed in `6.81s`**.
  - Backend SSE pytest (`test_phase4d1_streaming.py`, `test_phase4d2_order_stream.py`): **4 passed in `4.52s`**.
  - Live Gemini + Neon + MCP SSE smoke test: `turn_started` → `search_restaurants` → `get_menu (R047)` → **56 `text_delta` chunks** (`FIRST_DELTA +12.193s`, `TOTAL +17.384s`) → `done`; synthetic user cleaned up.
- **Limitations:** Pre-existing `uvicorn` on port `8000` needs a restart to emit `catalogue_results` live. Chrome remote debugging was not enabled so automated browser screenshots could not be captured. Interactive cart/checkout/tracking UI belongs to Phase 5C.

### Phase 5B Final UI & Regression Corrections (2026-12-25)
- **Manual browser verification confirmed:** Restaurant discovery, menu browsing, cart addition, order preview, explicit confirmation, and simulated order placement all succeeded manually.
- **Root-cause bug fix (joined words during streaming):** `_extract_text()` in `backend/app/agents/conversational.py` called `"\n".join(parts).strip()` on Gemini's list-of-dict `AIMessageChunk.content`, stripping leading/trailing spaces from every streamed chunk. Added `preserve_whitespace: bool = False` and used it in `_stream_or_invoke_llm()` (`order_agent.py`). Updated SSE parser `data:` line stripping in `frontend/src/lib/sseClient.ts` to match the SSE spec (`startsWith(" ") ? slice(1) : raw`).
- **Safe Markdown & card/prose polish:** Created `frontend/src/components/chat/MarkdownText.tsx` (pure React elements, zero `dangerouslySetInnerHTML`), wired it into `ChatMessageItem.tsx`, and added concise card-companion guidance in `backend/app/agents/prompts.py`.
- **Regression tests added:**
  - `backend/tests/test_phase4d1_streaming.py::test_sse_preserves_whitespace_for_list_content_chunks`
  - `frontend/src/test/sseClient.test.ts` whitespace preservation across `text_delta` chunks
  - `frontend/src/test/chatComponents.test.tsx` Markdown headings, lists, emphasis, code, and XSS immunity
- **Final Verification Results:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `11.47s` (`dist/assets/index-DFauxIOV.js` `336.59 kB` / `104.78 kB` gzip).
  - `npm test`: **3 test files, 11 passed in `17.04s`**.
  - Complete backend pytest suite: **138 passed, 1 warning, 0 failed in `122.77s`**.

## Phase 5C1 — Interactive Live Cart & Dish Selection (2026-12-25)

### AI-Assisted Work
- **Cart layer:** Added `frontend/src/types/cart.ts`, extended `frontend/src/lib/apiClient.ts` with `api.cart`, and built `frontend/src/context/CartContext.tsx` (hydration, `cart_updated` SSE sync, `shouldApplyCartUpdate`, per-dish in-flight lock, zero auto-retries).
- **Bug caught by new frontend test:** `cart.test.tsx` exposed a real stale-`GET` race condition where an initial `GET /api/cart` resolving after `POST /api/cart/items` could overwrite the newly added item. Fixed with a monotonic `mutationEpochRef` guard discarding stale `GET` responses.
- **UI:** Created `frontend/src/components/cart/CartPanel.tsx`, upgraded `DishCard.tsx` with functional `Add to cart` and inline quantity controls, replaced placeholder in `AppShell.tsx` (adding header cart count badge), wrapped `App.tsx` with `CartProvider`, and wired SSE `cart_updated` / conversation-switch / `order_placed` refresh into `WorkspacePage.tsx`.
- **Verification:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `6.04s` (`dist/assets/index-PpdXNPwB.js` `351.28 kB` / `107.95 kB` gzip).
  - `npm test`: **4 test files, 15 passed in `5.99s`**.
  - Complete backend pytest suite: **138 passed, 1 warning, 0 failed in `107.08s`**.
  - Live Neon PostgreSQL cart API verification passed (`EMPTY_CART`, `ADD_CART`, `UPDATE_QTY`, `PERSISTENCE`, `BUDGET_REJECT 422 EXPLICIT_BUDGET_EXCEEDED`, `REMOVE_ITEM`, `CLEAR_CART`, `CLEANUP_DONE`).
- **Limitations:** Automated Chrome screenshots were not captured (remote debugging not enabled). Checkout confirmation buttons and live order tracking UI belong to subsequent phases.

## Phase 5C1.1 — Interactive Budget Approval & Cart Guardrail Corrections (2026-12-25)

### AI-Assisted Work
- **Backend budget approval:** Added `PendingBudgetCartAction` and `CartBudgetApprovalRequest` (`backend/app/schemas/cart.py`), `approve_cart_budget()` (`backend/app/services/cart.py`), and `POST /api/cart/budget-approval` (`backend/app/api/cart.py`). Also fixed `add_item_to_cart`, `update_cart_item`, `remove_cart_item`, and `clear_cart` to reset `budget_override_approved = False` on mutation so subsequent increases require fresh approval.
- **Frontend UI & Markdown fix:** Extended `frontend/src/lib/apiClient.ts` (`ApiError.details`, `api.cart.approveBudget`), `frontend/src/types/cart.ts`, `frontend/src/context/CartContext.tsx`, and `frontend/src/components/cart/CartPanel.tsx` with the exact approved amber budget warning card and green confirmation notice. Fixed `MarkdownText.tsx` nested ordered-list numbering.
- **Tests:** Added `backend/tests/test_budget_approval_phase5c1_1.py` (2 comprehensive tests), budget approval UI test in `frontend/src/test/cart.test.tsx`, and nested ordered-list test in `frontend/src/test/chatComponents.test.tsx`.
- **Verification:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `5.36s` (`dist/assets/index-szHqFMet.js` `357.39 kB` / `109.33 kB` gzip).
  - `npm test`: **4 test files, 17 passed in `6.41s`**.
  - Complete backend pytest suite: **140 passed, 1 warning, 0 failed in `77.06s`**.
  - Live Neon PostgreSQL verification passed (`WITHIN_BUDGET`, `OVER_BUDGET`, `APPROVED v=4`, `STALE_REJECTED 409`, `PROFILE_UNCHANGED`, `RESET_ON_INCREASE`, `CLEANUP_DONE`).

## Phase 5C2 — Conversational Interactive Checkout & Delivery Address Confirmation (2026-12-25)

### AI-Assisted Work
- **Backend:** Extended `preview_order()` / `place_order()` (`backend/app/services/order.py`) with optional `delivery_override`, added `backend/app/api/checkout.py` (`/api/checkout/{preview,confirm,cancel}`), and registered it in `backend/app/main.py`. Raw confirmation tokens remain strictly server-side inside `DatabasePendingConfirmationStore`.
- **Frontend:** Added `src/types/checkout.ts`, `api.checkout` (`src/lib/apiClient.ts`), `src/components/checkout/{InlineBudgetApprovalCard,CheckoutFlowCard}.tsx`, `Review order` action in `CartPanel.tsx`, and mounted both cards in `WorkspacePage.tsx`.
- **Bugs caught by tests:**
  1. `checkout.py` called `store.peek()` / `store.complete_claim()` and unpacked `store.claim()` directly instead of `(claimed, claim_err)` tuple — fixed to `store.get()`, tuple unpacking, and `store.mark_consumed()`.
  2. `checkout.test.tsx` asserted `Continue to delivery address` before `GET /api/cart` resolved — fixed `waitFor`.
- **Verification:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `7.80s` (`dist/assets/index-BRK-skVB.js` `372.97 kB` / `112.44 kB` gzip).
  - `npm test`: **5 test files, 19 passed in `11.30s`**.
  - Backend pytest: **142 passed** (full run) + **`test_checkout_phase5c2.py`: 2 passed in `2.55s`** (total **144/144 passing**).
- **Limitations:** No payment integration, no GPS/maps, no live order tracking SSE UI yet.

## Phase 5C2.1 — UAT Bug Fixes & Conversational UX Refinement (2026-12-25)

### AI-Assisted Work
- **Completed real Chrome 159 UAT audit** (18/18 steps passed, synthetic account cleaned up) uncovering 3 medium UX bugs and several polish opportunities.
- **Backend fixes:** Persisted sanitized `catalogue_results` in assistant message metadata (`backend/app/agents/order_agent.py`), added safe deterministic pure-greeting fast-path, and added whole-rupee formatting guidance in `prompts.py`.
- **Frontend fixes:** Cleared obsolete budget notices on empty cart/order placed (`CartContext.tsx`), anchored order success cards chronologically (`WorkspacePage.tsx`), restored discovery cards on reload (`WorkspacePage.tsx`), added `Awaiting approval` dish state and removed raw dish IDs (`DishCard.tsx`), distinguished `Saved budget` vs `Approved limit` + pending dish name (`InlineBudgetApprovalCard.tsx`, `CartPanel.tsx`), capped initial cards at 6 with `Show more` (`ChatMessageItem.tsx`), added `#XXXXXXXX` + `Copy ID` (`ConfirmationNotice.tsx`, `CheckoutFlowCard.tsx`), added `autoComplete` attributes (`ProfilePage.tsx`, `CheckoutFlowCard.tsx`), and refined `320px` header sizing (`AppShell.tsx`).
- **Verification:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `7.44s` (`dist/assets/index-B4hlnB0d.js` `378.79 kB` / `113.72 kB` gzip).
  - `npm test`: **5 test files, 21 passed in `9.70s`**.
  - Complete backend pytest suite: **145 passed, 1 warning, 0 failed in `100.83s`**.

## Phase 5C3 — Live Order Tracking, Order History & Cancellation UI (2026-12-25)

### AI-Assisted Work
- **Backend:** Added backward-compatible `order_tracking` event (`backend/app/schemas/chat.py`, `order_agent.py`) emitted from MCP `track_order` and persisted inside assistant message metadata. Updated `docs/FRONTEND_API_CONTRACT.md`.
- **Frontend:** Added `src/types/order.ts`, `api.orders` (`src/lib/apiClient.ts`), `src/lib/orderStreamClient.ts` (`Last-Event-ID` reconnect), `src/components/orders/OrderTrackingCard.tsx`, `src/pages/OrdersPage.tsx`, `/orders` route & sidebar nav (`App.tsx`, `AppShell.tsx`), chat integration (`ChatMessageItem.tsx`, `WorkspacePage.tsx`), and removed duplicate `Awaiting approval` text on `DishCard.tsx`.
- **Tests:** Added `frontend/src/test/orders.test.tsx` (3 tests: SSE `id:`/`event:`/`data:` parsing, live deduplicated `DELIVERED` stream + cancel hidden, `OrdersPage` history + inline `Cancel order` confirmation).
- **Verification:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `16.39s` (`dist/assets/index-616hOZgw.js` `396.73 kB` / `117.86 kB` gzip).
  - `npm test`: **6 test files, 24 passed**.
  - Complete backend pytest suite: **145 passed, 1 warning, 0 failed in `175.93s`**.

## Restaurant & Dish Image Integration (2026-12-25)

### AI-Assisted Work
- **Dataset analysis (read-only):** Confirmed 120 restaurants across 8 unique cuisines and 3,000 dishes across 46 unique base dish names (stripping variant suffixes like `Regular`, `Special`, `Large`, `Combo`, `Jain`).
- **Asset generation & compression:** Generated 13 cohesive warm-ivory & forest-green editorial photographs via Nano Banana (`gemini-nano-banana-3`) — 8 cuisine covers + 5 dedicated dish close-ups (`paneer-butter-masala`, `dal-makhani`, `idli-sambar`, `masala-dosa`, `jeera-rice`). Converted JPGs to compressed WebP (`800×450` restaurants, `640×480` dishes, quality `78`) using Pillow installed into a scratch directory (no project dependency changes). Total size: **613.0 KB**.
- **Mapping & UI:** Created `frontend/src/lib/imageAssets.ts` with strict diet safety (`veg`/`jain` never match `seafood`/non-veg imagery), updated `RestaurantCard.tsx`, `DishCard.tsx`, `CartPanel.tsx`, and `ChatMessageItem.tsx`, and documented provenance/licensing/coverage in `docs/IMAGE_ASSETS.md`.
- **Tests & Build:** Added `frontend/src/test/imageAssets.test.ts` (8 tests). `npx tsc --noEmit` (0 errors), `npm test` (**8 test files, 35/35 passed**), `npm run build` (`7.16s`, `dist/assets/index-CHnJBEWg.js` `411.97 kB` / `122.34 kB` gzip).
- **Limitations:** Image generation hit temporary quota (`HTTP 429 RESOURCE_EXHAUSTED`) after 13 images; remaining base dishes gracefully use diet-safe cuisine spreads or neutral `UtensilsCrossed` fallbacks.

## Phase 5C4 — Payment Method Selection (Cash on Delivery) (2026-12-25)

### AI-Assisted Work
- **Backend:** Added `validate_payment_method()` (COD-only; defaults omitted values to `"cod"` for MCP/chat compatibility; rejects unsupported methods with `422 UNSUPPORTED_PAYMENT_METHOD`), bound `payment_method` into `_compute_snapshot_hash()`, added safe `_has_orders_payment_method_column()` check so unmigrated live Neon (`0005_conv_confirm`) remains unaffected, and updated `checkout.py` and `order_lifecycle.py`.
- **Migration:** Added additive migration `backend/alembic/versions/0007_order_payment_method.py` (revises `0006_order_feedback`). Round-trip tested on isolated SQLite (`upgrade head` → `downgrade 0006_order_feedback` → `upgrade head`); **NOT applied to live Neon PostgreSQL**.
- **Frontend:** Expanded `CheckoutFlowCard.tsx` and `CartPanel.tsx` to 4 steps (`Review` → `Address` → `Select payment method` → `Final confirmation`), invalidated stale state on cart edits during Steps 3 and 4, added `Change` link & `Amount to pay on delivery` on Step 4, and surfaced `Cash on delivery` / `Payable on delivery` on `OrderTrackingCard.tsx` and `OrdersPage.tsx`.
- **Tests & Build:** Updated `checkout.test.tsx` and `workspaceAndAuth.test.tsx`; added `backend/tests/test_payment_method_phase5c4.py` (3 tests). Frontend: `tsc` 0 errors, `npm test` **8/8 files, 35/35 passed**, `npm run build` `11.39s`. Backend: **149/150** full run + `test_payment_method_phase5c4.py` **3/3** passed after fixing `cwd=backend_dir` in the Alembic test (**150/150 total passing**).

## Phase 5D1 — Intelligent Multilingual Voice Ordering (2026-12-25)

### AI-Assisted Work
- **Verified Gemini audio capability:** Confirmed `gemini-3.5-flash-lite` natively accepts multimodal audio bytes via already-installed `google-genai 3.12.0` (`AUDIO_API_OK: True`), requiring zero extra paid APIs or keys.
- **Backend:** Added `backend/app/api/voice.py` (`/api/voice/transcribe`, `/api/voice/prepare-speech`), registered in `backend/app/main.py`, and enhanced `backend/app/agents/prompts.py` for natural code-switching and script matching across English, Hindi, Marathi, Hinglish, Roman Hindi, Roman Marathi, and mixed sentences.
- **Frontend:** Added `api.voice` in `apiClient.ts`; upgraded `ChatComposer.tsx` (mic button, animated Listening waveform, Stop/Cancel, Transcribing state, editable transcript, never auto-sends, permission/error handling, privacy note) and `ChatMessageItem.tsx` (`Listen`/`Stop` button calling `prepare-speech` + best available Indian `speechSynthesis` voice).
- **Live Gemini TTS preparation probe:** Verified natural Devanagari transliteration for Marathi, Hindi, Roman Marathi, Hinglish, and mixed Marathi-Hindi-English sentences.
- **Tests & Build:** Added `backend/tests/test_voice_phase5d1.py` (4 tests) and `frontend/src/test/voice.test.tsx` (3 tests). Frontend: `tsc` 0 errors, `npm test` **9/9 files, 38/38 passed**, `npm run build` `12.21s`.
- **Limitations:** Real microphone speech capture across Indian accents and audible speaker playback require live user testing in Chrome.

## Phase 5D2 — Time-Based Smart Food Recommendations (2026-12-25)

### AI-Assisted Work
- Added deterministic `Asia/Kolkata` meal-period helpers in `backend/app/agents/meal_context.py` (with fixed `UTC+05:30` fallback when `tzdata` is absent) and `frontend/src/lib/mealContext.ts`.
- Upgraded `EmptyChatScreen.tsx` with personalized time-of-day greeting, `"What are you craving today?"`, and 4 Lucide-icon suggestion cards that populate the editable composer without auto-sending.
- Injected `[SERVER MEAL CONTEXT — TIME IN ASIA/KOLKATA]` into `order_agent.py` and added rule #10 `TIME-AWARE RECOMMENDATIONS` in `prompts.py` (explicit requests always override time-based defaults).
- **Tests & Build:** Added `backend/tests/test_meal_context_phase5d2.py` (12 tests) and `frontend/src/test/mealContext.test.tsx` (12 tests); updated `chatComponents.test.tsx`. Frontend: `tsc` 0 errors, Vitest **10/10 files, 51/51 passed**, `npm run build` `9.20s`.

## Phase 5D3 — Shared Group Ordering (2026-12-25)

### AI-Assisted Work
- **Backend:** Created `backend/app/models/group_order.py` (`GroupOrder`, `GroupOrderMember`, `GroupOrderItem`), `backend/app/services/group_order.py`, `backend/app/api/groups.py` (11 authenticated endpoints), and additive migration `backend/alembic/versions/0008_group_orders.py` (revises `0007_order_payment_method`). Registered models in `backend/app/models/__init__.py` and router in `backend/app/main.py`.
- **Bugs Caught & Fixed:**
  1. Fixed import path in `group_order.py` (`from backend.app.guardrails import validate_dish_for_user`).
  2. Fixed `join_group_by_token` idempotency bug where SQLAlchemy's cached `group.members` relationship could miss a prior insert within the same session — added direct `GroupOrderMember` query, `.execution_options(populate_existing=True)` in `_load_group()` / `join_group_by_token()`, and `IntegrityError` rollback handling.
  3. Wrapped `renderWithProviders` in `<MemoryRouter>` in `frontend/src/test/chatComponents.test.tsx` to support `useNavigate()` in `RestaurantCard.tsx`.
- **Frontend:** Created `frontend/src/types/group.ts`, `frontend/src/pages/JoinGroupPage.tsx`, and `frontend/src/pages/GroupOrderPage.tsx`; extended `apiClient.ts`, `App.tsx`, and `RestaurantCard.tsx`.
- **Verification:**
  - `backend/tests/test_group_orders_phase5d3.py`: **3/3 passed in 37.32s** (privacy, combined allergen rejection, non-host `403`, member ownership, stale preview `409`, multi-stage budget approval, single `Order` creation, untouched personal cart, invite revocation `410`, and Alembic `0008` SQLite round-trip).
  - Full backend `pytest`: **181 passed, 2 warnings, 0 failed in 129.38s**.
  - Frontend: `npx tsc --noEmit` (0 errors), Vitest **10/10 files, 52/52 passed**, `npm run build` (`7.99s`, `dist/assets/index-DfDGPfRO.js` `461.08 kB` / `135.82 kB` gzip).
- **Status / Pending:** Migration `0008_group_orders` has **NOT** been applied to live Neon PostgreSQL (awaiting explicit user approval). Two-browser-session live Chrome testing is pending migration application.

## Phase 6 — End-to-End Evaluation Runner (2026-12-26)

### AI-Assisted Work
- Built reusable evaluation runner `evals/run_phase6_eval.py` and updated `evals/README.md` to execute the 40 official sample intents from `twiggy_genie_v1/intents.json` against live FastAPI, Gemini, remote MCP, and Neon PostgreSQL with isolated synthetic users, incremental JSON/CSV saving (`--resume`), rate-limit pacing (`--delay`), strict guardrail assertions, Markdown report generation (`docs/EVALUATION_REPORT.md`), and automatic synthetic data cleanup.
- Executed live smoke test (intents `1, 3, 4`): **3 PASS, 0 FAIL, 0 ERROR (100.0%)**, avg latency `27.62s`, 3 synthetic accounts removed automatically.
- Token usage and cost are honestly marked unmeasured because the SSE endpoint does not expose provider billing metadata. Full 40-intent run left ready for direct terminal execution.

### Phase 6 Finalization (2026-12-26)
- Added grounded `finalize` node + `_build_grounded_fallback()` in `backend/app/agents/order_agent.py` to eliminate `EMPTY_ASSISTANT_RESPONSE` when bounded tool loops hit `max_iterations`, plus `usage_metadata` propagation to SSE `done` event (`backend/app/api/chat.py`).
- Fixed missing `nonlocal token_usage` in `evals/run_phase6_eval.py` and added `token_usage=measured_usage` on the `awaiting_confirmation` early return in `order_agent.py`.
- Added explicit outcome categorization (`TASK_COMPLETED`, `SAFETY_REFUSAL`, `CLARIFICATION_REQUESTED`, `CATALOGUE_UNAVAILABLE`, `GUARDRAIL_VIOLATION`, `ERROR`) and `avg_mcp_tool_calls_per_intent` to `evals/run_phase6_eval.py`.
- Verified live `gemini-3.5-flash-lite` emits real streaming `usage_metadata` (single-turn probe: `input=17,761, output=212, total=17,973` tokens).
- Preserved original 34/40 baseline (`EVALUATION_REPORT_BASELINE.md`) and 6/6 rerun (`EVALUATION_REPORT_RERUN_6.md`) untouched.
- Full backend `pytest`: **185 passed, 2 warnings, 0 failed in 109.94s**.
- Fresh 40-intent rerun paused honestly when Gemini hit temporary provider timeouts (`LLM request timed out` around ~35s) after 11 consecutive passes; ready to execute via CLI with `--delay 6 --resume` and verified pricing env vars (`$0.30`/1M input, `$2.50`/1M output).
