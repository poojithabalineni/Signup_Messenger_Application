import unittest
import uuid

from fastapi import HTTPException
from sqlalchemy import select

from app.database import AsyncSessionLocal, connect_db
from app.models import Conversation, Message, User
from app.routers.e2ee import DeviceKeyUpload, get_user_device_keys, revoke_device_key, upsert_device_key
from app.routers.search import global_search
from app.services.file_validation import (
    sanitize_filename,
    validate_file_bytes_signature,
    validate_upload_metadata,
)


class MajorEnhancementsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()
        suffix = uuid.uuid4().hex[:8]
        async with AsyncSessionLocal() as db:
            self.u1 = User(
                first_name="Alice",
                last_name="E",
                full_name="Alice E",
                username=f"alice_e_{suffix}",
                email=f"alice_e_{suffix}@example.com",
                email_verified=True,
                password_hash="hash",
            )
            self.u2 = User(
                first_name="Bob",
                last_name="E",
                full_name="Bob E",
                username=f"bob_e_{suffix}",
                email=f"bob_e_{suffix}@example.com",
                email_verified=True,
                password_hash="hash",
            )
            self.u3 = User(
                first_name="Eve",
                last_name="E",
                full_name="Eve E",
                username=f"eve_e_{suffix}",
                email=f"eve_e_{suffix}@example.com",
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
            await db.flush()
            db.add(
                Message(
                    conversation_id=self.conv.id,
                    sender_id=self.u1.id,
                    message_type="text",
                    content=f"Project Apollo launch code {suffix}",
                    read_by=[self.u1.id],
                    delivered_to=[self.u1.id, self.u2.id],
                )
            )
            await db.commit()
            self.suffix = suffix

    def test_1_strict_file_validation_blocks_executables_and_spoofs(self):
        # Blocked extensions
        for bad in ("malware.exe", "script.sh", "run.bat", "installer.msi", "payload.dll", "evil.exe.pdf"):
            with self.assertRaises(HTTPException) as ctx:
                validate_upload_metadata(bad, "application/octet-stream")
            self.assertEqual(ctx.exception.status_code, 400)

        # Path traversal sanitization
        self.assertEqual(sanitize_filename("../../etc/passwd.pdf"), "passwd.pdf")

        # Renamed Windows PE executable disguised as .jpg
        with self.assertRaises(HTTPException) as ctx2:
            validate_file_bytes_signature(b"MZ\x90\x00\x03\x00\x00\x00fake-exe", ".jpg")
        self.assertEqual(ctx2.exception.status_code, 400)

        # Renamed Linux ELF binary disguised as .pdf
        with self.assertRaises(HTTPException) as ctx3:
            validate_file_bytes_signature(b"\x7fELF\x02\x01\x01\x00fake-elf", ".pdf")
        self.assertEqual(ctx3.exception.status_code, 400)

        # Valid PDF & PNG signatures pass
        validate_file_bytes_signature(b"%PDF-1.7\nhello", ".pdf")
        validate_file_bytes_signature(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", ".png")

    async def test_2_e2ee_public_key_registry_rejects_private_key(self):
        async with AsyncSessionLocal() as db:
            u1 = (await db.execute(select(User).where(User.id == self.u1.id))).scalar_one()

            # Uploading a JWK containing private key material ('d') MUST be rejected
            with self.assertRaises(HTTPException) as ctx:
                await upsert_device_key(
                    DeviceKeyUpload(
                        device_id="dev_test_01",
                        public_key_jwk={"kty": "EC", "crv": "P-256", "x": "abc", "y": "def", "d": "SECRET"},
                    ),
                    user=u1,
                    db=db,
                )
            self.assertEqual(ctx.exception.status_code, 400)

            # Valid public JWK succeeds and returns fingerprint
            saved = await upsert_device_key(
                DeviceKeyUpload(
                    device_id="dev_test_01",
                    public_key_jwk={"kty": "EC", "crv": "P-256", "x": "abc123", "y": "def456"},
                ),
                user=u1,
                db=db,
            )
            self.assertTrue(saved["fingerprint"])

            fetched = await get_user_device_keys(u1.id, user=u1, db=db)
            self.assertEqual(len(fetched["devices"]), 1)

            await revoke_device_key("dev_test_01", user=u1, db=db)
            after = await get_user_device_keys(u1.id, user=u1, db=db)
            self.assertEqual(len(after["devices"]), 0)

    async def test_3_global_search_respects_conversation_authorization(self):
        async with AsyncSessionLocal() as db:
            u2 = (await db.execute(select(User).where(User.id == self.u2.id))).scalar_one()
            u3 = (await db.execute(select(User).where(User.id == self.u3.id))).scalar_one()

            bob_res = await global_search(q=f"Apollo launch code {self.suffix}", kind="message", date_from=None, date_to=None, limit=10, user=u2, db=db)
            self.assertEqual(len(bob_res["messages"]), 1)

            eve_res = await global_search(q=f"Apollo launch code {self.suffix}", kind="message", date_from=None, date_to=None, limit=10, user=u3, db=db)
            self.assertEqual(len(eve_res["messages"]), 0)
