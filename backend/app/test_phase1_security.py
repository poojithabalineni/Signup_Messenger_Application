import io
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from fastapi import HTTPException
from sqlalchemy import delete, select
from starlette.datastructures import Headers, UploadFile

from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, MessagePermission, User
from app.routers.attachments import (
    download_attachment,
    get_attachment_access_url,
    revoke_attachment_access,
    store_attachment,
)
from app.routers.auth import login
from app.routers.conversations import create_conversation
from app.routers.messages import (
    forward_message,
    message_history,
    save_message,
    send_message,
    update_message_permissions,
)
from app.routers.users import get_security_dashboard, revoke_all_my_sessions, revoke_my_session
from app.schemas import (
    ConversationCreate,
    ForwardMessageRequest,
    LoginRequest,
    MessageCreate,
    MessagePermissionPolicy,
    MessagePermissionUpdate,
)
from app.security import hash_password


class Phase1SecurityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        self.tag = uuid.uuid4().hex[:8]
        self.user_ids = []
        self.conv_ids = []

        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Sec",
                last_name="One",
                full_name="Sec One",
                username=f"sec1_{self.tag}",
                email=f"sec1_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u2 = User(
                first_name="Sec",
                last_name="Two",
                full_name="Sec Two",
                username=f"sec2_{self.tag}",
                email=f"sec2_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u3 = User(
                first_name="Sec",
                last_name="Three",
                full_name="Sec Three",
                username=f"sec3_{self.tag}",
                email=f"sec3_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            db.add_all([self.u1, self.u2, self.u3])
            await db.commit()
            for u in (self.u1, self.u2, self.u3):
                await db.refresh(u)
                self.user_ids.append(u.id)

            conv1 = await create_conversation(ConversationCreate(participant_id=self.u2.id), self.u1, db)
            conv2 = await create_conversation(ConversationCreate(participant_id=self.u3.id), self.u2, db)
            self.conv_id = conv1["id"]
            self.conv2_id = conv2["id"]
            self.conv_ids.extend([self.conv_id, self.conv2_id])

    async def asyncTearDown(self):
        async with AsyncSessionLocal() as db:
            if self.conv_ids:
                await db.execute(delete(Conversation).where(Conversation.id.in_(self.conv_ids)))
            if self.user_ids:
                await db.execute(delete(User).where(User.id.in_(self.user_ids)))
            await db.commit()

    async def test_sec01_dynamic_permissions_and_expiry_enforcement(self):
        async with AsyncSessionLocal() as db:
            msg = await send_message(
                MessageCreate(
                    conversation_id=self.conv_id,
                    content="Confidential update",
                    permissions=MessagePermissionPolicy(
                        allow_forward=False,
                        allow_save=False,
                        allow_download=False,
                        expires_in_seconds=3600,
                    ),
                ),
                self.u1,
                db,
            )
            self.assertFalse(msg["permissions"]["allow_forward"])
            self.assertFalse(msg["permissions"]["allow_save"])

            # Backend rejects forward and save even if UI is bypassed
            with self.assertRaises(HTTPException) as fwd_ctx:
                await forward_message(msg["id"], ForwardMessageRequest(target_conversation_id=self.conv2_id), self.u2, db)
            self.assertEqual(fwd_ctx.exception.status_code, 403)

            with self.assertRaises(HTTPException) as save_ctx:
                await save_message(msg["id"], self.u2, db)
            self.assertEqual(save_ctx.exception.status_code, 403)

            # Non-sender cannot modify permissions
            with self.assertRaises(HTTPException) as perm_unauth:
                await update_message_permissions(msg["id"], MessagePermissionUpdate(allow_forward=True), self.u2, db)
            self.assertEqual(perm_unauth.exception.status_code, 403)

            # Sender can update permissions
            updated = await update_message_permissions(msg["id"], MessagePermissionUpdate(allow_forward=True), self.u1, db)
            self.assertTrue(updated["permissions"]["allow_forward"])

            # Expired message is excluded from history on access
            perm_row = (await db.execute(select(MessagePermission).where(MessagePermission.message_id == msg["id"]))).scalar_one()
            perm_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
            await db.commit()

            hist = await message_history(self.conv_id, 1, 50, None, self.u2, db)
            self.assertFalse(any(m["id"] == msg["id"] for m in hist["items"]))

    async def test_sec02_revocable_attachment_access_and_signed_url(self):
        async with AsyncSessionLocal() as db:
            upload = UploadFile(file=io.BytesIO(b"secret doc"), filename="secret.txt", headers=Headers({"content-type": "text/plain"}))
            att = await store_attachment(db, self.conv_id, upload, self.u1)

            # Issue short-lived signed access URL
            access_info = await get_attachment_access_url(att["id"], self.u2, db)
            self.assertFalse(access_info["revoked"])
            signed_token = access_info["access_url"].split("access_token=")[1]

            # Download via signed token succeeds for participant
            dl = await download_attachment(att["id"], user=None, db=db, access_token=signed_token)
            self.assertEqual(dl.headers["X-Content-Type-Options"], "nosniff")

            # Non-participant cannot revoke
            with self.assertRaises(HTTPException) as rev_unauth:
                await revoke_attachment_access(att["id"], self.u3, db)
            self.assertEqual(rev_unauth.exception.status_code, 403)

            # Sender revokes access -> signed token & download immediately fail
            rev_res = await revoke_attachment_access(att["id"], self.u1, db)
            self.assertTrue(rev_res["revoked"])

            with self.assertRaises(HTTPException) as dl_revoked:
                await download_attachment(att["id"], user=None, db=db, access_token=signed_token)
            self.assertEqual(dl_revoked.exception.status_code, 403)
            self.assertEqual(dl_revoked.exception.detail["code"], "ATTACHMENT_REVOKED")

    async def test_sec03_security_dashboard_and_session_revocation(self):
        fake_req = SimpleNamespace(headers={"user-agent": "SecurityTest/1.0"}, client=SimpleNamespace(host="127.0.0.1"))
        async with AsyncSessionLocal() as db:
            await login(LoginRequest(email_or_username=self.u1.email, password="StrongPass1!"), fake_req, db)
            await login(LoginRequest(email_or_username=self.u1.email, password="StrongPass1!"), fake_req, db)

            dash = await get_security_dashboard(self.u1, db)
            self.assertGreaterEqual(len(dash["sessions"]), 2)
            self.assertIn("privacy", dash)
            self.assertIn("attachment_grants", dash)
            self.assertIn("recent_activity", dash)

            # Revoke one session
            first_sid = dash["sessions"][0]["id"]
            await revoke_my_session(first_sid, self.u1, db)
            dash_after = await get_security_dashboard(self.u1, db)
            self.assertEqual(len(dash_after["sessions"]), len(dash["sessions"]) - 1)

            # Revoke all remaining sessions
            await revoke_all_my_sessions(self.u1, db)
            dash_final = await get_security_dashboard(self.u1, db)
            self.assertEqual(len(dash_final["sessions"]), 0)


if __name__ == "__main__":
    unittest.main()
