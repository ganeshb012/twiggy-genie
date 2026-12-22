"""Tests for authentication, JWT validation, profiles, and eval tokens."""

from datetime import timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from backend.app.auth.security import create_access_token
from backend.app.constants import CITY_CENTER_COORDINATES


def _register_user(
    client: TestClient,
    *,
    email: str = "alice@example.com",
    password: str = "StrongPass123!",
    name: str = "Alice",
    city: str = "Pune",
    diet: str = "veg",
    allergens: list[str] | None = None,
    default_budget: float | None = 500.0,
):
    return client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": password,
            "city": city,
            "address": "123 FC Road",
            "latitude": 18.5204,
            "longitude": 73.8567,
            "diet": diet,
            "allergens": allergens if allergens is not None else ["peanut"],
            "default_budget": default_budget,
        },
    )


def test_health_check(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "twiggy-genie-api"}


def test_register_and_duplicate_registration(client: TestClient) -> None:
    res = _register_user(client)
    assert res.status_code == 201
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["profile"]["email"] == "alice@example.com"
    assert body["profile"]["diet"] == "veg"
    assert body["profile"]["allergens"] == ["peanut"]
    assert body["profile"]["is_eval"] is False

    # Case-insensitive duplicate email must return 409 Conflict
    dup = _register_user(client, email="ALICE@EXAMPLE.COM")
    assert dup.status_code == 409


def test_login_success_and_invalid_credentials(client: TestClient) -> None:
    _register_user(client, email="bob@example.com", password="CorrectHorseBattery1!")

    ok = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "CorrectHorseBattery1!"},
    )
    assert ok.status_code == 200
    assert ok.json()["access_token"]
    assert ok.json()["profile"]["email"] == "bob@example.com"

    bad_pw = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "WrongPassword!"},
    )
    assert bad_pw.status_code == 401

    bad_email = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "CorrectHorseBattery1!"},
    )
    assert bad_email.status_code == 401


def test_profile_validation_and_update(client: TestClient) -> None:
    bad_diet = _register_user(client, email="d1@example.com", diet="keto")
    assert bad_diet.status_code == 422

    bad_allergen = _register_user(
        client, email="d2@example.com", allergens=["sesame"]
    )
    assert bad_allergen.status_code == 422

    reg = _register_user(client, email="carol@example.com", diet="eggetarian")
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    get_res = client.get("/api/profile", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["diet"] == "eggetarian"

    # Update valid fields
    patch_res = client.patch(
        "/api/profile",
        headers=headers,
        json={"diet": "jain", "allergens": ["dairy", "dairy", "gluten"], "default_budget": 350},
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["diet"] == "jain"
    assert updated["allergens"] == ["dairy", "gluten"]
    assert Decimal(str(updated["default_budget"])) == Decimal("350.00")

    # Attempting to pass arbitrary user_id must be rejected (extra="forbid")
    forbid_res = client.patch(
        "/api/profile",
        headers=headers,
        json={"user_id": "someone-else-id", "name": "Hacked"},
    )
    assert forbid_res.status_code == 422


def test_jwt_validation_and_expired_token(client: TestClient) -> None:
    assert client.get("/api/profile").status_code == 401
    assert (
        client.get(
            "/api/profile", headers={"Authorization": "Bearer not-a-real-jwt"}
        ).status_code
        == 401
    )

    reg = _register_user(client, email="dave@example.com")
    user_id = reg.json()["profile"]["user_id"]

    expired_token = create_access_token(
        user_id=user_id,
        email="dave@example.com",
        expires_delta=timedelta(seconds=-10),
    )
    res = client.get(
        "/api/profile", headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert res.status_code == 401
    assert "expired" in res.json()["detail"].lower()


def test_eval_token_contract_and_isolation(client: TestClient) -> None:
    r1 = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500},
    )
    assert r1.status_code == 200
    assert list(r1.json().keys()) == ["token"]
    t1 = r1.json()["token"]

    r2 = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": ["shellfish"], "city": "Mumbai", "budget": 800},
    )
    assert r2.status_code == 200
    t2 = r2.json()["token"]
    assert t1 != t2

    p1 = client.get("/api/profile", headers={"Authorization": f"Bearer {t1}"}).json()
    p2 = client.get("/api/profile", headers={"Authorization": f"Bearer {t2}"}).json()

    assert p1["user_id"] != p2["user_id"]
    assert p1["email"] != p2["email"]
    assert p1["is_eval"] is True
    assert p2["is_eval"] is True
    assert p1["city"] == "Pune"
    assert p1["diet"] == "veg"
    assert p1["allergens"] == ["peanut"]
    assert Decimal(str(p1["default_budget"])) == Decimal("500.00")

    expected_lat, expected_lng = CITY_CENTER_COORDINATES["pune"]
    assert Decimal(str(p1["latitude"])) == expected_lat
    assert Decimal(str(p1["longitude"])) == expected_lng

    # Mutating user 1's profile must not affect user 2 (cross-user isolation)
    patch = client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {t1}"},
        json={"diet": "jain", "city": "Delhi"},
    )
    assert patch.status_code == 200
    p2_after = client.get(
        "/api/profile", headers={"Authorization": f"Bearer {t2}"}
    ).json()
    assert p2_after["diet"] == "nonveg"
    assert p2_after["city"] == "Mumbai"
