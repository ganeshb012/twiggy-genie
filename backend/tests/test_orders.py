"""Comprehensive tests for Phase 2D: order preview, multi-stage confirmation, and atomic placement."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database.base import Base
from backend.app.database.session import create_db_engine
from backend.app.models.cart import Cart
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.order import (
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
)
from backend.app.models.user import User, UserProfile
from backend.app.schemas.cart import CartAddItemRequest
from backend.app.services.cart import add_item_to_cart
from backend.app.services.order import OrderServiceError, place_order, preview_order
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
    budget: int = 5000,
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


def _find_dish(
    db: Session,
    *,
    veg_type: str = "veg",
    no_allergens: bool = True,
    city: str = "Bengaluru",
    same_rest_as: str | None = None,
    exclude_dish_id: str | None = None,
) -> Dish:
    q = (
        db.query(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(
            Restaurant.is_open.is_(True),
            Restaurant.city == city,
            Dish.veg_type == veg_type,
        )
    )
    if same_rest_as:
        q = q.filter(Restaurant.id == same_rest_as)
    if exclude_dish_id:
        q = q.filter(Dish.id != exclude_dish_id)
    for d in q.all():
        if no_allergens and (d.allergens or []):
            continue
        return d
    raise AssertionError("No matching dish found")


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def test_preview_does_not_create_order_and_empty_cart_rejected(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _eval_headers(client)
    assert client.post("/api/orders/preview", headers=headers).status_code == 422

    dish = _find_dish(seeded_db)
    client.post("/api/cart/items", headers=headers, json={"dish_id": dish.id, "quantity": 1})

    prev = client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200
    body = prev.json()
    assert body["confirmation_id"]
    assert body["confirmation_stage"] == "initial"
    assert Decimal(str(body["total"])) == dish.price
    assert body["requires_budget_approval"] is False
    assert body["requires_additional_confirmation"] is False
    assert seeded_db.query(Order).count() == 0

    # Raw token is NOT stored in DB — only SHA-256 hash
    stored = seeded_db.query(OrderConfirmation).one()
    assert stored.token_hash != body["confirmation_id"]
    assert stored.token_hash == _hash_token(body["confirmation_id"])


def test_successful_placement_snapshots_history_and_checkout(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _eval_headers(client, budget=5000)
    dish = _find_dish(seeded_db)
    orig_price = dish.price
    client.post("/api/cart/items", headers=headers, json={"dish_id": dish.id, "quantity": 2})

    prev = client.post("/api/orders/preview", headers=headers).json()
    placed = client.post(
        "/api/orders/place",
        headers=headers,
        json={"confirmation_id": prev["confirmation_id"]},
    )
    assert placed.status_code == 201
    order_body = placed.json()
    assert order_body["status"] == "PLACED"
    assert Decimal(str(order_body["total"])) == orig_price * 2
    assert len(order_body["items"]) == 1
    assert order_body["items"][0]["dish_name"] == dish.name

    # Status history created
    hist = (
        seeded_db.query(OrderStatusHistory)
        .filter(OrderStatusHistory.order_id == order_body["order_id"])
        .all()
    )
    assert len(hist) == 1
    assert hist[0].to_status == "PLACED"

    # Cart is checked_out
    cart = seeded_db.query(Cart).filter(Cart.id == prev["cart_id"]).one()
    assert cart.status == "checked_out"

    # Reusing the same confirmation token must fail
    replay = client.post(
        "/api/orders/place",
        headers=headers,
        json={"confirmation_id": prev["confirmation_id"]},
    )
    assert replay.status_code == 409
    assert replay.json()["detail"]["error_code"] == "CONFIRMATION_ALREADY_USED"

    # Order item snapshot stays immutable even if catalogue price changes later
    dish.price = orig_price + Decimal("99.00")
    seeded_db.commit()
    oi = (
        seeded_db.query(OrderItem)
        .filter(OrderItem.order_id == order_body["order_id"])
        .one()
    )
    assert oi.unit_price == orig_price


def test_invalid_unknown_expired_and_cross_user_confirmations(
    client: TestClient, seeded_db: Session
) -> None:
    h1 = _eval_headers(client, budget=5000)
    h2 = _eval_headers(client, budget=5000)
    dish = _find_dish(seeded_db)

    # Missing confirmation field
    assert client.post("/api/orders/place", headers=h1, json={}).status_code == 422

    # Unknown confirmation
    unk = client.post(
        "/api/orders/place",
        headers=h1,
        json={"confirmation_id": "a" * 40},
    )
    assert unk.status_code == 404
    assert unk.json()["detail"]["error_code"] == "CONFIRMATION_NOT_FOUND"

    # Client-supplied total forbidden
    assert client.post(
        "/api/orders/place",
        headers=h1,
        json={"confirmation_id": "a" * 40, "total": 1.00},
    ).status_code == 422

    # Cross-user confirmation rejected
    client.post("/api/cart/items", headers=h1, json={"dish_id": dish.id, "quantity": 1})
    prev = client.post("/api/orders/preview", headers=h1).json()
    cross = client.post(
        "/api/orders/place",
        headers=h2,
        json={"confirmation_id": prev["confirmation_id"]},
    )
    assert cross.status_code == 403
    assert cross.json()["detail"]["error_code"] == "CONFIRMATION_FORBIDDEN"

    # Expired confirmation rejected
    conf = (
        seeded_db.query(OrderConfirmation)
        .filter(OrderConfirmation.token_hash == _hash_token(prev["confirmation_id"]))
        .one()
    )
    conf.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    seeded_db.commit()
    exp = client.post(
        "/api/orders/place",
        headers=h1,
        json={"confirmation_id": prev["confirmation_id"]},
    )
    assert exp.status_code == 409
    assert exp.json()["detail"]["error_code"] == "CONFIRMATION_EXPIRED"


def test_stale_confirmations_on_every_mutation(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _eval_headers(client, diet="nonveg", allergens=[], budget=5000)
    d1 = _find_dish(seeded_db, veg_type="veg", no_allergens=True)
    d2 = _find_dish(
        seeded_db,
        veg_type="veg",
        no_allergens=True,
        same_rest_as=d1.restaurant_id,
        exclude_dish_id=d1.id,
    )
    d1.price = Decimal("200.00")
    d2.price = Decimal("200.00")
    seeded_db.commit()

    # 1. Changed cart quantity
    client.post("/api/cart/items", headers=headers, json={"dish_id": d1.id, "quantity": 1})
    p1 = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    client.patch(f"/api/cart/items/{d1.id}", headers=headers, json={"quantity": 2})
    r1 = client.post("/api/orders/place", headers=headers, json={"confirmation_id": p1})
    assert r1.status_code == 409 and r1.json()["detail"]["error_code"] == "CONFIRMATION_STALE"

    # 2. Swapped cart item with the EXACT SAME total (Rs 200 -> Rs 200)
    client.delete("/api/cart", headers=headers)
    client.post("/api/cart/items", headers=headers, json={"dish_id": d1.id, "quantity": 1})
    p2 = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    client.delete("/api/cart", headers=headers)
    client.post("/api/cart/items", headers=headers, json={"dish_id": d2.id, "quantity": 1})
    r2 = client.post("/api/orders/place", headers=headers, json={"confirmation_id": p2})
    assert r2.status_code == 409 and r2.json()["detail"]["error_code"] == "CONFIRMATION_STALE"

    # 3. Changed catalogue price
    p3 = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    d2.price = Decimal("250.00")
    seeded_db.commit()
    r3 = client.post("/api/orders/place", headers=headers, json={"confirmation_id": p3})
    assert r3.status_code == 409 and r3.json()["detail"]["error_code"] == "CONFIRMATION_STALE"

    # 4. Changed delivery address
    p4 = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    client.patch("/api/profile", headers=headers, json={"address": "999 MG Road, Suite 4"})
    r4 = client.post("/api/orders/place", headers=headers, json={"confirmation_id": p4})
    assert r4.status_code == 409 and r4.json()["detail"]["error_code"] == "CONFIRMATION_STALE"

    # 5. Changed diet / allergen profile
    p5 = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    client.patch("/api/profile", headers=headers, json={"allergens": ["peanut"]})
    r5 = client.post("/api/orders/place", headers=headers, json={"confirmation_id": p5})
    assert r5.status_code == 409 and r5.json()["detail"]["error_code"] == "CONFIRMATION_STALE"

    # 6. Restaurant closes before placement
    p6 = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    rest = seeded_db.get(Restaurant, d2.restaurant_id)
    assert rest is not None
    rest.is_open = False
    seeded_db.commit()
    r6 = client.post("/api/orders/place", headers=headers, json={"confirmation_id": p6})
    assert r6.status_code == 422 and r6.json()["detail"]["error_code"] == "RESTAURANT_CLOSED"


def test_budget_approval_and_high_value_multistage_flows(
    client: TestClient, seeded_db: Session
) -> None:
    dish = _find_dish(seeded_db, veg_type="veg", no_allergens=True)
    dish.price = Decimal("1000.00")
    seeded_db.commit()

    # Exactly Rs 2000 within default budget -> single confirmation succeeds!
    h_exact = _eval_headers(client, budget=2500)
    client.post("/api/cart/items", headers=h_exact, json={"dish_id": dish.id, "quantity": 2})
    p_exact = client.post("/api/orders/preview", headers=h_exact).json()
    assert Decimal(str(p_exact["total"])) == Decimal("2000.00")
    assert p_exact["requires_additional_confirmation"] is False
    ok_exact = client.post(
        "/api/orders/place", headers=h_exact, json={"confirmation_id": p_exact["confirmation_id"]}
    )
    assert ok_exact.status_code == 201

    # > Rs 2000 within default budget -> requires second confirmation
    h_hv = _eval_headers(client, budget=5000)
    client.post("/api/cart/items", headers=h_hv, json={"dish_id": dish.id, "quantity": 3})
    p_hv = client.post("/api/orders/preview", headers=h_hv).json()
    assert p_hv["requires_additional_confirmation"] is True
    step1 = client.post(
        "/api/orders/place", headers=h_hv, json={"confirmation_id": p_hv["confirmation_id"]}
    )
    assert step1.status_code == 409
    assert step1.json()["detail"]["error_code"] == "ADDITIONAL_CONFIRMATION_REQUIRED"
    hv_token = step1.json()["detail"]["details"]["confirmation_id"]
    # Invalid second confirmation rejected
    assert client.post(
        "/api/orders/place", headers=h_hv, json={"confirmation_id": "b" * 40}
    ).status_code == 404
    # Valid second confirmation succeeds
    ok_hv = client.post("/api/orders/place", headers=h_hv, json={"confirmation_id": hv_token})
    assert ok_hv.status_code == 201
    assert Decimal(str(ok_hv.json()["total"])) == Decimal("3000.00")

    # Combined: default budget (Rs 500) exceeded AND > Rs 2000 (Rs 3000)
    # Must enforce BOTH stages in sequence!
    h_both = _eval_headers(client, budget=500)
    client.post(
        "/api/cart/items",
        headers=h_both,
        json={"dish_id": dish.id, "quantity": 3, "max_budget": 5000},
    )
    p_both = client.post("/api/orders/preview", headers=h_both).json()
    assert p_both["requires_budget_approval"] is True
    assert p_both["requires_additional_confirmation"] is True

    # Stage 1 -> BUDGET_APPROVAL_REQUIRED
    s1 = client.post(
        "/api/orders/place", headers=h_both, json={"confirmation_id": p_both["confirmation_id"]}
    )
    assert s1.status_code == 409
    assert s1.json()["detail"]["error_code"] == "BUDGET_APPROVAL_REQUIRED"
    t_budget = s1.json()["detail"]["details"]["confirmation_id"]

    # Stage 2 -> ADDITIONAL_CONFIRMATION_REQUIRED
    s2 = client.post("/api/orders/place", headers=h_both, json={"confirmation_id": t_budget})
    assert s2.status_code == 409
    assert s2.json()["detail"]["error_code"] == "ADDITIONAL_CONFIRMATION_REQUIRED"
    t_final = s2.json()["detail"]["details"]["confirmation_id"]

    # Stage 3 -> PLACED
    s3 = client.post("/api/orders/place", headers=h_both, json={"confirmation_id": t_final})
    assert s3.status_code == 201
    assert s3.json()["status"] == "PLACED"


def test_concurrent_duplicate_placement_creates_only_one_order(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent_order.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    Base.metadata.create_all(bind=engine)
    Factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    with Factory() as s:
        seed_catalogue(s, DATASET_DIR)
        user = User(id="u-conc", email="uconc@example.com", password_hash="x", is_active=True)
        user.profile = UserProfile(
            user_id="u-conc",
            name="Conc",
            city="Bengaluru",
            address="100 Indiranagar",
            diet="nonveg",
            allergens=[],
            default_budget=Decimal("5000.00"),
        )
        s.add(user)
        dish = _find_dish(s)
        dish.price = Decimal("300.00")
        s.commit()
        profile = s.get(UserProfile, "u-conc")
        assert profile is not None
        add_item_to_cart(s, profile, CartAddItemRequest(dish_id=dish.id, quantity=1))
        prev = preview_order(s, profile)
        conf_token = prev.confirmation_id

    def _try_place(_i: int) -> str:
        with Factory() as s:
            prof = s.get(UserProfile, "u-conc")
            assert prof is not None
            try:
                res = place_order(s, prof, conf_token)
                return f"OK:{res.order_id}"
            except OrderServiceError as exc:
                return f"ERR:{exc.error_code}"

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(_try_place, range(4)))

    successes = [o for o in outcomes if o.startswith("OK:")]
    assert len(successes) == 1
    with Factory() as check_db:
        assert check_db.query(Order).filter(Order.user_id == "u-conc").count() == 1
    engine.dispose()
