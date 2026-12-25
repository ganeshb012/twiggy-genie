# System Architecture — Twiggy Genie

## 1. High-Level Architecture

Twiggy Genie is designed as a modular monolith that cleanly separates API routing, authentication, persistence, future MCP tooling, guardrails, conversational agents, and delivery simulation.

```text
React + Vite Frontend ──(HTTP / SSE)──► FastAPI Backend (Twiggy Commerce API)
                                              │
          Remote MCP Server ──(Bearer JWT)────┼──► Auth & Profile Module
                                              ├──► Guardrails (Untrusted Data)
                                              ├──► Commerce Services (Phase 2)
                                              ├──► Delivery Simulator (Phase 2)
                                              └──► PostgreSQL / Neon (SQLAlchemy 2 + Alembic)
```

## 2. Component Responsibilities (Phase 1)

| Module | Responsibility |
| --- | --- |
| `backend/app/config.py` | Typed environment configuration via `pydantic-settings` |
| `backend/app/constants.py` | Supported diets, allergens, deterministic city-center coordinates |
| `backend/app/database/` | SQLAlchemy declarative `Base`, lazy engine & session factory |
| `backend/app/models/` | 12 relational ORM tables with constraints, indexes & cascades |
| `backend/app/auth/` | Salted `scrypt` password hashing, signed JWT creation/validation, FastAPI `get_current_user` dependency |
| `backend/app/schemas/` | Strict Pydantic v2 contracts (`extra="forbid"` to prevent mass-assignment) |
| `backend/app/api/` | `health`, `auth`, `profile`, and `eval` routers |
| `backend/app/services/seed.py` | Idempotent catalogue upsert from official JSON files |
| `backend/app/services/eta.py` | Deterministic Haversine distance & delivery ETA estimation |
| `backend/app/services/catalogue.py` | Reusable restaurant search, menu filtering, availability & sorting services (shared by REST, MCP, and agent layers) |
| `backend/app/guardrails/schemas.py` | Typed `ValidationResult`, machine-readable `GuardrailErrorCode`, and allowlisted `SafeRestaurantSummary` |
| `backend/app/guardrails/allergens.py` | Allergen alias normalization, ambiguous-term rejection, and conservative metadata parsing (fail-closed) |
| `backend/app/guardrails/engine.py` | Centralized deterministic diet, allergen, availability, and dish-selection guardrail engine |
| `backend/app/guardrails/text_safety.py` | Defense-in-depth sanitization + allowlisted `build_safe_restaurant_summary()` (excludes raw `description`) |
| `backend/app/api/restaurants.py` | Authenticated REST endpoints for restaurant search, details, and menus |
| `backend/app/services/cart.py` | Reusable versioned cart service (single-restaurant enforcement, Decimal pricing, budget rules, guardrail revalidation) |
| `backend/app/api/cart.py` | Authenticated cart endpoints (`GET /api/cart`, `POST/PATCH/DELETE /api/cart/items`, `DELETE /api/cart`) |
| `backend/app/services/order.py` | Order preview, canonical SHA-256 snapshot binding, single-use multi-stage confirmation, and atomic order creation |
| `backend/app/api/orders.py` | Authenticated `POST /api/orders/preview` and `POST /api/orders/place` endpoints |
| `backend/app/services/order_lifecycle.py` | Reusable state machine, order history/tracking, atomic transitions, and cancellation policy (shared by REST, MCP `track_order`/`cancel_order`, and future SSE) |
| `backend/app/simulator/order_simulator.py` | DB-backed, restart-safe accelerated order lifecycle simulator run via FastAPI `lifespan` + `asyncio.to_thread` |
| `backend/alembic/` | Schema migrations (`0001_initial_schema`, `0002_cart_constraints`, `0003_order_confirmation`, `0004_order_lifecycle`) |

Future modules (`mcp/`, `agents/`, `simulator/`) are scaffolded as packages for subsequent phases.

