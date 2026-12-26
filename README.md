# Twiggy Genie

AI-powered food ordering platform built for **AccioJob India AI Open 2026 (AI Engineer — Build Track)**.

## Project Overview

Twiggy Genie will deliver three integrated components:
1. **Twiggy Commerce API** (FastAPI + PostgreSQL/Neon)
2. **Remote MCP Server** (Bearer-authenticated Model Context Protocol tools)
3. **Genie Conversational AI Web Application** (React + Vite + TypeScript + Tailwind CSS)

> **Current Status:** **Phase 4B1 Complete & Live-Verified** — Commerce API (Phases 1–2F), Remote MCP Server with all 11 tools (Phases 3A–3D), and **LangGraph Conversational Genie Agent** (English, Hindi, Hinglish, Marathi) dynamically executing the 7 catalogue & cart MCP tools with code-level budget clamping, untrusted tool-data wrapping, bounded loops, and safe error handling. Order placement/cancellation, conversation memory, SSE, and frontend UI are deferred to Phase 4B2+.

## Technology Stack

- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PyJWT, `hashlib.scrypt`
- **Database:** PostgreSQL (recommended: Neon serverless cloud PostgreSQL)
- **Frontend:** React 19, Vite, TypeScript, Tailwind CSS v4
- **Testing:** pytest, HTTPX (`TestClient`)
- **Constraint:** Strictly no Docker / Docker Compose (designed for Windows, 8 GB RAM)

## Repository Structure

```text
twiggy-genie/
├── backend/
│   ├── alembic/               # Alembic config & initial migration (12 tables)
│   ├── app/
│   │   ├── api/               # FastAPI routers (health, auth, profile, eval)
│   │   ├── auth/              # scrypt password hashing & JWT bearer auth
│   │   ├── database/          # SQLAlchemy declarative base & session factory
│   │   ├── models/            # ORM models (12 tables)
│   │   ├── schemas/           # Pydantic v2 request/response contracts
│   │   ├── services/          # Dataset seeding service (Phase 2+: commerce)
│   │   ├── guardrails/        # Placeholder (Phase 2+)
│   │   ├── mcp/               # Placeholder (Phase 3+)
│   │   ├── agents/            # Placeholder (Phase 4+)
│   │   ├── simulator/         # Placeholder (Phase 2+)
│   │   ├── config.py          # Typed environment settings
│   │   ├── constants.py       # Diets, allergens, deterministic city centers
│   │   └── main.py            # FastAPI app entry point
│   ├── tests/                 # Dataset, seeding, auth, JWT & eval tests
│   ├── alembic.ini
│   ├── pytest.ini
│   └── requirements.txt
├── frontend/                  # Minimal React + Vite + TS + Tailwind scaffold
├── data/                      # Dataset notes (source remains in twiggy_genie_v1/)
├── scripts/
│   └── seed_db.py             # Idempotent CLI dataset seeder
├── evals/                     # Placeholder for M6 evaluation harness
├── docs/
│   └── DATASET_ANALYSIS.md    # Full audit of official dataset & injections
├── .env.example               # Placeholder environment variables
├── ARCHITECTURE.md            # System architecture & trade-offs
└── AI_USAGE_LOG.md            # Honest log of AI-assisted work & verification
```

## Windows Setup

### 1. Python Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
```

### 2. Environment Variables

Copy `.env.example` to `.env` (`.env` is gitignored):

```powershell
Copy-Item .env.example .env
```

Generate a strong `JWT_SECRET_KEY`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Configure `DATABASE_URL` in `.env` (example for Neon PostgreSQL):

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require
```

### 3. Database Migration & Dataset Seeding (PostgreSQL / Neon)

Once `DATABASE_URL` points to a real PostgreSQL instance:

```powershell
Set-Location backend
alembic upgrade head
Set-Location ..
python scripts\seed_db.py
```

Re-running `python scripts\seed_db.py` is safe and idempotent (0 duplicates).

### 4. Run Backend Development Server

```powershell
uvicorn backend.app.main:app --reload --port 8000
```

- Health check: `GET http://127.0.0.1:8000/api/health`
- OpenAPI docs: `http://127.0.0.1:8000/docs`

### 5. Frontend Scaffold (Optional in Phase 1)

```powershell
Set-Location frontend
npm install
npm run dev
```

## Testing Instructions

Run the Phase 1 automated test suite (uses an isolated temporary SQLite DB with foreign keys enabled — does not require PostgreSQL credentials):

```powershell
Set-Location backend
..\.venv\Scripts\pytest.exe
```

## Feature Status

| Feature | Status |
| --- | --- |
| Environment & dataset audit | Done |
| 12-table SQLAlchemy schema + Alembic migration | Done |
| Idempotent JSON dataset seeder | Done |
| `POST /api/auth/register` & `POST /api/auth/login` | Done |
| `GET /api/profile` & `PATCH /api/profile` | Done |
| `POST /api/eval/token` (isolated eval user + JWT) | Done |
| `GET /api/health` | Done |
| Commerce API — Restaurant search, details, menu & ETA | Done (Phase 2A) |
| Deterministic dietary, allergen & prompt-injection guardrails | Done (Phase 2B) |
| Commerce API — Cart management & budget validation | Done (Phase 2C) |
| Commerce API — Order preview, confirmation & placement | Done (Phase 2D) |
| Commerce API — Order lifecycle simulator, tracking & cancellation | Done (Phase 2E) |
| Remote MCP server — Foundation, auth & catalogue tools (`/mcp`) | Done (Phase 3A) |
| Remote MCP server — Cart & secure order tools (`add_to_cart`, `view_cart`, `preview_order`, `place_order`) | Done (Phase 3B) |
| Remote MCP server — Tracking & cancellation tools (`track_order`, `cancel_order`) | Done (Phase 3C) |
| Remote MCP server — Supplementary cart tools & final audit | Done (Phase 3D) |
| LangGraph agent foundation, LLM adapter & MCP client | Done (Phase 4A — live-verified with Gemini) |
| Conversational LangGraph agent & cart tool execution (EN/HI/Hinglish/MR) | Done (Phase 4B1 — live-verified) |
| Order confirmation UX, persistent memory, SSE & frontend UI | Planned (Phase 4B2+) |

