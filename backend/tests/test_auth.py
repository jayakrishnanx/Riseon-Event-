from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import ensure_owner_account, verify_password
from app.models import Owner


def test_health_check(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_owner_password_hashed_with_bcrypt(db_session: Session):
    owner = db_session.query(Owner).filter(Owner.username == "owner").first()
    assert owner is not None
    assert owner.password_hash != "test-password-123"
    assert owner.password_hash.startswith("$2")
    assert verify_password("test-password-123", owner.password_hash)
    assert not verify_password("wrong", owner.password_hash)


def test_login_and_me(client: TestClient):
    res = client.post(
        "/api/auth/login",
        json={"username": "owner", "password": "test-password-123"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["token_type"] == "bearer"
    assert data["username"] == "owner"

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert me.json()["username"] == "owner"


def test_invalid_login_and_missing_token(client: TestClient):
    bad = client.post(
        "/api/auth/login",
        json={"username": "owner", "password": "wrong-password"},
    )
    assert bad.status_code == 401

    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401


def test_change_login_credentials_persists(
    client: TestClient, auth_headers: dict[str, str], db_session: Session, test_settings
):
    wrong = client.put(
        "/api/auth/credentials",
        json={"current_password": "wrong", "new_password": "newpass123"},
        headers=auth_headers,
    )
    assert wrong.status_code == 400

    res = client.put(
        "/api/auth/credentials",
        json={
            "current_password": "test-password-123",
            "new_username": "riseon_admin",
            "new_password": "new-secret-password",
        },
        headers=auth_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["username"] == "riseon_admin"
    assert body["access_token"]

    # Ensure startup sync does not overwrite owner-changed credentials
    ensure_owner_account(db_session, test_settings)

    old_login = client.post(
        "/api/auth/login",
        json={"username": "owner", "password": "test-password-123"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/auth/login",
        json={"username": "riseon_admin", "password": "new-secret-password"},
    )
    assert new_login.status_code == 200
