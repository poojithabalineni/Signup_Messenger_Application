"""Tests for file uploads, strict executable blocking, and attachment permissions."""

import io
import pytest


@pytest.mark.uploads
async def test_valid_png_upload_and_permissions_enforced(client, make_user, auth_headers):
    sender = await make_user("UpSender")
    receiver = await make_user("UpRecv")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": receiver.id},
        headers=auth_headers(sender),
    ).json()["id"]

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    res = client.post(
        "/api/attachments/upload",
        files={"file": ("photo.png", io.BytesIO(png_bytes), "image/png")},
        data={
            "conversation_id": cid,
            "allow_forward": "false",
            "allow_save": "false",
            "allow_download": "false",
        },
        headers=auth_headers(sender),
    )
    assert res.status_code in (200, 201), res.text
    payload = res.json()
    att_id = payload["attachment"]["id"] if "attachment" in payload else payload["id"]

    # Recipient cannot download when allow_download=False
    dl_blocked = client.get(f"/api/attachments/{att_id}/download", headers=auth_headers(receiver))
    assert dl_blocked.status_code == 403

    # Recipient CAN view inline via /preview
    preview_ok = client.get(f"/api/attachments/{att_id}/preview", headers=auth_headers(receiver))
    assert preview_ok.status_code == 200


@pytest.mark.uploads
async def test_dangerous_executable_upload_rejected(client, make_user, auth_headers):
    sender = await make_user("UpBad")
    receiver = await make_user("UpBadR")
    cid = client.post(
        "/api/conversations/",
        json={"participant_id": receiver.id},
        headers=auth_headers(sender),
    ).json()["id"]

    exe_bytes = b"MZ\x90\x00" + b"\x00" * 32
    res = client.post(
        "/api/attachments/upload",
        files={"file": ("malware.exe", io.BytesIO(exe_bytes), "application/octet-stream")},
        data={"conversation_id": cid},
        headers=auth_headers(sender),
    )
    assert res.status_code in (400, 415)
