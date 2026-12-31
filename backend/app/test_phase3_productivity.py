import uuid
from datetime import datetime, timezone
import unittest

from fastapi import HTTPException
from sqlalchemy import delete

from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, User
from app.routers.conversations import create_conversation
from app.routers.inbox import get_priority_inbox, override_message_category, update_inbox_settings
from app.routers.messages import send_message, sync_offline_messages
from app.routers.timeline import create_timeline_event, delete_timeline_event, list_timeline_events, update_timeline_event
from app.schemas import (
    ConversationCreate,
    InboxSettingsUpdate,
    MessageCategoryUpdate,
    MessageCreate,
    OfflineSyncMessageItem,
    OfflineSyncRequest,
    TimelineEventCreate,
    TimelineEventUpdate,
)
from app.security import hash_password


class Phase3ProductivityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        self.tag = uuid.uuid4().hex[:8]
        self.user_ids = []
        self.conv_ids = []

        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Prod",
                last_name="One",
                full_name="Prod One",
                username=f"prod1_{self.tag}",
                email=f"prod1_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u2 = User(
                first_name="Prod",
                last_name="Two",
                full_name="Prod Two",
                username=f"prod2_{self.tag}",
                email=f"prod2_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u3 = User(
                first_name="Prod",
                last_name="Outsider",
                full_name="Prod Outsider",
                username=f"prod3_{self.tag}",
                email=f"prod3_{self.tag}@example.com",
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

    async def test_col04_priority_inbox_rules_and_override(self):
        async with AsyncSessionLocal() as db:
            m1 = await send_message(MessageCreate(conversation_id=self.conv_id, content="URGENT server outage"), self.u2, db)
            m2 = await send_message(MessageCreate(conversation_id=self.conv_id, content="casual coffee later"), self.u2, db)

            urgent = await get_priority_inbox("urgent", 50, self.u1, db)
            self.assertTrue(any(i["message_id"] == m1["id"] for i in urgent["items"]))
            self.assertFalse(any(i["message_id"] == m2["id"] for i in urgent["items"]))

            # User override
            await override_message_category(m2["id"], MessageCategoryUpdate(category="important"), self.u1, db)
            imp = await get_priority_inbox("important", 50, self.u1, db)
            self.assertTrue(any(i["message_id"] == m2["id"] and i["is_user_override"] for i in imp["items"]))

            # Disable classification falls back to neutral
            await update_inbox_settings(InboxSettingsUpdate(classification_enabled=False), self.u1, db)
            after_disable = await get_priority_inbox("urgent", 50, self.u1, db)
            self.assertFalse(any(i["message_id"] == m1["id"] for i in after_disable["items"]))

    async def test_col05_offline_sync_idempotency_and_auth(self):
        async with AsyncSessionLocal() as db:
            cid = f"offline-{uuid.uuid4().hex}"
            req = OfflineSyncRequest(
                messages=[
                    OfflineSyncMessageItem(client_message_id=cid, conversation_id=self.conv_id, content="Synced once"),
                ]
            )
            r1 = await sync_offline_messages(req, self.u1, db)
            r2 = await sync_offline_messages(req, self.u1, db)
            self.assertEqual(r1["items"][0]["status"], "synced")
            self.assertEqual(r2["items"][0]["status"], "synced")
            self.assertEqual(r1["items"][0]["message"]["id"], r2["items"][0]["message"]["id"])

            # Unauthorized user fails sync cleanly per item
            r_unauth = await sync_offline_messages(req, self.u3, db)
            self.assertEqual(r_unauth["items"][0]["status"], "failed")

    async def test_col06_conversation_timeline_events(self):
        async with AsyncSessionLocal() as db:
            msg = await send_message(MessageCreate(conversation_id=self.conv_id, content="Launch on Friday"), self.u1, db)
            evt = await create_timeline_event(
                self.conv_id,
                TimelineEventCreate(
                    event_type="milestone",
                    title="Launch Day",
                    description="Public release",
                    event_at=datetime.now(timezone.utc),
                    source_message_id=msg["id"],
                ),
                self.u1,
                db,
            )
            self.assertEqual(evt["source_message_id"], msg["id"])

            # Non-member cannot access timeline
            with self.assertRaises(HTTPException) as ctx:
                await list_timeline_events(self.conv_id, None, 50, self.u3, db)
            self.assertEqual(ctx.exception.status_code, 403)

            updated = await update_timeline_event(evt["id"], TimelineEventUpdate(title="Updated Launch"), self.u2, db)
            self.assertEqual(updated["title"], "Updated Launch")

            await delete_timeline_event(evt["id"], self.u1, db)
            empty = await list_timeline_events(self.conv_id, None, 50, self.u1, db)
            self.assertEqual(len(empty["items"]), 0)


if __name__ == "__main__":
    unittest.main()
