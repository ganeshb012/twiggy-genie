"""Tests for post-delivery customer feedback & reorder endpoints (POC 4)."""

from decimal import Decimal

from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.order import Order


def _auth_headers(client, *, city="Pune", diet="veg", allergens=None, budget=1000):
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": list(allergens or []),
            "city": city,
            "budget": budget,
        },
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _seed_and_place(client, db_session, hdr, *, deliver=True):
    rest = Restaurant(
        id="R_FB",
        name="Emerald Table",
        city="Pune",
        cuisine="North Indian",
        description="Fresh vegetarian kitchen",
        lat=Decimal("18.5116"),
        lng=Decimal("73.8745"),
        rating=Decimal("4.30"),
        open_hours="09:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish = Dish(
        id="D_FB_1",
        restaurant_id="R_FB",
        name="Dal Tadka",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=["dairy"],
        price=Decimal("220.00"),
        prep_minutes=15,
        rating=Decimal("4.50"),
    )
    db_session.add_all([rest, dish])
    db_session.commit()

    client.post("/api/cart/items", json={"dish_id": "D_FB_1", "quantity": 1}, headers=hdr)
    prev = client.post("/api/orders/preview", headers=hdr).json()
    placed = client.post(
        "/api/orders/place",
        json={"confirmation_id": prev["confirmation_id"]},
        headers=hdr,
    )
    assert placed.status_code == 201
    order_id = placed.json()["order_id"]

    if deliver:
        ord_row = db_session.get(Order, order_id)
        ord_row.status = "DELIVERED"
        db_session.commit()

    return order_id


def test_feedback_validation_isolation_duplicate_and_catalogue_immutable(client, db_session):
    hdr_a = _auth_headers(client, city="Pune", diet="veg", budget=1000)
    hdr_b = _auth_headers(client, city="Pune", diet="veg", budget=1000)
    order_id = _seed_and_place(client, db_session, hdr_a, deliver=False)

    # Not delivered yet -> 409
    not_deliv = client.post(
        f"/api/orders/{order_id}/feedback", json={"rating": 5}, headers=hdr_a
    )
    assert not_deliv.status_code == 409
    assert not_deliv.json()["detail"]["error_code"] == "ORDER_NOT_DELIVERED"

    # Mark delivered
    ord_row = db_session.get(Order, order_id)
    ord_row.status = "DELIVERED"
    db_session.commit()

    # Cross-user access -> 404
    assert client.get(f"/api/orders/{order_id}/feedback", headers=hdr_b).status_code == 404
    assert (
        client.post(f"/api/orders/{order_id}/feedback", json={"rating": 5}, headers=hdr_b).status_code
        == 404
    )

    # Invalid rating -> 422
    assert (
        client.post(f"/api/orders/{order_id}/feedback", json={"rating": 6}, headers=hdr_a).status_code
        == 422
    )

    # Valid submission
    sub = client.post(f"/api/orders/{order_id}/feedback", json={"rating": 5}, headers=hdr_a)
    assert sub.status_code == 201
    assert sub.json()["submitted"] is True
    assert sub.json()["rating"] == 5

    # Persists on GET
    got = client.get(f"/api/orders/{order_id}/feedback", headers=hdr_a)
    assert got.status_code == 200
    assert got.json()["submitted"] is True
    assert got.json()["rating"] == 5

    # Duplicate rejected -> 409
    dup = client.post(f"/api/orders/{order_id}/feedback", json={"rating": 4}, headers=hdr_a)
    assert dup.status_code == 409
    assert dup.json()["detail"]["error_code"] == "FEEDBACK_ALREADY_SUBMITTED"

    # Original restaurant rating UNCHANGED at 4.30
    rest = db_session.get(Restaurant, "R_FB")
    assert Decimal(str(rest.rating)) == Decimal("4.30")


def test_reorder_revalidates_and_never_places_order_automatically(client, db_session):
    hdr_a = _auth_headers(client, city="Pune", diet="veg", budget=1000)
    hdr_b = _auth_headers(client, city="Pune", diet="veg", budget=1000)
    order_id = _seed_and_place(client, db_session, hdr_a, deliver=True)

    # Cross-user reorder blocked
    assert client.post(f"/api/orders/{order_id}/reorder", headers=hdr_b).status_code == 404

    # Reorder succeeds into cart, does NOT place a new order
    ro = client.post(f"/api/orders/{order_id}/reorder", headers=hdr_a)
    assert ro.status_code == 200, ro.text
    body = ro.json()
    assert body["added_count"] == 1
    assert body["requires_review"] is True
    assert body["cart"]["items"][0]["dish_id"] == "D_FB_1"
    assert db_session.query(Order).count() == 1  # NO auto-placed order!

    # If user adds dairy allergen to profile, reorder skips unsafe dish
    client.delete("/api/cart", headers=hdr_a)
    client.patch("/api/profile", json={"allergens": ["dairy"]}, headers=hdr_a)
    ro2 = client.post(f"/api/orders/{order_id}/reorder", headers=hdr_a)
    assert ro2.status_code == 200
    assert ro2.json()["added_count"] == 0
    assert len(ro2.json()["skipped_items"]) == 1
    assert ro2.json()["skipped_items"][0]["error_code"] == "ALLERGEN_VIOLATION"
