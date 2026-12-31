"""Security tests: auth enforcement, blocking, tampered JWT, and E2EE private key rejection."""

import pytest


@pytest.mark.security
def test_invalid_bearer_token_rejected(client):
    res = client.get("/api/users/me", headers={"Authorization": "Bearer not.a.real.token"})
    assert res.status_code == 401


@pytest.mark.security
async def test_blocked_user_cannot_send_message_or_call(client, make_user, auth_headers):
    alice = await make_user("SecAlice")
    bob = await make_user("SecBob")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": bob.id},
        headers=auth_headers(alice),
    ).json()["id"]

    blk = client.post(f"/api/blocks/{bob.id}", headers=auth_headers(alice))
    assert blk.status_code in (200, 201), blk.text

    send = client.post(
        "/api/messages/",
        json={"conversation_id": cid, "content": "Blocked attempt"},
        headers=auth_headers(bob),
    )
    assert send.status_code == 403

    call = client.post(
        f"/api/conversations/{cid}/calls",
        json={"call_type": "voice"},
        headers=auth_headers(bob),
    )
    assert call.status_code == 403


@pytest.mark.security
async def test_e2ee_endpoint_rejects_private_key_d_parameter(client, make_user, auth_headers):
    user = await make_user("SecKey")
    res = client.put(
        "/api/e2ee/keys",
        json={
            "device_id": "test-dev-1",
            "public_key_jwk": {"kty": "EC", "crv": "P-256", "x": "abc", "y": "def", "d": "LEAKED_PRIVATE_KEY"},
        },
        headers=auth_headers(user),
    )
    assert res.status_code == 400