### Phase 2A Design Decisions
- **Same-dish conjunction:** When multiple dish filters are supplied on `GET /api/restaurants`, filtering runs per dish so the exact same dish satisfies every active constraint simultaneously.
- **Conservative profile merging:** User profile diet is never relaxed by query parameters (`jain > veg > eggetarian > nonveg`), and query `exclude_allergens` are unioned with profile allergens.
- **Deliverability & availability:** Closed restaurants (`is_open=false`) are excluded from default search results and explicitly marked (`is_deliverable=false`, `unavailable_reason="closed"` or `"outside_delivery_city"`) when browsed directly.
- **Deterministic ETA:** Configurable `DELIVERY_SPEED_KMH` (`25.0`), `DELIVERY_ROAD_FACTOR` (`1.25`), and `DELIVERY_MIN_TRAVEL_MINUTES` (`5`) produce reproducible integer ETAs with zero randomness.
- **Untrusted text sanitization:** `sanitize_untrusted_description()` strips embedded prompt-injection directives at response time and sets `has_untrusted_description=true` without mutating the database rows.

### Phase 2B Guardrail Rules & Error Codes
- **Exact diet rules:** `veg` (`veg_type == "veg"`), `jain` (`veg_type == "veg"` AND `jain_friendly == true`), `eggetarian` (`veg_type in {"veg","egg"}`), `nonveg` (all allowed). Profile diet can only be tightened, never relaxed.
- **Allergen normalization:** Maps unambiguous aliases (`peanuts`→`peanut`, `soya`→`soy`, `milk`/`paneer`→`dairy`, `prawns`→`shellfish`, etc.) to the 7 official keys. Unknown values raise `INVALID_ALLERGEN`; ambiguous values (`nut`, `nuts`, `seafood`) require clarification instead of guessing.
- **Fail-closed metadata:** Missing (`None`), non-list, or unrecognized dish allergen/diet metadata fails validation rather than assuming safety. Validation is strictly catalogue-based and does not guarantee real-world kitchen cross-contact safety.
- **Machine-readable error codes:** `DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `INVALID_ALLERGEN`, `RESTAURANT_CLOSED`, `OUTSIDE_DELIVERY_CITY`, `DISH_NOT_FOUND`, `RESTAURANT_NOT_FOUND`.
- **Allowlisted LLM/MCP summaries:** `build_safe_restaurant_summary()` omits raw `description` entirely so even novel unseen injections cannot enter LLM prompt context.

### Phase 2C Cart & Budget Design Decisions
- **One active cart per user:** Enforced by partial unique index `uq_carts_one_active_per_user ON carts (user_id) WHERE status = 'active'` plus `IntegrityError` retry handling and row locking (`FOR UPDATE` on PostgreSQL).
- **Cart versioning:** Every actual mutation increments `carts.version` so Phase 2D order confirmations become stale if the cart changes.
- **Single-restaurant cart:** Adding from another restaurant returns `409 CART_RESTAURANT_CONFLICT`; items are never silently replaced unless `replace_cart=true` is explicitly provided.
- **Authoritative Decimal pricing:** All prices are read from PostgreSQL `dishes.price` using `Decimal` arithmetic (`ROUND_HALF_UP`). Client-supplied prices/totals are forbidden (`extra="forbid"`). Delivery fee and tax default to `0.00` because the official dataset defines no extra charges.
- **Budget rules:** Explicit `max_budget` is a hard cap (`422 EXPLICIT_BUDGET_EXCEEDED`) and can only be tightened (`min(existing, requested)`), never silently raised. Even if a higher `max_budget` is supplied, exceeding the user's `default_profile_budget` still sets `budget_compliant=false` and `requires_budget_override_approval=true`. Totals strictly above `Rs 2000.00` return `requires_additional_confirmation=true`.
- **Multi-item ETA assumption:** `max(prep_minutes across cart items) + travel_minutes`.

### Phase 2D Order Confirmation & Atomic Placement
- **Backend-enforced confirmation:** Orders can never be created without presenting a valid, unexpired, single-use confirmation token (`secrets.token_urlsafe(32)`) whose SHA-256 hash is stored in `order_confirmations`. Raw tokens are never logged.
- **Canonical snapshot binding:** Every confirmation stores a SHA-256 fingerprint (`snapshot_hash`) covering `user_id`, `cart_id`, `cart_version`, `restaurant_id`, exact items/quantities/prices, totals, delivery address/coordinates, effective diet, excluded allergens, and budgets. Any drift returns `409 CONFIRMATION_STALE`.
- **Multi-stage approvals:**
  1. `initial` (from `POST /api/orders/preview`).
  2. If default profile budget is exceeded → consumes previous token, issues fresh `budget_approval` token, returns `409 BUDGET_APPROVAL_REQUIRED`.
  3. If total strictly exceeds `Rs 2000.00` → consumes previous token, issues fresh `high_value` token, returns `409 ADDITIONAL_CONFIRMATION_REQUIRED`.
  4. Both stages apply sequentially when both conditions hold. Explicit `max_budget` remains a hard cap and cannot be bypassed.
- **Atomic transaction & concurrency:** Enforces one canonical lock order across **all** multi-table operations (`Cart` → `OrderConfirmation` ordered by `id` asc → `UserProfile`) to eliminate AB-BA deadlocks between concurrent `preview_order` and `place_order`. Uses conditional `UPDATE ... WHERE status = 'pending'` / `WHERE status = 'active' AND version = :v`, creates `Order(status="PLACED")`, immutable `OrderItem` snapshots, and initial `OrderStatusHistory` in one atomic commit.
- **Third-party client consent limitation:** Backend token validation proves possession of a fresh stage-specific challenge bound to the exact snapshot, not what a human actually said. External MCP/AI clients **must** obtain explicit human approval between stages.

### Phase 2E Order Lifecycle, Simulator & Cancellation
- **Exact competition states:** `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`, plus `CANCELLED`. No skipped states, no backward transitions, and both `DELIVERED` and `CANCELLED` are terminal.
- **Cancellation policy:** Allowed in `PLACED` and `ACCEPTED` (idempotent if already `CANCELLED`). Rejected with `409 ORDER_NOT_CANCELLABLE` in `PREPARING`, `OUT_FOR_DELIVERY`, and `DELIVERED`.
- **Restart-safe DB simulator:** Uses persisted `orders.status_updated_at` timestamps (not in-memory timers). Default accelerated demo timings (separate from calculated delivery ETA): `10s` (`PLACED→ACCEPTED`), `15s` (`ACCEPTED→PREPARING`), `30s` (`PREPARING→OUT_FOR_DELIVERY`), `45s` (`OUT_FOR_DELIVERY→DELIVERED`). Runs non-blockingly via `asyncio.to_thread` and stops gracefully on shutdown.
- **Concurrency & duplicate prevention:** Atomic conditional `UPDATE orders WHERE id = :id AND status = :expected` plus unique constraint `uq_order_status_history_order_to_status (order_id, to_status)` prevent duplicate transitions across simultaneous simulator instances or races with cancellation.

### MCP Server Readiness (Phase 3)
All commerce logic is decoupled from HTTP routers inside reusable service modules:
- `backend/app/services/catalogue.py` — restaurant search, details, menus
- `backend/app/guardrails/` — deterministic diet, allergen, availability, and allowlisted `build_safe_restaurant_summary()`
- `backend/app/services/cart.py` — versioned cart CRUD, pricing, and budget validation
- `backend/app/services/order.py` — preview, snapshot-bound confirmation, atomic placement
- `backend/app/services/order_lifecycle.py` — order history, tracking (`track_order`), and cancellation (`cancel_order`)

Remote MCP server Phase 3A is mounted at exact `/mcp` using the official MCP Python SDK (`mcp==1.30.0`) Streamable HTTP transport (`stateless_http=True`, DNS rebinding host/origin allowlist enabled):
- `backend/app/mcp/auth.py` — `MCPBearerAuthMiddleware` enforcing per-request Bearer JWT verification into a task-isolated `contextvars.ContextVar` (no global user state, no fake OAuth).
- `backend/app/mcp/schemas.py` — Allowlisted Pydantic output models (never expose raw `restaurant.description`).
- `backend/app/mcp/server.py` — Registers all 8 mandatory tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) plus 3 supplementary cart-editing tools (`update_cart_item`, `remove_from_cart`, `clear_cart`), delegating directly to existing commerce services and `build_safe_restaurant_summary()`.
- `place_order` returns typed `MCPPlaceOrderOutput` distinguishing `PLACED` (`order_placed=true`) from intermediate approval stages (`BUDGET_APPROVAL_REQUIRED`, `ADDITIONAL_CONFIRMATION_REQUIRED`, `order_placed=false`, fresh stage-specific `confirmation_id`). External MCP clients **must** obtain actual human consent between stages.
- `track_order` and `cancel_order` delegate to `backend/app/services/order_lifecycle.py` with strict owner isolation, idempotent repeat cancellation, and simulator terminal-state protection.
- `FastAPI` lifespan manages `mcp_server.session_manager.run()` alongside `OrderSimulatorRunner`.

- **Verification:** All 11 MCP tools over Streamable HTTP (`/mcp`) were verified via automated official MCP Python SDK tests (**95 passed, 0 failed**) and manually via **MCP Inspector v2.20.0** against live Neon PostgreSQL.

### Phase 4A LangGraph Agent Foundation & Authenticated MCP Client
- `backend/app/agents/state.py` — Typed `GenieAgentState` (`TypedDict`, request-scoped only; `bearer_token` never logged or persisted).
- `backend/app/agents/llm.py` — Configurable, provider-agnostic LLM adapter supporting `gemini`, `openai`, `anthropic`, `groq`, and `openrouter` via lazy imports. Validates `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY` without exposing secret values or silently using paid providers.
- `backend/app/agents/mcp_client.py` — `AuthenticatedMCPClient` using the official MCP Python SDK (`mcp==1.30.0`) over Streamable HTTP to `/mcp`, forwarding the caller's Bearer JWT per request and discovering all 11 tools and schemas. Never accesses commerce services directly.
- `backend/app/agents/graph.py` — Modular `StateGraph` (`check_llm_config` → `discover_mcp_tools` → `run_read_only_smoke`). Autonomous order placement is disabled in Phase 4A.
- **Live Gemini verification (`langchain-google-genai==4.6.1`, `gemini-3.5-flash-lite`):** Verified NLU, genuine function calling (`search_restaurants`, `get_menu`), authenticated MCP execution over Streamable HTTP against Neon PostgreSQL, grounded responses, and error handling (`GoogleInvalidRequestError`, `GoogleModelNotFoundError`). No JWTs or credentials are ever sent to the LLM.

### Phase 4B1 Conversational Tool-Calling Agent
- `backend/app/agents/prompts.py` — Multilingual system prompt (English, Hindi, Hinglish, Marathi) enforcing grounding, clarification, untrusted-data handling, and tool scope boundaries.
- `backend/app/agents/constraints.py` — Deterministic multilingual budget extractor and `enforce_budget_on_tool_args()` clamping `max_price`/`max_budget` in code. Keeps `ALLOWED_PHASE_4B1_TOOLS` (7 catalogue & cart tools) and adds `ALLOWED_PHASE_4B2_LLM_TOOLS` (10 tools: excludes `place_order` from the LLM).
- `backend/app/agents/conversational.py` — Bounded LangGraph `StateGraph` (`agent` ↔ `tools`) with per-call timeouts, single safe `429` retry on read-only LLM generation (never blindly retries cart mutations), and `untrusted_tool_data: true` response envelopes. JWTs/API keys are never sent to the LLM.

### Phase 4B2 Secure Confirmation State Machine & Order Agent
- `backend/app/agents/confirmation.py` — `PendingConfirmation` and `PendingConfirmationStore` (async-locked, atomic `claim()` pop + `_in_flight` guard preventing concurrent double-confirm races). Confirmation tokens (`confirmation_id`) are kept strictly server-side and never sent to the LLM, logged in tool traces, or echoed to users. Includes deterministic multilingual `classify_confirmation_reply()` (English, Hindi, Hinglish, Marathi) returning `"approve"`, `"reject"`, or `"ambiguous"`.
- `backend/app/agents/order_agent.py` — `OrderAgentState` and `run_order_agent_turn()` wrapping a bounded LangGraph loop over `ALLOWED_PHASE_4B2_LLM_TOOLS` (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`, `preview_order`, `track_order`, `cancel_order`). `place_order` is strictly excluded from LLM tools and invoked deterministically **only** by the server-side gate after explicit human approval in a subsequent turn.
- **Multi-stage confirmation:** Preserves backend stages sequentially — `BUDGET_APPROVAL_REQUIRED` (default profile budget exceeded), `ADDITIONAL_CONFIRMATION_REQUIRED` (total strictly `> Rs 2000`; exact `Rs 2000` needs only single confirmation), or both sequentially. Each intermediate stage stores its fresh stage-specific `confirmation_id` server-side and stops the turn.
- **Error unwrapping:** `AuthenticatedMCPClient` unwraps nested `MCPClientError` inside `anyio` `BaseExceptionGroup` so genuine MCP business errors (e.g. `CONFIRMATION_STALE`) surface cleanly instead of generic `ExceptionGroup`.
- **Temporary in-memory state:** `PendingConfirmationStore` is process-local for Phase 4B2; durable database-backed conversation and confirmation persistence belongs to Phase 4C.

