from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from tests.helpers import PASSWORD, get_user, login_headers, make_campaign_with_user


def test_password_is_hashed_and_verifiable() -> None:
    hashed = hash_password("otra-clave-123")
    assert hashed != "otra-clave-123"
    assert verify_password("otra-clave-123", hashed)
    assert not verify_password("incorrecta", hashed)


def test_login_returns_token(client: TestClient, db: Session) -> None:
    make_campaign_with_user(db, "cliente-a", "ana")
    response = client.post("/auth/login", json={"username": "ana", "password": PASSWORD})
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"


def test_wrong_password_and_unknown_user_get_the_same_error(
    client: TestClient, db: Session
) -> None:
    make_campaign_with_user(db, "cliente-a", "ana")
    wrong_password = client.post("/auth/login", json={"username": "ana", "password": "mala"})
    unknown_user = client.post("/auth/login", json={"username": "nadie", "password": "mala"})
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()


def test_inactive_user_cannot_login(client: TestClient, db: Session) -> None:
    make_campaign_with_user(db, "cliente-a", "ana")
    user = get_user(db, "ana")
    user.is_active = False
    db.commit()
    response = client.post("/auth/login", json={"username": "ana", "password": PASSWORD})
    assert response.status_code == 401


def test_me_returns_own_campaign(client: TestClient, db: Session) -> None:
    make_campaign_with_user(db, "cliente-a", "ana")
    response = client.get("/me", headers=login_headers(client, "ana"))
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "ana"
    assert body["campaign"]["slug"] == "cliente-a"
    assert body["campaign"]["branding"]["primary_color"] == "#123456"


def test_protected_routes_reject_missing_or_invalid_token(client: TestClient) -> None:
    assert client.get("/me").status_code == 401
    assert client.get("/me", headers={"Authorization": "Bearer basura"}).status_code == 401
    assert client.get("/interactions").status_code == 401
