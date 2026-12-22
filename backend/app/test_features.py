import io
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import unittest

from fastapi import HTTPException
from sqlalchemy import delete, select
from starlette.datastructures import Headers, UploadFile

from app.background_tasks import dispatch_due_scheduled_messages, purge_expired_messages
from app.config import settings
from app.database import AsyncSessionLocal, connect_db
from app.models import (
    BlockedUser,
    Conversation,
    LoginAttempt,
    Message,
    ScheduledMessage,
    User,
)
from app.routers.attachments import download_attachment, store_attachment
from app.routers.auth import (
    forgot_password,
    forgot_password_verify_otp,
    initiate_account_recovery,
    login,
    reset_password,
    verify_account_recovery,
    complete_account_recovery,
)
from app.routers.blocks import block_user, unblock_user
from app.routers.conversations import create_conversation, update_disappearing_messages
from app.routers.messages import message_history, send_message
from app.routers.scheduled_messages import (
    create_scheduled_message,
    delete_scheduled_message,
    list_scheduled_messages,
    update_scheduled_message,
)
from app.routers.users import regenerate_recovery_codes
from app.schemas import (
    ConversationCreate,
    DisappearingMessagesUpdate,
    ForgotPasswordRequest,
    ForgotPasswordVerifyOTPRequest,
    LoginRequest,
    MessageCreate,
    RecoveryCompleteRequest,
    RecoveryInitiateRequest,
    RecoveryVerifyRequest,
    ResetPasswordRequest,
    ScheduledMessageCreate,
    ScheduledMessageUpdate,
)
from app.security import create_refresh_token, hash_password, validate_refresh_token


class FeatureIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        self.tag = uuid.uuid4().hex[:8]
        self.created_user_ids = []
        self.created_conv_ids = []
        self.attempt_keys = []

        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Alice",
                last_name="Tester",
                full_name="Alice Tester",
                username=f"alice_{self.tag}",
                email=f"alice_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
                security_question="Pet name?",
                security_answer_hash=hash_password("buddy"),
            )
            self.u2 = User(
                first_name="Bob",
                last_name="Tester",
                full_name="Bob Tester",
                username=f"bob_{self.tag}",
                email=f"bob_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
                security_question="City?",
                security_answer_hash=hash_password("delhi"),
            )
            self.u3 = User(
                first_name="Charlie",
                last_name="Outsider",
                full_name="Charlie Outsider",
                username=f"charlie_{self.tag}",
                email=f"charlie_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            db.add_all([self.u1, self.u2, self.u3])
            await db.commit()
            for u in (self.u1, self.u2, self.u3):
                await db.refresh(u)
                self.created_user_ids.append(u.id)

            conv = await create_conversation(
                ConversationCreate(participant_id=self.u2.id), self.u1, db
            )
            self.conv_id = conv["id"]
            self.created_conv_ids.append(self.conv_id)

    async def asyncTearDown(self):
        async with AsyncSessionLocal() as db:
            if self.created_conv_ids:
                await db.execute(delete(Conversation).where(Conversation.id.in_(self.created_conv_ids)))
            if self.created_user_ids:
                await db.execute(delete(BlockedUser).where(BlockedUser.blocker_id.in_(self.created_user_ids)))
                await db.execute(delete(User).where(User.id.in_(self.created_user_ids)))
            if self.attempt_keys:
                await db.execute(delete(LoginAttempt).where(LoginAttempt.attempt_key.in_(self.attempt_keys)))
            await db.commit()

    async def test_1_voice_message_upload_and_permissions(self):
        async with AsyncSessionLocal() as db:
            # Minimal valid WebM EBML header
            webm_bytes = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
            upload = UploadFile(
                file=io.BytesIO(webm_bytes),
                filename="voice.webm",
                headers=Headers({"content-type": "audio/webm;codecs=opus"}),
            )
            res = await store_attachment(db, self.conv_id, upload, self.u1, is_voice=True, duration_seconds=4.5)
            self.assertTrue(res["is_voice_message"])
            self.assertEqual(res["duration_seconds"], 4.5)
            self.assertEqual(res["message"]["message_type"], "voice")

            history = await message_history(self.conv_id, 1, 50, None, self.u2, db)
            saved_message = next(item for item in history["items"] if item["id"] == res["message"]["id"])
            self.assertEqual(saved_message["sender_id"], self.u1.id)
            self.assertEqual(saved_message["attachment"]["id"], res["id"])
            self.assertEqual(saved_message["attachment"]["duration_seconds"], 4.5)

            # Authorized participant can download
            dl = await download_attachment(res["id"], self.u2, db)
            self.assertEqual(dl.media_type, "audio/webm")

            # Non-participant is forbidden
            with self.assertRaises(HTTPException) as ctx:
                await download_attachment(res["id"], self.u3, db)
            self.assertEqual(ctx.exception.status_code, 403)

    async def test_2_login_rate_limiting(self):
        fake_req = SimpleNamespace(headers={}, client=SimpleNamespace(host=f"10.0.0.{uuid.uuid4().int % 200}"))
        self.attempt_keys.extend([f"id:{self.u1.email}", f"ip:{fake_req.client.host}"])

        async with AsyncSessionLocal() as db:
            for i in range(settings.login_max_attempts):
                with self.assertRaises(HTTPException) as ctx:
                    await login(
                        LoginRequest(email_or_username=self.u1.email, password="WrongPassword!"),
                        fake_req,
                        db,
                    )
                expected_status = 429 if i == settings.login_max_attempts - 1 else 401
                self.assertEqual(ctx.exception.status_code, expected_status)

            # Subsequent attempt while locked out must also return 429
            with self.assertRaises(HTTPException) as ctx:
                await login(
                    LoginRequest(email_or_username=self.u1.email, password="StrongPass1!"),
                    fake_req,
                    db,
                )
            self.assertEqual(ctx.exception.status_code, 429)

            # Simulate lockout expiration
            row = (
                await db.execute(select(LoginAttempt).where(LoginAttempt.attempt_key == f"id:{self.u1.email}"))
            ).scalar_one()
            row.locked_until = datetime.now(timezone.utc) - timedelta(seconds=5)
            ip_row = (
                await db.execute(select(LoginAttempt).where(LoginAttempt.attempt_key == f"ip:{fake_req.client.host}"))
            ).scalar_one()
            ip_row.locked_until = datetime.now(timezone.utc) - timedelta(seconds=5)
            await db.commit()

            auth_res = await login(
                LoginRequest(email_or_username=self.u1.email, password="StrongPass1!"),
                fake_req,
                db,
            )
            self.assertIn("access_token", auth_res)

    async def test_3_forgot_password_flow(self):
        captured_otp = {}

        async def fake_send_reset(recipient, otp_code):
            captured_otp["code"] = otp_code

        async with AsyncSessionLocal() as db:
            old_refresh = await create_refresh_token(db, self.u1.id)
            with patch("app.routers.auth.send_password_reset_email", side_effect=fake_send_reset):
                await forgot_password(ForgotPasswordRequest(email=self.u1.email), db)

            verify_res = await forgot_password_verify_otp(
                ForgotPasswordVerifyOTPRequest(email=self.u1.email, otp=captured_otp["code"]),
                db,
            )
            self.assertTrue(verify_res["verified"])

            await reset_password(
                ResetPasswordRequest(
                    email=self.u1.email,
                    reset_token=verify_res["reset_token"],
                    new_password="NewStrongPass2!",
                    confirm_password="NewStrongPass2!",
                ),
                db,
            )

            # Old refresh token must be revoked
            with self.assertRaises(HTTPException) as ctx:
                await validate_refresh_token(db, old_refresh)
            self.assertEqual(ctx.exception.status_code, 401)

    async def test_4_account_recovery_flow(self):
        captured_code = {}

        async def fake_send_recovery(recipient, code):
            captured_code["code"] = code

        async with AsyncSessionLocal() as db:
            codes_res = await regenerate_recovery_codes(self.u2, db)
            backup_code = codes_res["codes"][0]
            old_refresh = await create_refresh_token(db, self.u2.id)

            with patch("app.routers.auth.send_account_recovery_email", side_effect=fake_send_recovery):
                init_res = await initiate_account_recovery(
                    RecoveryInitiateRequest(identifier=self.u2.username),
                    db,
                )

            ver_res = await verify_account_recovery(
                RecoveryVerifyRequest(
                    recovery_id=init_res["recovery_id"],
                    email_code=captured_code["code"],
                    recovery_code=backup_code,
                ),
                db,
            )
            self.assertTrue(ver_res["verified"])

            # Old session revoked on recovery verification
            with self.assertRaises(HTTPException):
                await validate_refresh_token(db, old_refresh)

            comp_res = await complete_account_recovery(
                RecoveryCompleteRequest(
                    recovery_token=ver_res["recovery_token"],
                    unlock_only=True,
                ),
                db,
            )
            self.assertEqual(comp_res["status"], "completed")

    async def test_5_disappearing_messages_off_by_default_and_expiration(self):
        async with AsyncSessionLocal() as db:
            conv = (await db.execute(select(Conversation).where(Conversation.id == self.conv_id))).scalar_one()
            self.assertIsNone(conv.disappearing_duration_seconds)

            # Send message before enabling disappearing messages
            old_msg = await send_message(
                MessageCreate(conversation_id=self.conv_id, content="Old persistent message"),
                self.u1,
                db,
            )
            self.assertIsNone(old_msg["expires_at"])

            # Enable 1 minute disappearing messages
            await update_disappearing_messages(
                self.conv_id,
                DisappearingMessagesUpdate(duration_seconds=60),
                self.u1,
                db,
            )
            new_msg = await send_message(
                MessageCreate(conversation_id=self.conv_id, content="Ephemeral message"),
                self.u1,
                db,
            )
            self.assertIsNotNone(new_msg["expires_at"])

            # Force expiration in DB and run purge_expired_messages
            msg_row = (await db.execute(select(Message).where(Message.id == new_msg["id"]))).scalar_one()
            msg_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
            await db.commit()

            purged = await purge_expired_messages(db)
            self.assertGreaterEqual(purged, 1)

            history = await message_history(self.conv_id, 1, 50, None, self.u1, db)
            ids = [m["id"] for m in history["items"]]
            self.assertIn(old_msg["id"], ids)
            self.assertNotIn(new_msg["id"], ids)

    async def test_6_scheduled_messages_single_delivery(self):
        async with AsyncSessionLocal() as db:
            future = datetime.now(timezone.utc) + timedelta(minutes=10)
            created = await create_scheduled_message(
                ScheduledMessageCreate(
                    conversation_id=self.conv_id,
                    content="Future hello",
                    scheduled_for=future,
                    timezone_name="Asia/Kolkata",
                ),
                self.u1,
                db,
            )
            updated = await update_scheduled_message(
                created["id"],
                ScheduledMessageUpdate(content="Edited future hello"),
                self.u1,
                db,
            )
            self.assertEqual(updated["content"], "Edited future hello")

            listed = await list_scheduled_messages(self.conv_id, "pending", self.u1, db)
            self.assertTrue(any(item["id"] == created["id"] for item in listed["items"]))

            # Make it due and dispatch twice — must send only once
            row = (await db.execute(select(ScheduledMessage).where(ScheduledMessage.id == created["id"]))).scalar_one()
            row.scheduled_for = datetime.now(timezone.utc) - timedelta(seconds=2)
            await db.commit()

            sent_first = await dispatch_due_scheduled_messages(db)
            sent_second = await dispatch_due_scheduled_messages(db)
            self.assertEqual(sent_first, 1)
            self.assertEqual(sent_second, 0)

            # Cancel test
            c2 = await create_scheduled_message(
                ScheduledMessageCreate(
                    conversation_id=self.conv_id,
                    content="To cancel",
                    scheduled_for=future,
                ),
                self.u1,
                db,
            )
            await delete_scheduled_message(c2["id"], self.u1, db)

    async def test_7_block_and_unblock_enforcement(self):
        async with AsyncSessionLocal() as db:
            await block_user(self.u2.id, self.u1, db)

            # Neither user can send messages while blocked
            with self.assertRaises(HTTPException) as ctx1:
                await send_message(MessageCreate(conversation_id=self.conv_id, content="Blocked?"), self.u2, db)
            self.assertEqual(ctx1.exception.status_code, 403)

            with self.assertRaises(HTTPException) as ctx2:
                await send_message(MessageCreate(conversation_id=self.conv_id, content="Blocked?"), self.u1, db)
            self.assertEqual(ctx2.exception.status_code, 403)

            # Unblock restores messaging
            await unblock_user(self.u2.id, self.u1, db)
            ok_msg = await send_message(MessageCreate(conversation_id=self.conv_id, content="Back again"), self.u2, db)
            self.assertEqual(ok_msg["content"], "Back again")


if __name__ == "__main__":
    unittest.main()
