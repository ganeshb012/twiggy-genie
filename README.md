# Twiggy Genie

AI-powered food ordering platform built for **AccioJob India AI Open 2026 (AI Engineer — Build Track)**.

## Project Overview

Twiggy Genie will deliver three integrated components:
1. **Twiggy Commerce API** (FastAPI + PostgreSQL/Neon)
2. **Remote MCP Server** (Bearer-authenticated Model Context Protocol tools)
3. **Genie Conversational AI Web Application** (React + Vite + TypeScript + Tailwind CSS)

> **Current Status:** **Phase 1 Complete** — Project foundation, dataset audit, database models & Alembic migrations, idempotent JSON seeding, authentication, profile management, and evaluation token issuance.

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
| Commerce API (restaurants, dishes, cart, orders) | Planned (Phase 2) |
| Remote MCP server | Planned (Phase 3) |
| LangGraph Genie agent + UI + delivery simulator | Planned (Phase 4+) |

## Known Limitations

- PostgreSQL / Neon credentials are not yet configured in `.env`; live PostgreSQL migrations and seeding have **not** been tested against a real Postgres server yet.
- `twiggy_genie_v1/` is excluded from Git until dataset redistribution permission is confirmed.
- Frontend is currently a minimal scaffold pending Phase 4 UI development.