## Remote MCP Server (`/mcp`, `mcp==1.30.0`)

Transport: **Streamable HTTP** at exact `http://localhost:8000/mcp` with per-request `Authorization: Bearer <token>` (tokens from `POST /api/eval/token` work directly).

### Mandatory Tools (8)
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

### Supplementary Cart-Editing Tools (3)
9. `update_cart_item` (`dish_id`, absolute `quantity`)
10. `remove_from_cart` (`dish_id`)
11. `clear_cart`

### Manual MCP Inspector Verification (Completed — v2.20.0)
All **11** MCP tools were manually verified against live Neon PostgreSQL using **MCP Inspector v2.20.0** over Streamable HTTP with Bearer JWT authentication:
- Bearer JWT auth, tool discovery (all 11 tools), `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, confirmed `place_order`, automatic order status progression (`track_order`), delivered cancellation rejection (`cancel_order`), `update_cart_item` + budget override detection, `remove_from_cart`, and `clear_cart` all passed.
- Latest automated pytest suite: **95 passed, 0 failed**.

### Connecting with Official MCP Inspector (Windows PowerShell)
```powershell
# 1. Start the backend server
.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000

# 2. Obtain a fresh evaluation token (do NOT commit or share the token)
$tok = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token `
  -ContentType "application/json" `
  -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}').token

# 3. Launch official MCP Inspector (requires Node.js/npm)
npx @modelcontextprotocol/inspector
# Select Transport: Streamable HTTP
# URL: http://127.0.0.1:8000/mcp
# Header: Authorization: Bearer <paste $tok>
```

## Restaurant & Menu API (Phase 2A)

All endpoints require `Authorization: Bearer <token>` and automatically apply the authenticated user's profile restrictions (city default, strictest diet, merged allergen exclusions).

- `GET /api/restaurants` — Search restaurants with filters: `city`, `name`, `dish_name`, `cuisine`, `diet`, `jain_friendly`, `exclude_allergens` (repeated or comma-separated), `max_price`, `min_rating`, `spice_level` / `min_spice` / `max_spice` (0–5), `max_eta`, `include_closed` (default `false`), `sort_by` (`rating`, `eta`, `name`, `price`, `price_band`), `sort_order` (`asc`/`desc`), `page`, `page_size`.
- `GET /api/restaurants/{restaurant_id}` — Fetch single restaurant details, availability (`is_open`, `is_deliverable`, `unavailable_reason`), sanitized description, distance, and ETA.
- `GET /api/restaurants/{restaurant_id}/menu` — Fetch restaurant menu filtered by profile restrictions and query criteria (`dish_name`, `diet`, `jain_friendly`, `exclude_allergens`, `max_price`, `min_rating`, `spice_level`/`min_spice`/`max_spice`, `max_eta`, sorting, pagination).

### Delivery ETA Assumptions

- `Delivery ETA = prep_minutes + travel_minutes`
- `distance_km`: Great-circle Haversine distance between restaurant `(lat, lng)` and user delivery coordinates (falls back to deterministic city-center coordinates when unset).
- `travel_minutes = max(DELIVERY_MIN_TRAVEL_MINUTES, ceil((distance_km * DELIVERY_ROAD_FACTOR / DELIVERY_SPEED_KMH) * 60))`
- Defaults (configurable in `.env`): `DELIVERY_SPEED_KMH=25.0`, `DELIVERY_ROAD_FACTOR=1.25`, `DELIVERY_MIN_TRAVEL_MINUTES=5`.

## Commerce Backend Endpoint Inventory (Phases 1–2F Complete)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Public | Liveness check |
| `POST` | `/api/auth/register` | Public | Register user & profile |
| `POST` | `/api/auth/login` | Public | Authenticate & issue JWT |
| `POST` | `/api/eval/token` | Public | Issue isolated eval user JWT (exact contract) |
| `GET` | `/api/profile` | Bearer | Get authenticated user profile |
| `PATCH` | `/api/profile` | Bearer | Update own profile (`extra="forbid"`) |
| `GET` | `/api/restaurants` | Bearer | User-aware search, filters, ETA, pagination |
| `GET` | `/api/restaurants/{restaurant_id}` | Bearer | Restaurant detail, availability, sanitized description |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Bearer | Filtered menu with per-dish ETA |
| `GET` | `/api/cart` | Bearer | View revalidated active cart |
| `POST` | `/api/cart/items` | Bearer | Add/increment dish (guardrails + single-restaurant + budget) |
| `PATCH` | `/api/cart/items/{dish_id}` | Bearer | Set absolute quantity (`1..20`) |
| `DELETE` | `/api/cart/items/{dish_id}` | Bearer | Remove dish (even if unsafe) |
| `DELETE` | `/api/cart` | Bearer | Clear cart |
| `POST` | `/api/orders/preview` | Bearer | Validate cart & issue SHA-256 hashed snapshot confirmation |
| `POST` | `/api/orders/place` | Bearer | Multi-stage approval & atomic `PLACED` order creation |
| `GET` | `/api/orders` | Bearer | Paginated, status-filtered order history |
| `GET` | `/api/orders/{order_id}` | Bearer | Order detail, history & cancellation eligibility |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Atomic cancellation (`PLACED` / `ACCEPTED` only) |

## Known Limitations

- `twiggy_genie_v1/` is excluded from Git until dataset redistribution permission is confirmed.
- Live Neon PostgreSQL schema is at revision `0004_order_lifecycle` (Phases 2A–2F, 3A–3D, 4A, 4B1, and 4B2 verified end-to-end).
- No separate PostgreSQL concurrency test branch/instance is available locally (Docker prohibited); multi-threaded concurrency tests ran on isolated SQLite.
- Phase 4B2 uses an in-memory `PendingConfirmationStore` scoped by `(user_id, conversation_id)`; durable database-backed conversation and confirmation state belongs to Phase 4C.
- SSE live tracking, React/Vite frontend UI, and the 40-intent automated evaluation suite are deferred to subsequent phases.

## Phase 4B2 Status — Secure Order Confirmation, Placement, Tracking & Cancellation

- All 11 authenticated MCP tools are now integrated into the LangGraph Genie agent (`order_agent.py`):
  - **LLM-callable (10):** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`, `preview_order`, `track_order`, `cancel_order`.
  - **Server-only (1):** `place_order` is strictly excluded from LLM tool bindings and executed deterministically only after explicit human approval in a subsequent turn.
