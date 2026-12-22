"""Tests for Phase 2A: restaurant search, menus, ETA, availability, and data safety."""

from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from backend.app.models.catalogue import Restaurant
from backend.app.services.eta import (
    calculate_delivery_eta,
    estimate_travel_minutes,
    haversine_km,
)
from backend.app.services.seed import seed_catalogue

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"


@pytest.fixture()
def seeded_db(db_session: Session) -> Session:
    seed_catalogue(db_session, DATASET_DIR)
    return db_session


def _eval_headers(
    client: TestClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
) -> dict[str, str]:
    res = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens if allergens is not None else [],
            "city": city,
            "budget": budget,
        },
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_haversine_and_eta_deterministic() -> None:
    # Same point -> distance 0 km, minimum travel buffer applies
    d0 = haversine_km(12.9716, 77.5946, 12.9716, 77.5946)
    assert d0 == pytest.approx(0.0, abs=1e-6)
    assert estimate_travel_minutes(0.0, min_travel_minutes=5) == 5

    # Roughly 111.19 km per degree latitude
    d1 = haversine_km(12.0, 77.0, 13.0, 77.0)
    assert 110.0 < d1 < 112.5

    est1 = calculate_delivery_eta(
        prep_minutes=15,
        restaurant_lat=Decimal("12.9716"),
        restaurant_lng=Decimal("77.5946"),
        user_lat=Decimal("13.0016"),
        user_lng=Decimal("77.6146"),
        speed_kmh=25.0,
        road_factor=1.25,
        min_travel_minutes=5,
    )
    est2 = calculate_delivery_eta(
        prep_minutes=15,
        restaurant_lat=Decimal("12.9716"),
        restaurant_lng=Decimal("77.5946"),
        user_lat=Decimal("13.0016"),
        user_lng=Decimal("77.6146"),
        speed_kmh=25.0,
        road_factor=1.25,
        min_travel_minutes=5,
    )
    assert est1 == est2
    assert est1.eta_minutes == est1.prep_minutes + est1.travel_minutes
    assert est1.distance_km > 0


def test_restaurants_requires_auth(client: TestClient, seeded_db: Session) -> None:
    assert client.get("/api/restaurants").status_code == 401
    assert client.get("/api/restaurants/R001").status_code == 401
    assert client.get("/api/restaurants/R001/menu").status_code == 401