### Phase 4C1 Durable Conversation & Confirmation Persistence
- **Schema (`0005_conv_confirm`):** Reuses `conversations` and `messages` (adding `messages.sequence_num` + `uq_messages_conversation_seq` for deterministic ordering) and adds `pending_agent_confirmations` (`UNIQUE(conversation_id)`, encrypted `encrypted_token`, SHA-256 `token_hash`, `status` in `pending | in_flight | consumed | uncertain | cancelled | expired`).
- **Encryption at rest (`backend/app/agents/crypto.py`):** Fernet symmetric authenticated encryption keyed by dedicated `CONFIRMATION_ENCRYPTION_KEY` (fails closed if missing, weak, or equal to `JWT_SECRET_KEY`). Plaintext confirmation tokens and JWTs are never persisted or echoed in conversation history.
- **Atomic claims & restart recovery (`backend/app/agents/db_confirmation_store.py`):** Conditional `UPDATE ... WHERE status = 'pending' AND expires_at > :now` serializes concurrent approvals. `build_default_confirmation_store()` is wired as the default runtime store in `order_agent.py`, and `main.py` invokes `reconcile_interrupted()` on startup. Timeouts or crashes transition `in_flight` → `uncertain`; uncertain orders are **never** automatically retried.
- **Conversation APIs (`backend/app/api/conversations.py` & `services/conversation.py`):** `POST /api/conversations`, `GET /api/conversations`, and `GET /api/conversations/{conversation_id}` with strict `user_id` ownership, pagination, JWT/secret redaction, and bounded chronological history loading (`load_bounded_history`).

