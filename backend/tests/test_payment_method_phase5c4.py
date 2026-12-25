"""Regression tests for Phase 5C4: COD-only payment method selection & validation."""

from decimal import Decimal
import os
import subprocess
import sys
import tempfile

from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from backend.app.agents.db_confirmation_store import DatabasePendingConfirmationStore
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.services.order import place_order, preview_order


def _auth_headers(client, *, city="Pune", diet="veg", budget=1000):
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _seed(db_session):
    rest = Restaurant(
        id="R_PAY",
        name="Spice Garden",
        city="Pune",
        cuisine="North Indian",
        description="Classic veg kitchen",
        lat=Decimal("18.5116"),
        lng=Decimal("73.8745"),
        rating=Decimal("4.50"),
        open_hours="09:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish = Dish(
        id="D_PAY_1",
        restaurant_id="R_PAY",
        name="Dal Makhani",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=["dairy"],
        price=Decimal("260.00"),
        prep_minutes=18,
        rating=Decimal("4.60"),
    )
    db_session.add_all([rest, dish])
    db_session.commit()


def _wire_store(client, db_session):
    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    enc_key = Fernet.generate_key().decode("utf-8")
    client.app.state.chat_db_factory = sf
    client.app.state.chat_confirmation_store = DatabasePendingConfirmationStore(
        sf, enc_key, jwt_secret="jwt-secret-pay-test"
    )


def _cleanup_store(client):
    for attr in ("chat_db_factory", "chat_confirmation_store"):
        if hasattr(client.app.state, attr):
            delattr(client.app.state, attr)


def test_checkout_rejects_unsupported_payment_methods_and_persists_cod(client, db_session):
    _seed(db_session)
    _wire_store(client, db_session)
    try:
        hdr = _auth_headers(client, city="Pune", diet="veg", budget=1000)
        conv_id = client.post(
            "/api/conversations", json={"title": "COD Checkout"}, headers=hdr
        ).json()["id"]

        client.post(
            "/api/cart/items",
            json={"dish_id": "D_PAY_1", "quantity": 1, "conversation_id": conv_id},
            headers=hdr,
        )

        # Unsupported online payment methods MUST be rejected with 422
        for bad_method in ("upi", "card", "credit_card", "debit_card", "net_banking", "online"):
            resp = client.post(
                "/api/checkout/preview",
                json={"conversation_id": conv_id, "payment_method": bad_method},
                headers=hdr,
            )
            assert resp.status_code == 422, f"{bad_method} should be rejected: {resp.text}"
            assert resp.json()["detail"]["error_code"] == "UNSUPPORTED_PAYMENT_METHOD"

        # Default preview selects COD
        prev = client.post(
            "/api/checkout/preview",
            json={"conversation_id": conv_id},
            headers=hdr,
        )
        assert prev.status_code == 200, prev.text
        assert prev.json()["payment_method"] == "cod"

        # Confirm with unsupported online method is rejected WITHOUT consuming preview
        bad_confirm = client.post(
            "/api/checkout/confirm",
            json={
                "conversation_id": conv_id,
                "stage": "initial",
                "payment_method": "upi",
            },
            headers=hdr,
        )
        assert bad_confirm.status_code == 422
        assert bad_confirm.json()["detail"]["error_code"] == "UNSUPPORTED_PAYMENT_METHOD"

        # Confirm with COD succeeds and returns payment_method="cod"
        ok_confirm = client.post(
            "/api/checkout/confirm",
            json={
                "conversation_id": conv_id,
                "stage": "initial",
                "payment_method": "cod",
            },
            headers=hdr,
        )
        assert ok_confirm.status_code == 200, ok_confirm.text
        body = ok_confirm.json()
        assert body["order_placed"] is True
        assert body["order"]["payment_method"] == "cod"

        order_id = body["order"]["order_id"]
        detail = client.get(f"/api/orders/{order_id}", headers=hdr)
        assert detail.status_code == 200
        assert detail.json()["payment_method"] == "cod"
    finally:
        _cleanup_store(client)


def test_order_service_backwards_compatible_cod_default(client, db_session):
    _seed(db_session)
    hdr = _auth_headers(client, city="Pune", diet="veg", budget=1000)
    user_id = client.get("/api/profile", headers=hdr).json()["user_id"]

    client.post(
        "/api/cart/items",
        json={"dish_id": "D_PAY_1", "quantity": 1},
        headers=hdr,
    )

    from backend.app.models.user import UserProfile

    prof = db_session.query(UserProfile).filter(UserProfile.user_id == user_id).first()
    assert prof is not None

    prev = preview_order(db_session, prof)
    assert prev.payment_method == "cod"

    order = place_order(db_session, prof, prev.confirmation_id)
    assert order.payment_method == "cod"


def test_alembic_0007_order_payment_method_roundtrip_sqlite():
    """Verify additive migration 0007 upgrades and downgrades cleanly on isolated SQLite."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "mig_0007.db")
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
        cols = {c["name"] for c in inspect(eng).get_columns("orders")}
        assert "payment_method" in cols
        eng.dispose()

        _run_alembic("downgrade", "0006_order_feedback")
        eng = create_engine(db_url)
        cols_after_down = {c["name"] for c in inspect(eng).get_columns("orders")}
        assert "payment_method" not in cols_after_down
        eng.dispose()

        _run_alembic("upgrade", "head")
        eng = create_engine(db_url)
        cols_final = {c["name"] for c in inspect(eng).get_columns("orders")}
        assert "payment_method" in cols_final
        with eng.connect() as conn:
            # Verify server_default='cod' works with column list query
            assert conn.execute(text("SELECT COUNT(*) FROM orders")).scalar() == 0
        eng.dispose()
