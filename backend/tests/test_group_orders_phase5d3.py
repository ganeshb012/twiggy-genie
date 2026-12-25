"""Comprehensive regression tests for Phase 5D3 shared group ordering."""

from decimal import Decimal
import os
import subprocess
import sys
import tempfile

from sqlalchemy import create_engine, inspect

from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.group_order import GroupOrder


def _auth(client, *, city="Pune", diet="veg", allergens=None, budget=1000):
    r = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert r.status_code == 200
    tok = r.json()["token"]
    hdr = {"Authorization": f"Bearer {tok}"}
    prof = client.get("/api/profile", headers=hdr).json()
    return hdr, prof


def _seed(db_session):
    rest = Restaurant(
        id="R_GRP",
        name="Courtyard Kitchen",
        city="Pune",
        cuisine="North Indian",
        description="Group friendly dining",
        lat=Decimal("18.5116"),
        lng=Decimal("73.8745"),
        rating=Decimal("4.60"),
        open_hours="08:00-23:30",
        is_open=True,
        price_band=2,
    )
    d1 = Dish(
        id="D_GRP_1",
        restaurant_id="R_GRP",
        name="Dal Tadka",
        veg_type="veg",
        jain_friendly=True,
        spice_level=2,
        allergens=[],
        price=Decimal("220.00"),
        prep_minutes=15,
        rating=Decimal("4.50"),
    )
    d2 = Dish(
        id="D_GRP_2",
        restaurant_id="R_GRP",
        name="Paneer Butter Masala",
        veg_type="veg",
        jain_friendly=True,
        spice_level=2,
        allergens=["dairy"],
        price=Decimal("320.00"),
        prep_minutes=20,
        rating=Decimal("4.70"),
    )
    d_peanut = Dish(
        id="D_GRP_PN",
        restaurant_id="R_GRP",
        name="Peanut Chikki",
        veg_type="veg",
        jain_friendly=True,
        spice_level=0,
        allergens=["peanut"],
        price=Decimal("150.00"),
        prep_minutes=10,
        rating=Decimal("4.30"),
    )
    db_session.add_all([rest, d1, d2, d_peanut])
    db_session.commit()


def test_group_order_end_to_end_privacy_guardrails_stale_and_checkout(client, db_session):
    _seed(db_session)
    host_hdr, host_prof = _auth(client, diet="veg", allergens=[], budget=500)
    friend_hdr, friend_prof = _auth(client, diet="veg", allergens=["peanut"], budget=1000)
    outsider_hdr, _ = _auth(client, diet="veg", allergens=[], budget=1000)

    # Set personal cart item for host BEFORE group order — must remain untouched!
    client.post(
        "/api/cart/items",
        json={"dish_id": "D_GRP_1", "quantity": 1},
        headers=host_hdr,
    )

    # 1. Host creates group; raw invite token returned once, only SHA-256 hash stored
    created = client.post(
        "/api/groups", json={"restaurant_id": "R_GRP"}, headers=host_hdr
    )
    assert created.status_code == 201, created.text
    g = created.json()
    gid = g["group_id"]
    raw_token = g["invite_token"]
    assert raw_token and len(raw_token) >= 32
    db_row = db_session.get(GroupOrder, gid)
    assert db_row is not None
    assert db_row.invite_token_hash != raw_token
    assert len(db_row.invite_token_hash) == 64

    # 2. Outsider cannot access group
    assert client.get(f"/api/groups/{gid}", headers=outsider_hdr).status_code == 403

    # 3. Friend joins via invite token; duplicate join is idempotent
    j1 = client.post(f"/api/groups/join/{raw_token}", headers=friend_hdr)
    assert j1.status_code == 200, j1.text
    j2 = client.post(f"/api/groups/join/{raw_token}", headers=friend_hdr)
    assert j2.status_code == 200
    assert len(j2.json()["members"]) == 2

    # 4. Privacy: no private allergens, emails, or delivery addresses exposed in response!
    detail_text = j2.text
    assert "peanut" not in detail_text.lower()
    assert friend_prof["email"] not in detail_text
    assert host_prof["email"] not in detail_text
    if host_prof.get("address"):
        assert host_prof["address"] not in detail_text

    # 5. Combined allergen guardrail blocks Peanut Chikki without leaking who has the allergy
    blocked = client.post(
        f"/api/groups/{gid}/items",
        json={"dish_id": "D_GRP_PN", "quantity": 1},
        headers=host_hdr,
    )
    assert blocked.status_code == 422
    assert "friend" not in blocked.text.lower()
    assert friend_prof["name"].lower() not in blocked.text.lower()

    # 6. Host and friend add different dishes; combined totals calculated server-side
    a_host = client.post(
        f"/api/groups/{gid}/items",
        json={"dish_id": "D_GRP_1", "quantity": 1},
        headers=host_hdr,
    )
    assert a_host.status_code == 200
    a_friend = client.post(
        f"/api/groups/{gid}/items",
        json={"dish_id": "D_GRP_2", "quantity": 1},
        headers=friend_hdr,
    )
    assert a_friend.status_code == 200
    body = a_friend.json()
    assert Decimal(body["total"]) == Decimal("540.00")  # 220 + 320
    assert body["item_count"] == 2

    # 7. Member CANNOT edit or delete another member's dish
    assert (
        client.patch(
            f"/api/groups/{gid}/items/D_GRP_1",
            json={"quantity": 3},
            headers=friend_hdr,
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/groups/{gid}/items/D_GRP_1", headers=friend_hdr
        ).status_code
        == 404
    )

    # 8. Non-host CANNOT preview, confirm, close, or revoke invite
    assert (
        client.post(
            f"/api/groups/{gid}/checkout/preview",
            json={"payment_method": "cod"},
            headers=friend_hdr,
        ).status_code
        == 403
    )
    assert (
        client.post(f"/api/groups/{gid}/close", headers=friend_hdr).status_code == 403
    )
    assert (
        client.post(f"/api/groups/{gid}/revoke-invite", headers=friend_hdr).status_code
        == 403
    )

    # 9. Unsupported payment method rejected
    assert (
        client.post(
            f"/api/groups/{gid}/checkout/preview",
            json={"payment_method": "upi"},
            headers=host_hdr,
        ).status_code
        == 422
    )

    # 10. Stale checkout preview invalidated when friend modifies cart
    prev1 = client.post(
        f"/api/groups/{gid}/checkout/preview",
        json={"delivery_address": "22 FC Road", "delivery_city": "Pune", "payment_method": "cod"},
        headers=host_hdr,
    )
    assert prev1.status_code == 200, prev1.text
    client.patch(
        f"/api/groups/{gid}/items/D_GRP_2",
        json={"quantity": 2},
        headers=friend_hdr,
    )
    stale = client.post(
        f"/api/groups/{gid}/checkout/confirm",
        json={"stage": "initial", "payment_method": "cod"},
        headers=host_hdr,
    )
    assert stale.status_code == 409

    # 11. Fresh preview -> budget approval (> Rs 500 host budget) -> single Order placed!
    prev2 = client.post(
        f"/api/groups/{gid}/checkout/preview",
        json={"delivery_address": "22 FC Road", "delivery_city": "Pune", "payment_method": "cod"},
        headers=host_hdr,
    )
    assert prev2.status_code == 200
    assert Decimal(prev2.json()["total"]) == Decimal("860.00")  # 220 + 640
    assert prev2.json()["requires_budget_approval"] is True

    c1 = client.post(
        f"/api/groups/{gid}/checkout/confirm",
        json={"stage": "initial", "payment_method": "cod"},
        headers=host_hdr,
    )
    assert c1.status_code == 200
    assert c1.json()["order_placed"] is False
    assert c1.json()["stage"] == "budget_approval"

    c2 = client.post(
        f"/api/groups/{gid}/checkout/confirm",
        json={"stage": "budget_approval", "payment_method": "cod"},
        headers=host_hdr,
    )
    assert c2.status_code == 200
    assert c2.json()["order_placed"] is True
    order_id = c2.json()["order_id"]

    # Duplicate placement blocked
    assert (
        client.post(
            f"/api/groups/{gid}/checkout/confirm",
            json={"stage": "budget_approval", "payment_method": "cod"},
            headers=host_hdr,
        ).status_code
        == 409
    )

    # Order exists in existing /api/orders tracking/history API
    detail = client.get(f"/api/orders/{order_id}", headers=host_hdr)
    assert detail.status_code == 200
    assert Decimal(detail.json()["total"]) == Decimal("860.00")
    assert detail.json()["payment_method"] == "cod"

    # Host personal cart remains UNTOUCHED (still 1x D_GRP_1!)
    personal = client.get("/api/cart", headers=host_hdr).json()
    assert len(personal["items"]) == 1
    assert personal["items"][0]["dish_id"] == "D_GRP_1"
    assert personal["items"][0]["quantity"] == 1


