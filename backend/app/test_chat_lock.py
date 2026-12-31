import unittest
import uuid
from fastapi import HTTPException
from sqlalchemy import select

from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, ConversationPreference, Message, User
from app.routers.conversations import (
    ChatLockRequest,
    ChatUnlockRequest,
    conversation_response,
    lock_conversation,
    unlock_conversation,
)


class ChatLockTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        suffix = uuid.uuid4().hex[:8]
        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Lock",
                last_name="A",
                full_name="Lock A",
                username=f"lock_a_{suffix}",
                email=f"lock_a_{suffix}@example.com",
                email_verified=True,
                password_hash="hash",
            )
            self.u2 = User(
                first_name="Lock",
                last_name="B",
                full_name="Lock B",
                username=f"lock_b_{suffix}",
                email=f"lock_b_{suffix}@example.com",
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
            await db.flush()
            self.msg = Message(
                conversation_id=self.conv.id,
                sender_id=self.u2.id,
                message_type="text",
                content="Top secret message",
                read_by=[self.u2.id],
                delivered_to=[self.u1.id, self.u2.id],
            )
            db.add(self.msg)
            await db.commit()

    async def test_lock_masks_preview_hashes_pin_and_unlocks(self):
        async with AsyncSessionLocal() as db:
            u1 = (await db.execute(select(User).where(User.id == self.u1.id))).scalar_one()
            u2 = (await db.execute(select(User).where(User.id == self.u2.id))).scalar_one()
            conv = (await db.execute(select(Conversation).where(Conversation.id == self.conv.id))).scalar_one()

            # Lock conversation for u1 with PIN 4829
            res = await lock_conversation(conv.id, ChatLockRequest(pin="4829"), user=u1, db=db)
            self.assertTrue(res["is_locked"])

            # Verify PIN is stored hashed, never plaintext
            pref = (
                await db.execute(
                    select(ConversationPreference).where(
                        ConversationPreference.user_id == u1.id,
                        ConversationPreference.conversation_id == conv.id,
                    )
                )
            ).scalar_one()
            self.assertIsNotNone(pref.lock_pin_hash)
            self.assertNotEqual(pref.lock_pin_hash, "4829")

            # u1 sees masked preview; u2 is unaffected
            u1_view = await conversation_response(db, conv, u1.id)
            u2_view = await conversation_response(db, conv, u2.id)
            self.assertTrue(u1_view["is_locked"])
            self.assertEqual(u1_view["latest_message"]["content"], "Locked chat")
            self.assertFalse(u2_view["is_locked"])
            self.assertEqual(u2_view["latest_message"]["content"], "Top secret message")

            # Wrong PIN -> 403
            with self.assertRaises(HTTPException) as ctx:
                await unlock_conversation(conv.id, ChatUnlockRequest(pin="0000"), user=u1, db=db)
            self.assertEqual(ctx.exception.status_code, 403)

            # Correct PIN unlocks without removing lock
            unlocked = await unlock_conversation(conv.id, ChatUnlockRequest(pin="4829"), user=u1, db=db)
            self.assertTrue(unlocked["unlocked"])
            self.assertTrue(unlocked["is_locked"])

            # Remove lock with correct PIN
            removed = await unlock_conversation(
                conv.id, ChatUnlockRequest(pin="4829", remove_lock=True), user=u1, db=db
            )
            self.assertFalse(removed["is_locked"])
