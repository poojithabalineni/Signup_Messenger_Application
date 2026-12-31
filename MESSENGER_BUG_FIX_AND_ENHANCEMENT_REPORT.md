# Messenger Bug Fix & Enhancement Report

## 1. Identified Problems & Root Causes

| # | Feature Area | Original Problem | Root Cause | Severity |
|---|---|---|---|---|
| 1 | **Message Permissions (Forward, Save, Download)** | Recipients could still access restricted actions on attachments/voice; disabled permissions reset to enabled after logout/login. | (a) `uploadFile` / `sendVoiceMessage` in `Messenger.jsx` and `store_attachment` in `attachments.py` did not accept or persist `allow_forward` / `allow_save` / `allow_download`. (b) `messagePermissions` was stored only in React `useState` and reset after sending/logout. | **High** |
| 2 | **Read Receipts & Unread Counts** | Opening a conversation and reading messages left the unread count stuck at 1, 2, or 3. | (a) `MessageBubble.jsx` used `IntersectionObserver` with `threshold: 0.25` while checking `entry.intersectionRatio >= 0.6`, so tall/partially visible messages never triggered `onRead`. (b) No batch `POST /api/messages/{conversation_id}/read-all` endpoint existed to clear unread messages upon opening a conversation. | **High** |
| 3 | **File & Attachment Uploads (11 MB failing)** | Small files (~10 KB) worked, but uploads ≥ 1 MB (e.g. 11 MB) failed. | (a) `frontend/nginx.conf` had no `client_max_body_size`, so Nginx defaulted to **1 MB** and returned `413`. (b) `frontend/src/services/api.ts` enforced a 15-second global timeout, aborting larger uploads. (c) `backend/app/config.py` defaulted `MAX_UPLOAD_SIZE` to 50 MB instead of 100 MB. | **High** |
| 4 | **Profile Picture Visibility** | Uploader saw their new profile picture, but other users didn't see updates cleanly or audit logs were wrong. | (a) `users.py` `update_profile` had a copy-paste audit event (`privacy.settings.updated`). (b) `Messenger.jsx` only updated `user.profile_updated` when a user was connected in an active WS room; `ConversationSidebar` and `Avatar.jsx` needed resilient error handling and no stale object URL reuse. | **Medium** |
| 5 | **Group Decision Engine (Inline Polls)** | Polls/proposals only appeared inside the separate `DecisionsDialog` modal, not in the group chat message timeline. | `decisions.py` `create_proposal` did not create a `Message` (`message_type="poll"`) in the conversation, and `MessageBubble.jsx` had no interactive poll card renderer. | **High** |
| 6 | **Intelligent Priority Inbox** | Basic substring matching misclassified negation (e.g. `"Not urgent, FYI"`) and missed Important, Personal, and Low categories. | `inbox.py` `_classify_message_rule_based` used naive `kw in text` checks for only Urgent/Work without word boundaries, negation handling, confidence scoring, or full category rules. | **Medium** |

---

## 2. Database Changes (Non-Destructive Alembic Migration `0007_permissions_and_polls`)
- `conversation_preferences`: add nullable/defaulted JSON column `default_message_permissions` (`{"allow_forward": true, "allow_save": true, "allow_download": true}`) so sender permission defaults persist in PostgreSQL across refreshes, logout/login, and devices.
- `messages`: add nullable `poll_id VARCHAR(36)` (with index) referencing `decision_proposals.id` (`ON DELETE SET NULL`) so group polls appear natively in the chat message timeline.

Existing records are preserved without dropping or altering existing data.

---

## 3. Planned Fixes & Affected Files

