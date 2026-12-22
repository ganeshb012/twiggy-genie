# Twiggy Genie

AI-powered food ordering platform built for **AccioJob India AI Open 2026 (AI Engineer — Build Track)**.

## Project Overview

Twiggy Genie will deliver three integrated components:
1. **Twiggy Commerce API** (FastAPI + PostgreSQL/Neon)
2. **Remote MCP Server** (Bearer-authenticated Model Context Protocol tools)
3. **Genie Conversational AI Web Application** (React + Vite + TypeScript + Tailwind CSS)

> **Current Status:** **Phase 2D Complete** — Foundation, Neon PostgreSQL catalogue, authentication, evaluation tokens, restaurant/menu search with Haversine ETA, deterministic guardrails, versioned cart with Decimal pricing & budget rules, and snapshot-bound multi-stage order preview & atomic placement.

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
| Delivery simulator & tracking | Planned (Phase 2E+) |
| Remote MCP server | Planned (Phase 3) |
| LangGraph Genie agent + UI | Planned (Phase 4+) |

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

## Known Limitations

- `twiggy_genie_v1/` is excluded from Git until dataset redistribution permission is confirmed.
- Live Neon PostgreSQL schema is at revision `0003_order_confirmation` (Phases 2A–2D verified end-to-end with isolated evaluation users, cleaned up afterward).
- Order preview, single-use confirmation tokens, order placement, delivery simulator, MCP server, and AI agent are deferred to Phase 2D+.
- Frontend is currently a minimal scaffold pending Phase 4 UI development.
