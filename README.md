# LAN Messenger

A React, FastAPI, PostgreSQL 17, and WebSocket messenger for local-network use. It supports
private and group conversations, attachments, profile pictures, per-message emoji
reactions, per-user archive/restore, and delivered/read receipts. Message, edit,
upload, and receipt times are displayed in India Standard Time (IST). Messages
support separate **Delete for me** and sender-only **Delete for everyone** actions.

## Run with Docker Compose

From the project root:

```bash
cp .env.example .env
```

Edit `.env` and replace `JWT_SECRET` with a long, random secret before using the app.
Then run:

```bash
docker compose up --build -d
docker compose ps
```

- Web app: http://localhost:5173
- Swagger UI: http://localhost:8000/docs
- API health: http://localhost:8000/api/health

To open the web app from another device on the same network, use the host computer's
LAN IP address, for example `http://192.168.1.25:5173`. Allow the selected ports
through the host firewall if needed. `0.0.0.0` is a server bind address, not a URL
to enter in the browser.

Docker Compose stores PostgreSQL data in a named volume (`postgres_data`) and stores uploaded files in
`backend/uploads` on the host. `docker compose down` stops the services without
deleting PostgreSQL data. **Do not use `docker compose down -v` unless you intend to
permanently delete the PostgreSQL volume.** The app defaults to ports 5173, 8000, and
5432; set `WEB_HOST_PORT`, `API_HOST_PORT`, or `POSTGRES_HOST_PORT` in `.env` to
change the host ports.

## Local development

Start a local PostgreSQL 17 instance (with database `lan_messenger`), then from the project root:

```bash
cp .env.example .env
# Set JWT_SECRET to a long, random value in .env.
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

The local frontend is at http://localhost:5173 and the API docs at
http://localhost:8000/docs. Local development uses `DATABASE_URL` from `.env`
(default `postgresql+psycopg://localhost:5432/lan_messenger`).

### Database Migrations (Alembic)

```bash
docker compose exec -T backend alembic upgrade head
```

## API and real-time events

Swagger at `/docs` documents the REST API. The WebSocket protocol is described in
the `WEBSOCKET` section and at `GET /api/websocket`. Connect to
`/ws/chat/{conversation_id}?token=<access_token>` using the authenticated user's
JWT access token. The frontend connects automatically.

Useful routes include:

- `POST /api/auth/register` and `POST /api/auth/login`
- `GET/POST /api/conversations/`; `PUT` and `DELETE /api/conversations/{id}/archive`
- `GET /api/messages/{conversation_id}` and `POST /api/messages/`
- `DELETE /api/messages/{message_id}` with `{"delete_type":"for_me"}` or
  `{"delete_type":"for_everyone"}`
- `POST /api/messages/{message_id}/read` and `PUT /api/messages/{message_id}/reactions`
- `POST` and `DELETE /api/users/me/profile-picture`
- `POST /api/attachments/upload` with `conversation_id` and `file` multipart fields
- `GET /api/messages/{conversation_id}/attachments`

Profile-picture uploads are limited by `MAX_PROFILE_PICTURE_SIZE` (5 MiB by
default). Other uploads use `MAX_UPLOAD_SIZE` (50 MiB by default), are stored under
`UPLOAD_DIR`, and can only be downloaded by conversation members. Supported file
extensions are JPG/JPEG, PNG, GIF, WEBP, PDF, DOC/DOCX, TXT, XLS/XLSX, CSV,
PPT/PPTX, ZIP, MP4, MOV, WEBM, OGG, OPUS, MP3, WAV, and M4A.

## Voice messages

In a supported browser, use the microphone button in a conversation to record a
voice message. Recordings can be paused, resumed, stopped for preview, or
discarded before sending. Sent audio is stored as a conversation attachment and
linked to a regular persisted `voice` message, so it remains in message history
after a refresh and uses the existing sender, conversation, and read-receipt
behavior. Voice uploads use `POST /api/attachments/voice` with multipart
`conversation_id`, `duration_seconds`, and `file` fields. Playback is served by
the authenticated `GET /api/attachments/{attachment_id}/download` route, which
permits conversation participants only. Microphone recording requires browser
microphone permission and a secure context (HTTPS or localhost).

## Message deletion

`DELETE /api/messages/{message_id}` requires a JSON body with `delete_type` set to
`for_me` or `for_everyone`. **Delete for me** records the current user's ID on the
message and hides it from that user's history, including after reconnects; other
participants retain the original. **Delete for everyone** is limited to the
original sender, redacts the stored text and attachment reference, and replaces
the content with “This message was deleted.” for conversation participants.
Connected clients receive immediate WebSocket updates; disconnected clients see
the persisted state when they reconnect. No deletion time limit is currently
enforced. Deleted attachment downloads and shared-file listings are revoked.

## Tests

From the project root:

```bash
docker compose exec -T backend python -m unittest app.test_exceptions app.test_features -v
python3 -m compileall -q backend/app
cd frontend && npm run build
```

Forwarding, pinning, voice/video calling, and notification-preference controls are
not implemented; the Forward and Pin menu entries are disabled.
