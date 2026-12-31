import unittest
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select

from app.background_tasks import expire_ringing_calls
from app.database import AsyncSessionLocal, connect_db
from app.models import CallRecord, Conversation, Message, Notification, RefreshToken, User
from app.routers.calls import CallStateUpdate, accept_call, end_call, start_call, update_call_state
from app.schemas import CallCreate
from app.security import create_refresh_token, rotate_refresh_token
from app.websocket_manager import ConnectionManager


class _FakeWS:
    def __init__(self):
        self.events = []

    async def accept(self):
        pass

    async def send_json(self, data):
        self.events.append(data)


class CallingAndAuthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        suffix = uuid.uuid4().hex[:8]
        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Poojitha",
                last_name="A",
                full_name="Poojitha A",
                username=f"poo_c_{suffix}",
                email=f"poo_c_{suffix}@example.com",
                email_verified=True,
                password_hash="hash",
            )
            self.u2 = User(
                first_name="Nikhil",
                last_name="B",
                full_name="Nikhil B",
                username=f"nik_c_{suffix}",
                email=f"nik_c_{suffix}@example.com",
                email_verified=True,
                password_hash="hash",
            )
            db.add_all([self.u1, self.u2])
            await db.flush()
            self.conv = Conversation(
                conversation_type="private",
                participants=sorted([self.u1.id, self.u2.id]),
                participant_key=":".join(sorted([self.u1.id, self.u2.id])),
                administrators=[],
                archived_by=[],
                hidden_by=[],
            )
            db.add(self.conv)
            await db.commit()
            await db.refresh(self.u1)
            await db.refresh(self.u2)
            await db.refresh(self.conv)

    async def test_1_global_multidevice_ws_delivery(self):
        mgr = ConnectionManager()
        ws_tab1 = _FakeWS()
        ws_tab2 = _FakeWS()
        # User B is connected to TWO DIFFERENT conversation rooms (not the caller's room)
        await mgr.connect("room-other-1", f"{self.u2.id}:1", self.u2.id, ws_tab1)
        await mgr.connect("room-other-2", f"{self.u2.id}:2", self.u2.id, ws_tab2)

        sent = await mgr.send_to_user_global(self.u2.id, {"event": "call.incoming", "data": {"call_id": "abc"}})
        self.assertEqual(sent, 2)
        self.assertEqual(ws_tab1.events[0]["event"], "call.incoming")
        self.assertEqual(ws_tab2.events[0]["event"], "call.incoming")

    async def test_2_missed_call_timeout_and_idempotency(self):
        async with AsyncSessionLocal() as db:
            u1 = (await db.execute(select(User).where(User.id == self.u1.id))).scalar_one()
            call = await start_call(self.conv.id, CallCreate(call_type="video"), user=u1, db=db)

            # Force call started_at past ringing timeout
            rec = (await db.execute(select(CallRecord).where(CallRecord.id == call["id"]))).scalar_one()
            rec.started_at = datetime.now(timezone.utc) - timedelta(seconds=120)
            await db.commit()

            first = await expire_ringing_calls(db)
            second = await expire_ringing_calls(db)
            self.assertEqual(first, 1)
            self.assertEqual(second, 0)

            rec_after = (await db.execute(select(CallRecord).where(CallRecord.id == call["id"]))).scalar_one()
            self.assertEqual(rec_after.status, "missed")

            missed_msgs = (
                await db.execute(
                    select(Message).where(
                        Message.conversation_id == self.conv.id,
                        Message.message_type == "system",
                        Message.content.like("Missed video call from %"),
                    )
                )
            ).scalars().all()
            self.assertEqual(len(missed_msgs), 1)

            notif_count = (
                await db.execute(
                    select(func.count(Notification.id)).where(
                        Notification.user_id == self.u2.id,
                        Notification.notification_type == "missed_call",
                    )
                )
            ).scalar()
            self.assertEqual(notif_count, 1)

    async def test_3_atomic_accept_prevents_duplicate_and_state_updates(self):
        async with AsyncSessionLocal() as db:
            u1 = (await db.execute(select(User).where(User.id == self.u1.id))).scalar_one()
            u2 = (await db.execute(select(User).where(User.id == self.u2.id))).scalar_one()

            call = await start_call(self.conv.id, CallCreate(call_type="voice"), user=u1, db=db)
            accepted = await accept_call(call["id"], user=u2, db=db)
            self.assertEqual(accepted["status"], "accepted")

            # Second device trying to accept the same call must get 409
            with self.assertRaises(HTTPException) as ctx:
                await accept_call(call["id"], user=u2, db=db)
            self.assertEqual(ctx.exception.status_code, 409)

            conn = await update_call_state(call["id"], CallStateUpdate(status="connected"), user=u1, db=db)
            self.assertEqual(conn["status"], "connected")

            ended = await end_call(call["id"], user=u2, db=db)
            self.assertEqual(ended["status"], "ended")

    async def test_4_refresh_token_rotation_and_reuse_detection(self):
        async with AsyncSessionLocal() as db:
            t1 = await create_refresh_token(db, self.u1.id, user_agent="MacBook", ip_address="127.0.0.1")
            access2, t2, _ = await rotate_refresh_token(db, t1, user_agent="MacBook", ip_address="127.0.0.1")
            self.assertTrue(access2)
            self.assertNotEqual(t1, t2)

            # Reusing already-rotated token t1 must fail with 401 and revoke the family (including t2)
            with self.assertRaises(HTTPException) as ctx:
                await rotate_refresh_token(db, t1, user_agent="Attacker", ip_address="10.0.0.9")
            self.assertEqual(ctx.exception.status_code, 401)

            with self.assertRaises(HTTPException) as ctx2:
                await rotate_refresh_token(db, t2, user_agent="MacBook", ip_address="127.0.0.1")
            self.assertEqual(ctx2.exception.status_code, 401)

            active_remaining = (
                await db.execute(
                    select(func.count(RefreshToken.id)).where(
                        RefreshToken.user_id == self.u1.id,
                        RefreshToken.revoked_at.is_(None),
                    )
                )
            ).scalar()
            self.assertEqual(active_remaining, 0)