### Backend
- `backend/app/models.py`: add `default_message_permissions` on `ConversationPreference`, `poll_id` on `Message`.
- `backend/alembic/versions/0007_permissions_and_polls.py`: idempotent additive migration.
- `backend/app/config.py` & `.env.example`: raise default `MAX_UPLOAD_SIZE` to `104857600` (100 MB).
- `backend/app/schemas.py`: add `default_message_permissions` to `ConversationPreferenceUpdate`.
- `backend/app/routers/conversations.py`: return & persist `default_message_permissions` in `preferences`.
- `backend/app/routers/attachments.py`: accept optional `allow_forward`, `allow_save`, `allow_download` form fields on `/upload` and `/voice`, persist `MessagePermission` on the created message.
- `backend/app/routers/messages.py`: add `POST /api/messages/{conversation_id}/read-all` (respects `read_receipts_enabled`, broadcasts `message.read`), include serialized `poll` in `detailed_message_response` when `poll_id` is set.
- `backend/app/routers/decisions.py`: create a `message_type="poll"` message in the conversation when a proposal is created and broadcast `message.received`.
- `backend/app/routers/inbox.py`: upgrade `_classify_message_rule_based` with regex word boundaries, phrase matching, negation detection, conflict weighting, confidence thresholds, and all 6 categories (`urgent`, `important`, `work`, `personal`, `low`, `neutral`).
- `backend/app/routers/users.py`: fix copy-paste audit event in `update_profile` to `profile.updated`.

### Frontend
- `frontend/nginx.conf`: add `client_max_body_size 110m;` and proxy upload timeouts (`300s`).
- `frontend/src/services/api.ts`: allow longer timeout on `FormData` uploads.
- `frontend/src/components/MessageBubble.jsx`: fix `IntersectionObserver` threshold (`0.1` with `entry.isIntersecting`), add interactive `PollMessageCard` directly in the chat timeline, and show clear restricted state.
- `frontend/src/components/AttachmentPreview.jsx`: show clear "Download disabled by sender" state when `allow_download === false` for recipients.
- `frontend/src/components/MessageComposer.jsx`: display file sizes, allow upload cancellation via `AbortController`, persist permissions via callback, and raise accepted limit messaging to 100 MB.
- `frontend/src/pages/Messenger.jsx`: load/persist `default_message_permissions` via `PUT /api/conversations/{id}/preferences`, send permissions on text, file, and voice uploads, call `read-all` when opening/viewing a visible conversation (and for incoming messages when visible), update inline poll cards on `proposal.updated`, and support upload cancellation.

---

## 4. Security Implications
- All permission restrictions (`allow_forward`, `allow_save`, `allow_download`) are enforced server-side on API routes and attachment downloads; UI never claims to prevent screenshots or external screen recordings.
- No public upload paths are exposed; all downloads require JWT auth or a scoped short-lived signed token.
- `client_max_body_size` is explicitly capped at `110m` in Nginx while FastAPI strictly enforces `MAX_UPLOAD_SIZE` (default 100 MB) and `USER_STORAGE_QUOTA_BYTES` using chunked streaming.
- Priority Inbox classification runs 100% locally on deterministic rules without sending private messages to external AI services.

---

## 5. Testing Plan (Two Separate User Accounts + Outsider)
1. Permissions: User A disables all 3 permissions, sends text + attachment to User B; verify User B gets `403` on forward/save/download; verify permissions persist after reload and fresh DB query.
2. Read receipts: User A sends 3 messages; User B opens conversation (`read-all`); verify `unread_count == 0` in conversation list; verify `read_receipts_enabled=False` is respected.
3. Large uploads: Upload 10 KB, 1 MB, 5 MB, 11 MB files through FastAPI & verify 100 MB limit config + rejection when exceeding limit.
4. Profile picture: User A uploads & updates picture; verify User B sees the new URL and can fetch it via authorized endpoint.
5. Inline group polls: User A creates a poll in a group conversation; verify a `message_type="poll"` message exists in `message_history`; multiple members vote; verify vote counts and close behavior.
6. Priority Inbox: Verify `urgent`, `important`, `work`, `personal`, `low`, `neutral`, negation (`"Not urgent, please check whenever convenient"`), and persistent manual override.
