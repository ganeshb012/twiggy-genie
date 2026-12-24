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
