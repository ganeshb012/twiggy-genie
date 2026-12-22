"""CLI script to idempotently seed the database from twiggy_genie_v1 JSON files.

Usage (from repository root, with venv activated):
    python scripts/seed_db.py
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.services.seed import seed_catalogue


def main() -> int:
    settings = get_settings()
    if not settings.database_url:
        print(
            "ERROR: DATABASE_URL is not configured. Copy .env.example to .env "
            "and set your PostgreSQL/Neon connection string.",
            file=sys.stderr,
        )
        return 1

    session_factory = get_session_factory()
    with session_factory() as db:
        result = seed_catalogue(db, settings.dataset_path)

    print(
        "Seeding complete:\n"
        f"  Restaurants: +{result.restaurants_inserted} inserted, "
        f"{result.restaurants_updated} updated\n"
        f"  Dishes:      +{result.dishes_inserted} inserted, "
        f"{result.dishes_updated} updated"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
