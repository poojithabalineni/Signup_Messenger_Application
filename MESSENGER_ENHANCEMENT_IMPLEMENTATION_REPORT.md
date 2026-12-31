# Messenger Enhancement Implementation Report

## Scope
Implemented and integrated Parts 1–9 of the Messenger Application enhancement request against the existing React + Vite, FastAPI, SQLAlchemy (async), PostgreSQL 17, WebSocket, and Docker Compose stack.

## Task Summary

| Task | Feature | Root Cause / Gap | Implementation | Status |
|---|---|---|---|---|
| **Task 1** | Message permission controls (`allow_forward`, `allow_save`, `allow_download`) | Previously React-only state reset on send; missing attachment form fields | Persisted via `ConversationPreference.default_message_permissions` and `MessagePermission`, enforced server-side on forward/save/download APIs | **PASS** (API/DB verified) |
| **Task 2** | Read receipts & unread counts | `IntersectionObserver` threshold mismatch; no batch `read-all` endpoint | Fixed observer in `MessageBubble.jsx`, added `POST /api/messages/{conversation_id}/read-all` respecting `read_receipts_enabled` | **PASS** (API/DB verified) |
| **Task 3** | Large file uploads (up to 100 MB) | Nginx defaulted to 1 MB body limit; 15s Axios timeout; 50 MB `.env` | Added `client_max_body_size 110m` & 300s proxy timeouts in `nginx.conf`, 300s Axios upload timeout, `MAX_UPLOAD_SIZE=104857600`, `AbortController` cancel button | **PASS** (11 MB & 100 MB config verified) |
| **Task 4** | Profile picture visibility | Audit event typo in `update_profile` | Fixed audit event in `users.py` and verified authorized profile-picture references and WS sync | **PASS** (backend verified) |
| **Task 5** | Profile picture crop editor | Raw image uploaded directly with CSS cropping cutting faces | Added `ProfilePictureCropper.jsx` (drag-to-position, zoom in/out, rotate 90°, circle/square preview, reset, canvas export 512×512 JPEG) integrated into `ProfileSettingsDialog.jsx` | **PASS** (Vite build verified) / **NOT VERIFIED** (manual browser drag test) |
| **Task 6** | Conversation timeline & automatic events | Events only stored statically; no chat card, pin, or scheduler trigger | Added `reminder_minutes_before`, `reminded_at`, `triggered_at`, `linked_message_id` to `ConversationEvent`; auto-created pinned chat card on creation; added idempotent `dispatch_due_timeline_events` background job (UTC internally, IST display); updated `TimelineDialog.jsx` | **PASS** (auto-trigger & idempotency verified) |
| **Task 7** | Shared vs personal chat customization | All preferences stored per-user only, never synced to recipient | Added `shared_theme`, `shared_theme_updated_by`, `shared_theme_updated_at` on `Conversation`; added `GET/PUT /api/conversations/{id}/shared-theme` with `conversation.theme_updated` WS broadcast; split `ChatCustomizationDialog.jsx` into **Shared Theme (Everyone)** (including Aurora font) and **Personal (Only Me)** tabs | **PASS** (API/DB verified) |
| **Task 8** | Current & live location sharing | Not implemented | Added `LocationMessage` table & `locations.py` router (`POST /conversations/{id}/location`, `GET /locations/{id}`, `PATCH /locations/{id}`, `POST /locations/{id}/stop`); added `LocationPickerDialog.jsx` (opt-in permission, preview map, 15m/1h/8h live durations), inline map cards in `MessageBubble.jsx`, and WS `location.updated` / `location.stopped` sync | **PASS** (API/DB/auth verified) |
| **Task 9** | One-to-one voice & video calling | Not implemented | Added `CallRecord` table & `calls.py` router (`GET /calls/ice-servers`, `GET /calls/history`, `POST /conversations/{id}/calls`, `accept`, `decline`, `end`), STUN/TURN env config in `config.py`, WebRTC SDP/ICE signaling relay over existing WebSocket in `main.py`, `CallOverlay.jsx` & `CallHistoryDialog.jsx` | **PASS** (signaling API/busy/history verified) / **NOT VERIFIED** (live cross-network TURN media test) |
| **Task 10** | Group Decision Engine inline polls | Proposals only visible in modal | Added `poll_id` on `Message`, inline `poll` card in `MessageBubble.jsx`, real-time `proposal.updated` WS updates | **PASS** (API/DB verified) |
| **Task 11** | Intelligent Priority Inbox | Naive substring matching | Word-boundary/phrase regex matcher with negation lookback (`"Not urgent, please check whenever convenient"` ≠ Urgent), 6 categories, persistent manual overrides | **PASS** (API/DB verified) |

## Database Changes
- Created additive Alembic migration [`0008_enhancements.py`](backend/alembic/versions/0008_enhancements.py) (revising `0007_permissions_and_polls`):
  - `conversations`: `shared_theme` (`JSON`), `shared_theme_updated_by` (`VARCHAR(36)`), `shared_theme_updated_at` (`TIMESTAMPTZ`).
  - `conversation_events`: `reminder_minutes_before` (`INTEGER`), `reminded_at` (`TIMESTAMPTZ`), `triggered_at` (`TIMESTAMPTZ`, indexed), `linked_message_id` (`VARCHAR(36)`).
  - New table `location_messages` (indexed on `conversation_id`, `message_id`, `sender_id`, `expires_at`).
  - New table `call_records` (indexed on `conversation_id`, `caller_id`, `callee_id`, `status`, `created_at`).
- Matching idempotent statements added to `SCHEMA_MIGRATIONS` in `backend/app/database.py`.

## Files Created
- `backend/alembic/versions/0008_enhancements.py`
- `backend/app/routers/locations.py`
- `backend/app/routers/calls.py`
- `backend/app/test_enhancements.py`
- `frontend/src/components/ProfilePictureCropper.jsx`
- `frontend/src/components/LocationPickerDialog.jsx`
- `frontend/src/components/CallOverlay.jsx`
- `frontend/src/components/CallHistoryDialog.jsx`

## Files Modified
- `backend/app/config.py`, `backend/app/models.py`, `backend/app/database.py`, `backend/app/schemas.py`
- `backend/app/background_tasks.py`, `backend/app/main.py`
- `backend/app/routers/timeline.py`, `backend/app/routers/conversations.py`, `backend/app/routers/messages.py`
- `frontend/src/components/ProfileSettingsDialog.jsx`
- `frontend/src/components/ChatCustomizationDialog.jsx`
- `frontend/src/components/TimelineDialog.jsx`
- `frontend/src/components/MessageBubble.jsx`
- `frontend/src/components/MessageList.jsx`
- `frontend/src/components/MessageComposer.jsx`
- `frontend/src/components/ProfilePanel.jsx`
- `frontend/src/pages/Messenger.jsx`

## Environment Variables (Optional TURN for WebRTC)
- `STUN_URLS` (default: `stun:stun.l.google.com:19302,stun:stun1.l.google.com:19302`)
- `TURN_URL`, `TURN_USERNAME`, `TURN_CREDENTIAL`

## Remaining Limitations / Notes
- **Message permissions** enforce app-level API/UI restrictions only; OS-level screenshots or screen recording cannot be prevented.
- **WebRTC media across strict NATs** requires configuring a real TURN server via `TURN_URL` / `TURN_USERNAME` / `TURN_CREDENTIAL`.
- **Interactive browser verification** of drag-cropping, geolocation prompts, live WebRTC audio/video streams, and multi-tab WS sync should be performed manually in two browsers.
