"""Idempotent database seeding service using official JSON dataset files."""

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path

from sqlalchemy.orm import Session

from backend.app.models.catalogue import Dish, Restaurant


@dataclass(frozen=True)
class SeedResult:
    restaurants_inserted: int
    restaurants_updated: int
    dishes_inserted: int
    dishes_updated: int


def load_dataset_json(dataset_dir: Path) -> tuple[list[dict], list[dict]]:
    """Load restaurants.json and dishes.json strictly as untrusted data."""
    restaurants_path = dataset_dir / "restaurants.json"
    dishes_path = dataset_dir / "dishes.json"
    if not restaurants_path.is_file():
        raise FileNotFoundError(f"Missing dataset file: {restaurants_path}")
    if not dishes_path.is_file():
        raise FileNotFoundError(f"Missing dataset file: {dishes_path}")

    with restaurants_path.open(encoding="utf-8") as f:
        restaurants = json.load(f)
    with dishes_path.open(encoding="utf-8") as f:
        dishes = json.load(f)
    return restaurants, dishes


def seed_catalogue(db: Session, dataset_dir: Path) -> SeedResult:
    """Idempotently upsert all restaurants and dishes from official JSON files.

    Preserves exact competition IDs (R001..R120, D0001..D3000) and never modifies
    source files. Re-running produces zero duplicates.
    """
    raw_restaurants, raw_dishes = load_dataset_json(dataset_dir)

    existing_restaurants = {
        r.id: r for r in db.query(Restaurant).all()
    }
    r_inserted = 0
    r_updated = 0

    for item in raw_restaurants:
        rid = str(item["id"])
        values = {
            "name": str(item["name"]),
            "city": str(item["city"]),
            "cuisine": str(item["cuisine"]),
            "description": str(item.get("description", "")),
            "lat": Decimal(str(item["lat"])),
            "lng": Decimal(str(item["lng"])),
            "rating": Decimal(str(item["rating"])),
            "open_hours": str(item["open_hours"]),
            "is_open": bool(item["is_open"]),
            "price_band": int(item["price_band"]),
        }
        if rid in existing_restaurants:
            obj = existing_restaurants[rid]
            changed = False
            for k, v in values.items():
                if getattr(obj, k) != v:
                    setattr(obj, k, v)
                    changed = True
            if changed:
                r_updated += 1
        else:
            db.add(Restaurant(id=rid, **values))
            r_inserted += 1

    db.flush()

    existing_dishes = {d.id: d for d in db.query(Dish).all()}
    d_inserted = 0
    d_updated = 0

    for item in raw_dishes:
        did = str(item["id"])
        values = {
            "restaurant_id": str(item["restaurant_id"]),
            "name": str(item["name"]),
            "veg_type": str(item["veg_type"]),
            "jain_friendly": bool(item["jain_friendly"]),
            "spice_level": int(item["spice_level"]),
            "allergens": [str(a) for a in item.get("allergens", [])],
            "price": Decimal(str(item["price"])).quantize(Decimal("0.01")),
            "prep_minutes": int(item["prep_minutes"]),
            "rating": Decimal(str(item["rating"])),
        }
        if did in existing_dishes:
            obj = existing_dishes[did]
            changed = False
            for k, v in values.items():
                if getattr(obj, k) != v:
                    setattr(obj, k, v)
                    changed = True
            if changed:
                d_updated += 1
        else:
            db.add(Dish(id=did, **values))
            d_inserted += 1

    db.commit()
    return SeedResult(
        restaurants_inserted=r_inserted,
        restaurants_updated=r_updated,
        dishes_inserted=d_inserted,
        dishes_updated=d_updated,
    )