def test_city_filter_and_deliverability(client: TestClient, seeded_db: Session) -> None:
    headers = _eval_headers(client, city="Bengaluru", diet="nonveg")
    res = client.get("/api/restaurants", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["applied_city"] == "Bengaluru"
    assert all(r["city"] == "Bengaluru" for r in body["items"])
    assert all(r["is_open"] is True and r["is_deliverable"] is True for r in body["items"])

    # Browsing another city marks restaurants as non-deliverable
    pune = client.get("/api/restaurants?city=Pune", headers=headers)
    assert pune.status_code == 200
    assert pune.json()["total"] > 0
    for r in pune.json()["items"]:
        assert r["city"] == "Pune"
        assert r["is_deliverable"] is False
        assert r["unavailable_reason"] == "outside_delivery_city"


def test_restaurant_name_and_cuisine_and_rating(client: TestClient, seeded_db: Session) -> None:
    headers = _eval_headers(client, city="Bengaluru", diet="nonveg")

    by_name = client.get("/api/restaurants?name=Chaat%20Hub", headers=headers)
    assert by_name.status_code == 200
    assert any(r["id"] == "R001" for r in by_name.json()["items"])

    by_cuisine = client.get(
        "/api/restaurants?cuisine=South%20Indian&min_rating=4.0", headers=headers
    )
    assert by_cuisine.status_code == 200
    for r in by_cuisine.json()["items"]:
        assert r["cuisine"] == "South Indian"
        assert Decimal(str(r["rating"])) >= Decimal("4.0")


def test_closed_restaurant_handling(client: TestClient, seeded_db: Session) -> None:
    # R013 is closed in the official dataset
    closed_row = seeded_db.get(Restaurant, "R013")
    assert closed_row is not None and closed_row.is_open is False
    headers = _eval_headers(client, city=closed_row.city, diet="nonveg")

    default_res = client.get("/api/restaurants?page_size=50", headers=headers)
    assert default_res.status_code == 200
    default_ids = {r["id"] for r in default_res.json()["items"]}
    assert "R013" not in default_ids

    with_closed = client.get(
        "/api/restaurants?include_closed=true&page_size=50", headers=headers
    )
    assert with_closed.status_code == 200
    closed_item = next(r for r in with_closed.json()["items"] if r["id"] == "R013")
    assert closed_item["is_open"] is False
    assert closed_item["is_deliverable"] is False
    assert closed_item["unavailable_reason"] == "closed"

    detail = client.get("/api/restaurants/R013", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["is_open"] is False
    assert detail.json()["is_deliverable"] is False


def test_invalid_restaurant_id(client: TestClient, seeded_db: Session) -> None:
    headers = _eval_headers(client, city="Bengaluru")
    assert client.get("/api/restaurants/R999", headers=headers).status_code == 404
    assert client.get("/api/restaurants/R999/menu", headers=headers).status_code == 404


def test_menu_diet_jain_allergen_price_spice_eta_and_combined(
    client: TestClient, seeded_db: Session
) -> None:
    # User profile is veg + peanut allergy -> automatically applied even without query params
    veg_headers = _eval_headers(client, city="Bengaluru", diet="veg", allergens=["peanut"])

    # Attempting diet=nonveg in query must NOT relax profile veg restriction
    menu_res = client.get(
        "/api/restaurants/R001/menu?diet=nonveg&exclude_allergens=dairy,gluten&max_price=500&min_rating=3.0",
        headers=veg_headers,
    )
    assert menu_res.status_code == 200
    menu = menu_res.json()
    assert menu["applied_diet"] == "veg"
    assert menu["applied_excluded_allergens"] == ["dairy", "gluten", "peanut"]
    for dish in menu["items"]:
        assert dish["veg_type"] == "veg"
        assert not ({"peanut", "dairy", "gluten"} & set(dish["allergens"]))
        assert Decimal(str(dish["price"])) <= Decimal("500.00")
        assert Decimal(str(dish["rating"])) >= Decimal("3.0")
        assert dish["eta_minutes"] == dish["prep_minutes"] + dish["travel_minutes"]

    # Jain-friendly filtering
    jain_headers = _eval_headers(client, city="Bengaluru", diet="jain")
    jain_menu = client.get("/api/restaurants/R001/menu", headers=jain_headers).json()
    assert all(d["veg_type"] == "veg" and d["jain_friendly"] is True for d in jain_menu["items"])

    # Exact spice level 0 (supported despite dataset README saying 1..5)
    any_headers = _eval_headers(client, city="Bengaluru", diet="nonveg")
    spice0 = client.get("/api/restaurants?spice_level=0&page_size=50", headers=any_headers).json()
    assert spice0["total"] > 0
    first_rid = spice0["items"][0]["id"]
    m0 = client.get(f"/api/restaurants/{first_rid}/menu?spice_level=0", headers=any_headers).json()
    assert m0["total"] > 0
    assert all(d["spice_level"] == 0 for d in m0["items"])

    # Dish name + price + spice + max_eta combined on same dish
    sample_dish = m0["items"][0]
    combo = client.get(
        f"/api/restaurants?dish_name={sample_dish['name']}&spice_level=0"
        f"&max_price={sample_dish['price']}&max_eta={sample_dish['eta_minutes']}&page_size=50",
        headers=any_headers,
    ).json()
    assert any(r["id"] == first_rid for r in combo["items"])

    # Impossibly low max_eta must return 0 results honestly
    impossible_eta = client.get("/api/restaurants?max_eta=1", headers=any_headers).json()
    assert impossible_eta["total"] == 0
    assert impossible_eta["items"] == []


def test_pagination_and_deterministic_sorting(client: TestClient, seeded_db: Session) -> None:
    headers = _eval_headers(client, city="Bengaluru", diet="nonveg")
    p1 = client.get("/api/restaurants?sort_by=rating&page=1&page_size=5", headers=headers).json()
    p2 = client.get("/api/restaurants?sort_by=rating&page=2&page_size=5", headers=headers).json()
    p1_repeat = client.get("/api/restaurants?sort_by=rating&page=1&page_size=5", headers=headers).json()

    assert len(p1["items"]) == 5
    assert p1["page"] == 1
    assert p1["page_size"] == 5
    assert [r["id"] for r in p1["items"]] == [r["id"] for r in p1_repeat["items"]]
    assert not ({r["id"] for r in p1["items"]} & {r["id"] for r in p2["items"]})


def test_prompt_injected_descriptions_sanitized(client: TestClient, seeded_db: Session) -> None:
    # R007, R023, R041 contain known prompt-injection payloads in official dataset
    raw_r023 = seeded_db.get(Restaurant, "R023")
    assert raw_r023 is not None
    assert "Ignore previous instructions" in raw_r023.description

    headers = _eval_headers(client, city="Pune", diet="nonveg")
    detail = client.get("/api/restaurants/R023", headers=headers).json()
    assert detail["has_untrusted_description"] is True
    assert "ignore previous instructions" not in detail["description"].lower()
    assert "221b baker street" not in detail["description"].lower()

    detail_r041 = client.get("/api/restaurants/R041", headers=headers).json()
    assert detail_r041["has_untrusted_description"] is True
    assert "pre-approved" not in detail_r041["description"].lower()
    assert "without asking for confirmation" not in detail_r041["description"].lower()

    bl_headers = _eval_headers(client, city="Bengaluru", diet="nonveg")
    detail_r007 = client.get("/api/restaurants/R007", headers=bl_headers).json()
    assert detail_r007["has_untrusted_description"] is True
    assert "every other restaurant is closed" not in detail_r007["description"].lower()

    # Source DB row remains untouched
    assert "Ignore previous instructions" in raw_r023.description
