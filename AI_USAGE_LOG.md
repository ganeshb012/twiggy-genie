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
