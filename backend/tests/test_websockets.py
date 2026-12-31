"""Tests for WebSocket ticket issuance and authorization."""

import pytest


@pytest.mark.websocket
async def test_ws_ticket_issued_for_member(client, make_user, auth_headers):
    u1 = await make_user("WsOne")
    u2 = await make_user("WsTwo")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": u2.id},
        headers=auth_headers(u1),
    ).json()["id"]

    res = client.post(f"/api/auth/ws-ticket?conversation_id={cid}", headers=auth_headers(u1))
    assert res.status_code == 200, res.text
    assert "ticket" in res.json()
    assert res.json()["expires_in_seconds"] > 0


@pytest.mark.websocket
async def test_ws_ticket_forbidden_for_non_member(client, make_user, auth_headers):
    u1 = await make_user("WsA")
    u2 = await make_user("WsB")
    outsider = await make_user("WsOut")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": u2.id},
        headers=auth_headers(u1),
    ).json()["id"]

    res = client.post(f"/api/auth/ws-ticket?conversation_id={cid}", headers=auth_headers(outsider))
    assert res.status_code in (401, 403)
