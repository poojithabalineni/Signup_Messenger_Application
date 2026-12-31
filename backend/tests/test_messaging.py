"""Tests for text messaging, edit, delete, reactions, pinning, and disappearing messages."""

import pytest


async def _create_dm(client, make_user, auth_headers):
    alice = await make_user("AliceMsg")
    bob = await make_user("BobMsg")
    conv_res = client.post(
        "/api/conversations/",
        json={"participant_id": bob.id},
        headers=auth_headers(alice),
    )
    assert conv_res.status_code in (200, 201), conv_res.text
    return alice, bob, conv_res.json()["id"]


@pytest.mark.messaging
async def test_send_edit_and_list_messages(client, make_user, auth_headers):
    alice, bob, cid = await _create_dm(client, make_user, auth_headers)
    send = client.post(
        "/api/messages/",
        json={"conversation_id": cid, "content": "Hello Bob!"},
        headers=auth_headers(alice),
    )
    assert send.status_code in (200, 201), send.text
    msg_id = send.json()["id"]

    edit = client.put(
        f"/api/messages/{msg_id}",
        json={"content": "Hello Bob (edited)!"},
        headers=auth_headers(alice),
    )
    assert edit.status_code == 200
    assert edit.json()["content"] == "Hello Bob (edited)!"
    assert edit.json()["is_edited"] is True

    listing = client.get(f"/api/messages/{cid}", headers=auth_headers(bob))
    assert listing.status_code == 200
    assert any(m["id"] == msg_id for m in listing.json()["items"])


@pytest.mark.messaging
async def test_sticker_token_message_persists(client, make_user, auth_headers):
    alice, _, cid = await _create_dm(client, make_user, auth_headers)
    token = "[[STICKER:happy:1:0:0:0]]"
    res = client.post(
        "/api/messages/",
        json={"conversation_id": cid, "content": token},
        headers=auth_headers(alice),
    )
    assert res.status_code in (200, 201), res.text
    assert res.json()["content"] == token


@pytest.mark.messaging
async def test_delete_message_for_me_preserves_for_peer(client, make_user, auth_headers):
    alice, bob, cid = await _create_dm(client, make_user, auth_headers)
    send = client.post(
        "/api/messages/",
        json={"conversation_id": cid, "content": "Keep for Bob"},
        headers=auth_headers(alice),
    )
    msg_id = send.json()["id"]

    del_res = client.request(
        "DELETE",
        f"/api/messages/{msg_id}",
        json={"delete_type": "for_me"},
        headers=auth_headers(alice),
    )
    assert del_res.status_code == 200, del_res.text

    bob_msgs = client.get(f"/api/messages/{cid}", headers=auth_headers(bob)).json()["items"]
    assert any(m["id"] == msg_id for m in bob_msgs)


@pytest.mark.messaging
async def test_disappearing_messages_configuration(client, make_user, auth_headers):
    alice, _, cid = await _create_dm(client, make_user, auth_headers)
    put_res = client.put(
        f"/api/conversations/{cid}/disappearing-messages",
        json={"duration_seconds": 86400},
        headers=auth_headers(alice),
    )
    assert put_res.status_code == 200
    assert put_res.json()["disappearing_duration_seconds"] == 86400
