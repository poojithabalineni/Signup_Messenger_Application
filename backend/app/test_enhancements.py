import unittest
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select

from app.background_tasks import dispatch_due_timeline_events
from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, ConversationEvent, LocationMessage, Message, User
from app.routers.calls import accept_call, decline_call, end_call, get_ice_servers, list_call_history, start_call
from app.routers.conversations import (
    get_conversation,
    get_conversation_preferences,
    get_shared_theme,
    update_conversation_preferences,
    update_shared_theme,
)
from app.routers.locations import get_location, share_location, stop_live_location, update_live_location
from app.routers.timeline import create_timeline_event, update_timeline_event
from app.schemas import (
    CallCreate,
    ConversationPreferenceUpdate,
    LocationMessageCreate,
    LocationMessageUpdate,
    SharedThemeUpdate,
    TimelineEventCreate,
    TimelineEventUpdate,
)


class EnhancementIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        suffix = uuid.uuid4().hex[:8]
        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Poojitha",
                last_name="A",
                full_name="Poojitha A",
                username=f"poo_{suffix}",
                email=f"poo_{suffix}@example.com",
                email_verified=True,
                password_hash="hash",
            )
            self.u2 = User(
                first_name="Nikhil",
                last_name="B",
                full_name="Nikhil B",
                username=f"nik_{suffix}",
                email=f"nik_{suffix}@example.com",
                email_verified=True,
                password_hash="hash",
            )
            self.u3 = User(
                first_name="Outsider",
                last_name="C",
                full_name="Outsider C",
                username=f"out_{suffix}",
                email=f"out_{suffix}@example.com",
                email_verified=True,
                password_hash="hash",
            )
            db.add_all([self.u1, self.u2, self.u3])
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
            await db.refresh(self.u3)
            await db.refresh(self.conv)

    async def test_1_timeline_event_pinning_and_auto_trigger_idempotent(self):
        async with AsyncSessionLocal() as db:
            u1 = (await db.execute(select(User).where(User.id == self.u1.id))).scalar_one()
            due_time = datetime.now(timezone.utc) + timedelta(minutes=10)
            evt = await create_timeline_event(
                self.conv.id,
                TimelineEventCreate(
                    event_type="milestone",
                    title="Work progress",
                    description="Check deployment status",
                    event_at=due_time,
                    reminder_minutes_before=15,
                    pin_to_chat=True,
                ),
                user=u1,
                db=db,
            )
            self.assertIsNotNone(evt["linked_message_id"])

            # Verify chat card was created and pinned
            linked = (await db.execute(select(Message).where(Message.id == evt["linked_message_id"]))).scalar_one()
            self.assertTrue(linked.is_pinned)

            # Reminder should fire once because event is in 10 min (< 15 min)
            await dispatch_due_timeline_events(db)
            await dispatch_due_timeline_events(db)
            evt_row = (await db.execute(select(ConversationEvent).where(ConversationEvent.id == evt["id"]))).scalar_one()
            self.assertIsNotNone(evt_row.reminded_at)
            self.assertIsNone(evt_row.triggered_at)

            # Move event into the past to simulate scheduled time arrival
            evt_row.event_at = datetime.now(timezone.utc) - timedelta(seconds=5)
            await db.commit()

            fired_first = await dispatch_due_timeline_events(db)
            fired_second = await dispatch_due_timeline_events(db)
            self.assertEqual(fired_first, 1)
            self.assertEqual(fired_second, 0)  # no duplicate notifications

            evt_after = (await db.execute(select(ConversationEvent).where(ConversationEvent.id == evt["id"]))).scalar_one()
            self.assertEqual(evt_after.status, "due")
            self.assertIsNotNone(evt_after.triggered_at)

            # Complete event -> unpins card
            completed = await update_timeline_event(
                evt["id"],
                TimelineEventUpdate(status="completed"),
                user=u1,
                db=db,
            )
            self.assertEqual(completed["status"], "completed")
            linked_after = (await db.execute(select(Message).where(Message.id == evt["linked_message_id"]))).scalar_one()
            self.assertFalse(linked_after.is_pinned)

    async def test_2_shared_theme_sync_vs_personal_preferences(self):
        async with AsyncSessionLocal() as db:
            u1 = (await db.execute(select(User).where(User.id == self.u1.id))).scalar_one()
            u2 = (await db.execute(select(User).where(User.id == self.u2.id))).scalar_one()

            await update_shared_theme(
                self.conv.id,
                SharedThemeUpdate(
                    wallpaper="aurora",
                    font_family="aurora",
                    accent_color="#6366f1",
                    bubble_style="rounded",
                ),
                user=u1,
                db=db,
            )
            await update_conversation_preferences(
                self.conv.id,
                ConversationPreferenceUpdate(font_size="large", notifications_enabled=False),
                user=u1,
                db=db,
            )

            # User B sees the exact same shared theme
            b_theme = await get_shared_theme(self.conv.id, user=u2, db=db)
            self.assertEqual(b_theme["shared_theme"]["wallpaper"], "aurora")
            self.assertEqual(b_theme["shared_theme"]["font_family"], "aurora")
            self.assertEqual(b_theme["shared_theme"]["accent_color"], "#6366f1")

            b_conv = await get_conversation(self.conv.id, user=u2, db=db)
            self.assertEqual(b_conv["shared_theme"]["wallpaper"], "aurora")

            # User B's personal preferences are NOT affected by User A's personal settings
            b_pref = await get_conversation_preferences(self.conv.id, user=u2, db=db)
            self.assertEqual(b_pref["font_size"], "medium")
            self.assertTrue(b_pref["notifications_enabled"])

    async def test_3_location_current_live_stop_and_auth(self):
        async with AsyncSessionLocal() as db:
            u1 = (await db.execute(select(User).where(User.id == self.u1.id))).scalar_one()
            u2 = (await db.execute(select(User).where(User.id == self.u2.id))).scalar_one()
            u3 = (await db.execute(select(User).where(User.id == self.u3.id))).scalar_one()

            msg = await share_location(
                self.conv.id,
                LocationMessageCreate(latitude=17.385, longitude=78.4867, label="Office", is_live=True, duration_minutes=60),
                user=u1,
                db=db,
            )
            loc_id = msg["location"]["id"]
            self.assertTrue(msg["location"]["is_active"])

            # Recipient can view
            fetched = await get_location(loc_id, user=u2, db=db)
            self.assertAlmostEqual(fetched["latitude"], 17.385, places=3)

            # Outsider cannot view
            with self.assertRaises(HTTPException) as ctx:
                await get_location(loc_id, user=u3, db=db)
            self.assertEqual(ctx.exception.status_code, 403)

            # Sender updates live location
            updated = await update_live_location(
                loc_id,
                LocationMessageUpdate(latitude=17.390, longitude=78.490, accuracy=12.5),
                user=u1,
                db=db,
            )
            self.assertAlmostEqual(updated["latitude"], 17.390, places=3)

            # Sender stops sharing -> further updates rejected
            stopped = await stop_live_location(loc_id, user=u1, db=db)
            self.assertFalse(stopped["is_active"])
            with self.assertRaises(HTTPException) as ctx2:
                await update_live_location(
                    loc_id,
                    LocationMessageUpdate(latitude=17.400, longitude=78.500),
                    user=u1,
                    db=db,
                )
            self.assertEqual(ctx2.exception.status_code, 409)

    async def test_4_calls_lifecycle_and_history(self):
        async with AsyncSessionLocal() as db:
            u1 = (await db.execute(select(User).where(User.id == self.u1.id))).scalar_one()
            u2 = (await db.execute(select(User).where(User.id == self.u2.id))).scalar_one()

            ice = await get_ice_servers(user=u1)
            self.assertIn("ice_servers", ice)
            self.assertGreaterEqual(len(ice["ice_servers"]), 1)

            call = await start_call(self.conv.id, CallCreate(call_type="video"), user=u1, db=db)
            self.assertEqual(call["status"], "ringing")

            # Busy check: calling u2 while ringing returns 409
            with self.assertRaises(HTTPException) as ctx:
                await start_call(self.conv.id, CallCreate(call_type="voice"), user=u1, db=db)
            self.assertEqual(ctx.exception.status_code, 409)

            accepted = await accept_call(call["id"], user=u2, db=db)
            self.assertEqual(accepted["status"], "accepted")

            ended = await end_call(call["id"], user=u1, db=db)
            self.assertEqual(ended["status"], "ended")

            # Decline flow
            call2 = await start_call(self.conv.id, CallCreate(call_type="voice"), user=u1, db=db)
            declined = await decline_call(call2["id"], user=u2, db=db)
            self.assertEqual(declined["status"], "declined")

            history = await list_call_history(limit=10, user=u1, db=db)
            ids = {item["id"] for item in history["items"]}
            self.assertIn(call["id"], ids)
            self.assertIn(call2["id"], ids)