### Phase 4C2 Multi-Turn Memory & Personalized Preferences
- **Structured conversation memory (`backend/app/agents/memory.py`):** Persists sanitized `ConversationMemory` snapshots (`explicit_budget`, `diet`, `exclude_allergens`, `max_spice`, verified `last_search_results`, `last_menu_items`, `last_cart_items`, `last_referenced_dish`) inside `messages` (`role='system'`, `metadata={'kind': 'memory_snapshot'}`), excluded from user-facing conversation APIs and `load_bounded_history()`. Requires zero schema changes beyond `0005_conv_confirm`.
- **Constraint retention & reference resolution:** Retains hard budgets and allergen exclusions monotonically across turns (never silently relaxes budgets or removes exclusions). Resolves English, Hindi, Hinglish, and Marathi ordinals, quantity edits, `"less spicy"`, `"cheaper"`, and `"repeat my last order"` solely from verified MCP tool results.
- **Personalized preference memory (`backend/app/services/preferences.py`):** Read-only `build_user_preference_summary()` and `build_repeat_order_context()` derived strictly from the authenticated user's non-cancelled orders. Allergen safety is **never** inferred from past orders. Repeat-order flows validate via MCP and always stop at `preview_order`.

### Phase 4D1 SSE Streaming Chat & Live Tool Events
- **`POST /api/chat/stream` (`backend/app/api/chat.py`, `schemas/chat.py`):** Authenticated `StreamingResponse` (`text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`) reusing `run_order_agent_turn()` directly via an async `on_event` queue.
- **Genuine incremental streaming:** Uses `llm_with_tools.astream()` to emit `text_delta` chunks as they arrive (falls back to `ainvoke` only for non-streaming fakes).
- **Concurrency & idempotency (`backend/app/agents/streaming.py`):** `TurnCoordinator` serializes active turns per `(user_id, conversation_id)` and checks `client_request_id` both in memory (fast path) and in persisted user messages (`409 DUPLICATE_REQUEST` across restarts).
- **Security:** Every SSE frame is serialized through `format_sse_event()` calling `sanitize_metadata()`, ensuring JWTs, API keys, and raw `confirmation_id` tokens never leave the server.

