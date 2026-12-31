"""Tests for user profile viewing, editing, privacy settings, and user search."""

import pytest


@pytest.mark.profile
async def test_get_current_user_profile(client, make_user, auth_headers):
    user = await make_user("ProfGet")
    res = client.get("/api/users/me", headers=auth_headers(user))
    assert res.status_code == 200
    data = res.json()
    assert data["username"] == user.username
    assert "password_hash" not in data


@pytest.mark.profile
async def test_update_profile_about_and_full_name(client, make_user, auth_headers):
    user = await make_user("ProfUpd")
    res = client.put(
        "/api/users/me",
        json={"full_name": "Updated Full Name", "about": "Building LAN Messenger"},
        headers=auth_headers(user),
    )
    assert res.status_code == 200
    assert res.json()["full_name"] == "Updated Full Name"
    assert res.json()["about"] == "Building LAN Messenger"


@pytest.mark.profile
async def test_search_users_finds_peer(client, make_user, auth_headers):
    me = await make_user("Searcher")
    peer = await make_user("Findable")
    res = client.get(f"/api/users/?search={peer.username}", headers=auth_headers(me))
    assert res.status_code == 200
    items = res.json() if isinstance(res.json(), list) else res.json().get("items", [])
    ids = [u["id"] for u in items]
    assert peer.id in ids


@pytest.mark.profile
def test_profile_requires_authentication(client):
    res = client.get("/api/users/me")
    assert res.status_code in (401, 403)
