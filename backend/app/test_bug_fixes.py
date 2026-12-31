import io
import uuid
import unittest

from fastapi import HTTPException
from sqlalchemy import delete
from starlette.datastructures import Headers, UploadFile

from app.config import settings
from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, User
from app.routers.attachments import download_attachment, store_attachment
from app.routers.conversations import (
    create_conversation,
    get_conversation,
    update_conversation_preferences,
)
from app.routers.decisions import cast_vote, close_proposal, create_proposal
from app.routers.groups import create_group
from app.routers.inbox import get_priority_inbox, override_message_category
from app.routers.messages import (
    forward_message,
    mark_conversation_read_all,
    message_history,
    save_message,
    send_message,
)
from app.routers.users import update_privacy_settings
from app.schemas import (
    ConversationCreate,
    ConversationPreferenceUpdate,
    ForwardMessageRequest,
    GroupCreate,
    MessageCategoryUpdate,
    MessageCreate,
    MessagePermissionPolicy,
    PrivacySettingsUpdate,
    ProposalCreate,
    VoteRequest,
)
from app.security import hash_password


class BugFixVerificationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        self.tag = uuid.uuid4().hex[:8]
        self.user_ids = []
        self.conv_ids = []

        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="User",
                last_name="Alpha",
                full_name="User Alpha",
                username=f"alpha_{self.tag}",
                email=f"alpha_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u2 = User(
                first_name="User",
                last_name="Beta",
                full_name="User Beta",
                username=f"beta_{self.tag}",
                email=f"beta_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u3 = User(
                first_name="User",
                last_name="Gamma",
                full_name="User Gamma",
                username=f"gamma_{self.tag}",
                email=f"gamma_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            db.add_all([self.u1, self.u2, self.u3])
            await db.commit()
            for u in (self.u1, self.u2, self.u3):
                await db.refresh(u)
                self.user_ids.append(u.id)

            conv = await create_conversation(ConversationCreate(participant_id=self.u2.id), self.u1, db)
            conv2 = await create_conversation(ConversationCreate(participant_id=self.u3.id), self.u2, db)
            self.conv_id = conv["id"]
            self.conv2_id = conv2["id"]
            self.conv_ids.extend([self.conv_id, self.conv2_id])

    async def asyncTearDown(self):
        async with AsyncSessionLocal() as db:
            if self.conv_ids:
                await db.execute(delete(Conversation).where(Conversation.id.in_(self.conv_ids)))
            if self.user_ids:
                await db.execute(delete(User).where(User.id.in_(self.user_ids)))
            await db.commit()

    async def test_1_permissions_on_attachment_and_persistence(self):
        async with AsyncSessionLocal() as db:
            # Persist restricted default message permissions in PostgreSQL
            await update_conversation_preferences(
                self.conv_id,
                ConversationPreferenceUpdate(
                    default_message_permissions={
                        "allow_forward": False,
                        "allow_save": False,
                        "allow_download": False,
                    }
                ),
                self.u1,
                db,
            )
            # Simulate logout/login reload by fetching conversation fresh
            reloaded = await get_conversation(self.conv_id, self.u1, db)
            self.assertEqual(
                reloaded["preferences"]["default_message_permissions"],
                {"allow_forward": False, "allow_save": False, "allow_download": False},
            )

            # Upload attachment with all 3 permissions disabled
            upload = UploadFile(
                file=io.BytesIO(b"restricted file content"),
                filename="restricted.txt",
                headers=Headers({"content-type": "text/plain"}),
            )
            res = await store_attachment(
                db,
                self.conv_id,
                upload,
                self.u1,
                permissions=MessagePermissionPolicy(allow_forward=False, allow_save=False, allow_download=False),
            )
            msg_id = res["message"]["id"]
            att_id = res["id"]

            # Recipient u2 is blocked from forwarding, saving, and downloading
            with self.assertRaises(HTTPException) as fwd_ctx:
                await forward_message(msg_id, ForwardMessageRequest(target_conversation_id=self.conv2_id), self.u2, db)
            self.assertEqual(fwd_ctx.exception.status_code, 403)

            with self.assertRaises(HTTPException) as save_ctx:
                await save_message(msg_id, self.u2, db)
            self.assertEqual(save_ctx.exception.status_code, 403)

            with self.assertRaises(HTTPException) as dl_ctx:
                await download_attachment(att_id, user=self.u2, db=db)
            self.assertEqual(dl_ctx.exception.status_code, 403)

    async def test_2_read_all_clears_unread_count(self):
        async with AsyncSessionLocal() as db:
            for i in range(3):
                await send_message(MessageCreate(conversation_id=self.conv_id, content=f"Msg {i+1}"), self.u1, db)

            before = await get_conversation(self.conv_id, self.u2, db)
            self.assertEqual(before["unread_count"], 3)

            # Opening conversation calls read-all -> unread_count becomes 0
            read_res = await mark_conversation_read_all(self.conv_id, self.u2, db)
            self.assertEqual(read_res["marked_count"], 3)

            after = await get_conversation(self.conv_id, self.u2, db)
            self.assertEqual(after["unread_count"], 0)

            # With read_receipts_enabled=False, read_by is still persisted so unread_count resets to 0
            # across logout/login (only the outgoing read receipt broadcast to the sender is suppressed).
            from sqlalchemy import select
            u2_fresh = (await db.execute(select(User).where(User.id == self.u2.id))).scalar_one()
            await update_privacy_settings(PrivacySettingsUpdate(read_receipts_enabled=False), u2_fresh, db)
            await send_message(MessageCreate(conversation_id=self.conv_id, content="Private receipt"), self.u1, db)
            persisted = await mark_conversation_read_all(self.conv_id, u2_fresh, db)
            self.assertEqual(persisted["marked_count"], 1)
            after_private = await get_conversation(self.conv_id, u2_fresh, db)
            self.assertEqual(after_private["unread_count"], 0)

            # System messages (e.g. missed call, timeline event, disappearing toggle) must NEVER inflate unread_count
            from app.models import Message
            db.add(Message(
                conversation_id=self.conv_id,
                sender_id=self.u1.id,
                message_type="system",
                content="Missed voice call from Sender.",
                read_by=[self.u1.id],
                delivered_to=[self.u1.id, self.u2.id],
            ))
            await db.commit()
            after_sys = await get_conversation(self.conv_id, u2_fresh, db)
            self.assertEqual(after_sys["unread_count"], 0)

    async def test_3_large_11mb_upload_and_100mb_limit(self):
        self.assertGreaterEqual(settings.max_upload_size, 100 * 1024 * 1024)
        async with AsyncSessionLocal() as db:
            payload = b"A" * (11 * 1024 * 1024)  # 11 MB valid UTF-8 text
            upload = UploadFile(
                file=io.BytesIO(payload),
                filename="large_11mb.txt",
                headers=Headers({"content-type": "text/plain"}),
            )
            res = await store_attachment(db, self.conv_id, upload, self.u1)
            self.assertEqual(res["file_size"], 11 * 1024 * 1024)

            dl = await download_attachment(res["id"], user=self.u2, db=db)
            self.assertEqual(dl.headers["X-Content-Type-Options"], "nosniff")

    async def test_4_inline_group_poll_card_and_voting(self):
        async with AsyncSessionLocal() as db:
            grp = await create_group(
                GroupCreate(group_name="Poll Group", member_ids=[self.u2.id, self.u3.id]),
                self.u1,
                db,
            )
            self.conv_ids.append(grp["id"])

            prop = await create_proposal(
                grp["id"],
                ProposalCreate(title="Team lunch?", options=["Pizza", "Biryani"], voting_mode="single"),
                self.u1,
                db,
            )
            # Poll must appear directly in the group chat message history
            hist = await message_history(grp["id"], 1, 50, None, self.u2, db)
            poll_msgs = [m for m in hist["items"] if m["message_type"] == "poll" and m["poll_id"] == prop["id"]]
            self.assertEqual(len(poll_msgs), 1)
            self.assertEqual(poll_msgs[0]["poll"]["title"], "Team lunch?")

            opt_pizza = prop["options"][0]["id"]
            await cast_vote(prop["id"], VoteRequest(option_ids=[opt_pizza]), self.u2, db)
            await cast_vote(prop["id"], VoteRequest(option_ids=[opt_pizza]), self.u3, db)
            closed = await close_proposal(prop["id"], self.u1, db)
            self.assertEqual(closed["decision_record"]["winning_label"], "Pizza")
            self.assertEqual(closed["decision_record"]["total_votes"], 2)

    async def test_5_priority_inbox_negation_and_all_categories(self):
        async with AsyncSessionLocal() as db:
            m_urgent = await send_message(MessageCreate(conversation_id=self.conv_id, content="URGENT server outage right now"), self.u1, db)
            m_neg = await send_message(MessageCreate(conversation_id=self.conv_id, content="Not urgent, please check whenever convenient"), self.u1, db)
            m_imp = await send_message(MessageCreate(conversation_id=self.conv_id, content="Approval required for the budget"), self.u1, db)
            m_work = await send_message(MessageCreate(conversation_id=self.conv_id, content="Client meeting presentation tomorrow"), self.u1, db)
            m_pers = await send_message(MessageCreate(conversation_id=self.conv_id, content="Family dinner this weekend"), self.u1, db)
            m_low = await send_message(MessageCreate(conversation_id=self.conv_id, content="Just an update, FYI"), self.u1, db)

            urgent_ids = {i["message_id"] for i in (await get_priority_inbox("urgent", 50, self.u2, db))["items"]}
            self.assertIn(m_urgent["id"], urgent_ids)
            self.assertNotIn(m_neg["id"], urgent_ids)

            low_ids = {i["message_id"] for i in (await get_priority_inbox("low", 50, self.u2, db))["items"]}
            self.assertIn(m_neg["id"], low_ids)
            self.assertIn(m_low["id"], low_ids)

            imp_ids = {i["message_id"] for i in (await get_priority_inbox("important", 50, self.u2, db))["items"]}
            self.assertIn(m_imp["id"], imp_ids)

            work_ids = {i["message_id"] for i in (await get_priority_inbox("work", 50, self.u2, db))["items"]}
            self.assertIn(m_work["id"], work_ids)

            pers_ids = {i["message_id"] for i in (await get_priority_inbox("personal", 50, self.u2, db))["items"]}
            self.assertIn(m_pers["id"], pers_ids)

            # Manual override persists
            await override_message_category(m_low["id"], MessageCategoryUpdate(category="urgent"), self.u2, db)
            urgent_after = {i["message_id"] for i in (await get_priority_inbox("urgent", 50, self.u2, db))["items"]}
            self.assertIn(m_low["id"], urgent_after)


if __name__ == "__main__":
    unittest.main()
