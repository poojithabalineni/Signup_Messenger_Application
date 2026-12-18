from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from jose import JWTError, jwt
from sqlalchemy import select

from app.background_tasks import start_background_jobs, stop_background_jobs
from app.config import settings
from app.database import AsyncSessionLocal, close_db, connect_db
from app.models import Conversation, Message, User
from app.routers import attachments, auth, blocks, contacts, conversations, groups, health, messages, notifications, scheduled_messages, users
from app.routers.attachments import message_attachments_router
from app.routers.messages import create_message
from app.utils import parse_uuid
from app.websocket_manager import manager

app = FastAPI(
    title="LAN Messenger API",
    version="1.0.0",
    description="Real-time LAN messenger REST and WebSocket API backed by PostgreSQL + SQLAlchemy ORM.",
    openapi_tags=[
        {"name": "AUTHENTICATION", "description": "Registration, email OTP verification, sign-in, token refresh, and logout."},
        {"name": "USERS", "description": "Authenticated user discovery and profile management."},
        {"name": "CONVERSATIONS", "description": "Private conversation creation, listing, archiving, and hiding."},
        {"name": "MESSAGES", "description": "Persisted conversation messages, history, editing, deletion, and read receipts."},
        {"name": "ATTACHMENTS", "description": "Authorized upload, metadata, listing, download, and deletion of shared files."},
        {"name": "GROUPS", "description": "Group creation, membership, administration, and details."},
        {"name": "CONTACTS", "description": "Per-user contact management."},
        {"name": "NOTIFICATIONS", "description": "Notification listing and read state."},
        {"name": "HEALTH", "description": "Application and database health."},
        {"name": "WEBSOCKET", "description": "WebSocket authentication and real-time event protocol."},
    ],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup():
    await connect_db()
    start_background_jobs()


@app.on_event("shutdown")
async def shutdown():
    await stop_background_jobs()
    await close_db()


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(conversations.router)
app.include_router(messages.router)
app.include_router(attachments.router)
app.include_router(message_attachments_router)
app.include_router(groups.router)
app.include_router(contacts.router)
app.include_router(notifications.router)
app.include_router(scheduled_messages.router)
app.include_router(blocks.router)
app.include_router(health.router)


@app.websocket("/ws/chat/{conversation_id}")
async def chat_socket(websocket: WebSocket, conversation_id: str, token: str):
    """Authenticate using `?token=<access_token>` and join a participant-only room."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if payload.get("type") != "access":
            raise JWTError("Not an access token")
        user_id = parse_uuid(payload["sub"], "user_id")
        conv_id = parse_uuid(conversation_id, "conversation_id")
    except (JWTError, KeyError, HTTPException, TypeError):
        await websocket.close(code=4401)
        return

    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        conversation = (
            await db.execute(select(Conversation).where(Conversation.id == conv_id))
        ).scalar_one_or_none()
        participants = conversation.participants if conversation else []
        if not user or not conversation or user_id not in {str(item) for item in participants}:
            await websocket.close(code=4403)
            return

        socket_id = f"{user_id}:{id(websocket)}"
        await manager.connect(conversation_id, socket_id, user_id, websocket)
        user.status = "online"

        undelivered = (
            await db.execute(
                select(Message)
                .where(
                    Message.conversation_id == conv_id,
                    Message.sender_id != user_id,
                    Message.is_deleted.is_(False),
                )
                .order_by(Message.created_at.asc())
            )
        ).scalars().all()
        undelivered_ids = []
        delivered_at = datetime.now(timezone.utc)
        delivered_iso = delivered_at.isoformat()
        for msg in undelivered:
            deliv = list(msg.delivered_to or [])
            if user_id not in deliv:
                msg.delivered_to = [*deliv, user_id]
                ts = dict(msg.delivered_timestamps or {})
                ts[user_id] = delivered_iso
                msg.delivered_timestamps = ts
                undelivered_ids.append(msg.id)
        await db.commit()

        if undelivered_ids:
            await manager.broadcast(
                conversation_id,
                {
                    "event": "message.delivered",
                    "data": {
                        "message_ids": undelivered_ids,
                        "user_id": user_id,
                        "delivered_at": delivered_at,
                    },
                },
            )

    await manager.broadcast(
        conversation_id,
        {
            "event": "user.online",
            "data": {"conversation_id": conversation_id, "user_id": user_id},
        },
        skip_user_id=user_id,
    )

    try:
        while True:
            event = await websocket.receive_json()
            if not isinstance(event, dict):
                await websocket.send_json(
                    {"event": "error", "data": {"code": "INVALID_EVENT", "message": "Event must be a JSON object"}}
                )
                continue
            event_name = event.get("event")
            data = event.get("data", {})
            if not isinstance(data, dict):
                await websocket.send_json(
                    {"event": "error", "data": {"code": "INVALID_EVENT", "message": "Event data must be an object"}}
                )
                continue

            if event_name == "message.send":
                content = data.get("content")
                client_message_id = data.get("client_message_id")
                if not isinstance(content, str) or not content.strip() or len(content) > 10000:
                    await websocket.send_json(
                        {
                            "event": "error",
                            "data": {
                                "code": "INVALID_EVENT",
                                "message": "content must contain 1 to 10000 characters",
                                "client_message_id": client_message_id,
                            },
                        }
                    )
                    continue
                if client_message_id is not None and (
                    not isinstance(client_message_id, str) or not client_message_id or len(client_message_id) > 100
                ):
                    await websocket.send_json(
                        {
                            "event": "error",
                            "data": {
                                "code": "INVALID_EVENT",
                                "message": "client_message_id must be a non-empty string of at most 100 characters",
                            },
                        }
                    )
                    continue
                async with AsyncSessionLocal() as db:
                    try:
                        conv = (
                            await db.execute(select(Conversation).where(Conversation.id == conv_id))
                        ).scalar_one_or_none()
                        sender = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
                        if not conv or not sender:
                            continue
                        await create_message(
                            db,
                            conv,
                            sender,
                            content.strip(),
                            reply_to=data.get("reply_to"),
                            client_message_id=client_message_id,
                        )
                    except HTTPException as error:
                        detail = error.detail if isinstance(error.detail, dict) else {}
                        await websocket.send_json(
                            {
                                "event": "error",
                                "data": {
                                    "code": detail.get("code", "MESSAGE_REJECTED"),
                                    "message": detail.get("message", "The message could not be sent"),
                                    "client_message_id": client_message_id,
                                },
                            }
                        )
            elif event_name in ("typing.start", "typing.stop"):
                await manager.broadcast(
                    conversation_id,
                    {"event": event_name, "data": {"conversation_id": conversation_id, "user_id": user_id}},
                    skip_user_id=user_id,
                )
            elif event_name == "message.read":
                message_id = data.get("message_id")
                try:
                    msg_uuid = parse_uuid(message_id, "message_id")
                except HTTPException:
                    await websocket.send_json(
                        {"event": "error", "data": {"code": "INVALID_MESSAGE_ID", "message": "message_id is invalid"}}
                    )
                    continue
                async with AsyncSessionLocal() as db:
                    message = (
                        await db.execute(
                            select(Message).where(Message.id == msg_uuid, Message.conversation_id == conv_id)
                        )
                    ).scalar_one_or_none()
                    if not message or message.sender_id == user_id:
                        await websocket.send_json(
                            {
                                "event": "error",
                                "data": {
                                    "code": "MESSAGE_NOT_FOUND",
                                    "message": "Message was not found or cannot be marked read",
                                },
                            }
                        )
                        continue
                    read_by = list(message.read_by or [])
                    if user_id in read_by:
                        continue
                    read_at = datetime.now(timezone.utc)
                    read_iso = read_at.isoformat()
                    message.read_by = [*read_by, user_id]
                    deliv = list(message.delivered_to or [])
                    if user_id not in deliv:
                        message.delivered_to = [*deliv, user_id]
                    r_ts = dict(message.read_timestamps or {})
                    r_ts[user_id] = read_iso
                    message.read_timestamps = r_ts
                    d_ts = dict(message.delivered_timestamps or {})
                    d_ts[user_id] = read_iso
                    message.delivered_timestamps = d_ts
                    await db.commit()
                    await manager.broadcast(
                        conversation_id,
                        {
                            "event": "message.read",
                            "data": {
                                "message_id": message_id,
                                "user_id": user_id,
                                "conversation_id": conversation_id,
                                "read_at": read_at,
                            },
                        },
                    )
            else:
                await websocket.send_json(
                    {"event": "error", "data": {"code": "UNKNOWN_EVENT", "message": "Unsupported event"}}
                )
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(conversation_id, socket_id)
        if not manager.is_user_connected(user_id):
            async with AsyncSessionLocal() as db:
                u = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
                if u:
                    u.status = "offline"
                    u.last_seen = datetime.now(timezone.utc)
                    await db.commit()
        await manager.broadcast(
            conversation_id,
            {"event": "user.offline", "data": {"conversation_id": conversation_id, "user_id": user_id}},
            skip_user_id=user_id,
        )


@app.get(
    "/api/websocket",
    tags=["WEBSOCKET"],
    summary="Document the real-time chat WebSocket",
)
async def websocket_documentation():
    return {
        "path": "/ws/chat/{conversation_id}",
        "authentication": "JWT access token in the token query parameter",
        "events": {
            "message.send": {"data": {"content": "Hello!", "reply_to": None}},
            "message.received": {"data": {"id": "message_id", "sender_id": "user_id", "content": "Hello!", "created_at": "ISO-8601"}},
            "typing.start": {"data": {}},
            "typing.stop": {"data": {}},
            "message.read": {"data": {"message_id": "message_id"}},
            "message.deleted": {"data": {"message_id": "message_id", "delete_type": "for_everyone"}},
            "message.deleted_for_me": {"data": {"message_id": "message_id", "user_id": "user_id"}},
            "user.online": {"data": {"user_id": "user_id"}},
            "user.offline": {"data": {"user_id": "user_id"}},
            "error": {"data": {"code": "INVALID_EVENT", "message": "Readable error"}},
        },
        "disconnect_codes": {"4401": "Missing or invalid access token", "4403": "Not a conversation participant"},
    }
