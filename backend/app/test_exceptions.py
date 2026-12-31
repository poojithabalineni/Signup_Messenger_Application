import io
import json
import smtplib
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from jose import jwt
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from starlette.datastructures import Headers, UploadFile

from app.background_tasks import dispatch_due_scheduled_messages
from app.config import settings
from app.database import AsyncSessionLocal, connect_db
from app.email_service import send_email
from app.exceptions import (
    DatabaseUnavailableError,
    EmailDeliveryError,
)
from app.exceptions.exception_handlers import (
    app_exception_handler,
    database_unavailable_handler,
    integrity_error_handler,
    sqlalchemy_error_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.main import app
from app.models import Conversation, EmailOTP, ScheduledMessage, User
from app.routers.attachments import download_attachment, store_attachment
from app.routers.auth import issue_ws_ticket, list_sessions, login, refresh, register, revoke_session, verify_otp
from app.routers.conversations import get_conversation
from app.routers.messages import create_message
from app.routers.users import get_user
from app.schemas import LoginRequest, MessageCreate, RefreshRequest, RegisterRequest, VerifyOTPRequest
from app.security import get_current_user, hash_password
from app.websocket_manager import ConnectionManager


def _fake_request(method: str = "GET", path: str = "/test"):
    return SimpleNamespace(method=method, url=SimpleNamespace(path=path))


class ExceptionHandlerUnitTests(unittest.IsolatedAsyncioTestCase):
    async def test_18_database_unavailable_returns_503(self):
        exc = OperationalError("SELECT 1", {}, Exception("connection refused"))
        res = await database_unavailable_handler(_fake_request(), exc)
        body = json.loads(res.body)
        self.assertEqual(res.status_code, 503)
        self.assertEqual(body["detail"]["code"], "DATABASE_UNAVAILABLE")

    async def test_19_database_transaction_integrity_and_generic_errors(self):
        orig = SimpleNamespace(pgcode="23505")
        res_dup = await integrity_error_handler(_fake_request("POST", "/api/auth/register"), IntegrityError("INSERT", {}, orig))
        body_dup = json.loads(res_dup.body)
        self.assertEqual(res_dup.status_code, 409)
        self.assertEqual(body_dup["detail"]["code"], "DUPLICATE_RECORD")
        self.assertNotIn("INSERT", res_dup.body.decode())

        res_err = await sqlalchemy_error_handler(_fake_request(), SQLAlchemyError("internal sql failure"))
        body_err = json.loads(res_err.body)
        self.assertEqual(res_err.status_code, 500)
        self.assertEqual(body_err["detail"]["code"], "DATABASE_ERROR")
        self.assertNotIn("internal sql failure", res_err.body.decode())

        res_custom = await app_exception_handler(_fake_request(), DatabaseUnavailableError())
        self.assertEqual(res_custom.status_code, 503)

    async def test_22_unexpected_internal_error_hides_stack_trace(self):
        res = await unhandled_exception_handler(_fake_request(), RuntimeError("secret internal stack detail"))
        body = json.loads(res.body)
        self.assertEqual(res.status_code, 500)
        self.assertEqual(body["detail"]["code"], "INTERNAL_SERVER_ERROR")
        self.assertNotIn("secret internal stack detail", res.body.decode())
        self.assertIn(Exception, app.exception_handlers)

    async def test_01_and_11_pydantic_validation_errors(self):
        # 1. Invalid registration input
        exc = RequestValidationError(
            [{"loc": ("body", "email"), "msg": "value is not a valid email address", "type": "value_error"}]
        )
        res = await validation_exception_handler(_fake_request("POST", "/api/auth/register"), exc)
        body = json.loads(res.body)
        self.assertEqual(res.status_code, 422)
        self.assertEqual(body["detail"]["code"], "VALIDATION_ERROR")

        # 11. Invalid message payload
        with self.assertRaises(ValidationError):
            MessageCreate(conversation_id="abc", message_type="invalid")


class ExceptionHandlingIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        self.tag = uuid.uuid4().hex[:8]
        self.user_ids = []
        self.conv_ids = []
        self.otp_emails = []

        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Ex",
                last_name="One",
                full_name="Ex One",
                username=f"ex1_{self.tag}",
                email=f"ex1_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u2 = User(
                first_name="Ex",
                last_name="Two",
                full_name="Ex Two",
                username=f"ex2_{self.tag}",
                email=f"ex2_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u3 = User(
                first_name="Ex",
                last_name="Three",
                full_name="Ex Three",
                username=f"ex3_{self.tag}",
                email=f"ex3_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            db.add_all([self.u1, self.u2, self.u3])
            await db.commit()
            for u in (self.u1, self.u2, self.u3):
                await db.refresh(u)
                self.user_ids.append(u.id)

            conv = Conversation(
                conversation_type="private",
                participants=sorted([self.u1.id, self.u2.id]),
                participant_key=":".join(sorted([self.u1.id, self.u2.id])),
                administrators=[],
                archived_by=[],
                hidden_by=[],
            )
            db.add(conv)
            await db.commit()
            await db.refresh(conv)
            self.conv_id = conv.id
            self.conv_ids.append(conv.id)

    async def asyncTearDown(self):
        async with AsyncSessionLocal() as db:
            if self.conv_ids:
                await db.execute(delete(Conversation).where(Conversation.id.in_(self.conv_ids)))
            if self.user_ids:
                await db.execute(delete(User).where(User.id.in_(self.user_ids)))
            if self.otp_emails:
                await db.execute(delete(EmailOTP).where(EmailOTP.email.in_(self.otp_emails)))
            await db.commit()

    async def test_02_duplicate_registration(self):
        async with AsyncSessionLocal() as db:
            payload = RegisterRequest(
                first_name="Dup",
                last_name="User",
                username=self.u1.username,
                email=self.u1.email,
                password="StrongPass1!",
                confirm_password="StrongPass1!",
                security_question="Pet name?",
                security_answer="Buddy",
            )
            with self.assertRaises(HTTPException) as ctx:
                await register(payload, db)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.detail["code"], "DUPLICATE_EMAIL")

    async def test_03_invalid_login_credentials(self):
        fake_req = SimpleNamespace(headers={}, client=SimpleNamespace(host=f"10.1.0.{uuid.uuid4().int % 200}"))
        async with AsyncSessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                await login(LoginRequest(email_or_username=self.u1.email, password="WrongPassword!"), fake_req, db)
            self.assertEqual(ctx.exception.status_code, 401)
            self.assertEqual(ctx.exception.detail["code"], "INVALID_CREDENTIALS")

    async def test_04_and_05_expired_and_invalid_jwt(self):
        expired_token = jwt.encode(
            {"sub": self.u1.id, "exp": datetime.now(timezone.utc) - timedelta(minutes=5), "type": "access"},
            settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        )
        async with AsyncSessionLocal() as db:
            with self.assertRaises(HTTPException) as exp_ctx:
                await get_current_user(SimpleNamespace(credentials=expired_token), db)
            self.assertEqual(exp_ctx.exception.status_code, 401)
            self.assertEqual(exp_ctx.exception.detail["code"], "TOKEN_EXPIRED")

            with self.assertRaises(HTTPException) as inv_ctx:
                await get_current_user(SimpleNamespace(credentials="not.a.jwt"), db)
            self.assertEqual(inv_ctx.exception.status_code, 401)
            self.assertEqual(inv_ctx.exception.detail["code"], "INVALID_TOKEN")

    async def test_06_and_07_invalid_and_expired_otp(self):
        otp_email = f"otp_{self.tag}@example.com"
        self.otp_emails.append(otp_email)
        now = datetime.now(timezone.utc)
        async with AsyncSessionLocal() as db:
            otp_row = EmailOTP(
                email=otp_email,
                otp_hash="wronghash",
                expires_at=now + timedelta(minutes=5),
                attempts=0,
                created_at=now,
            )
            db.add(otp_row)
            await db.commit()

            with self.assertRaises(HTTPException) as inv_ctx:
                await verify_otp(VerifyOTPRequest(email=otp_email, otp="123456"), db)
            self.assertEqual(inv_ctx.exception.status_code, 400)
            self.assertEqual(inv_ctx.exception.detail["code"], "INVALID_OTP")

            otp_row.expires_at = now - timedelta(seconds=5)
            await db.commit()
            with self.assertRaises(HTTPException) as exp_ctx:
                await verify_otp(VerifyOTPRequest(email=otp_email, otp="123456"), db)
            self.assertEqual(exp_ctx.exception.status_code, 400)
            self.assertEqual(exp_ctx.exception.detail["code"], "OTP_EXPIRED")

    async def test_08_09_10_missing_user_missing_conv_and_unauthorized_conv(self):
        async with AsyncSessionLocal() as db:
            with self.assertRaises(HTTPException) as u_ctx:
                await get_user(str(uuid.uuid4()), self.u1, db)
            self.assertEqual(u_ctx.exception.status_code, 404)

            with self.assertRaises(HTTPException) as c_ctx:
                await get_conversation(str(uuid.uuid4()), self.u1, db)
            self.assertEqual(c_ctx.exception.status_code, 403)

            with self.assertRaises(HTTPException) as unauth_ctx:
                await get_conversation(self.conv_id, self.u3, db)
            self.assertEqual(unauth_ctx.exception.status_code, 403)

    async def test_12_13_14_15_attachment_failures(self):
        async with AsyncSessionLocal() as db:
            # 12. Invalid extension
            bad_ext = UploadFile(file=io.BytesIO(b"123"), filename="bad.exe", headers=Headers({"content-type": "application/octet-stream"}))
            with self.assertRaises(HTTPException) as ctx12:
                await store_attachment(db, self.conv_id, bad_ext, self.u1)
            self.assertEqual(ctx12.exception.status_code, 400)

            # 13. Empty file
            empty = UploadFile(file=io.BytesIO(b""), filename="empty.txt", headers=Headers({"content-type": "text/plain"}))
            with self.assertRaises(HTTPException) as ctx13:
                await store_attachment(db, self.conv_id, empty, self.u1)
            self.assertEqual(ctx13.exception.status_code, 400)
            self.assertEqual(ctx13.exception.detail["code"], "EMPTY_FILE")

            # 14. Oversized upload
            with patch.object(settings, "max_upload_size", 5):
                big = UploadFile(file=io.BytesIO(b"1234567890"), filename="big.txt", headers=Headers({"content-type": "text/plain"}))
                with self.assertRaises(HTTPException) as ctx14:
                    await store_attachment(db, self.conv_id, big, self.u1)
                self.assertEqual(ctx14.exception.status_code, 413)

            # 15. Missing stored file on disk
            valid = UploadFile(file=io.BytesIO(b"hello"), filename="hi.txt", headers=Headers({"content-type": "text/plain"}))
            saved = await store_attachment(db, self.conv_id, valid, self.u1)
            from app.models import Attachment
            from sqlalchemy import select
            att = (await db.execute(select(Attachment).where(Attachment.id == saved["id"]))).scalar_one()
            (settings.upload_dir.resolve() / att.stored_filename).unlink(missing_ok=True)
            with self.assertRaises(HTTPException) as ctx15:
                await download_attachment(saved["id"], self.u1, db)
            self.assertEqual(ctx15.exception.status_code, 404)

    async def test_16_and_17_smtp_auth_and_connection_failures(self):
        with (
            patch.object(settings, "smtp_host", "smtp.example.com"),
            patch.object(settings, "smtp_from_email", "noreply@example.com"),
        ):
            with patch("app.email_service._send_smtp_email_sync", side_effect=smtplib.SMTPAuthenticationError(535, b"Auth failed")):
                with self.assertRaises(EmailDeliveryError) as auth_ctx:
                    await send_email("user@example.com", "Test", "hi", "<p>hi</p>")
                self.assertEqual(auth_ctx.exception.status_code, 502)
                self.assertNotIn("535", auth_ctx.exception.message)

            with patch("app.email_service._send_smtp_email_sync", side_effect=smtplib.SMTPConnectError(421, b"Connect failed")):
                with self.assertRaises(EmailDeliveryError) as conn_ctx:
                    await send_email("user@example.com", "Test", "hi", "<p>hi</p>")
                self.assertEqual(conn_ctx.exception.status_code, 503)

    async def test_20_websocket_disconnect_cleanup(self):
        mgr = ConnectionManager()
        dead_ws = MagicMock()
        dead_ws.accept = AsyncMock()
        dead_ws.send_json = AsyncMock(side_effect=RuntimeError("WebSocket is closed"))
        await mgr.connect(self.conv_id, "sock-1", self.u1.id, dead_ws)
        self.assertTrue(mgr.is_user_connected(self.u1.id))
        await mgr.broadcast(self.conv_id, {"event": "ping", "data": {}})
        self.assertFalse(mgr.is_user_connected(self.u1.id))

    async def test_21_background_task_failure_isolation(self):
        async with AsyncSessionLocal() as db:
            sched = ScheduledMessage(
                conversation_id=self.conv_id,
                sender_id=self.u1.id,
                content="Will fail",
                scheduled_for=datetime.now(timezone.utc) - timedelta(seconds=5),
                timezone_name="Asia/Kolkata",
                status="pending",
            )
            db.add(sched)
            await db.commit()
            await db.refresh(sched)

            with patch("app.background_tasks.create_message", side_effect=HTTPException(status_code=403, detail={"message": "Blocked"})):
                sent = await dispatch_due_scheduled_messages(db)
            self.assertEqual(sent, 0)
            await db.refresh(sched)
            self.assertEqual(sched.status, "failed")

    async def test_23_refresh_rotation_reuse_detection_and_sessions(self):
        fake_req = SimpleNamespace(headers={"user-agent": "UnitTestBrowser/1.0"}, client=SimpleNamespace(host="127.0.0.1"))
        async with AsyncSessionLocal() as db:
            auth_res = await login(LoginRequest(email_or_username=self.u1.email, password="StrongPass1!"), fake_req, db)
            r1 = auth_res["refresh_token"]

            # Rotate r1 -> r2
            rot = await refresh(RefreshRequest(refresh_token=r1), fake_req, db)
            r2 = rot["refresh_token"]
            self.assertNotEqual(r1, r2)

            # Active session is listed
            sessions = await list_sessions(self.u1, db)
            self.assertGreaterEqual(len(sessions["items"]), 1)

            # Reusing old r1 must fail with TOKEN_REUSE_DETECTED and revoke r2 too
            with self.assertRaises(HTTPException) as reuse_ctx:
                await refresh(RefreshRequest(refresh_token=r1), fake_req, db)
            self.assertEqual(reuse_ctx.exception.status_code, 401)
            self.assertEqual(reuse_ctx.exception.detail["code"], "TOKEN_REUSE_DETECTED")

            with self.assertRaises(HTTPException) as revoked_ctx:
                await refresh(RefreshRequest(refresh_token=r2), fake_req, db)
            self.assertEqual(revoked_ctx.exception.status_code, 401)

    async def test_24_ws_ticket_idempotency_and_storage_quota(self):
        async with AsyncSessionLocal() as db:
            # Single-use WS ticket for participant works; non-participant is forbidden
            ticket_res = await issue_ws_ticket(self.conv_id, self.u1, db)
            self.assertIn("ticket", ticket_res)
            with self.assertRaises(HTTPException) as ws_unauth:
                await issue_ws_ticket(self.conv_id, self.u3, db)
            self.assertEqual(ws_unauth.exception.status_code, 403)

            # Idempotent message creation with same client_message_id
            conv = (await db.execute(select(Conversation).where(Conversation.id == self.conv_id))).scalar_one()
            cid = f"idem-{uuid.uuid4().hex}"
            m1 = await create_message(db, conv, self.u1, "Hello once", client_message_id=cid)
            m2 = await create_message(db, conv, self.u1, "Hello once", client_message_id=cid)
            self.assertEqual(m1["id"], m2["id"])

            # Storage quota exceeded rejection
            with patch.object(settings, "user_storage_quota_bytes", 2):
                over = UploadFile(file=io.BytesIO(b"12345"), filename="over.txt", headers=Headers({"content-type": "text/plain"}))
                with self.assertRaises(HTTPException) as q_ctx:
                    await store_attachment(db, self.conv_id, over, self.u1)
                self.assertEqual(q_ctx.exception.status_code, 413)
                self.assertEqual(q_ctx.exception.detail["code"], "STORAGE_QUOTA_EXCEEDED")


if __name__ == "__main__":
    unittest.main()
