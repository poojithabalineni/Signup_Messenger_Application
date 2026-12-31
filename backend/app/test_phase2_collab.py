import uuid
import unittest

from fastapi import HTTPException
from sqlalchemy import delete

from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, User
from app.routers.conversations import create_conversation
from app.routers.decisions import cast_vote, close_proposal, create_proposal
from app.routers.messages import send_message
from app.routers.vault import create_vault_item, delete_vault_item, list_vault_items, update_vault_item
from app.routers.workspaces import create_workspace, create_workspace_item, delete_workspace_item, get_workspace, update_workspace_item
from app.schemas import (
    ConversationCreate,
    MessageCreate,
    MessagePermissionPolicy,
    ProposalCreate,
    VaultItemCreate,
    VaultItemUpdate,
    VoteRequest,
    WorkspaceCreate,
    WorkspaceItemCreate,
    WorkspaceItemUpdate,
)
from app.security import hash_password


class Phase2CollaborationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        self.tag = uuid.uuid4().hex[:8]
        self.user_ids = []
        self.conv_ids = []

        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Col",
                last_name="One",
                full_name="Col One",
                username=f"col1_{self.tag}",
                email=f"col1_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u2 = User(
                first_name="Col",
                last_name="Two",
                full_name="Col Two",
                username=f"col2_{self.tag}",
                email=f"col2_{self.tag}@example.com",
                email_verified=True,
                password_hash=hash_password("StrongPass1!"),
            )
            self.u3 = User(
                first_name="Col",
                last_name="Outsider",
                full_name="Col Outsider",
                username=f"col3_{self.tag}",
                email=f"col3_{self.tag}@example.com",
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

    async def test_col01_shared_chat_workspace(self):
        async with AsyncSessionLocal() as db:
            ws = await create_workspace(self.conv_id, WorkspaceCreate(title="Launch Hub", description="Docs & tasks"), self.u1, db)
            self.assertEqual(ws["title"], "Launch Hub")

            # Non-member cannot access workspace
            with self.assertRaises(HTTPException) as ctx:
                await get_workspace(self.conv_id, self.u3, db)
            self.assertEqual(ctx.exception.status_code, 403)

            item = await create_workspace_item(
                ws["id"],
                WorkspaceItemCreate(item_type="note", title="Kickoff notes", content="Scope confirmed"),
                self.u2,
                db,
            )
            updated = await update_workspace_item(ws["id"], item["id"], WorkspaceItemUpdate(status="completed"), self.u1, db)
            self.assertEqual(updated["status"], "completed")

            fetched = await get_workspace(self.conv_id, self.u1, db)
            self.assertEqual(len(fetched["items"]), 1)
            self.assertGreaterEqual(len(fetched["activity"]), 2)

            await delete_workspace_item(ws["id"], item["id"], self.u1, db)
            fetched_after = await get_workspace(self.conv_id, self.u1, db)
            self.assertEqual(len(fetched_after["items"]), 0)

    async def test_col02_structured_group_decision_engine(self):
        async with AsyncSessionLocal() as db:
            prop = await create_proposal(
                self.conv_id,
                ProposalCreate(title="Release date?", options=["Friday", "Monday"], voting_mode="single", is_anonymous=True),
                self.u1,
                db,
            )
            opt_a, opt_b = prop["options"][0]["id"], prop["options"][1]["id"]

            # Vote by u1 and u2 on opt_a (anonymous -> voter_ids hidden)
            v1 = await cast_vote(prop["id"], VoteRequest(option_ids=[opt_a]), self.u1, db)
            self.assertEqual(v1["options"][0]["voter_ids"], [])
            v2 = await cast_vote(prop["id"], VoteRequest(option_ids=[opt_a]), self.u2, db)
            self.assertEqual(v2["options"][0]["vote_count"], 2)

            # Non-member cannot vote
            with self.assertRaises(HTTPException) as unauth:
                await cast_vote(prop["id"], VoteRequest(option_ids=[opt_b]), self.u3, db)
            self.assertEqual(unauth.exception.status_code, 403)

            # Close proposal and verify immutable decision record
            closed = await close_proposal(prop["id"], self.u1, db)
            self.assertEqual(closed["status"], "closed")
            self.assertEqual(closed["decision_record"]["winning_label"], "Friday")

            # Voting after close is rejected
            with self.assertRaises(HTTPException) as closed_ctx:
                await cast_vote(prop["id"], VoteRequest(option_ids=[opt_b]), self.u1, db)
            self.assertEqual(closed_ctx.exception.status_code, 409)

    async def test_col03_personal_knowledge_vault(self):
        async with AsyncSessionLocal() as db:
            item = await create_vault_item(
                VaultItemCreate(item_type="note", title="FastAPI Tips", content="Use Alembic migrations", category="study", tags=["backend", "python"]),
                self.u1,
                db,
            )
            self.assertEqual(set(item["tags"]), {"backend", "python"})

            # Isolation: u2 cannot see u1's vault items
            u2_list = await list_vault_items(None, None, None, 1, 20, self.u2, db)
            self.assertFalse(any(i["id"] == item["id"] for i in u2_list["items"]))

            # Search & tag filter
            found = await list_vault_items("Alembic", "study", "python", 1, 20, self.u1, db)
            self.assertTrue(any(i["id"] == item["id"] for i in found["items"]))

            # Respects SEC-01 allow_save=False when saving a message into Vault
            restricted_msg = await send_message(
                MessageCreate(
                    conversation_id=self.conv_id,
                    content="Do not save",
                    permissions=MessagePermissionPolicy(allow_save=False),
                ),
                self.u1,
                db,
            )
            with self.assertRaises(HTTPException) as deny_ctx:
                await create_vault_item(
                    VaultItemCreate(item_type="message", title="Sneaky save", source_message_id=restricted_msg["id"]),
                    self.u2,
                    db,
                )
            self.assertEqual(deny_ctx.exception.status_code, 403)

            updated = await update_vault_item(item["id"], VaultItemUpdate(category="work"), self.u1, db)
            self.assertEqual(updated["category"], "work")
            await delete_vault_item(item["id"], self.u1, db)


if __name__ == "__main__":
    unittest.main()