- Multilingual deterministic confirmation classification supports **English, Hindi, Hinglish, and Marathi** (`approve`, `reject`, `ambiguous`).
- Multi-stage approvals (`BUDGET_APPROVAL_REQUIRED`, `ADDITIONAL_CONFIRMATION_REQUIRED` for totals strictly `> Rs 2000`, or both sequentially) are enforced server-side.
## Phase 4C1 Status — Database-Backed Conversation & Confirmation Persistence

- Reuses existing `conversations` and `messages` tables with deterministic `sequence_num` ordering (`uq_messages_conversation_seq`).
- Adds Alembic migration `0005_conv_confirm` (17 chars, under PostgreSQL's `VARCHAR(32)` limit) creating `pending_agent_confirmations` with encrypted token storage (`encrypted_token` via Fernet), SHA-256 `token_hash`, atomic `pending` → `in_flight` claiming, and `uncertain` restart recovery.
- New environment requirement: `CONFIRMATION_ENCRYPTION_KEY` (must be separate from `JWT_SECRET_KEY`; see `.env.example`).
- New authenticated APIs:
  - `POST /api/conversations`
  - `GET /api/conversations` (paginated, deterministic `updated_at DESC, id DESC`)
  - `GET /api/conversations/{conversation_id}` (paginated messages in `sequence_num ASC`, strict cross-user isolation)
- Migration round-trip (`upgrade head` → `downgrade 0004_order_lifecycle` → `upgrade head`) verified on an isolated temporary SQLite database.
- Phase 4C1 is now **live-verified** on Neon PostgreSQL (migration `0005_conv_confirm` applied, `CONFIRMATION_ENCRYPTION_KEY` configured).
- `DatabasePendingConfirmationStore` is wired as the default runtime store inside `run_order_agent_turn()`, and `main.py` runs `reconcile_interrupted()` automatically on startup.
- Fresh uninterrupted pytest suite: **129 passed, 1 warning, 0 failed in 75.90s**.
- Live Neon PostgreSQL + Gemini 3.5 Flash-Lite restart verification passed: `add_to_cart` (`R047`/`D1163`) → `preview_order` → **full backend restart** → history & Fernet-encrypted confirmation survived → `"haan confirm karo"` placed exactly 1 order → replay blocked → expired/rejected/uncertain recovery verified (no auto-retry) → simulator progressed order `PLACED` → `ACCEPTED` → synthetic eval users cleaned up.

## Phase 4C2 Status — Multi-Turn Intelligence & Personalized Preference Memory

- Structured conversation memory (`backend/app/agents/memory.py`) persists explicit budget, diet, allergen exclusions, spice limits, and verified MCP tool outputs (`search_restaurants`, `get_menu`, cart items) inside `messages` (`role='system'`, hidden from user conversation APIs and `load_bounded_history()`).
- Zero schema changes required beyond `0005_conv_confirm`; works immediately on live Neon PostgreSQL and survives backend restarts.
- Multilingual reference resolution (English, Hindi, Hinglish, Marathi): ordinals (`"second one"`, `"doosra"`, `"दुसरा"`), quantity edits (`"make it two"`), `"less spicy"`, `"cheaper"`, and `"repeat my last order"`.
- Read-only personalized preference memory (`backend/app/services/preferences.py`) derived from non-cancelled verified orders (`top_cuisines`, `frequent_dishes`, `average_order_total`, `preferred_spice_range`) — strictly isolated per user and **never** infers absence of allergies.
- Repeat-order assistance validates current prices/availability via MCP and **always stops at `preview_order`** for explicit confirmation.
- Final uninterrupted pytest suite: **133 passed, 1 warning, 0 failed in 59.13s**.
- Final live Phase 4C1+4C2 verification (Gemini 3.5 Flash-Lite + Neon PostgreSQL + backend restart) passed: `search_restaurants` (budget `500.0`, `dairy`-free) → `get_menu` (`D1154`) → `"Add the second one"` (`add_to_cart`) → `"Make it two"` (`update_cart_item`) → **backend restart** (budget `500.0` & `['dairy']` survived; internal `system` memory snapshots hidden from API; user B received `404` on user A's conversation) → `preview_order` → `"confirm order"` (`order_placed`) → preference isolation (`A=1`, `B=0`) → repeat order stopped at `preview_order` (`awaiting_confirmation`). Synthetic eval users cleaned up.

## Phase 4D1 Status — Real-Time SSE Streaming Chat & Live Tool/Cart Events

- Authenticated endpoint: `POST /api/chat/stream` (`text/event-stream`), accepting `{conversation_id, message, client_request_id}` (`extra="forbid"`; user identity derived strictly from JWT).
- Reuses the existing LangGraph `order_agent.py` (no duplicate agent) with genuine incremental LLM streaming (`llm_with_tools.astream()`).
- Typed SSE events: `turn_started`, `tool_started`, `tool_completed`, `text_delta`, `cart_updated`, `confirmation_required`, `order_placed`, `error`, `done` — all passed through secret/JWT/`confirmation_id` redaction.
- Per-`(user_id, conversation_id)` concurrency locking + `client_request_id` idempotency (in-memory fast check + persisted DB check across restarts → `409 Conflict`).
- Full pytest regression suite: **134 passed, 1 warning, 0 failed in 69.95s**.
- Live Gemini 3.5 Flash-Lite + Neon PostgreSQL SSE verification passed:
  - Turn 1: `turn_started` → `tool_started` → `tool_completed` → `cart_updated` → `tool_started` → `tool_completed` → `confirmation_required` → `text_delta` → `done`
  - Duplicate `client_request_id`: rejected with `409`
  - Turn 2 (`"haan confirm karo"`): `turn_started` → `tool_started` → `tool_completed` → `order_placed` → `text_delta` → `done`

## Phase 4D2 Status — Real-Time Order Tracking via SSE

- Authenticated endpoint: `GET /api/orders/{order_id}/stream` (`text/event-stream`, read-only, owner-only; rejects URL query tokens with `400`).
- Typed SSE events with stable order-scoped `id: <order_id>:<history_id>`: `order_snapshot`, `order_status_changed`, `order_cancelled`, `order_delivered`, `heartbeat`, `stream_error`, `stream_completed`.
- Reconnect recovery via `Last-Event-ID` validated strictly within the requested `order_id` (zero duplicate status events, cross-order IDs safely ignored).
- Releases DB connections between every poll cycle and closes immediately on terminal state (`DELIVERED` / `CANCELLED`) or disconnect.
- Full pytest regression suite: **136 passed, 1 warning, 0 failed in 73.75s**.
- Live verification passed:
  - **Phase 4D1 incremental Gemini streaming:** 17 real `text_delta` chunks arriving incrementally (`+13.872s`, `+13.939s`, `+13.989s`, `+14.072s`, `+14.155s`, `+14.194s`).
  - **Phase 4D2 Neon SSE order tracking:** `order_snapshot (PLACED)` → live simulator `order_status_changed (ACCEPTED)` → cancelled & reconnected with `Last-Event-ID` emitting **only** `order_status_changed (CANCELLED)` → `order_cancelled` → `stream_completed`. Synthetic eval user cleaned up.

## Phase 4E Status — Final Backend Integration & Frontend Readiness

- Frontend integration contract published at [`docs/FRONTEND_API_CONTRACT.md`](docs/FRONTEND_API_CONTRACT.md) covering all REST endpoints, SSE chat & tracking schemas, error codes, confirmation stages, headers, and MCP tool inventory.
- Full pytest regression suite: **136 passed, 1 warning, 0 failed in 76.15s**.
- Live Phase 4E integration verification (Gemini 3.5 Flash-Lite + Neon PostgreSQL + Streamable HTTP `/mcp`) passed:
  - All 11 MCP tools discoverable (`add_to_cart`, `cancel_order`, `clear_cart`, `get_menu`, `place_order`, `preview_order`, `remove_from_cart`, `search_restaurants`, `track_order`, `update_cart_item`, `view_cart`).
  - `R007` prompt-injection payload absent from MCP response.
  - Live SSE search latency recorded: `first_delta=15.493s`, `total=19.273s`.
  - Cross-user conversation & cart isolation verified (`404` on other user's conversation, empty cart for user B).
  - Dual approval preview verified on live catalogue: `total=Rs 2142.00` → `budget_approval=True`, `high_value=True`.
- **Backend is ready for frontend implementation (Phase 5).**

## Phase 5A Status — Frontend Foundation, Authentication & Responsive Layout

- Implemented modular React 19 + TypeScript + Vite + Tailwind CSS v4 + `lucide-react` frontend in `frontend/` using a warm white/ivory, charcoal, and muted forest-green/sage editorial design system.
- Exact API alignment verified against `backend/app/schemas/auth.py` and `conversation.py` (`AuthResponse.profile`, `latitude`/`longitude`, required `city` on register, `PATCH /api/profile`, `POST/GET /api/conversations`).
- **Pages & Layout:**
  - `/login` and `/register` (`AuthLayout`, inline validation, accessible labels, session-expiry banner, real backend integration).
  - `/` and `/conversations/:conversationId` (`AppShell` 3-column desktop workspace with left navigation/conversations sidebar, spacious central workspace showing active safeguards or persisted messages, and right cart panel reserved for Phase 5C; collapsible drawers on tablet/mobile).
  - `/profile` (personal details, delivery city/address/coordinates, diet selector, allergen exclusions, default budget wired to `GET/PATCH /api/profile`).
- **Build & Type Check:** `npx tsc --noEmit` passed (0 errors); `npm run build` succeeded in `5.04s` (`dist/assets/index-*.js` `313.81 kB` / `97.49 kB` gzip, `dist/assets/index-*.css` `22.54 kB` / `5.13 kB` gzip).
- **Live Integration Verification:** Verified `GET /api/health`, CORS preflight (`http://127.0.0.1:5173`), `POST /api/auth/register` (`201`), `POST /api/auth/login` (`200`), invalid token `401`, `GET/PATCH /api/profile` (`200`), `POST /api/conversations` (`201`), and `GET /api/conversations/{id}` (`200`) against live Neon PostgreSQL; synthetic test user deleted afterward.
- **Note / Limitation:** Phase 5A intentionally stops before streaming chat (Phase 5B) and live cart/order tracking UI (Phase 5C). Automated visual browser screenshots across `1440px`/`1024px`/`390px` were not captured in this session (no headless browser tool available in this session).

## Phase 5B Status — Conversational AI Interface, Real-Time SSE Streaming & Discovery Cards

- Replaced the development workspace with a live conversational AI interface backed by `POST /api/chat/stream` using an authenticated fetch-based SSE client (`frontend/src/lib/sseClient.ts`) supporting partial frames, CRLF/LF normalization, multi-byte UTF-8 multilingual text (English, Hindi, Hinglish, Marathi), and strict no-auto-retry safety on uncertain mutations.
- Added backward-compatible `catalogue_results` SSE event in `backend/app/schemas/chat.py` and `backend/app/agents/order_agent.py` emitting sanitized, allowlisted MCP outputs for `search_restaurants` and `get_menu` (zero LLM text parsing).
- New frontend components: `EmptyChatScreen` (`"What are you craving?"`, personalized greeting, clickable suggestions, no dev-phase announcements), `ChatComposer`, `ChatMessageItem` (safe React text rendering, zero raw HTML), `ToolActivityRow`, `RestaurantCard` (with live **View menu** action invoking the agent), `DishCard`, and `ConfirmationNotice`.
- **Tests & Build:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: succeeded in `10.02s` (`dist/assets/index-CYkeiRI5.js` `333.98 kB` / `103.96 kB` gzip).
  - `npm test` (Vitest + RTL): **3 test files passed, 10/10 tests passed in `6.81s`**.
  - Backend SSE regression tests (`test_phase4d1_streaming.py`, `test_phase4d2_order_stream.py`): **4 passed in `4.52s`** (including `test_sse_emits_structured_catalogue_results`).
- **Live Gemini + Neon + MCP SSE Check:** `turn_started` → `search_restaurants` → `get_menu (R047)` → **56 incremental `text_delta` chunks** (`FIRST_DELTA +12.193s`, `TOTAL +17.384s`) → `done`. Synthetic eval user cleaned up.
- **Note:** Restart any running `uvicorn` instance without `--reload` so the new `catalogue_results` SSE event is active live. Full interactive cart/checkout/tracking UI belongs to Phase 5C.

### Phase 5B Final UI & Regression Corrections (Verified)
- **Manual browser verification (completed):** Confirmed restaurant discovery, menu browsing, cart addition, order preview, explicit confirmation, and simulated order placement end-to-end.
- **SSE joined-word fix:** Root cause in `backend/app/agents/conversational.py` (`_extract_text` called `"\n".join(parts).strip()` on Gemini's list-of-dict `AIMessageChunk` payloads, stripping leading/trailing spaces). Added `preserve_whitespace=True` and wired it inside `_stream_or_invoke_llm()` in `backend/app/agents/order_agent.py`.
- **Safe Markdown rendering:** Added pure-React `frontend/src/components/chat/MarkdownText.tsx` (headings, ordered/unordered lists, `**bold**`, `*italic*`, inline code; zero `dangerouslySetInnerHTML`, zero raw HTML execution).
- **Reduced prose/card repetition:** Added concise response-style guidance in `backend/app/agents/prompts.py` when structured restaurant/dish cards are shown.
- **Final Verification Counts:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `11.47s` (`dist/assets/index-DFauxIOV.js` `336.59 kB` / `104.78 kB` gzip, `dist/assets/index-BURFL01i.css` `29.98 kB` / `6.18 kB` gzip).
  - `npm test` (Vitest + RTL): **3 test files passed, 11/11 tests passed**.
  - Complete backend pytest suite: **138 passed, 1 warning, 0 failed in 122.77s**.

## Phase 5C1 Status — Interactive Live Cart & Dish Selection

- **Interactive Dish Cards (`frontend/src/components/chat/DishCard.tsx`):** Functional **Add to cart** buttons using verified `restaurant_id` and `dish_id`, automatically transitioning to synced `−` / `qty` / `+` quantity controls with loading, confirmation, and inline guardrail error states.
- **Live Order Summary Panel (`frontend/src/components/cart/CartPanel.tsx`):** Replaced the right-sidebar placeholder inside both desktop rail (`xl:block`) and mobile/tablet drawer (`xl:hidden`) with full cart management: restaurant info, item quantities, unit/line prices, remove item, inline clear-cart confirmation, subtotal/delivery/tax/total, ETA, dietary & allergen summary, guardrail/budget warnings, high-value notice, and empty state.
- **Real-Time Sync & Race Protection (`frontend/src/context/CartContext.tsx`):** Hydrates on auth, syncs on conversation switching, `cart_updated` SSE events, and `order_placed`. Uses monotonic `cart_version` checks (`shouldApplyCartUpdate`) and `mutationEpochRef` to prevent stale `GET /api/cart` or older SSE events from overwriting newer state, plus per-dish `inFlight` locking to prevent duplicate submissions. Zero automatic retries on uncertain mutations.
- **Verification Results:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `6.04s` (`dist/assets/index-PpdXNPwB.js` `351.28 kB` / `107.95 kB` gzip, `dist/assets/index-DT6b7MJH.css` `32.38 kB` / `6.50 kB` gzip).
  - `npm test` (Vitest + RTL): **4 test files passed, 15/15 tests passed in `5.99s`**.
  - Complete backend pytest suite: **138 passed, 1 warning, 0 failed in `107.08s`**.
  - Live Neon PostgreSQL verification passed (empty cart, add `R047/D1163`, update qty `v=2 -> v=3`, persistence, `422 EXPLICIT_BUDGET_EXCEEDED`, remove, clear, cleanup).
- **Scope Boundary:** Checkout confirmation buttons, live order tracking SSE UI, voice ordering, and group ordering remain deferred to subsequent phases.

## Phase 5C1.1 Status — Interactive Budget Approval & Final Cart Guardrail Corrections

- **Backend Endpoint (`POST /api/cart/budget-approval`):** Order-specific approval strictly bound to the authenticated user, active `cart_id`, exact `cart_version`, and DB-computed `approved_total`. Never modifies `user_profile.default_budget`, never bypasses dietary/allergen guardrails, increments `cart.version` (invalidating stale confirmations), and never places an order automatically.
- **Automatic Reset on Cart Mutations:** Any subsequent cart modification resets `budget_override_approved = False` so further increases always require fresh approval.
- **Budget Warning UI (`CartPanel.tsx`, `CartContext.tsx`):** Displays the approved amber warning (`"You're ₹X over your budget."`, **`Approve ₹X extra`**, **`Adjust cart`**) for both default-profile budget and staged explicit hard-budget exceedances, followed by a green **`Budget increase approved`** notice after server approval.
- **Markdown Nested Ordered-List Fix:** Updated `MarkdownText.tsx` so ordered lists containing nested bullet points maintain sequential numbering (`1.`, `2.`, ...) inside a single `<ol>`.
- **Final Verification Results:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `5.36s` (`dist/assets/index-szHqFMet.js` `357.39 kB` / `109.33 kB` gzip).
  - `npm test` (Vitest + RTL): **4 test files passed, 17/17 tests passed in `6.41s`**.
  - Complete backend pytest suite: **140 passed, 1 warning, 0 failed in `77.06s`**.
  - Live Neon PostgreSQL verification passed (`WITHIN_BUDGET`, `OVER_BUDGET`, `APPROVED v=4`, `STALE_REJECTED 409`, `PROFILE_UNCHANGED`, `RESET_ON_INCREASE`, `CLEANUP_DONE`).

## Phase 5C2 Status — Conversational Interactive Checkout & Delivery Address Confirmation

- **Server-Side Checkout Controller (`backend/app/api/checkout.py`):** Added `POST /api/checkout/preview`, `POST /api/checkout/confirm`, and `POST /api/checkout/cancel` reusing existing `services/order.py`, `services/cart.py`, and `DatabasePendingConfirmationStore`. Raw confirmation tokens remain strictly server-side.
- **Order-Specific Delivery Address Override:** Extended `preview_order()` / `place_order()` with optional `delivery_override` (validated against supported cities and restaurant delivery city; never overwrites `user_profile.address`).
- **Interactive Conversational Cards:**
  - `InlineBudgetApprovalCard.tsx`: shares exact single `CartContext` approval state with `CartPanel`.
  - `CheckoutFlowCard.tsx`: 3-step compact card (`Review your order` → `Confirm delivery address` with saved/edit/new modes → `Final order confirmation` with stage-aware explicit `Place order`, `Edit cart`, and `Cancel`).
  - Functional **`Review order`** action added to `CartPanel.tsx` (disabled while budget approval or guardrails remain unresolved).
- **Verification Results:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `7.80s` (`dist/assets/index-BRK-skVB.js` `372.97 kB` / `112.44 kB` gzip).
  - `npm test` (Vitest + RTL): **5 test files passed, 19/19 tests passed in `11.30s`**.
  - Backend pytest: **142 passed** (full run) + **`test_checkout_phase5c2.py`: 2 passed in `2.55s`** (total **144/144 passing**).
- **Scope Boundary:** No payment integration, no live GPS/geolocation/maps, no live order tracking UI yet.

## Phase 5C2.1 Status — UAT Bug Fixes & Conversational UX Refinement

- **Cleared stale budget approval notices:** `CartContext` now clears `budgetApprovedNotice` and `pendingBudgetApproval` whenever the cart empties (order placement, clear, or reset), and `onOrderPlaced` clears notices immediately.
- **Chronological order success card:** `CheckoutFlowCard` appends the order confirmation card directly inside `messages` via `onOrderPlaced` so follow-up messages appear *below* it.
- **Persisted restaurant & dish cards:** `order_agent.py` persists sanitized `catalogue_results` in assistant message metadata; `WorkspacePage.tsx` restores interactive restaurant and dish cards on refresh/conversation reopen (prices/availability are always revalidated on mutation).
- **Pending dish & clearer budget labels:** `DishCard` shows **`Awaiting approval`** for staged over-budget dishes (raw dish IDs removed from visible card footer). `InlineBudgetApprovalCard` names the pending dish and separates `Saved budget` vs `Approved limit` vs `Proposed` vs `Extra needed`.
- **Card pagination (`Show more`):** `ChatMessageItem` displays the first **6** restaurant/dish cards with a functional **`Show more` / `Show fewer`** toggle.
- **Short order ref + `Copy ID`:** Order cards display `#XXXXXXXX` with a **`Copy ID`** button for the full UUID.
- **Deterministic greeting fast-path:** Pure greetings (`"Hello"`, `"Hi"`, `"Namaste"`, etc.) respond immediately without a ~12s LLM round-trip (only when no pending confirmation or food/budget intent exists).
- **Polish:** Added `autoComplete` attributes, consistent whole-rupee prompt formatting (`₹286`), and tighter narrow-mobile header sizing (`320px`).
- **Verification Results:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `7.44s` (`dist/assets/index-B4hlnB0d.js` `378.79 kB` / `113.72 kB` gzip).
  - `npm test` (Vitest + RTL): **5 test files passed, 21/21 tests passed in `9.70s`**.
  - Complete backend pytest suite: **145 passed, 1 warning, 0 failed in `100.83s`**.

## Phase 5C3 Status — Live Order Tracking, Order History & Cancellation UI

- **Live SSE Order Tracking (`GET /api/orders/{order_id}/stream`):** Authenticated fetch-based SSE client (`frontend/src/lib/orderStreamClient.ts`) with `Last-Event-ID` reconnect recovery, duplicate transition suppression, automatic terminal-state close (`DELIVERED` / `CANCELLED`), and clean abort on unmount/logout.
- **Reusable `OrderTrackingCard`:** Automatically appears inside chat after order placement AND when Genie runs MCP `track_order` (via new backward-compatible `order_tracking` SSE event + persisted metadata), showing lifecycle progress stepper, restaurant, short `#XXXXXXXX` ref + `Copy ID`, total, ETA, timestamped status history, and inline-confirmed **`Cancel order`** (strictly gated by `order.can_cancel`).
- **Order History Page (`/orders`):** Added `Orders` link in `AppShell` navigation backed by `GET /api/orders` with expandable live tracking cards and clean loading/empty/error states.
- **UI Refinement:** Removed the duplicate `"Awaiting approval"` label on `DishCard`.
- **Verification Results:**
  - `npx tsc --noEmit`: 0 errors.
  - `npm run build`: `16.39s` (`dist/assets/index-616hOZgw.js` `396.73 kB` / `117.86 kB` gzip).
  - `npm test` (Vitest + RTL): **6 test files passed, 24/24 tests passed**.
  - Complete backend pytest suite: **145 passed, 1 warning, 0 failed in `175.93s`**.
- **Scope Boundary:** Delivery tracking uses the existing persisted order status simulator (no maps, GPS, live rider location, payment, voice, or group ordering).

## Restaurant & Dish Image Integration

- Added **13 original, locally stored, compressed WebP editorial photographs** (`613.0 KB` total; zero external hotlinks) documented in [`docs/IMAGE_ASSETS.md`](docs/IMAGE_ASSETS.md):
  - `frontend/public/images/restaurants/`: 8 cuisine covers (`800×450`, `42–65 KB` each) — **120 / 120 (100.0%)** restaurant coverage.
  - `frontend/public/images/dishes/`: 5 dedicated dish close-ups (`640×480`, `30–44 KB` each) plus diet-safe representative cuisine fallbacks — **2,559 / 3,000 (85.3%)** dish coverage (`391` exact, `2,168` representative spread, `441` neutral fallback).
- Created `frontend/src/lib/imageAssets.ts` enforcing variant suffix normalization and **strict diet safety** (vegetarian/Jain dishes never display seafood or non-vegetarian imagery; `Veg Thali (Coastal)` renders a neutral fallback icon).
- Updated `RestaurantCard.tsx` (`aspect-[16/9]` cover photo), `DishCard.tsx` (`aspect-[4/3]` dish photo), `CartPanel.tsx` (compact `h-10 w-10` thumbnails), and `ChatMessageItem.tsx` (representative imagery disclosure). All images use `loading="lazy"`, fixed aspect ratios, accessible `alt` text, and graceful `onError` neutral fallbacks.
- **Verification:** `npx tsc --noEmit` (0 errors), `npm test` (**8 test files, 35/35 passed** including `imageAssets.test.ts`), `npm run build` (`7.16s`).

## Phase 5C4 Status — Payment Method Selection (Cash on Delivery)

- Upgraded interactive checkout from 3 steps to **4 steps** inside `CheckoutFlowCard.tsx` and `CartPanel.tsx`:
  1. `Step 1 of 4 · Review your order`
  2. `Step 2 of 4 · Confirm delivery address`
  3. `Step 3 of 4 · Select payment method` (`Cash on delivery` enabled & selected by default with *"Pay cash / UPI at the time of delivery."*; `UPI`, `Credit / Debit card`, and `Net banking` disabled with `Coming soon` badges; authoritative cart total displayed)
  4. `Step 4 of 4 · Final order confirmation` (selected payment method with `Change` link back to Step 3, `Amount to pay on delivery`, explicit `Place order`)
- Updated `CartPanel.tsx` non-clickable green `Checkout in progress` status panel to show dynamic `Step X of 4` labels, preventing accidental checkout restarts.
- Added server-side payment validation (`validate_payment_method` in `backend/app/services/order.py`), snapshot hash binding, and API checks in `backend/app/api/checkout.py` rejecting unsupported online methods (`upi`, `card`, `credit_card`, `debit_card`, `net_banking`, `online`) with HTTP `422` (`UNSUPPORTED_PAYMENT_METHOD`).
- Added additive migration [`backend/alembic/versions/0007_order_payment_method.py`](backend/alembic/versions/0007_order_payment_method.py) (`orders.payment_method VARCHAR(32) NOT NULL DEFAULT 'cod'`, check constraint `ck_orders_payment_method`), **verified on isolated SQLite only — NOT yet applied to live Neon PostgreSQL**. Backwards-compatible fallback preserves live Neon (`0005_conv_confirm`) and existing MCP tools without crashing.
- Updated `OrderTrackingCard.tsx` and `OrdersPage.tsx` to display `Cash on delivery` and `Payable on delivery` (never marking payment as collected/paid).
- **Verification:** `npx tsc --noEmit` (0 errors), `npm test` (**8/8 files, 35/35 passed**), `npm run build` (`11.39s`), backend pytest (**150/150 passing**, including `test_payment_method_phase5c4.py` 3/3 passed with isolated SQLite Alembic round-trip).

## Phase 5D1 Status — Intelligent Multilingual Voice Ordering

- **Natural multilingual code-switching (`backend/app/agents/prompts.py`):** Automatically detects and mirrors English, Hindi (Devanagari), Marathi (Devanagari), Hinglish, Roman Hindi, Roman Marathi, and mixed sentences (Marathi+English, Marathi+Hindi, Marathi+Hindi+English) with zero language dropdowns and no forced translation/transliteration.
- **Authenticated Speech-to-Text (`POST /api/voice/transcribe`):** Uses the existing configured Gemini multimodal model (`gemini-3.5-flash-lite` via `google-genai 3.12.0`). Validates MIME allowlist & `10 MB` cap, processes audio strictly in memory (zero audio stored, zero transcripts logged), reads optional `conversation_id` script-style hint, and **never auto-submits** recognized speech.
- **Pronunciation-Aware TTS Preparation (`POST /api/voice/prepare-speech`):** Fast-paths pure Devanagari (`mr-IN`/`hi-IN`) and transliterates Roman Marathi, Roman Hindi, Hinglish, and mixed-language text into natural Devanagari before browser `speechSynthesis` playback so Indian phrases are not read as English.
- **UI (`ChatComposer.tsx`, `ChatMessageItem.tsx`):** Added Microphone button beside Send (no language dropdown), Listening state with animated waveform & timer, `Stop`/`Cancel` controls, `Transcribing…` indicator, editable transcript in composer, privacy notice, and `Listen`/`Stop` playback button below completed assistant responses.
- **Live Verification Note:** Genuine microphone voice capture and listening to actual spoken pronunciation across Marathi, Hindi, English, and mixed sentences require live user participation in Chrome; automated tests and live Gemini API probes verified audio acceptance and transliteration.

## Phase 5D2 Status — Time-Based Smart Food Recommendations

- **Deterministic `Asia/Kolkata` (IST) meal context** ([`backend/app/agents/meal_context.py`](backend/app/agents/meal_context.py), [`frontend/src/lib/mealContext.ts`](frontend/src/lib/mealContext.ts)) with zero DB tables, zero external APIs, and zero GPS/weather requirements:
  - `06:00–10:59`: **Breakfast** (`Good morning, {FirstName}.`)
  - `11:00–15:59`: **Lunch** (`Good afternoon, {FirstName}.`)
  - `16:00–18:59`: **Evening snacks** (`Good evening, {FirstName}.`)
  - `19:00–22:59`: **Dinner** (`Good evening, {FirstName}.`)
  - `23:00–05:59`: **Late-night meals** (`Up late, {FirstName}?`)
- **UI (`EmptyChatScreen.tsx`):** Personalized time-of-day greeting, `"What are you craving today?"`, and **4 contextual suggestion cards with Lucide icons** tailored to meal period, city, and default budget. Clicking any card populates the editable composer without auto-sending.
- **Agent (`prompts.py`, `order_agent.py`):** Injects `[SERVER MEAL CONTEXT — TIME IN ASIA/KOLKATA]` into the Gemini agent for open-ended queries (*"What should I eat?"*, *"Mujhe kuch accha khana hai."*, *"Mala kahitari mast khaychay."*). Explicit user requests and all MCP guardrails always take priority.
- **Verification:** Frontend `tsc` (0 errors), Vitest (**10/10 files, 51/51 passed**), Vite build (`9.20s`), and backend `pytest` (all Phase 5D2 IST boundary + context injection tests passing).

## Phase 5D3 Status — Shared Group Ordering

- **Collaborative ordering isolated from personal carts:** Hosts start a group order directly from any restaurant card (**`Group order`** button next to **`View menu`**) and share a cryptographically random invite link (`/groups/join/:token`). Only SHA-256 token hashes are stored in the database, with 24-hour expiration and host revocation support.
- **Endpoints (`backend/app/api/groups.py`):**
  - `POST /api/groups` — create a group order for a restaurant (returns raw `invite_token` once)
  - `GET /api/groups` — list authenticated user's groups
  - `POST /api/groups/join/{token}` — idempotent join via invite token (bumps `cart_version` & invalidates stale previews)
  - `GET /api/groups/{group_id}` — member-only group snapshot (menu, items grouped by member, server-computed totals)
  - `POST /api/groups/{group_id}/items`, `PATCH /api/groups/{group_id}/items/{dish_id}`, `DELETE /api/groups/{group_id}/items/{dish_id}` — strict member ownership (members edit/remove only their own items)
  - `POST /api/groups/{group_id}/close` and `POST /api/groups/{group_id}/revoke-invite` — host-only lifecycle controls
  - `POST /api/groups/{group_id}/checkout/preview` and `POST /api/groups/{group_id}/checkout/confirm` — host-only 4-step COD checkout bound to exact `cart_version` and snapshot hash (enforcing budget approval > host default & high-value second confirmation > ₹2,000, creating exactly one `Order` usable in `/orders` tracking/history)
- **Privacy & combined guardrails:** Enforces strictest combined diet (`jain > veg > eggetarian > nonveg`) and union of allergen exclusions across all members conservatively without exposing any member's private allergy profile, diet, email, or delivery address to other participants.
- **Frontend UI (`JoinGroupPage.tsx`, `GroupOrderPage.tsx`):** Forest-green `#263F34` / warm-white `#FAF9F6` editorial design, member initials, Copy/Revoke/Close controls, 4-second live polling, shared cart grouped by member, and host-only 4-step COD checkout.
- **Database Migration (`backend/alembic/versions/0008_group_orders.py`):**
  - Applied cleanly to live Neon PostgreSQL (`0007_order_payment_method` → `0008_group_orders`), creating `group_orders`, `group_order_members`, and `group_order_items` with all baseline tables intact.
- **Verification:**
  - Backend `pytest`: **181 passed, 2 warnings, 0 failed in 129.38s** (including `test_group_orders_phase5d3.py` 3/3 passed).
  - Frontend `tsc` (0 errors), Vitest (**12/12 files, 64/64 passed**), Vite build (`8.55s`).
  - Live two-session Chrome verification passed (including catalogue ID hiding, registration budget preservation, safe invite redirects across `/login` ↔ `/register`, and clean post-order confirmation banner with `Copy ID`).

## End-to-End Evaluation

- Reusable automated evaluation runner implemented at [`evals/run_evaluation.py`](evals/run_evaluation.py) targeting all 40 official sample intents in `twiggy_genie_v1/intents.json`.
- Distinguishes honest outcome categories (`TASK_COMPLETED`, `SAFETY_REFUSAL`, `CLARIFICATION_REQUESTED`, `CATALOGUE_UNAVAILABLE`, `GUARDRAIL_VIOLATION`, `ERROR`), reports average MCP tool calls per intent, and captures **real** Gemini streaming `usage_metadata` tokens (`input_tokens`, `output_tokens`, `total_tokens`) on the SSE `done` event.
- **Final 40-Intent Evaluation Results ([`docs/EVALUATION_REPORT.md`](docs/EVALUATION_REPORT.md)):**
  - **40 / 40 unique official intents evaluated (composite with `#24` retest):** **40 PASS, 0 FAIL, 0 ERROR (100.0%)**
  - **Provenance:** Combines `#1–#11` (fresh run), `#12` (single-intent verification), `#13–#23, #25–#40` (39/40 run), and `#24` (retest after generic truncation/finish-reason recovery fix). All intermediate baseline (`34/40`, 85.0%), rerun (`6/6`), and 39/40 (`97.5%`) reports are archived outside the repository in `D:\twiggy-genie-eval-archive\`.
  - **Measured Gemini token usage & cost (`#12–#40`, 29/40 intents):** `471,732` input + `4,462` output = `476,194` total tokens → **`$0.152675`** (`~$0.005265`/intent avg) at verified `gemini-3.5-flash-lite` pricing (`$0.30`/1M in, `$2.50`/1M out). `#1–#11` are recorded honestly as `not_exposed` / `not_measurable`.
  - **Dataset limitation noted:** Intent `#5` expects >₹2,000 second confirmation for 10 paneer biryanis in Pune, but paneer biryani does not exist in Pune's open catalogue — the agent honestly reported unavailability without placing an order.
  - **Complete backend regression suite:** **187 passed, 2 warnings, 0 failed in 110.71s**.
  - **Result files:** [`evals/results/evaluation_results.json`](evals/results/evaluation_results.json), [`evals/results/evaluation_results.csv`](evals/results/evaluation_results.csv)
- Run the full 40-intent evaluation locally (with backend running on port `8000` and verified pricing env vars):
  ```powershell
  $env:GEMINI_INPUT_COST_PER_1M='0.30'
  $env:GEMINI_OUTPUT_COST_PER_1M='2.50'
  .\.venv\Scripts\python.exe evals\run_evaluation.py --resume --delay 12
  ```
