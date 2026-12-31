"""Tests for voice message uploads and metadata."""

import io
import pytest


@pytest.mark.voice
async def test_voice_message_upload_and_duration(client, make_user, auth_headers):
    sender = await make_user("VoiceS")
    receiver = await make_user("VoiceR")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": receiver.id},
        headers=auth_headers(sender),
    ).json()["id"]

    # Minimal valid WebM EBML header bytes
    webm_bytes = b"\x1a\x45\xdf\xa3" + b"\x00" * 128
    res = client.post(
        "/api/attachments/voice",
        files={"file": ("voice-note.webm", io.BytesIO(webm_bytes), "audio/webm")},
        data={"conversation_id": cid, "duration_seconds": "4.5"},
        headers=auth_headers(sender),
    )
    assert res.status_code in (200, 201), res.text
    payload = res.json()
    att = payload["attachment"] if "attachment" in payload else payload
    assert att["is_voice_message"] is True
    assert float(att["duration_seconds"]) == pytest.approx(4.5, rel=0.1)


@pytest.mark.voice
async def test_empty_voice_upload_rejected(client, make_user, auth_headers):
    sender = await make_user("VoiceE")
    receiver = await make_user("VoiceER")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": receiver.id},
        headers=auth_headers(sender),
    ).json()["id"]

    res = client.post(
        "/api/attachments/voice",
        files={"file": ("empty.webm", io.BytesIO(b""), "audio/webm")},
        data={"conversation_id": cid},
        headers=auth_headers(sender),
    )
    assert res.status_code == 400
