import io
import unittest
import uuid
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, UploadFile
from sqlalchemy import func, select

from app.database import AsyncSessionLocal, connect_db
from app.exceptions import EmailDeliveryError
from app.models import Message, User, UserInvite
from app.routers.invites import (
    InviteCreate,
    create_invite,
    resend_invite,
    revoke_invite,
    validate_invite,
)
from app.routers.statuses import (
    StatusCreate,
    StatusReply,
    create_status,
    delete_status,
    list_statuses,
    mark_status_viewed,
    reply_status,
    upload_status_media,
)


class _FakeURL:
    scheme = "http"


class _FakeRequest:
    headers = {"host": "localhost:5173", "x-forwarded-proto": "http"}
    url = _FakeURL()


class StatusAndInviteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()

    async def _make_user(self, db, label: str) -> User:
        suffix = uuid.uuid4().hex[:8]
        u = User(
            first_name=label,
            last_name="Test",
            full_name=f"{label} Test",
            username=f"{label.lower()}_{suffix}",
            email=f"{label.lower()}_{suffix}@example.com",
            email_verified=True,
            password_hash="hashed",
        )
        db.add(u)
        await db.commit()
        await db.refresh(u)
        return u

    async def test_status_media_view_reply_and_delete(self):
        async with AsyncSessionLocal() as db:
            owner = await self._make_user(db, "Owner")
            viewer = await self._make_user(db, "Viewer")

            # 1. Text status
            t = await create_status(StatusCreate(content="Hello world", bg_color="#005c4b"), user=owner, db=db)
            self.assertEqual(t["media_type"], "text")

            # 2. Image status upload
            fake_png = b"\x89PNG\r\n\x1a\n" + b"0" * 128
            upload = UploadFile(filename="pic.png", file=io.BytesIO(fake_png), headers={"content-type": "image/png"})
            m = await upload_status_media(file=upload, caption="My photo", bg_color="#0b141a", user=owner, db=db)
            self.assertEqual(m["media_type"], "image")
            self.assertTrue(m["media_url"].startswith("/api/statuses/"))

            # 3. View tracking (idempotent per viewer)
            v1 = await mark_status_viewed(m["id"], user=viewer, db=db)
            v2 = await mark_status_viewed(m["id"], user=viewer, db=db)
            self.assertEqual(v1["view_count"], 1)
            self.assertEqual(v2["view_count"], 1)

            listed = await list_statuses(user=owner, db=db)
            found = next(it for it in listed["items"] if it["id"] == m["id"])
            self.assertEqual(found["view_count"], 1)
            self.assertEqual(found["viewers"][0]["user_id"], viewer.id)

            # 4. Reply sends DM
            rep = await reply_status(m["id"], StatusReply(text="Nice photo!"), user=viewer, db=db)
            self.assertTrue(rep["sent"])
            msg = (await db.execute(select(Message).where(Message.id == rep["message_id"]))).scalar_one()
            self.assertIn("Nice photo!", msg.content)

            # 5. Delete removes status
            deleted = await delete_status(m["id"], user=owner, db=db)
            self.assertTrue(deleted["deleted"])
            await delete_status(t["id"], user=owner, db=db)

    async def test_invite_email_send_retry_and_validation(self):
        async with AsyncSessionLocal() as db:
            inviter = await self._make_user(db, "Inviter")
            recipient = f"new_{uuid.uuid4().hex[:8]}@example.com"

            # 1. Successful email delivery
            with patch("app.routers.invites.send_invite_email", new=AsyncMock(return_value=None)) as mock_send:
                inv = await create_invite(
                    InviteCreate(email=recipient, note="Welcome aboard", expires_hours=48),
                    _FakeRequest(),
                    user=inviter,
                    db=db,
                )
                self.assertTrue(inv["email_sent"])
                self.assertIsNone(inv["email_error"])
                mock_send.assert_awaited_once()
                self.assertIn(inv["code"], mock_send.call_args.kwargs["invite_url"])
                self.assertEqual(mock_send.call_args.kwargs["note"], "Welcome aboard")

            # 2. Validation matches intended recipient email
            ok_val = await validate_invite(inv["code"], email=recipient, db=db)
            self.assertTrue(ok_val["valid"])
            with self.assertRaises(HTTPException) as mismatch_ctx:
                await validate_invite(inv["code"], email="other@example.com", db=db)
            self.assertEqual(mismatch_ctx.exception.status_code, 403)

            # 3. SMTP failure records error and retry succeeds without creating duplicates
            fail_email = f"fail_{uuid.uuid4().hex[:8]}@example.com"
            with patch(
                "app.routers.invites.send_invite_email",
                new=AsyncMock(side_effect=EmailDeliveryError(message="SMTP unreachable")),
            ):
                failed_inv = await create_invite(
                    InviteCreate(email=fail_email, note="Retry me", expires_hours=24),
                    _FakeRequest(),
                    user=inviter,
                    db=db,
                )
                self.assertFalse(failed_inv["email_sent"])
                self.assertIn("SMTP unreachable", failed_inv["email_error"])

            with patch("app.routers.invites.send_invite_email", new=AsyncMock(return_value=None)):
                resent = await resend_invite(failed_inv["id"], _FakeRequest(), user=inviter, db=db)
                self.assertTrue(resent["email_sent"])
                self.assertIsNone(resent["email_error"])

            count = (await db.execute(select(func.count(UserInvite.id)).where(UserInvite.email == fail_email))).scalar()
            self.assertEqual(count, 1)

            # 4. Revoked invite is rejected
            await revoke_invite(inv["id"], user=inviter, db=db)
            with self.assertRaises(HTTPException) as rev_ctx:
                await validate_invite(inv["code"], db=db)
            self.assertEqual(rev_ctx.exception.status_code, 410)