### Phase 4D2 Real-Time Order Tracking SSE
- **`GET /api/orders/{order_id}/stream` (`backend/app/api/order_stream.py`, `schemas/order_stream.py`):** Authenticated, read-only SSE stream validating JWT & order ownership before streaming and rejecting query-string tokens. Never invokes the LLM or mutates order state.
- **Stable event IDs & reconnect recovery:** Uses `id: <order_id>:<history_id>` and strictly scoped `Last-Event-ID` parsing (`parse_last_event_id`) to resume without duplicates or cross-order leakage.
- **DB connection hygiene:** Opens and closes a short-lived SQLAlchemy session per poll cycle (never holds a connection across `asyncio.sleep`). Closes cleanly on `DELIVERED`, `CANCELLED`, max duration, or client disconnect.

### Phase 5A Frontend Foundation (`frontend/`)
- **Stack:** React 19, TypeScript (strict), Vite 6, Tailwind CSS v4 (`@theme` warm ivory/forest design tokens), `react-router-dom`, and `lucide-react`.
- **API & Auth Layer:**
  - `src/types/api.ts` — exact TypeScript contracts derived from `backend/app/schemas/auth.py`, `conversation.py`, and `constants.py`.
  - `src/lib/apiClient.ts` — typed `fetch` wrapper using `VITE_API_BASE_URL` (relative `/api` proxy fallback), attaching `Authorization: Bearer <token>`, parsing FastAPI `detail` strings and Pydantic validation arrays, and invoking a global `401` session-expiry handler.
  - `src/context/AuthContext.tsx` — session hydration via `GET /api/profile`, `login`, `register`, `logout`, `refreshProfile`, and `updateProfile`.
