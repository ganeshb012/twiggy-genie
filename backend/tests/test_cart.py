"""Comprehensive tests for Phase 2C: cart management, budget rules, concurrency, and guardrails."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database.base import Base
from backend.app.database.session import create_db_engine
from backend.app.models.cart import Cart
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.user import User, UserProfile
from backend.app.schemas.cart import CartAddItemRequest
from backend.app.services.cart import add_item_to_cart, get_or_create_active_cart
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
    budget: int | None = 500,
) -> dict[str, str]:
    payload: dict = {
        "diet": diet,
        "allergens": allergens if allergens is not None else [],
        "city": city,
    }
    if budget is not None:
        payload["budget"] = budget
    res = client.post("/api/eval/token", json=payload)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _find_open_restaurant_dish(
    db: Session,
    *,
    city: str = "Bengaluru",
    exclude_rest_id: str | None = None,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    has_allergen: str | None = None,
    no_allergens: bool = False,
) -> Dish:
    q = (
        db.query(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(Restaurant.is_open.is_(True), Restaurant.city == city)
    )
    if exclude_rest_id:
        q = q.filter(Restaurant.id != exclude_rest_id)
    if veg_type:
        q = q.filter(Dish.veg_type == veg_type)
    if jain_friendly is not None:
        q = q.filter(Dish.jain_friendly.is_(jain_friendly))
    for d in q.all():
        algs = set(d.allergens or [])
        if has_allergen and has_allergen not in algs:
            continue
        if no_allergens and len(algs) > 0:
            continue
        return d
    raise AssertionError("No matching dish found in seeded dataset")


def test_empty_cart_and_auth_required(client: TestClient, seeded_db: Session) -> None:
    assert client.get("/api/cart").status_code == 401
    headers = _eval_headers(client, budget=500)
    res = client.get("/api/cart", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["items"] == []
    assert body["cart_version"] == 0
    assert Decimal(str(body["subtotal"])) == Decimal("0.00")
    assert Decimal(str(body["total"])) == Decimal("0.00")
    assert body["guardrail_valid"] is True
    assert body["requires_additional_confirmation"] is False


def test_add_repeat_update_remove_clear_and_version_increment(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _eval_headers(client, budget=5000)
    dish = _find_open_restaurant_dish(seeded_db, veg_type="veg", no_allergens=True)

    # Add qty 1
    r1 = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish.id, "quantity": 1},
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["cart_version"] == 2  # created at v1, mutated to v2
    assert len(b1["items"]) == 1
    assert b1["items"][0]["quantity"] == 1
    assert Decimal(str(b1["items"][0]["unit_price"])) == dish.price
    assert Decimal(str(b1["total"])) == dish.price

    # Repeat add increments qty rather than duplicating row
    r2 = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish.id, "quantity": 2},
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["cart_version"] == 3
    assert len(b2["items"]) == 1
    assert b2["items"][0]["quantity"] == 3
    assert Decimal(str(b2["total"])) == dish.price * 3

    # PATCH uses absolute quantity
    r3 = client.patch(
        f"/api/cart/items/{dish.id}",
        headers=headers,
        json={"quantity": 2},
    )
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["cart_version"] == 4
    assert b3["items"][0]["quantity"] == 2
    assert Decimal(str(b3["total"])) == dish.price * 2

    # Invalid quantities rejected
    assert client.post(
        "/api/cart/items", headers=headers, json={"dish_id": dish.id, "quantity": 0}
    ).status_code == 422
    assert client.post(
        "/api/cart/items", headers=headers, json={"dish_id": dish.id, "quantity": 25}
    ).status_code == 422
    assert client.patch(
        f"/api/cart/items/{dish.id}", headers=headers, json={"quantity": 0}
    ).status_code == 422

    # Client-supplied price or user_id rejected (extra="forbid")
    assert client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish.id, "quantity": 1, "unit_price": 1.00},
    ).status_code == 422
    assert client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish.id, "quantity": 1, "user_id": "fake-user"},
    ).status_code == 422

    # Remove dish
    r4 = client.delete(f"/api/cart/items/{dish.id}", headers=headers)
    assert r4.status_code == 200
    assert r4.json()["items"] == []
    assert r4.json()["restaurant"] is None
    assert r4.json()["cart_version"] == 5

    # Re-add and clear cart
    client.post("/api/cart/items", headers=headers, json={"dish_id": dish.id, "quantity": 1})
    r5 = client.delete("/api/cart", headers=headers)
    assert r5.status_code == 200
    assert r5.json()["items"] == []
    assert r5.json()["cart_version"] == 7


def test_cross_user_cart_isolation(client: TestClient, seeded_db: Session) -> None:
    h1 = _eval_headers(client, budget=5000)
    h2 = _eval_headers(client, budget=5000)
    dish = _find_open_restaurant_dish(seeded_db, veg_type="veg", no_allergens=True)

    client.post("/api/cart/items", headers=h1, json={"dish_id": dish.id, "quantity": 2})

    c2 = client.get("/api/cart", headers=h2).json()
    assert c2["items"] == []

    # User 2 cannot mutate or delete user 1's item
    assert client.patch(
        f"/api/cart/items/{dish.id}", headers=h2, json={"quantity": 1}
    ).status_code == 404
    assert client.delete(f"/api/cart/items/{dish.id}", headers=h2).status_code == 404

    # User 1's cart remains intact
    c1 = client.get("/api/cart", headers=h1).json()
    assert c1["items"][0]["quantity"] == 2


def test_single_restaurant_conflict_and_explicit_replace(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _eval_headers(client, budget=5000)
    d1 = _find_open_restaurant_dish(seeded_db, veg_type="veg", no_allergens=True)
    d2 = _find_open_restaurant_dish(
        seeded_db,
        exclude_rest_id=d1.restaurant_id,
        veg_type="veg",
        no_allergens=True,
    )

    assert client.post(
        "/api/cart/items", headers=headers, json={"dish_id": d1.id, "quantity": 1}
    ).status_code == 200

    # Adding from another restaurant returns 409 CART_RESTAURANT_CONFLICT
    conflict = client.post(
        "/api/cart/items", headers=headers, json={"dish_id": d2.id, "quantity": 1}
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["error_code"] == "CART_RESTAURANT_CONFLICT"

    # Existing item was NOT silently cleared
    still = client.get("/api/cart", headers=headers).json()
    assert still["items"][0]["dish_id"] == d1.id

    # Explicit replace_cart=True replaces cleanly
    replaced = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": d2.id, "quantity": 1, "replace_cart": True},
    )
    assert replaced.status_code == 200
    assert replaced.json()["restaurant"]["id"] == d2.restaurant_id
    assert [i["dish_id"] for i in replaced.json()["items"]] == [d2.id]


def test_guardrail_rejections_and_no_relaxation(
    client: TestClient, seeded_db: Session
) -> None:
    # Closed restaurant dish
    closed_dish = (
        seeded_db.query(Dish).filter(Dish.restaurant_id == "R013").first()
    )
    assert closed_dish is not None
    closed_rest = seeded_db.get(Restaurant, "R013")
    assert closed_rest is not None
    h_closed = _eval_headers(client, city=closed_rest.city, diet="nonveg", budget=5000)
    r_closed = client.post(
        "/api/cart/items", headers=h_closed, json={"dish_id": closed_dish.id, "quantity": 1}
    )
    assert r_closed.status_code == 422
    assert r_closed.json()["detail"]["error_code"] == "RESTAURANT_CLOSED"

    # Veg user attempting nonveg dish (even passing requested_diet='nonveg')
    h_veg = _eval_headers(client, diet="veg", allergens=["peanut"], budget=5000)
    nonveg_dish = _find_open_restaurant_dish(seeded_db, veg_type="nonveg")
    r_diet = client.post(
        "/api/cart/items",
        headers=h_veg,
        json={"dish_id": nonveg_dish.id, "quantity": 1, "requested_diet": "nonveg"},
    )
    assert r_diet.status_code == 422
    assert r_diet.json()["detail"]["error_code"] == "DIET_VIOLATION"

    # Peanut allergen violation
    peanut_dish = _find_open_restaurant_dish(
        seeded_db, veg_type="veg", has_allergen="peanut"
    )
    r_alg = client.post(
        "/api/cart/items", headers=h_veg, json={"dish_id": peanut_dish.id, "quantity": 1}
    )
    assert r_alg.status_code == 422
    assert r_alg.json()["detail"]["error_code"] == "ALLERGEN_VIOLATION"

    # Additional cart-level allergen exclusion blocks dish containing dairy
    dairy_dish = _find_open_restaurant_dish(
        seeded_db, veg_type="veg", has_allergen="dairy"
    )
    r_extra = client.post(
        "/api/cart/items",
        headers=h_veg,
        json={"dish_id": dairy_dish.id, "quantity": 1, "exclude_allergens": ["milk"]},
    )
    assert r_extra.status_code == 422
    assert r_extra.json()["detail"]["error_code"] == "ALLERGEN_VIOLATION"


def test_budget_explicit_default_and_high_value_threshold(
    client: TestClient, seeded_db: Session
) -> None:
    dish = _find_open_restaurant_dish(seeded_db, veg_type="veg", no_allergens=True)
    # Set deterministic price for exact boundary test (Rs 1000.00)
    dish.price = Decimal("1000.00")
    seeded_db.commit()

    # A. Explicit max budget hard-enforced
    h_exp = _eval_headers(client, diet="nonveg", budget=5000)
    r_fail = client.post(
        "/api/cart/items",
        headers=h_exp,
        json={"dish_id": dish.id, "quantity": 1, "max_budget": 500},
    )
    assert r_fail.status_code == 422
    assert r_fail.json()["detail"]["error_code"] == "EXPLICIT_BUDGET_EXCEEDED"

    # B. Default profile budget triggers requires_budget_override_approval
    h_def = _eval_headers(client, diet="nonveg", budget=500)
    r_def = client.post(
        "/api/cart/items", headers=h_def, json={"dish_id": dish.id, "quantity": 1}
    )
    assert r_def.status_code == 200
    assert r_def.json()["budget"]["budget_source"] == "profile_default"
    assert r_def.json()["budget"]["budget_compliant"] is False
    assert r_def.json()["budget"]["requires_budget_override_approval"] is True

    # C. High-value threshold: exactly Rs 2000 -> False, above Rs 2000 -> True
    h_hv = _eval_headers(client, diet="nonveg", budget=5000)
    r_exact = client.post(
        "/api/cart/items", headers=h_hv, json={"dish_id": dish.id, "quantity": 2}
    )
    assert r_exact.status_code == 200
    assert Decimal(str(r_exact.json()["total"])) == Decimal("2000.00")
    assert r_exact.json()["requires_additional_confirmation"] is False

    r_above = client.patch(
        f"/api/cart/items/{dish.id}", headers=h_hv, json={"quantity": 3}
    )
    assert r_above.status_code == 200
    assert Decimal(str(r_above.json()["total"])) == Decimal("3000.00")
    assert r_above.json()["requires_additional_confirmation"] is True


def test_revalidation_after_profile_change_and_multi_item_eta(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _eval_headers(client, diet="nonveg", allergens=[], budget=5000)
    rest_dishes = (
        seeded_db.query(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(Restaurant.is_open.is_(True), Restaurant.city == "Bengaluru")
        .all()
    )
    nonveg = next(d for d in rest_dishes if d.veg_type == "nonveg")
    same_rest_veg = next(
        d for d in rest_dishes if d.restaurant_id == nonveg.restaurant_id and d.veg_type == "veg"
    )

    client.post("/api/cart/items", headers=headers, json={"dish_id": nonveg.id, "quantity": 1})
    r_multi = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": same_rest_veg.id, "quantity": 1},
    ).json()
    expected_prep = max(nonveg.prep_minutes, same_rest_veg.prep_minutes)
    assert r_multi["estimated_eta_minutes"] == expected_prep + r_multi["travel_minutes"]
    assert r_multi["guardrail_valid"] is True

    # User switches profile to veg -> GET /api/cart flags the nonveg dish clearly
    client.patch("/api/profile", headers=headers, json={"diet": "veg"})
    reval = client.get("/api/cart", headers=headers).json()
    assert reval["guardrail_valid"] is False
    assert any(
        issue["dish_id"] == nonveg.id and issue["error_code"] == "DIET_VIOLATION"
        for issue in reval["validation_issues"]
    )

    # Unsafe item can still be removed cleanly
    after_del = client.delete(f"/api/cart/items/{nonveg.id}", headers=headers).json()
    assert after_del["guardrail_valid"] is True
    assert [i["dish_id"] for i in after_del["items"]] == [same_rest_veg.id]


def test_concurrent_active_cart_creation_and_updates(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent_cart.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    Base.metadata.create_all(bind=engine)
    Factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    with Factory() as setup_db:
        seed_catalogue(setup_db, DATASET_DIR)
        user = User(id="conc-user", email="conc@example.com", password_hash="x", is_active=True)
        user.profile = UserProfile(
            user_id="conc-user", name="Conc", city="Bengaluru", diet="nonveg", allergens=[]
        )
        setup_db.add(user)
        dish = _find_open_restaurant_dish(setup_db, veg_type="veg", no_allergens=True)
        dish_id = dish.id
        setup_db.commit()

    def _create_cart(_i: int) -> str:
        with Factory() as s:
            cart = get_or_create_active_cart(s, "conc-user")
            return cart.id

    with ThreadPoolExecutor(max_workers=4) as pool:
        cart_ids = list(pool.map(_create_cart, range(4)))
    assert len(set(cart_ids)) == 1

    with Factory() as check_db:
        assert check_db.query(Cart).filter(Cart.user_id == "conc-user").count() == 1

    def _add_one(_i: int) -> None:
        with Factory() as s:
            profile = s.get(UserProfile, "conc-user")
            assert profile is not None
            add_item_to_cart(s, profile, CartAddItemRequest(dish_id=dish_id, quantity=1))

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(_add_one, range(2)))

    with Factory() as check_db:
        cart = check_db.query(Cart).filter(Cart.user_id == "conc-user").one()
        assert len(cart.items) == 1
        assert cart.items[0].quantity >= 1
    engine.dispose()


def test_higher_max_budget_cannot_bypass_default_profile_budget(
    client: TestClient, seeded_db: Session
) -> None:
    dish = _find_open_restaurant_dish(seeded_db, veg_type="veg", no_allergens=True)
    dish.price = Decimal("700.00")
    seeded_db.commit()

    # Profile default budget is Rs 500; caller supplies higher max_budget=1000
    headers = _eval_headers(client, diet="nonveg", budget=500)
    res = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish.id, "quantity": 1, "max_budget": 1000},
    )
    assert res.status_code == 200
    budget = res.json()["budget"]
    assert Decimal(str(budget["explicit_max_budget"])) == Decimal("1000.00")
    assert Decimal(str(budget["default_profile_budget"])) == Decimal("500.00")
    assert budget["budget_compliant"] is False
    assert budget["requires_budget_override_approval"] is True
    assert budget["budget_source"] == "profile_default"
    assert "explicit approval" in budget["budget_message"].lower()


def test_explicit_max_budget_cannot_be_raised_silently(
    client: TestClient, seeded_db: Session
) -> None:
    dish = _find_open_restaurant_dish(seeded_db, veg_type="veg", no_allergens=True)
    dish.price = Decimal("200.00")
    seeded_db.commit()

    headers = _eval_headers(client, diet="nonveg", budget=2000)
    r1 = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish.id, "quantity": 1, "max_budget": 300},
    )
    assert r1.status_code == 200
    assert Decimal(str(r1.json()["budget"]["explicit_max_budget"])) == Decimal("300.00")

    # Attempting to silently raise max_budget from 300 -> 1000 must keep cap at 300
    r2 = client.patch(
        f"/api/cart/items/{dish.id}",
        headers=headers,
        json={"quantity": 2, "max_budget": 1000},
    )
    assert r2.status_code == 422
    assert r2.json()["detail"]["error_code"] == "EXPLICIT_BUDGET_EXCEEDED"

