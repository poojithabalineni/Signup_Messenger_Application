import io
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from bson import ObjectId
from starlette.datastructures import Headers, UploadFile

from app.main import app
from app.routers.attachments import validate_file_signature
from app.routers.conversations import conversation_response, restore_conversation
from app.routers.messages import (
    MessageDeleteRequest,
    MessageReactionCreate,
    delete_message,
    message_history,
    message_response,
    read_message,
    set_message_reaction,
)
from app.routers.users import upload_profile_picture


class AsyncCursor:
    def __init__(self, items):
        self.items = items

    def __aiter__(self):
        async def iterate():
            for item in self.items:
                yield item
        return iterate()


class FakeCollection:
    def __init__(self, items=None):
        self.items = items or []

    def find(self, query):
        return AsyncCursor(self.items)

    async def find_one(self, *args, **kwargs):
        return None

    async def count_documents(self, query):
        return 0


class FakeDatabase:
    def __init__(self, users):
        self.users = FakeCollection(users)
        self.messages = FakeCollection()


class ApiDocumentationTests(unittest.TestCase):
    def test_chat_and_attachment_routes_are_documented(self):
        schema = app.openapi()
        paths = schema["paths"]
        for path in (
            "/api/conversations/",
            "/api/conversations/{conversation_id}/archive",
            "/api/messages/{conversation_id}",
            "/api/messages/{message_id}/reactions",
            "/api/users/me/profile-picture",
            "/api/attachments/upload",
            "/api/messages/upload",
            "/api/messages/{conversation_id}/attachments",
            "/api/websocket",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)
        self.assertIn("delete", paths["/api/conversations/{conversation_id}/archive"])
        self.assertIn("put", paths["/api/messages/{message_id}/reactions"])
        self.assertIn("post", paths["/api/users/me/profile-picture"])
        self.assertIn("delete", paths["/api/users/me/profile-picture"])
        self.assertIn("WEBSOCKET", {tag["name"] for tag in schema["tags"]})


class ConversationSerializationTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_conversation_resolves_other_participant_profile(self):
        current_id = ObjectId()
        other_id = ObjectId()
        fake_db = FakeDatabase([
            {"_id": current_id, "full_name": "Current User", "username": "current"},
            {"_id": other_id, "full_name": "Rahul Kumar", "username": "rahul", "profile_picture": "/profile/rahul.png"},
        ])
        conversation = {
            "_id": ObjectId(),
            "conversation_type": "private",
            "participants": [str(current_id), str(other_id)],
        }
        with patch("app.routers.conversations.database", fake_db):
            response = await conversation_response(conversation, str(current_id))
        self.assertEqual(response["other_participant"]["full_name"], "Rahul Kumar")
        self.assertEqual(response["other_participant"]["username"], "rahul")
        self.assertEqual(response["other_participant"]["profile_picture"], "/profile/rahul.png")


class ConversationArchiveTests(unittest.IsolatedAsyncioTestCase):
    async def test_restore_removes_only_current_users_archive_flag(self):
        current_id = ObjectId()
        conversation = {"_id": ObjectId()}
        update_one = AsyncMock()
        fake_db = SimpleNamespace(conversations=SimpleNamespace(update_one=update_one))
        with patch("app.routers.conversations.database", fake_db), patch(
            "app.routers.conversations.is_member", new=AsyncMock(return_value=conversation)
        ):
            response = await restore_conversation(str(conversation["_id"]), {"_id": current_id})

        update_one.assert_awaited_once_with(
            {"_id": conversation["_id"]},
            {"$pull": {"archived_by": str(current_id)}},
        )
        self.assertEqual(response["message"], "Conversation restored")


class ProfilePictureTests(unittest.IsolatedAsyncioTestCase):
    async def test_upload_persists_file_metadata_and_versioned_profile_url(self):
        user_id = ObjectId()
        picture_id = ObjectId()
        user = {"_id": user_id, "full_name": "Current User", "username": "current", "email": "current@example.com"}
        saved_changes = {}
        picture_document = {}

        async def update_user(_query, update):
            saved_changes.update(update["$set"])
            return SimpleNamespace(matched_count=1)

        async def fetch_user(_query):
            return {**user, **saved_changes}

        async def insert_picture(document):
            picture_document.update(document)
            return SimpleNamespace(inserted_id=picture_id)

        fake_db = SimpleNamespace(
            profile_pictures=SimpleNamespace(insert_one=AsyncMock(side_effect=insert_picture)),
            users=SimpleNamespace(
                update_one=AsyncMock(side_effect=update_user),
                find_one=AsyncMock(side_effect=fetch_user),
            ),
        )
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
        image = UploadFile(
            file=io.BytesIO(png),
            filename="avatar.png",
            headers=Headers({"content-type": "image/png"}),
        )

        with tempfile.TemporaryDirectory() as directory, \
             patch("app.routers.users.database", fake_db), \
             patch("app.routers.users.manager.broadcast_all", new=AsyncMock()), \
             patch("app.routers.users.settings.upload_dir", Path(directory)):
            response = await upload_profile_picture(image, user)
            stored_path = Path(directory) / picture_document["stored_filename"]
            self.assertTrue(stored_path.is_file())

        self.assertEqual(picture_document["user_id"], str(user_id))
        self.assertEqual(picture_document["mime_type"], "image/png")
        self.assertEqual(response["profile_picture"], f"/api/users/{user_id}/avatar/{picture_id}")
        self.assertEqual(saved_changes["profile_picture_id"], str(picture_id))

    async def test_upload_rejects_non_image_file(self):
        image = UploadFile(file=io.BytesIO(b"file"), filename="avatar.pdf")
        with self.assertRaises(HTTPException) as raised:
            await upload_profile_picture(image, {"_id": ObjectId()})
        self.assertEqual(raised.exception.status_code, 400)
        await image.close()