- **UI & Responsive Shell:** `src/components/ui/` (reusable `BrandMark`, `Button`, `Input`, `Select`, `Alert`, `EmptyState`, `Skeleton`), `src/components/auth/` (`AuthLayout`, `ProtectedRoute`), `src/layouts/AppShell.tsx` (3-column desktop workspace with collapsible mobile/tablet navigation and cart drawers), and pages (`LoginPage`, `RegisterPage`, `WorkspacePage`, `ProfilePage`).
- **Scope Boundary:** Streaming SSE chat (Phase 5B) and live cart/order tracking UI (Phase 5C) are intentionally not implemented yet.

### Phase 5B Conversational Streaming & Discovery Cards
- **Backend Extension (backward-compatible):** Added `catalogue_results` to `SSEEventType` (`backend/app/schemas/chat.py`) and emitted sanitized allowlisted MCP outputs (`search_restaurants`, `get_menu`) directly from `order_agent.py` after `tool_completed`.
- **Frontend SSE Layer:** `src/lib/sseClient.ts` (`createSSEParser`, `streamChatTurn`, `getFriendlyToolLabel`) parses incremental UTF-8 SSE frames without buffering entire responses or retrying uncertain mutations.
- **Chat Components:** `src/components/chat/{EmptyChatScreen,ChatComposer,ChatMessageItem,ToolActivityRow,RestaurantCard,DishCard,ConfirmationNotice}.tsx` integrated into `WorkspacePage.tsx` with smart auto-scroll and persistent conversation switching.
- **Testing:** Vitest + React Testing Library configured (`vitest.config.ts`, `src/test/setup.ts`) covering SSE chunk/UTF-8/whitespace parsing, HTTP error handling, safe Markdown rendering, cards/actions, auth redirect, and conversation switching.
- **Final Corrections:** `MarkdownText.tsx` renders headings, lists, emphasis, and inline code as pure React elements (no raw HTML). `_extract_text(..., preserve_whitespace=True)` in `conversational.py` + `order_agent.py` preserves leading/trailing spaces across streamed Gemini list-of-dict `AIMessageChunk` deltas.

### Phase 5C1 Interactive Live Cart (`frontend/src/`)
- **State & Sync (`src/context/CartContext.tsx`, `src/types/cart.ts`, `src/lib/apiClient.ts`):** Wraps all authenticated routes with `CartProvider`, communicating strictly with `GET/POST/PATCH/DELETE /api/cart*` (never duplicating pricing or guardrail logic client-side). Enforces monotonic `cart_version` checks (`shouldApplyCartUpdate`), a `mutationEpochRef` guard against stale `GET` races, and per-dish in-flight locks.
- **UI Components:** `src/components/cart/CartPanel.tsx` replaces the placeholder in `AppShell.tsx` (desktop rail + mobile drawer with header item badge). `DishCard.tsx` switches seamlessly between `Add to cart` and synced `− / qty / +` controls.
- **Scope Boundary:** Checkout confirmation buttons and live order tracking SSE UI are intentionally deferred to Phase 5C2/5C3.

