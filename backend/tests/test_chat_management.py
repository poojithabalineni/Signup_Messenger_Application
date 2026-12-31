"""Tests for group chats, archiving, chat lock, mute, favourite, clear, and reports."""

import pytest


@pytest.mark.chats
async def test_create_group_and_archive_toggle(client, make_user, auth_headers):
    u1 = await make_user("GrpOne")
    u2 = await make_user("GrpTwo")
    res = client.post(
        "/api/groups/",
        json={"group_name": "Pytest Team", "member_ids": [u2.id]},
        headers=auth_headers(u1),
    )
    assert res.status_code in (200, 201), res.text
    cid = res.json()["id"]

    arch = client.put(f"/api/conversations/{cid}/archive", headers=auth_headers(u1))
    assert arch.status_code == 200
    unarch = client.delete(f"/api/conversations/{cid}/archive", headers=auth_headers(u1))
    assert unarch.status_code == 200


@pytest.mark.chats
async def test_chat_lock_mute_favourite_clear_and_report(client, make_user, auth_headers):
    u1 = await make_user("SwipeOne")
    u2 = await make_user("SwipeTwo")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": u2.id},
        headers=auth_headers(u1),
    ).json()["id"]

    # Lock & unlock
    lock_res = client.post(f"/api/conversations/{cid}/lock", json={"pin": "2468"}, headers=auth_headers(u1))
    assert lock_res.status_code == 200
    bad_pin = client.post(f"/api/conversations/{cid}/unlock", json={"pin": "0000"}, headers=auth_headers(u1))
    assert bad_pin.status_code == 403
    ok_pin = client.post(f"/api/conversations/{cid}/unlock", json={"pin": "2468", "remove_lock": True}, headers=auth_headers(u1))
    assert ok_pin.status_code == 200

    # Mute / Unmute
    mute_on = client.put(f"/api/conversations/{cid}/mute", json={"muted": True, "duration_hours": 8}, headers=auth_headers(u1))
    assert mute_on.status_code == 200
    assert mute_on.json()["is_muted"] is True
    mute_off = client.put(f"/api/conversations/{cid}/mute", json={"muted": False, "duration_hours": 0}, headers=auth_headers(u1))
    assert mute_off.status_code == 200
    assert mute_off.json()["is_muted"] is False

    # Favourite
    fav = client.put(f"/api/conversations/{cid}/favourite", json={"is_favourite": True}, headers=auth_headers(u1))
    assert fav.status_code == 200
    assert fav.json()["is_favourite"] is True

    # Clear chat (per-user)
    clear = client.post(f"/api/conversations/{cid}/clear", headers=auth_headers(u1))
    assert clear.status_code == 200
    assert clear.json()["cleared"] is True

    # Report
    rep = client.post(f"/api/conversations/{cid}/report", json={"reason": "Spam", "details": "Test report"}, headers=auth_headers(u1))
    assert rep.status_code == 201
    assert rep.json()["status"] == "submitted"