class MessageReactionTests(unittest.IsolatedAsyncioTestCase):
    async def test_reaction_is_atomically_replaced_for_current_user(self):
        message_id = ObjectId()
        conversation_id = ObjectId()
        user_id = ObjectId()
        message = {"_id": message_id, "conversation_id": str(conversation_id), "sender_id": str(ObjectId())}
        updated = {
            **message,
            "reactions": [{"user_id": str(user_id), "emoji": "😂"}],
        }
        update_result = SimpleNamespace(matched_count=1)
        fake_db = SimpleNamespace(messages=SimpleNamespace(
            find_one=AsyncMock(side_effect=[message, updated]),
            update_one=AsyncMock(return_value=update_result),
        ))
        with patch("app.routers.messages.database", fake_db), \
             patch("app.routers.messages.is_member", new=AsyncMock()), \
             patch("app.routers.messages.manager.broadcast", new=AsyncMock()):
            response = await set_message_reaction(
                str(message_id),
                MessageReactionCreate(emoji="😂"),
                {"_id": user_id},
            )

        pipeline = fake_db.messages.update_one.await_args.args[1]
        self.assertIn("$concatArrays", pipeline[0]["$set"]["reactions"])
        self.assertEqual(response["reactions"], [{"user_id": str(user_id), "emoji": "😂"}])


class MessageReadTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_status_persists_once_and_broadcasts_once(self):
        message_id = ObjectId()
        user_id = ObjectId()
        message = {
            "_id": message_id,
            "sender_id": str(ObjectId()),
            "conversation_id": str(ObjectId()),
            "read_by": [],
        }
        fake_db = SimpleNamespace(messages=SimpleNamespace(
            find_one=AsyncMock(return_value=message),
            update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)),
        ))
        broadcast = AsyncMock()
        with patch("app.routers.messages.database", fake_db), \
             patch("app.routers.messages.is_member", new=AsyncMock()), \
             patch("app.routers.messages.manager.broadcast", new=broadcast):
            response = await read_message(str(message_id), {"_id": user_id})

        self.assertTrue(response["newly_read"])
        update = fake_db.messages.update_one.await_args.args[1]
        self.assertEqual(update["$addToSet"]["read_by"], str(user_id))
        self.assertEqual(update["$set"][f"read_timestamps.{user_id}"], response["read_at"])
        self.assertEqual(update["$set"][f"delivered_timestamps.{user_id}"], response["read_at"])
        broadcast.assert_awaited_once()