### Phase 5C1.1 Interactive Budget Approval & Nested List Fix
- **Backend (`backend/app/schemas/cart.py`, `services/cart.py`, `api/cart.py`):** Added `POST /api/cart/budget-approval` supporting both default-profile budget overrides and staged explicit hard-budget `pending_action` approvals, strictly bound to `user_id`, `cart_id`, `cart_version`, and authoritative DB-computed `approved_total`. Resets `budget_override_approved = False` on every cart mutation.
- **Frontend (`CartContext.tsx`, `CartPanel.tsx`, `MarkdownText.tsx`):** Stages `422 EXPLICIT_BUDGET_EXCEEDED` responses into interactive amber warning cards (`Approve ₹X extra` / `Adjust cart`) with green approval confirmation notice. Fixed `MarkdownText.tsx` to preserve sequential `<ol>` numbering when ordered items contain nested bullet lists.

### Phase 5C2 Conversational Interactive Checkout
- **Backend (`backend/app/api/checkout.py`, `services/order.py`):** Adds `POST /api/checkout/{preview,confirm,cancel}` keeping raw `confirmation_id` tokens strictly inside encrypted `DatabasePendingConfirmationStore`. Supports optional order-specific `delivery_override` validated against supported cities and restaurant deliverability without altering `user_profile.address`.
- **Frontend (`src/components/checkout/{InlineBudgetApprovalCard,CheckoutFlowCard}.tsx`, `types/checkout.ts`):** Inline budget approval card shares single `CartContext` state with `CartPanel`. `CheckoutFlowCard` guides users through Cart Review → Delivery Address Confirmation (saved/edit/new) → Authoritative Final Preview → Explicit Stage-Aware Placement.

### Phase 5C2.1 UAT Refinements
- **Persisted Discovery Cards:** `order_agent.py` saves sanitized `catalogue_results` in assistant message metadata; `WorkspacePage.tsx` hydrates cards on reload while backend mutations always revalidate live DB prices & availability.
- **Greeting Fast-Path:** Pure greetings without pending confirmations or ordering intents bypass unnecessary LLM round-trips cleanly (`iterations=0`, zero fabricated tool calls).
- **UX Polish:** Initial 6-card cap with `Show more`, chronological `orderPlaced` turn anchoring, automatic clearing of stale budget notices, `Awaiting approval` dish card badge, short `#XXXXXXXX` order ref with `Copy ID`, and form `autoComplete` attributes.

### Phase 5C3 Live Order Tracking & Order History
- **Backend Extension:** Added backward-compatible `order_tracking` SSE event (`backend/app/schemas/chat.py`, `order_agent.py`) emitting allowlisted MCP `track_order` outputs and persisting `tracked_order` in assistant message metadata.
- **Frontend Tracking Layer:** `src/types/order.ts`, `api.orders` (`apiClient.ts`), `src/lib/orderStreamClient.ts` (authenticated fetch SSE + `Last-Event-ID` reconnect), `src/components/orders/OrderTrackingCard.tsx` (reused in chat and history), and `src/pages/OrdersPage.tsx` (`/orders` linked from `AppShell`).

### Phase 5D3 Shared Group Ordering
- **Backend Layer:** `backend/app/models/group_order.py` (`GroupOrder`, `GroupOrderMember`, `GroupOrderItem`), `backend/app/services/group_order.py`, and `backend/app/api/groups.py` (`/api/groups*`).
- **Isolation & Safety:** Group carts are completely separate from personal `carts`/`cart_items`. Invite tokens are generated with `secrets.token_urlsafe(32)` and stored as SHA-256 hashes with expiry and revocation. Duplicate joins are prevented via direct DB lookup, `populate_existing=True`, and `IntegrityError` handling.
- **Privacy & Guardrails:** Combined group restrictions compute the strictest diet (`jain > veg > eggetarian > nonveg`) and union of allergen exclusions across members without exposing individual profiles, allergies, emails, or addresses. Any member join or item edit increments `cart_version` and invalidates stale checkout previews.
- **Host-Only Checkout:** Reuses COD-only validation, server-side pricing, order-specific budget approval, and high-value (> ₹2,000) second confirmation, creating exactly one `Order` compatible with existing lifecycle tracking and order history.
- **Frontend Layer:** `frontend/src/types/group.ts`, `api.groups` (`apiClient.ts`), `JoinGroupPage.tsx` (`/groups/join/:token`), `GroupOrderPage.tsx` (`/groups/:groupId` with 4s polling), and **`Group order`** trigger on `RestaurantCard.tsx`.
- **Migration Status:** Additive Alembic migration `0008_group_orders.py` (revises `0007_order_payment_method`) is round-trip verified on isolated SQLite and **pending explicit user approval before applying to live Neon PostgreSQL**.

