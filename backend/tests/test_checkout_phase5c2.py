"""Automated tests for Phase 5C2: interactive checkout & delivery address confirmation."""

from decimal import Decimal

from cryptography.fernet import Fernet
from sqlalchemy.orm import sessionmaker

from backend.app.agents.db_confirmation_store import DatabasePendingConfirmationStore
from backend.app.models.catalogue import Dish, Restaurant


def _auth_headers(client, *, city="Pune", diet="veg", budget=1000):
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _seed_catalogue(db_session):
    rest = Restaurant(
        id="R_CHK",
        name="Banyan Kitchen",
        city="Pune",
        cuisine="North Indian",
        description="Warm comfort food",
        lat=Decimal("18.5116"),
        lng=Decimal("73.8745"),
        rating=Decimal("4.60"),
        open_hours="09:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish = Dish(
        id="D_CHK_1",
        restaurant_id="R_CHK",
        name="Paneer Butter Masala",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=["dairy"],
        price=Decimal("320.00"),
        prep_minutes=20,
        rating=Decimal("4.70"),
    )
    feast = Dish(
        id="D_CHK_HV",
        restaurant_id="R_CHK",
        name="Grand Thali",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=Decimal("2200.00"),
        prep_minutes=30,
        rating=Decimal("4.80"),
    )
    db_session.add_all([rest, dish, feast])
    db_session.commit()


def _wire_store(client, db_session):
    sf = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    enc_key = Fernet.generate_key().decode("utf-8")
    client.app.state.chat_db_factory = sf
    client.app.state.chat_confirmation_store = DatabasePendingConfirmationStore(
        sf, enc_key, jwt_secret="jwt-secret-different"
    )


def _cleanup_store(client):
    for attr in ("chat_db_factory", "chat_confirmation_store"):
        if hasattr(client.app.state, attr):
            delattr(client.app.state, attr)


def test_checkout_address_override_no_token_leak_and_duplicate_prevention(client, db_session):
    _seed_catalogue(db_session)
    _wire_store(client, db_session)
    try:
        hdr_a = _auth_headers(client, city="Pune", diet="veg", budget=1000)
        hdr_b = _auth_headers(client, city="Pune", diet="veg", budget=1000)

        # Save a default profile address
        client.patch(
            "/api/profile",
            json={"address": "10 Saved Street, Kothrud"},
            headers=hdr_a,
        )

        conv_id = client.post(
            "/api/conversations", json={"title": "Checkout 5C2"}, headers=hdr_a
        ).json()["id"]

        # Add dish
        add = client.post(
            "/api/cart/items",
            json={"dish_id": "D_CHK_1", "quantity": 1, "conversation_id": conv_id},
            headers=hdr_a,
        )
        assert add.status_code == 200

        # Unsupported city rejected
        bad_city = client.post(
            "/api/checkout/preview",
            json={
                "conversation_id": conv_id,
                "delivery_address": {"address": "123 Lane", "city": "Atlantis"},
            },
            headers=hdr_a,
        )
        assert bad_city.status_code == 422

        # Different city outside restaurant delivery area rejected
        out_city = client.post(
            "/api/checkout/preview",
            json={
                "conversation_id": conv_id,
                "delivery_address": {"address": "123 MG Road", "city": "Mumbai"},
            },
            headers=hdr_a,
        )
        assert out_city.status_code == 422
        assert out_city.json()["detail"]["error_code"] == "OUTSIDE_DELIVERY_CITY"

        # Valid order-specific address override in Pune
        prev = client.post(
            "/api/checkout/preview",
            json={
                "conversation_id": conv_id,
                "delivery_address": {"address": "42 Office Park, Baner", "city": "Pune"},
            },
            headers=hdr_a,
        )
        assert prev.status_code == 200, prev.text
        p_body = prev.json()
        assert "confirmation_id" not in p_body  # raw token NEVER leaves server!
        assert p_body["delivery_address"]["address"] == "42 Office Park, Baner"
        assert p_body["delivery_address"]["city"] == "Pune"

        # Cross-user confirm blocked
        iso = client.post(
            "/api/checkout/confirm",
            json={"conversation_id": conv_id, "stage": "initial"},
            headers=hdr_b,
        )
        assert iso.status_code == 404

        # Valid explicit confirm places order with order-specific address
        conf = client.post(
            "/api/checkout/confirm",
            json={"conversation_id": conv_id, "stage": "initial"},
            headers=hdr_a,
        )
        assert conf.status_code == 200, conf.text
        c_body = conf.json()
        assert c_body["order_placed"] is True
        assert c_body["order"]["delivery_address"]["address"] == "42 Office Park, Baner"

        # Saved profile address remains UNCHANGED
        prof = client.get("/api/profile", headers=hdr_a).json()
        assert prof["address"] == "10 Saved Street, Kothrud"

        # Duplicate confirm rejected
        dup = client.post(
            "/api/checkout/confirm",
            json={"conversation_id": conv_id, "stage": "initial"},
            headers=hdr_a,
        )
        assert dup.status_code == 409
    finally:
        _cleanup_store(client)


def test_checkout_high_value_multistage_and_stale_invalidation(client, db_session):
    _seed_catalogue(db_session)
    _wire_store(client, db_session)
    try:
        hdr = _auth_headers(client, city="Pune", diet="veg", budget=5000)
        conv_id = client.post(
            "/api/conversations", json={"title": "HV Checkout"}, headers=hdr
        ).json()["id"]

        client.post(
            "/api/cart/items",
            json={"dish_id": "D_CHK_HV", "quantity": 1, "conversation_id": conv_id},
            headers=hdr,
        )
        prev = client.post(
            "/api/checkout/preview",
            json={"conversation_id": conv_id},
            headers=hdr,
        )
        assert prev.status_code == 200
        assert prev.json()["requires_additional_confirmation"] is True

        # Stage 1 confirm advances to high_value (NO order placed yet!)
        s1 = client.post(
            "/api/checkout/confirm",
            json={"conversation_id": conv_id, "stage": "initial"},
            headers=hdr,
        )
        assert s1.status_code == 200
        assert s1.json()["order_placed"] is False
        assert s1.json()["stage"] == "high_value"

        # Calling with wrong stage rejected
        bad_stage = client.post(
            "/api/checkout/confirm",
            json={"conversation_id": conv_id, "stage": "initial"},
            headers=hdr,
        )
        assert bad_stage.status_code == 409

        # Stage 2 explicit confirm places order
        s2 = client.post(
            "/api/checkout/confirm",
            json={"conversation_id": conv_id, "stage": "high_value"},
            headers=hdr,
        )
        assert s2.status_code == 200
        assert s2.json()["order_placed"] is True

        # Stale invalidation test: add item -> preview -> mutate cart -> confirm fails 409
        client.post(
            "/api/cart/items",
            json={"dish_id": "D_CHK_1", "quantity": 1, "conversation_id": conv_id},
            headers=hdr,
        )
        p2 = client.post(
            "/api/checkout/preview",
            json={"conversation_id": conv_id},
            headers=hdr,
        )
        assert p2.status_code == 200
        client.patch(
            "/api/cart/items/D_CHK_1",
            json={"quantity": 2, "conversation_id": conv_id},
            headers=hdr,
        )
        stale = client.post(
            "/api/checkout/confirm",
            json={"conversation_id": conv_id, "stage": "initial"},
            headers=hdr,
        )
        assert stale.status_code == 409
        assert stale.json()["detail"]["error_code"] == "CONFIRMATION_STALE"
    finally:
        _cleanup_store(client)