class MessageDeleteTests(unittest.IsolatedAsyncioTestCase):
    async def test_delete_for_me_only_adds_current_user_and_targets_their_devices(self):
        message_id = ObjectId()
        conversation_id = ObjectId()
        sender_id = ObjectId()
        user_id = ObjectId()
        message = {
            "_id": message_id,
            "conversation_id": str(conversation_id),
            "sender_id": str(sender_id),
            "message_type": "text",
            "content": "Keep this for the other participant",
        }
        update_one = AsyncMock(return_value=SimpleNamespace(modified_count=1))
        fake_db = SimpleNamespace(messages=SimpleNamespace(
            find_one=AsyncMock(return_value=message),
            update_one=update_one,
        ))
        send_to_user = AsyncMock()
        with patch("app.routers.messages.database", fake_db), \
             patch("app.routers.messages.is_member", new=AsyncMock(return_value={"_id": conversation_id})), \
             patch("app.routers.messages.manager.send_to_user", new=send_to_user):
            response = await delete_message(
                str(message_id),
                MessageDeleteRequest(delete_type="for_me"),
                {"_id": user_id},
            )

        update = update_one.await_args.args[1]
        self.assertEqual(update["$addToSet"]["deleted_for_user_ids"], str(user_id))
        self.assertNotIn("$set", update)
        self.assertEqual(response["delete_type"], "for_me")
        send_to_user.assert_awaited_once()
        self.assertEqual(send_to_user.await_args.args[1], str(user_id))

    async def test_delete_for_everyone_redacts_message_and_revokes_attachment(self):
        message_id = ObjectId()
        conversation_id = ObjectId()
        user_id = ObjectId()
        attachment_id = ObjectId()
        message = {
            "_id": message_id,
            "conversation_id": str(conversation_id),
            "sender_id": str(user_id),
            "message_type": "attachment",
            "content": None,
            "attachment_id": str(attachment_id),
        }
        messages = SimpleNamespace(
            find_one=AsyncMock(return_value=message),
            update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)),
        )
        attachments = SimpleNamespace(update_one=AsyncMock())
        fake_db = SimpleNamespace(messages=messages, attachments=attachments)
        broadcast = AsyncMock()
        with patch("app.routers.messages.database", fake_db), \
             patch("app.routers.messages.is_member", new=AsyncMock(return_value={"_id": conversation_id})), \
             patch("app.routers.messages.manager.broadcast", new=broadcast):
            response = await delete_message(
                str(message_id),
                MessageDeleteRequest(delete_type="for_everyone"),
                {"_id": user_id},
            )

        changes = messages.update_one.await_args.args[1]["$set"]
        self.assertIsNone(changes["content"])
        self.assertIsNone(changes["attachment_id"])
        self.assertTrue(changes["is_deleted_for_everyone"])
        self.assertEqual(changes["deleted_by"], str(user_id))
        attachments.update_one.assert_awaited_once()
        self.assertEqual(response["delete_type"], "for_everyone")
        self.assertNotIn("content", response)
        broadcast.assert_awaited_once()

    async def test_non_sender_cannot_delete_for_everyone(self):
        message_id = ObjectId()
        message = {
            "_id": message_id,
            "conversation_id": str(ObjectId()),
            "sender_id": str(ObjectId()),
        }
        update_one = AsyncMock()
        fake_db = SimpleNamespace(messages=SimpleNamespace(
            find_one=AsyncMock(return_value=message),
            update_one=update_one,
        ))
        with patch("app.routers.messages.database", fake_db), patch(
            "app.routers.messages.is_member", new=AsyncMock()
        ):
            with self.assertRaises(HTTPException) as raised:
                await delete_message(
                    str(message_id),
                    MessageDeleteRequest(delete_type="for_everyone"),
                    {"_id": ObjectId()},
                )

        self.assertEqual(raised.exception.status_code, 403)
        update_one.assert_not_awaited()

    async def test_history_excludes_only_messages_hidden_for_current_user(self):
        user_id = ObjectId()
        conversation_id = ObjectId()

        class Cursor:
            def sort(self, *_args):
                return self

            def skip(self, *_args):
                return self

            def limit(self, *_args):
                return self

            def __aiter__(self):
                return AsyncCursor([]).__aiter__()

        queries = []

        def find(query):
            queries.append(query)
            return Cursor()

        fake_db = SimpleNamespace(messages=SimpleNamespace(find=find))
        with patch("app.routers.messages.database", fake_db), patch(
            "app.routers.messages.is_member",
            new=AsyncMock(return_value={"_id": conversation_id}),
        ):
            response = await message_history(
                str(conversation_id),
                page=1,
                limit=50,
                user={"_id": user_id},
            )

        self.assertEqual(response["items"], [])
        self.assertEqual(
            queries[0]["$or"],
            [
                {"is_deleted_for_everyone": True},
                {"is_deleted": True},
                {"deleted_for_user_ids": {"$ne": str(user_id)}},
            ],
        )

    def test_serialization_redacts_legacy_globally_deleted_messages(self):
        response = message_response({
            "_id": ObjectId(),
            "conversation_id": str(ObjectId()),
            "sender_id": str(ObjectId()),
            "message_type": "text",
            "content": "Secret text",
            "attachment_id": str(ObjectId()),
            "is_deleted": True,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        })

        self.assertIsNone(response["content"])
        self.assertIsNone(response["attachment_id"])
        self.assertTrue(response["is_deleted_for_everyone"])


class AttachmentValidationTests(unittest.TestCase):
    def test_rejects_file_signature_extension_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            fake_image = Path(directory) / "not-an-image.jpg"
            fake_image.write_bytes(b"%PDF-1.7 " + b"0" * 24)
            with self.assertRaises(HTTPException) as raised:
                validate_file_signature(fake_image, ".jpg")
            self.assertEqual(raised.exception.status_code, 400)

    def test_accepts_valid_image_signature(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "sample.png"
            image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
            validate_file_signature(image, ".png")


if __name__ == "__main__":
    unittest.main()
