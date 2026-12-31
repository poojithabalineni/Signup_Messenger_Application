"""Exception handling and standardized error envelope tests."""

import pytest


@pytest.mark.exceptions
def test_health_check_endpoint(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json().get("status") == "healthy"


@pytest.mark.exceptions
async def test_invalid_uuid_returns_400_not_500(client, make_user, auth_headers):
    user = await make_user("ExcUser")
    res = client.get("/api/conversations/not-a-valid-uuid", headers=auth_headers(user))
    assert res.status_code in (400, 422)


@pytest.mark.exceptions
async def test_nonexistent_conversation_returns_403_or_404(client, make_user, auth_headers):
    user = await make_user("ExcUser2")
    res = client.get("/api/conversations/00000000-0000-0000-0000-000000000000", headers=auth_headers(user))
    assert res.status_code in (403, 404)


@pytest.mark.exceptions
def test_google_unconfigured_does_not_leak_secrets(client):
    res = client.post("/api/auth/google", json={"credential": "x" * 30})
    assert res.status_code in (401, 503)
    assert "GOOGLE_CLIENT_SECRET" not in res.text
