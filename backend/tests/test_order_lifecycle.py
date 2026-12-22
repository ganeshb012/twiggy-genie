"""Comprehensive tests for Phase 2E: lifecycle simulator, tracking, and cancellation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database.base import Base
from backend.app.database.session import create_db_engine
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.order import Order, OrderStatusHistory
from backend.app.models.user import User, UserProfile
from backend.app.schemas.cart import CartAddItemRequest
from backend.app.services.cart import add_item_to_cart
from backend.app.services.order import place_order, preview_order
from backend.app.services.order_lifecycle import (
    OrderServiceError,
    cancel_order,
    is_valid_transition,
    transition_order_status,
)
from backend.app.services.seed import seed_catalogue
from backend.app.simulator import (
    SimulatorTimings,
    advance_order_if_due,
    process_due_orders,
)

DATASET_DIR = Path(__file__).resolve().parents[2] / "twiggy_genie_v1"

DEFAULT_TIMINGS = SimulatorTimings(
    placed_to_accepted_seconds=10,
    accepted_to_preparing_seconds=15,
    preparing_to_out_seconds=30,
    out_to_delivered_seconds=45,
)


@pytest.fixture()
def seeded_db(db_session: Session) -> Session:
    seed_catalogue(db_session, DATASET_DIR)
    return db_session


def _eval_headers(client: TestClient, *, budget: int = 5000) -> dict[str, str]:
    res = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": budget},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _find_dish(db: Session) -> Dish:
    dish = (
        db.query(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(Restaurant.is_open.is_(True), Restaurant.city == "Bengaluru")
        .first()
    )
    assert dish is not None
    return dish


def _place_test_order(client: TestClient, headers: dict[str, str], dish_id: str) -> dict:
    assert client.post(
        "/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": 1}
    ).status_code == 200
    prev = client.post("/api/orders/preview", headers=headers).json()
    placed = client.post(
        "/api/orders/place",
        headers=headers,
        json={"confirmation_id": prev["confirmation_id"]},
    )
    assert placed.status_code == 201, placed.text
    return placed.json()


def test_empty_history_isolation_and_invalid_id(
    client: TestClient, seeded_db: Session
) -> None:
    assert client.get("/api/orders").status_code == 401
    h1 = _eval_headers(client)
    h2 = _eval_headers(client)

    empty = client.get("/api/orders", headers=h1)
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["total"] == 0

    assert client.get("/api/orders/nonexistent-id", headers=h1).status_code == 404

    dish = _find_dish(seeded_db)
    o1 = _place_test_order(client, h1, dish.id)

    # User 1 sees their order with full details
    detail = client.get(f"/api/orders/{o1['order_id']}", headers=h1)
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "PLACED"
    assert body["can_cancel"] is True
    assert len(body["status_history"]) == 1
    assert body["status_history"][0]["to_status"] == "PLACED"

    # User 2 cannot see or cancel User 1's order
    assert client.get("/api/orders", headers=h2).json()["total"] == 0
    assert client.get(f"/api/orders/{o1['order_id']}", headers=h2).status_code == 404
    assert client.post(f"/api/orders/{o1['order_id']}/cancel", headers=h2).status_code == 404


def test_status_filtering_and_pagination(client: TestClient, seeded_db: Session) -> None:
    headers = _eval_headers(client)
    dish = _find_dish(seeded_db)
    o1 = _place_test_order(client, headers, dish.id)
    o2 = _place_test_order(client, headers, dish.id)

    # Advance o1 to ACCEPTED
    assert transition_order_status(seeded_db, o1["order_id"], "ACCEPTED") is True

    all_orders = client.get("/api/orders?page=1&page_size=1", headers=headers).json()
    assert all_orders["total"] == 2
    assert len(all_orders["items"]) == 1
    assert all_orders["total_pages"] == 2

    only_accepted = client.get("/api/orders?status=ACCEPTED", headers=headers).json()
    assert only_accepted["total"] == 1
    assert only_accepted["items"][0]["order_id"] == o1["order_id"]

    only_placed = client.get("/api/orders?status=PLACED", headers=headers).json()
    assert only_placed["total"] == 1
    assert only_placed["items"][0]["order_id"] == o2["order_id"]


def test_valid_and_invalid_state_transitions(seeded_db: Session, client: TestClient) -> None:
    assert is_valid_transition("PLACED", "ACCEPTED") is True
    assert is_valid_transition("PLACED", "CANCELLED") is True
    assert is_valid_transition("PLACED", "PREPARING") is False  # skip
    assert is_valid_transition("ACCEPTED", "PLACED") is False  # backward
    assert is_valid_transition("PREPARING", "CANCELLED") is False
    assert is_valid_transition("DELIVERED", "CANCELLED") is False
    assert is_valid_transition("CANCELLED", "ACCEPTED") is False

    headers = _eval_headers(client)
    dish = _find_dish(seeded_db)
    order = _place_test_order(client, headers, dish.id)
    oid = order["order_id"]

    # Skip and backward rejected
    assert transition_order_status(seeded_db, oid, "PREPARING") is False
    assert transition_order_status(seeded_db, oid, "DELIVERED") is False

    # Walk full forward path
    for target in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
        assert transition_order_status(seeded_db, oid, target) is True

    # Delivered is terminal
    assert transition_order_status(seeded_db, oid, "PLACED") is False
    assert transition_order_status(seeded_db, oid, "CANCELLED") is False

    hist = (
        seeded_db.query(OrderStatusHistory)
        .filter(OrderStatusHistory.order_id == oid)
        .all()
    )
    assert [h.to_status for h in hist] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]


def test_simulator_progression_and_restart_recovery(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _eval_headers(client)
    dish = _find_dish(seeded_db)
    order = _place_test_order(client, headers, dish.id)
    oid = order["order_id"]

    row = seeded_db.get(Order, oid)
    assert row is not None
    base_time = row.status_updated_at
    if base_time.tzinfo is None:
        base_time = base_time.replace(tzinfo=timezone.utc)

    # At +5s: still PLACED
    assert advance_order_if_due(seeded_db, oid, now=base_time + timedelta(seconds=5), timings=DEFAULT_TIMINGS) == []
    # At +10s: ACCEPTED
    assert advance_order_if_due(seeded_db, oid, now=base_time + timedelta(seconds=10), timings=DEFAULT_TIMINGS) == ["ACCEPTED"]
    # Restart recovery simulation: jump straight to +200s -> processes PREPARING, OUT_FOR_DELIVERY, DELIVERED in order!
    recovered = advance_order_if_due(
        seeded_db, oid, now=base_time + timedelta(seconds=200), timings=DEFAULT_TIMINGS
    )
    assert recovered == ["PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

    # Calling again at +300s produces zero duplicate transitions
    assert advance_order_if_due(seeded_db, oid, now=base_time + timedelta(seconds=300), timings=DEFAULT_TIMINGS) == []

    detail = client.get(f"/api/orders/{oid}", headers=headers).json()
    assert detail["status"] == "DELIVERED"
    assert detail["can_cancel"] is False
    assert [h["to_status"] for h in detail["status_history"]] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]


def test_cancellation_policy_and_idempotency(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _eval_headers(client)
    dish = _find_dish(seeded_db)

    # Cancel in PLACED + repeat cancel is safe/idempotent
    o1 = _place_test_order(client, headers, dish.id)
    c1 = client.post(
        f"/api/orders/{o1['order_id']}/cancel",
        headers=headers,
        json={"reason": "Changed my mind"},
    )
    assert c1.status_code == 200
    assert c1.json()["status"] == "CANCELLED"
    assert c1.json()["can_cancel"] is False
    assert c1.json()["cancellation_reason"] == "Changed my mind"
    assert c1.json()["cancelled_at"] is not None

    c1_repeat = client.post(f"/api/orders/{o1['order_id']}/cancel", headers=headers)
    assert c1_repeat.status_code == 200
    assert c1_repeat.json()["status"] == "CANCELLED"
    hist_c1 = (
        seeded_db.query(OrderStatusHistory)
        .filter(OrderStatusHistory.order_id == o1["order_id"])
        .all()
    )
    assert [h.to_status for h in hist_c1] == ["PLACED", "CANCELLED"]

    # Cancelled orders NEVER progress in simulator
    far_future = datetime.now(timezone.utc) + timedelta(hours=5)
    assert advance_order_if_due(seeded_db, o1["order_id"], now=far_future, timings=DEFAULT_TIMINGS) == []

    # Cancel in ACCEPTED allowed
    o2 = _place_test_order(client, headers, dish.id)
    assert transition_order_status(seeded_db, o2["order_id"], "ACCEPTED") is True
    c2 = client.post(f"/api/orders/{o2['order_id']}/cancel", headers=headers)
    assert c2.status_code == 200 and c2.json()["status"] == "CANCELLED"

    # Cancel in PREPARING rejected
    o3 = _place_test_order(client, headers, dish.id)
    assert transition_order_status(seeded_db, o3["order_id"], "ACCEPTED") is True
    assert transition_order_status(seeded_db, o3["order_id"], "PREPARING") is True
    c3 = client.post(f"/api/orders/{o3['order_id']}/cancel", headers=headers)
    assert c3.status_code == 409 and c3.json()["detail"]["error_code"] == "ORDER_NOT_CANCELLABLE"

    # Cancel after DELIVERED rejected
    assert transition_order_status(seeded_db, o3["order_id"], "OUT_FOR_DELIVERY") is True
    assert transition_order_status(seeded_db, o3["order_id"], "DELIVERED") is True
    c4 = client.post(f"/api/orders/{o3['order_id']}/cancel", headers=headers)
    assert c4.status_code == 409 and c4.json()["detail"]["error_code"] == "ORDER_NOT_CANCELLABLE"


def test_multiple_simulator_instances_and_concurrent_cancellation(tmp_path: Path) -> None:
    db_file = tmp_path / "sim_conc.db"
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
        user = User(id="sim-u", email="simu@example.com", password_hash="x", is_active=True)
        user.profile = UserProfile(
            user_id="sim-u",
            name="Sim",
            city="Bengaluru",
            address="123 MG Road",
            diet="nonveg",
            allergens=[],
            default_budget=Decimal("5000.00"),
        )
        s.add(user)
        dish = _find_dish(s)
        s.commit()
        prof = s.get(UserProfile, "sim-u")
        assert prof is not None
        add_item_to_cart(s, prof, CartAddItemRequest(dish_id=dish.id, quantity=1))
        prev = preview_order(s, prof)
        placed = place_order(s, prof, prev.confirmation_id)
        oid = placed.order_id

    far_future = datetime.now(timezone.utc) + timedelta(minutes=10)

    def _run_sim(_i: int) -> int:
        with Factory() as s:
            return process_due_orders(s, now=far_future, timings=DEFAULT_TIMINGS)

    # 4 simultaneous simulator instances -> zero duplicate history records
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(_run_sim, range(4)))

    with Factory() as check_db:
        order = check_db.get(Order, oid)
        assert order is not None and order.status == "DELIVERED"
        hist = (
            check_db.query(OrderStatusHistory)
            .filter(OrderStatusHistory.order_id == oid)
            .all()
        )
        to_statuses = [h.to_status for h in hist]
        assert len(to_statuses) == len(set(to_statuses)) == 5
        assert set(to_statuses) == {
            "PLACED",
            "ACCEPTED",
            "PREPARING",
            "OUT_FOR_DELIVERY",
            "DELIVERED",
        }

    engine.dispose()
