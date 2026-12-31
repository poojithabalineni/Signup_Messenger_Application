import unittest
import uuid

from sqlalchemy import select

from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, ConversationPreference, Message, User, UserReport
from app.routers.calls import CallCreate, start_call
from app.routers.conversations import (
    FavouriteRequest,
    MuteRequest,
    ReportRequest,
    clear_conversation,
    favourite_conversation,
    mute_conversation,
    report_conversation,
)


class SwipeActionsAndGroupCallTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_group_call_and_swipe_actions_persistence(self):
        async with AsyncSessionLocal() as db:
            u1 = await self._make_user(db, "G1")
            u2 = await self._make_user(db, "G2")
            u3 = await self._make_user(db, "G3")

            conv = Conversation(
                conversation_type="group",
                group_name="Test Call Group",
                participants=[u1.id, u2.id, u3.id],
            )
            db.add(conv)
            await db.commit()
            await db.refresh(conv)

            # 1. Group voice call initiation succeeds and reports participant_count=3
            call_data = await start_call(conv.id, CallCreate(call_type="voice"), user=u1, db=db)
            self.assertTrue(call_data["is_group"])
            self.assertEqual(call_data["participant_count"], 3)

            # 2. Mute / Unmute persistence
            m1 = await mute_conversation(conv.id, MuteRequest(muted=True, duration_hours=8), user=u1, db=db)
            self.assertTrue(m1["is_muted"])
            self.assertIsNotNone(m1["muted_until"])
            m2 = await mute_conversation(conv.id, MuteRequest(muted=False, duration_hours=0), user=u1, db=db)
            self.assertFalse(m2["is_muted"])

            # 3. Favourite persistence (scoped to u1 only)
            f1 = await favourite_conversation(conv.id, FavouriteRequest(is_favourite=True), user=u1, db=db)
            self.assertTrue(f1["is_favourite"])
            u2_pref = (
                await db.execute(
                    select(ConversationPreference).where(
                        ConversationPreference.user_id == u2.id,
                        ConversationPreference.conversation_id == conv.id,
                    )
                )
            ).scalar_one_or_none()
            self.assertIsNone(u2_pref)

            # 4. Clear chat hides message for u1 only, preserving it for u2
            msg = Message(conversation_id=conv.id, sender_id=u2.id, message_type="text", content="Keep for u2")
            db.add(msg)
            await db.commit()
            await db.refresh(msg)
            cleared = await clear_conversation(conv.id, user=u1, db=db)
            self.assertTrue(cleared["cleared"])
            await db.refresh(msg)
            self.assertIn(u1.id, msg.deleted_for_user_ids or [])
            self.assertNotIn(u2.id, msg.deleted_for_user_ids or [])

            # 5. Report persists securely in user_reports
            rep = await report_conversation(conv.id, ReportRequest(reason="Spam", details="Repeated spam"), user=u1, db=db)
            self.assertEqual(rep["status"], "submitted")
            saved = (await db.execute(select(UserReport).where(UserReport.id == rep["id"]))).scalar_one()
            self.assertEqual(saved.reason, "Spam")