def test_group_invite_revocation_and_close(client, db_session):
    _seed(db_session)
    host_hdr, _ = _auth(client)
    friend_hdr, _ = _auth(client)

    created = client.post(
        "/api/groups", json={"restaurant_id": "R_GRP"}, headers=host_hdr
    ).json()
    gid = created["group_id"]
    raw_token = created["invite_token"]

    rev = client.post(f"/api/groups/{gid}/revoke-invite", headers=host_hdr)
    assert rev.status_code == 200
    assert (
        client.post(f"/api/groups/join/{raw_token}", headers=friend_hdr).status_code
        == 410
    )

    closed = client.post(f"/api/groups/{gid}/close", headers=host_hdr)
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"


def test_alembic_0008_group_orders_roundtrip_sqlite():
    """Verify additive migration 0008 upgrades and downgrades cleanly on isolated SQLite."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "mig_0008.db")
        db_url = f"sqlite:///{db_path}"
        env = os.environ.copy()
        env["DATABASE_URL"] = db_url

        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        backend_dir = os.path.join(repo_root, "backend")
        alembic_ini = os.path.join(backend_dir, "alembic.ini")
        env["PYTHONPATH"] = repo_root

        def _run_alembic(*args: str):
            res = subprocess.run(
                [sys.executable, "-m", "alembic", "-c", alembic_ini, *args],
                cwd=backend_dir,
                env=env,
                capture_output=True,
                text=True,
            )
            assert res.returncode == 0, f"alembic {args} failed:\n{res.stdout}\n{res.stderr}"

        _run_alembic("upgrade", "head")
        eng = create_engine(db_url)
        insp = inspect(eng)
        for tbl in ("group_orders", "group_order_members", "group_order_items"):
            assert insp.has_table(tbl), f"missing {tbl}"
        eng.dispose()

        _run_alembic("downgrade", "0007_order_payment_method")
        eng = create_engine(db_url)
        insp = inspect(eng)
        for tbl in ("group_orders", "group_order_members", "group_order_items"):
            assert not insp.has_table(tbl), f"{tbl} should be dropped on downgrade"
        eng.dispose()

        _run_alembic("upgrade", "head")
        eng = create_engine(db_url)
        insp = inspect(eng)
        for tbl in ("group_orders", "group_order_members", "group_order_items"):
            assert insp.has_table(tbl)
        eng.dispose()
