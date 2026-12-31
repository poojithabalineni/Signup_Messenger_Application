import io
import uuid
from datetime import datetime, timedelta, timezone
import unittest

from fastapi import HTTPException
from sqlalchemy import delete, select
from starlette.datastructures import Headers, UploadFile

from app.background_tasks import process_overdue_check_ins
from app.database import AsyncSessionLocal, connect_db
from app.models import CheckIn, Conversation, User
from app.routers.attachments import get_voice_transcript, retry_voice_transcription, store_attachment
from app.routers.conversations import create_conversation
from app.routers.safety import acknowledge_check_in, cancel_check_in, create_check_in
from app.schemas import CheckInCreate, ConversationCreate
from app.security import hash_password


class Phase6And7Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        self.tag = uuid.uuid4().hex[:8]
        self.user_ids = []
        self.conv_ids = []

        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Safe",
                last_name="One",
                full_name="Safe One",
                username=f"safe1_{self.tag}",
                email=f"safe1_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u2 = User(
                first_name="Safe",
                last_name="Two",
                full_name="Safe Two",
                username=f"safe2_{self.tag}",
                email=f"safe2_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u3 = User(
                first_name="Safe",
                last_name="Outsider",
                full_name="Safe Outsider",
                username=f"safe3_{self.tag}",
                email=f"safe3_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            db.add_all([self.u1, self.u2, self.u3])
            await db.commit()
            for u in (self.u1, self.u2, self.u3):
                await db.refresh(u)
                self.user_ids.append(u.id)

            conv = await create_conversation(ConversationCreate(participant_id=self.u2.id), self.u1, db)
            self.conv_id = conv["id"]
            self.conv_ids.append(self.conv_id)

    async def asyncTearDown(self):
        async with AsyncSessionLocal() as db:
            if self.conv_ids:
                await db.execute(delete(Conversation).where(Conversation.id.in_(self.conv_ids)))
            if self.user_ids:
                await db.execute(delete(User).where(User.id.in_(self.user_ids)))
            await db.commit()

    async def test_voice01_transcript_permissions_and_provider_state(self):
        async with AsyncSessionLocal() as db:
            webm_bytes = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
            up = UploadFile(file=io.BytesIO(webm_bytes), filename="note.webm", headers=Headers({"content-type": "audio/webm"}))
            att = await store_attachment(db, self.conv_id, up, self.u1, is_voice=True, duration_seconds=2.5)

            # Participant sees honest provider_unconfigured status
            tr = await get_voice_transcript(att["id"], self.u2, db)
            self.assertEqual(tr["status"], "provider_unconfigured")

            # Retry creates/updates record idempotently
            r1 = await retry_voice_transcription(att["id"], self.u2, db)
            r2 = await retry_voice_transcription(att["id"], self.u1, db)
            self.assertEqual(r1["attachment_id"], r2["attachment_id"])

            # Non-participant is forbidden
            with self.assertRaises(HTTPException) as ctx:
                await get_voice_transcript(att["id"], self.u3, db)
            self.assertEqual(ctx.exception.status_code, 403)

    async def test_safe01_check_in_lifecycle_and_idempotent_escalation(self):
        async with AsyncSessionLocal() as db:
            future = datetime.now(timezone.utc) + timedelta(hours=1)
            ci = await create_check_in(
                CheckInCreate(
                    title="Evening commute",
                    note="Let me know if delayed",
                    deadline_at=future,
                    recipient_ids=[self.u2.id],
                    location_enabled=True,
                    location_expires_minutes=60,
                ),
                self.u1,
                db,
            )
            self.assertEqual(ci["status"], "active")
            self.assertEqual(len(ci["location_grants"]), 1)

            # Non-creator cannot acknowledge or cancel
            with self.assertRaises(HTTPException) as ctx:
                await acknowledge_check_in(ci["id"], self.u2, db)
            self.assertEqual(ctx.exception.status_code, 403)

            # Overdue check-in notifies each recipient at most once
            row = (await db.execute(select(CheckIn).where(CheckIn.id == ci["id"]))).scalar_one()
            row.deadline_at = datetime.now(timezone.utc) - timedelta(seconds=5)
            await db.commit()

            n1 = await process_overdue_check_ins(db)
            n2 = await process_overdue_check_ins(db)
            self.assertEqual(n1, 1)
            self.assertEqual(n2, 0)

            # Cancel revokes location grant automatically
            cancelled = await cancel_check_in(ci["id"], self.u1, db)
            self.assertEqual(cancelled["status"], "cancelled")
            self.assertIsNotNone(cancelled["location_grants"][0]["revoked_at"])


if __name__ == "__main__":
    unittest.main()
