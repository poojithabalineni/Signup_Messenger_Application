"""Tests for 1:1 and group voice/video call signalling and history."""

import pytest


@pytest.mark.calls
async def test_ice_servers_endpoint_available(client, make_user, auth_headers):
    user = await make_user("IceUser")
    res = client.get("/api/calls/ice-servers", headers=auth_headers(user))
    assert res.status_code == 200
    assert "ice_servers" in res.json()


@pytest.mark.calls
async def test_one_to_one_call_lifecycle(client, make_user, auth_headers):
    caller = await make_user("Caller1")
    callee = await make_user("Callee1")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": callee.id},
        headers=auth_headers(caller),
    ).json()["id"]

    started = client.post(
        f"/api/conversations/{cid}/calls",
        json={"call_type": "video"},
        headers=auth_headers(caller),
    )
    assert started.status_code == 201, started.text
    call_id = started.json()["id"]
    assert started.json()["call_type"] == "video"

    accepted = client.post(f"/api/calls/{call_id}/accept", headers=auth_headers(callee))
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"

    # Duplicate accept blocked
    dup = client.post(f"/api/calls/{call_id}/accept", headers=auth_headers(callee))
    assert dup.status_code in (400, 409)

    ended = client.post(f"/api/calls/{call_id}/end", headers=auth_headers(caller))
    assert ended.status_code == 200

    history = client.get("/api/calls/history", headers=auth_headers(caller))
    assert history.status_code == 200
    assert any(item["id"] == call_id for item in history.json().get("items", []))


@pytest.mark.calls
async def test_group_call_initiation(client, make_user, auth_headers):
    u1 = await make_user("GC1")
    u2 = await make_user("GC2")
    u3 = await make_user("GC3")
    cid = client.post(
        "/api/groups/",
        json={"group_name": "Call Squad", "member_ids": [u2.id, u3.id]},
        headers=auth_headers(u1),
    ).json()["id"]

    started = client.post(
        f"/api/conversations/{cid}/calls",
        json={"call_type": "voice"},
        headers=auth_headers(u1),
    )
    assert started.status_code == 201, started.text
    assert started.json()["is_group"] is True
    assert started.json()["participant_count"] == 3
