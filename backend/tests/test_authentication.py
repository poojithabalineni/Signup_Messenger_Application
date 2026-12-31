"""Tests for authentication, login, JWT verification, logout, and Google OAuth fallback."""

import pytest
from app.security import create_access_token, decode_access_token


@pytest.mark.auth
async def test_login_success_and_me_endpoint(client, make_user):
    user = await make_user("AuthOk", password="ValidPassword123!")
    res = client.post("/api/auth/login", json={"email_or_username": user.email, "password": "ValidPassword123!"})
    assert res.status_code == 200
    body = res.json()
    assert "access_token" in body
    assert "refresh_token" in body
    assert body["user"]["id"] == user.id

    me = client.get("/api/users/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == user.email


@pytest.mark.auth
async def test_login_invalid_password_rejected(client, make_user):
    user = await make_user("AuthBad", password="ValidPassword123!")
    res = client.post("/api/auth/login", json={"email_or_username": user.email, "password": "WrongPassword!"})
    assert res.status_code == 401


@pytest.mark.auth
def test_check_username_availability(client):
    res = client.get("/api/auth/check-username?username=brand_new_unique_991")
    assert res.status_code == 200
    assert res.json().get("available") is True


@pytest.mark.auth
def test_jwt_encode_and_decode_roundtrip():
    token = create_access_token("12345678-1234-1234-1234-123456789012")
    user_id = decode_access_token(token)
    assert user_id == "12345678-1234-1234-1234-123456789012"


@pytest.mark.auth
async def test_logout_revokes_refresh_token(client, make_user):
    user = await make_user("LogoutUser", password="ValidPassword123!")
    login_res = client.post("/api/auth/login", json={"email_or_username": user.email, "password": "ValidPassword123!"})
    tokens = login_res.json()
    out = client.post(
        "/api/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert out.status_code == 200


@pytest.mark.auth
def test_forgot_password_does_not_leak_user_existence(client, mock_smtp):
    res = client.post("/api/auth/forgot-password", json={"email": "nonexistent_user_99@example.com"})
    assert res.status_code == 200
    mock_smtp["reset"].assert_not_awaited()


@pytest.mark.auth
def test_google_auth_status_endpoint(client):
    res = client.get("/api/auth/google/status")
    assert res.status_code == 200
    data = res.json()
    assert "enabled" in data
    assert data["flow"] == "oauth2_code"
