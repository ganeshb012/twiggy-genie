"""Tests for official dataset integrity and idempotent database seeding."""

import json
from collections import Counter
from pathlib import Path

from sqlalchemy.orm import Session

from backend.app.models.catalogue import Dish, Restaurant
from backend.app.services.seed import seed_catalogue

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"


def test_dataset_counts_and_invariants() -> None:
    with (DATASET_DIR / "restaurants.json").open(encoding="utf-8") as f:
        restaurants = json.load(f)
    with (DATASET_DIR / "dishes.json").open(encoding="utf-8") as f:
        dishes = json.load(f)
    with (DATASET_DIR / "intents.json").open(encoding="utf-8") as f:
        intents = json.load(f)

    assert len(restaurants) == 120
    assert len(dishes) == 3000
    assert len(intents) == 40

    cities = Counter(r["city"] for r in restaurants)
    assert len(cities) == 6
    assert all(count == 20 for count in cities.values())

    per_rest = Counter(d["restaurant_id"] for d in dishes)
    assert len(per_rest) == 120
    assert all(count == 25 for count in per_rest.values())

    # Spice levels 0 through 5 must be supported
    spice_levels = {d["spice_level"] for d in dishes}
    assert spice_levels == {0, 1, 2, 3, 4, 5}

    # Unique IDs preserved
    assert len({r["id"] for r in restaurants}) == 120
    assert len({d["id"] for d in dishes}) == 3000
    assert "R001" in {r["id"] for r in restaurants}
    assert "D0001" in {d["id"] for d in dishes}


def test_idempotent_seeding(db_session: Session) -> None:
    first = seed_catalogue(db_session, DATASET_DIR)
    assert first.restaurants_inserted == 120
    assert first.restaurants_updated == 0
    assert first.dishes_inserted == 3000
    assert first.dishes_updated == 0

    # Second run must produce zero duplicates and zero unnecessary updates
    second = seed_catalogue(db_session, DATASET_DIR)
    assert second.restaurants_inserted == 0
    assert second.restaurants_updated == 0
    assert second.dishes_inserted == 0
    assert second.dishes_updated == 0

    assert db_session.query(Restaurant).count() == 120
    assert db_session.query(Dish).count() == 3000

    # Verify original IDs and spice_level=0 rows survived intact
    r001 = db_session.get(Restaurant, "R001")
    d0001 = db_session.get(Dish, "D0001")
    assert r001 is not None and r001.city == "Bengaluru"
    assert d0001 is not None and d0001.restaurant_id == "R001"
    assert db_session.query(Dish).filter(Dish.spice_level == 0).count() == 430