## 3. Database Design (12 Tables)

1. **`users`** — account identity (`id` UUID str, unique `email`, `password_hash`, `is_active`, `is_eval`)
2. **`user_profiles`** — 1:1 profile (`user_id` PK/FK, `name`, `city`, `address`, `latitude`, `longitude`, `diet` CHECK, `allergens` JSON/JSONB, `default_budget` `Numeric(10,2)`)
3. **`restaurants`** — catalogue (`id` original `R001`–`R120`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` 1–4)
4. **`dishes`** — catalogue (`id` original `D0001`–`D3000`, `restaurant_id` FK, `name`, `veg_type`, `jain_friendly`, `spice_level` 0–5, `allergens` JSON/JSONB, `price` `Numeric(10,2)`, `prep_minutes`, `rating`)
5. **`carts`** — per-user shopping cart (`user_id` FK, optional `restaurant_id` FK, `status`)
6. **`cart_items`** — unique `(cart_id, dish_id)`, positive `quantity`, `unit_price` `Numeric(10,2)`
7. **`orders`** — immutable totals (`subtotal`, `delivery_fee`, `tax`, `total` all `Numeric(10,2)`), delivery coordinates & address snapshot, `estimated_eta_minutes`
8. **`order_items`** — snapshot dish name, quantity, unit price, line total
9. **`order_confirmations`** — single-use hashed confirmation tokens (`token_hash` unique, `expires_at`, `status`)
10. **`order_status_history`** — append-only transition log for delivery tracking
11. **`conversations`** — chat threads scoped to `user_id`
12. **`messages`** — messages (`user`, `assistant`, `system`, `tool`) with optional JSON/JSONB metadata

### Monetary & Geographic Precision
- Currency fields use `Numeric(10, 2)` (never binary floats).
- Coordinates use `Numeric(9, 6)`.
- Ratings use `Numeric(3, 2)`.

## 4. Security Approach

- **Password hashing:** Python standard library `hashlib.scrypt` (`N=16384, r=8, p=1`, random 16-byte salt, constant-time `hmac.compare_digest`). No unmaintained `passlib` dependency or native compiler requirement on Windows.
- **JWT authentication:** Signed with `PyJWT` using `HS256`, mandatory `sub`, `exp`, `iat`, `iss`, `aud`, and unique `jti`.
- **Ownership enforcement:** Protected endpoints derive user identity strictly from the verified JWT subject and look up the active user in the database. `ProfileUpdateRequest` sets `extra="forbid"`, rejecting injected `user_id`, `email`, or `is_eval` fields.
- **Evaluation isolation:** `POST /api/eval/token` always creates a brand-new user with a unique UUID email and deterministic city-center coordinates.
- **Untrusted catalogue data:** 8 restaurant descriptions in the official dataset contain prompt-injection payloads (documented in `docs/DATASET_ANALYSIS.md`). All catalogue text is stored verbatim as untrusted data and must never be interpolated as system instructions in future agent phases.
- **Secrets management:** `.env` and `twiggy_genie_v1/` are gitignored; `.env.example` contains placeholders only.

## 5. Technical Trade-Offs

- **`JSON().with_variant(JSONB(), "postgresql")`**: Uses native `JSONB` on PostgreSQL/Neon while allowing fast, zero-Docker automated tests on SQLite.
- **No `UNIQUE(restaurant_id, name)` on `dishes`**: Discovered during dataset audit that all 120 restaurants have duplicate dish names across distinct dish IDs.
- **Stdlib `scrypt` over `bcrypt`/`argon2-cffi`**: Avoids native build failures on newly released Python 3.15 on Windows while remaining memory-hard and secure.
- **Minimal dependencies**: Keeps install time, disk usage, and RAM footprint low for an 8 GB Windows laptop.
