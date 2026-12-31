import uuid
import unittest

from fastapi import HTTPException
from sqlalchemy import delete

from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, User
from app.routers.ai import (
    assistant_query,
    conversation_catch_up,
    rewrite_draft,
    semantic_search,
    smart_replies,
    update_ai_settings,
)
from app.routers.conversations import create_conversation
from app.routers.messages import send_message
from app.routers.tasks import create_task, delete_task, list_tasks, update_task
from app.schemas import (
    AISettingsUpdate,
    AssistantQueryRequest,
    ConversationCreate,
    MessageCreate,
    RewriteRequest,
    SemanticSearchRequest,
    SmartReplyRequest,
    TaskCreate,
    TaskUpdate,
)
from app.security import hash_password


class Phase4And5AITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        self.tag = uuid.uuid4().hex[:8]
        self.user_ids = []
        self.conv_ids = []

        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Ai",
                last_name="One",
                full_name="Ai One",
                username=f"ai1_{self.tag}",
                email=f"ai1_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u2 = User(
                first_name="Ai",
                last_name="Two",
                full_name="Ai Two",
                username=f"ai2_{self.tag}",
                email=f"ai2_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u3 = User(
                first_name="Ai",
                last_name="Outsider",
                full_name="Ai Outsider",
                username=f"ai3_{self.tag}",
                email=f"ai3_{self.tag}@example.com",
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

    async def test_ai01_semantic_recall_respects_authorization(self):
        async with AsyncSessionLocal() as db:
            m = await send_message(MessageCreate(conversation_id=self.conv_id, content="PostgreSQL migration schedule confirmed"), self.u1, db)
            res = await semantic_search(SemanticSearchRequest(query="PostgreSQL migration"), self.u2, db)
            self.assertTrue(any(i["message_id"] == m["id"] for i in res["items"]))

            # Outsider cannot retrieve unauthorized messages via semantic search
            res_out = await semantic_search(SemanticSearchRequest(query="PostgreSQL migration"), self.u3, db)
            self.assertEqual(res_out["items"], [])

    async def test_ai02_and_ai05_smart_replies_rewrite_and_opt_out(self):
        async with AsyncSessionLocal() as db:
            sr = await smart_replies(SmartReplyRequest(conversation_id=self.conv_id, tone="professional"), self.u1, db)
            self.assertTrue(sr["draft_only"])
            self.assertEqual(len(sr["suggestions"]), 3)

            rw = await rewrite_draft(RewriteRequest(text="send me the report", tone="professional"), self.u1, db)
            self.assertTrue(rw["draft_only"])
            self.assertTrue(rw["rewritten"].endswith("."))

            # Disable AI globally -> both return 403 AI_DISABLED
            await update_ai_settings(AISettingsUpdate(ai_enabled=False), self.u1, db)
            with self.assertRaises(HTTPException) as sr_ctx:
                await smart_replies(SmartReplyRequest(conversation_id=self.conv_id), self.u1, db)
            self.assertEqual(sr_ctx.exception.status_code, 403)
            with self.assertRaises(HTTPException) as rw_ctx:
                await rewrite_draft(RewriteRequest(text="hello"), self.u1, db)
            self.assertEqual(rw_ctx.exception.status_code, 403)

    async def test_ai03_catch_up_summary_and_ai06_assistant(self):
        async with AsyncSessionLocal() as db:
            await send_message(MessageCreate(conversation_id=self.conv_id, content="Can you review the API?"), self.u2, db)
            await send_message(MessageCreate(conversation_id=self.conv_id, content="Please send the updated deck before deadline"), self.u2, db)

            summary = await conversation_catch_up(self.conv_id, self.u1, db)
            self.assertEqual(summary["message_count"], 2)
            self.assertEqual(len(summary["questions"]), 1)
            self.assertEqual(len(summary["action_items"]), 1)

            ast = await assistant_query(AssistantQueryRequest(query="updated deck"), self.u1, db)
            self.assertFalse(ast["actions_executed"])
            self.assertGreaterEqual(len(ast["citations"]), 1)

    async def test_ai04_tasks_crud_and_authorization(self):
        async with AsyncSessionLocal() as db:
            msg = await send_message(MessageCreate(conversation_id=self.conv_id, content="Prepare release notes"), self.u1, db)
            t = await create_task(TaskCreate(title="Write release notes", source_message_id=msg["id"], assignee_id=self.u2.id), self.u1, db)
            self.assertEqual(t["source_message_id"], msg["id"])

            # Outsider cannot update task
            with self.assertRaises(HTTPException) as unauth:
                await update_task(t["id"], TaskUpdate(status="done"), self.u3, db)
            self.assertEqual(unauth.exception.status_code, 403)

            done = await update_task(t["id"], TaskUpdate(status="done"), self.u2, db)
            self.assertEqual(done["status"], "done")

            u2_tasks = await list_tasks("done", self.u2, db)
            self.assertTrue(any(item["id"] == t["id"] for item in u2_tasks["items"]))

            await delete_task(t["id"], self.u1, db)


if __name__ == "__main__":
    unittest.main()
