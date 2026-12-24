"""Automated tests for Phase 4D2: Real-time SSE order tracking."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import uuid

from sqlalchemy.orm import sessionmaker

from backend.app.models.catalogue import Restaurant
from backend.app.models.order import Order, OrderStatusHistory


def _new_user_token(client):
    resp = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 500},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert prof.status_code == 200
    return token, prof.json()["user_id"]


def _parse_sse(raw_text: str) -> list[tuple[str | None, str, dict]]:
    out = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_id = None
        ev_name = None
        ev_data = None
        for line in block.splitlines():
            if line.startswith("id:"):
                ev_id = line.split(":", 1)[1].strip()
            elif line.startswith("event:"):
                ev_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                ev_data = json.loads(line.split(":", 1)[1].strip())
        if ev_name is not None and ev_data is not None:
            out.append((ev_id, ev_name, ev_data))
    return out


def _seed_order_with_history(db_session, user_id: str, statuses: list[str], rest_id: str = "R950"):
    if db_session.get(Restaurant, rest_id) is None:
        db_session.add(
            Restaurant(
                id=rest_id,
                name="Track Kitchen",
                city="Pune",
                cuisine="Indian",
                description="Safe desc",
                lat=Decimal("18.520400"),
                lng=Decimal("73.856700"),
                rating=Decimal("4.40"),
                open_hours="09:00-23:00",
                is_open=True,
                price_band=2,
            )
        )
        db_session.flush()

    now = datetime.now(timezone.utc)
    order = Order(
        id=str(uuid.uuid4()),
        user_id=user_id,
        restaurant_id=rest_id,
        status=statuses[-1],
        subtotal=Decimal("200.00"),
        delivery_fee=Decimal("0.00"),
        tax=Decimal("0.00"),
        total=Decimal("200.00"),
        delivery_city="Pune",
        delivery_address="Pune Center",
        delivery_lat=Decimal("18.520400"),
        delivery_lng=Decimal("73.856700"),
        estimated_eta_minutes=25,
        status_updated_at=now + timedelta(seconds=len(statuses)),
        created_at=now,
    )
    db_session.add(order)
    db_session.flush()

    hist_rows = []
    prev = None
    for idx, st in enumerate(statuses):
        h = OrderStatusHistory(
            order_id=order.id,
            from_status=prev,
            to_status=st,
            note=f"to {st}",
            created_at=now + timedelta(seconds=idx),
        )
        db_session.add(h)
        hist_rows.append(h)
        prev = st
    db_session.commit()
    return order, hist_rows


def test_order_stream_auth_ownership_query_token_rejected(client, db_session):
    tok_a, uid_a = _new_user_token(client)
    tok_b, _uid_b = _new_user_token(client)
    order, _ = _seed_order_with_history(db_session, uid_a, ["PLACED", "DELIVERED"])

    # Unauthenticated rejected
    assert client.get(f"/api/orders/{order.id}/stream").status_code == 401

    # Query-string token rejected
    assert (
        client.get(
            f"/api/orders/{order.id}/stream?token={tok_a}",
            headers={"Authorization": f"Bearer {tok_a}"},
        ).status_code
        == 400
    )

    # Cross-user rejected with 404
    assert (
        client.get(
            f"/api/orders/{order.id}/stream",
            headers={"Authorization": f"Bearer {tok_b}"},
        ).status_code
        == 404
    )

    # Missing order rejected with 404
    assert (
        client.get(
            "/api/orders/does-not-exist/stream",
            headers={"Authorization": f"Bearer {tok_a}"},
        ).status_code
        == 404
    )


def test_order_stream_delivered_cancelled_and_reconnect_recovery(client, db_session):
    tok, uid = _new_user_token(client)
    hdr = {"Authorization": f"Bearer {tok}"}
    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    client.app.state.order_stream_db_factory = sf
    client.app.state.order_stream_poll_seconds = 0.05

    try:
        # 1. Delivered terminal order closes cleanly with order_snapshot -> order_delivered -> stream_completed
        order_del, hist_del = _seed_order_with_history(
            db_session,
            uid,
            ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"],
        )
        r_del = client.get(f"/api/orders/{order_del.id}/stream", headers=hdr)
        assert r_del.status_code == 200
        assert "text/event-stream" in r_del.headers["content-type"]
        assert tok not in r_del.text
        evs = _parse_sse(r_del.text)
        assert [e[1] for e in evs] == ["order_snapshot", "order_delivered", "stream_completed"]
        assert evs[0][2]["status"] == "DELIVERED"
        assert evs[0][2]["can_cancel"] is False
        assert evs[0][2]["estimated_eta_minutes"] == 25

        # 2. Reconnect with Last-Event-ID at PREPARING emits ONLY OUT_FOR_DELIVERY + DELIVERED (no duplicates!)
        last_id = f"{order_del.id}:{hist_del[2].id}"
        r_rec = client.get(
            f"/api/orders/{order_del.id}/stream",
            headers={**hdr, "Last-Event-ID": last_id},
        )
        assert r_rec.status_code == 200
        evs_rec = _parse_sse(r_rec.text)
        changed = [e[2]["status"] for e in evs_rec if e[1] == "order_status_changed"]
        assert changed == ["OUT_FOR_DELIVERY", "DELIVERED"]
        assert evs_rec[-1][1] == "stream_completed"

        # 3. Cancelled order emits order_cancelled -> stream_completed
        order_can, _ = _seed_order_with_history(db_session, uid, ["PLACED", "CANCELLED"])
        r_can = client.get(f"/api/orders/{order_can.id}/stream", headers=hdr)
        assert r_can.status_code == 200
        evs_can = _parse_sse(r_can.text)
        assert [e[1] for e in evs_can] == ["order_snapshot", "order_cancelled", "stream_completed"]
        assert evs_can[0][2]["can_cancel"] is False

        # 4. Cross-order Last-Event-ID is safely ignored (emits fresh snapshot)
        foreign_last_id = f"{order_del.id}:{hist_del[1].id}"
        r_for = client.get(
            f"/api/orders/{order_can.id}/stream",
            headers={**hdr, "Last-Event-ID": foreign_last_id},
        )
        evs_for = _parse_sse(r_for.text)
        assert evs_for[0][1] == "order_snapshot"
        assert evs_for[0][2]["order_id"] == order_can.id
    finally:
        for attr in ("order_stream_db_factory", "order_stream_poll_seconds"):
            if hasattr(client.app.state, attr):
                delattr(client.app.state, attr)
