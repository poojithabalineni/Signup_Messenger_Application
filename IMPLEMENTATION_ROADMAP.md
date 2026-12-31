# LAN Messenger — Implementation Roadmap (18 Backlog Tasks)

> **Phase 0 Deliverable — No application code modified.**  
> Source of truth: `Messenger_Application_Development_Backlog` (18 tasks across 5 modules: 8× P1, 6× P2, 4× P3).  
> Repository baseline: `main` branch (clean).

---

## 1. Existing Project Architecture Assessment

### 1.1 Verified Technology Stack
- **Frontend:** React 18 (`18.3.1`), JavaScript + TypeScript, Vite (`6.0.7`), Tailwind CSS 4 + custom CSS ([styles.css](file:///Users/poojithabalineni/Signup_Messenger_Application/frontend/src/styles.css)), React Router DOM (`7.1.1`), Axios (`1.7.9`), Lucide React (`0.468.0`).
- **Backend:** Python 3.11, FastAPI (`0.115.6`), Uvicorn (`0.34.0`), Pydantic (`2.10.4`), SQLAlchemy (`>=2.0.36`, async), Alembic (`>=1.14.0`), Psycopg 3 (`>=3.2.0`), `python-jose` (HS256 JWT with `iss`/`aud`), `bcrypt` (`4.2.1`).
- **Database:** PostgreSQL 17 (`postgres:17-alpine` in Docker Compose).
- **Real-Time & Background Jobs:** FastAPI WebSockets + in-memory `ConnectionManager` ([websocket_manager.py](file:///Users/poojithabalineni/Signup_Messenger_Application/backend/app/websocket_manager.py)), single-use DB-backed `WebSocketTicket`, `asyncio` background loops ([background_tasks.py](file:///Users/poojithabalineni/Signup_Messenger_Application/backend/app/background_tasks.py)) with PostgreSQL advisory locks (`pg_try_advisory_lock`).
- **Infrastructure:** Docker + Docker Compose (`postgres`, `backend`, `frontend` via Nginx 1.27).

### 1.2 Existing Modules & Reusable Capabilities
| Area | Existing Implementation | Reusable For Backlog Tasks |
|---|---|---|
| **Auth & Sessions** | `RefreshToken` rotation + reuse detection, `GET/DELETE /api/auth/sessions`, `POST /api/auth/ws-ticket`, DB-backed `_enforce_rate_limit` | **SEC-03** (sessions already built), **COL-05** (401 refresh interceptor in `api.ts`) |
| **Privacy & Blocks** | `User` visibility settings (`last_seen`, `online_status`, `profile_picture`, `read_receipts_enabled`), `BlockedUser`, `GET/PUT /api/users/me/privacy` | **SEC-03** (privacy & blocks already built), **SAFE-01** (block/abuse controls) |
| **Messages & Expiry** | `Message` with `expires_at`, `client_message_id` unique partial index `uq_messages_client_idempotency`, `is_pinned`, `SavedMessage` (`POST/DELETE /api/messages/{id}/save`, `GET /api/messages/saved/all`), `forward`, `date` filter | **SEC-01** (expiry & forward/save enforcement), **COL-03** (can extend `SavedMessage` or link vault items), **COL-05** (idempotency key already in DB!) |
| **Attachments & Voice** | Private local storage (`UPLOAD_DIR`), magic-byte + MIME + quota validation, `GET /api/attachments/{id}/download`, `POST /api/attachments/voice`, `Attachment.is_voice_message`, `duration_seconds` | **SEC-02** (private streaming already exists; needs revocation & signed short-lived access), **VOICE-01** (voice upload & metadata ready) |
| **Groups & Roles** | `Conversation` (`private`/`group`), `administrators` list, `is_member` helper | **COL-01**, **COL-02**, **COL-06** (membership & admin checks) |
| **Notifications & Scheduler** | `Notification` model + `/api/notifications`, `ScheduledMessage` + `dispatch_due_scheduled_messages` | **AI-04** (task reminders), **COL-04** (priority notifications), **SAFE-01** (deadline alerts) |
| **Exception & Logging** | `app/exceptions/` (`AppBaseException`, global handlers, `X-Request-ID` correlation, structured logging) | All 18 tasks |

### 1.3 Existing Limitations & Missing Infrastructure
1. **No AI / LLM / Embedding Provider:** No `OPENAI_API_KEY` / `GEMINI_API_KEY` / Ollama config, and no `pgvector` extension enabled in PostgreSQL yet (**AI-01..06**, **VOICE-01**).
2. **No Speech-to-Text (STT) Provider:** No Whisper / Deepgram / Google STT integration (**VOICE-01**).
3. **No IndexedDB / Service Worker Offline Queue:** Frontend currently stores auth in `localStorage` and has optimistic WebSocket `"sending"` state in memory only (**COL-05**).
4. **No Cryptographic Signing / Issuer Trust Store:** `python-jose` is installed, but no X.509/JWS/VC issuer registry or `cryptography` PKI verification service exists (**SEC-04**).
5. **No Per-Message Permission Policy or Attachment Revocation Table:** Deletion/expiry exists, but not granular `can_forward` / `can_download` / `can_save` or attachment-level `revoked_at` (**SEC-01**, **SEC-02**).
6. **In-Memory WebSocket `ConnectionManager`:** Works for single-instance LAN deployments; multi-replica horizontal scaling would require Redis Pub/Sub (not needed unless scaling beyond 1 backend container).
7. **Legacy `test_api.py`:** Still references `bson.ObjectId` (retired); active PostgreSQL tests live in `test_features.py` and `test_exceptions.py` (24/24 passing).

---

## 2. Existing vs. Proposed Feature Comparison & Gap Analysis

| Task ID | What Already Exists | What Is Missing |
|---|---|---|
| **SEC-01** | `Message.expires_at`, `forward`, `save`, `download_attachment`, `is_member` | `MessagePermission` table, policy evaluator (`allow_forward`, `allow_download`, `allow_save`, per-message `expires_at`), composer policy picker, `PATCH /api/messages/{id}/permissions`, audit events |
| **SEC-02** | Private `UPLOAD_DIR` + authenticated `download_attachment` + `Attachment.deleted_at` | `AttachmentAccess` revocation record, short-lived signed download tokens (`GET /api/attachments/{id}/access`), `POST /api/attachments/{id}/revoke`, UI revoked state |
| **SEC-03** | `GET/DELETE /api/auth/sessions`, `GET/PUT /api/users/me/privacy`, `GET/DELETE /api/blocks` | Unified `GET /api/users/me/security` dashboard endpoint, `SecurityActivity` audit log, location/attachment grant aggregation, dedicated Dashboard UI |
| **SEC-04** | None (only JWT HS256 in `python-jose`) | Standard selection (e.g. JWS/VC with Ed25519/ECDSA via `cryptography`), `TrustedIssuer`, `IssuerKeyVersion`, `CredentialRecord`, `CredentialRevocation`, verify/share UI |
| **COL-01** | `Conversation` (private & group), `administrators`, `WebSocket` broadcast | `ChatWorkspace`, `WorkspaceItem` (docs/links/notes/milestones), `WorkspaceActivity`, workspace APIs + WS events + Conversation Workspace tab |
| **COL-02** | `Conversation` roles, `WebSocket` broadcast, `background_tasks.py` | `DecisionProposal`, `DecisionOption`, `DecisionVote`, `DecisionRecord`, transactional voting, deadline auto-closure, proposal/voting UI |
| **COL-03** | `SavedMessage` (`save`, `unsave`, `GET /api/messages/saved/all`) + `SavedMessagesDialog.jsx` | `VaultItem` (messages, links, attachments, titles), `VaultTag`, `VaultItemTag`, PostgreSQL full-text search (`tsvector` / `GIN`), category filters, source-revocation/deletion markers |
| **COL-04** | `ConversationPreference.notifications_enabled`, `Notification` model | `UserInboxRules`, `MessageCategory` / `ConversationCategory`, deterministic rule engine, `GET /api/inbox/priority`, `PATCH /api/messages/{id}/category`, UI filters |
| **COL-05** | `Message.client_message_id` + partial unique index `uq_messages_client_idempotency` + `message.ack` + `api.ts` 401 refresh | IndexedDB persistent queue (`idb` or native IndexedDB wrapper), `POST /api/messages/sync`, offline queue UI & retry/edit/delete of queued messages |
| **COL-06** | `messages.created_at` IST formatting, `Message.is_pinned` | `ConversationEvent` model, manual/AI event creation, `GET/POST /api/conversations/{id}/timeline`, `PATCH/DELETE /api/timeline/events/{id}`, Timeline tab UI |
| **AI-01** | `GET /api/messages/{id}` text/date search, `Message.expires_at` / deletion | `pgvector` extension (or fallback), `MessageEmbedding`, async embedding worker, authorized semantic search (`POST /api/search/semantic`), Semantic Search UI |
| **AI-02** | `MessageComposer.jsx` draft & tone UI patterns | `UserAISettings`, `AIUsage`, LLM provider adapter (provider-independent), `POST /api/ai/smart-replies`, `GET/PUT /api/users/me/ai-settings`, draft-only UI chips |
| **AI-03** | `Message.read_by` / `read_timestamps` per-user read tracking | `ConversationSummary`, unread interval cursor query, async summarization worker, `GET /api/conversations/catch-up`, Catch-Up Inbox UI |
| **AI-04** | `Notification`, `ScheduledMessage` background worker | `UserTask`, task CRUD (`POST/GET/PATCH/DELETE /api/tasks`), optional NLP extraction with confirmation, reminder worker, Task UI + message action |
| **AI-05** | `MessageComposer.jsx` | `POST /api/ai/rewrite` with size/rate limits, tone modes (`neutral`, `friendly`, `concise`, `professional`), side-by-side preview/apply/discard UI |
| **AI-06** | Depends on AI-01, AI-02, AI-03, AI-04 | `UserAssistantSettings`, scoped tool orchestration, `POST /api/assistant/query`, confirmation gates, Assistant panel UI |
| **VOICE-01** | Voice recording, `POST /api/attachments/voice`, `Attachment.is_voice_message`, `VoiceMessagePlayer.jsx` | `VoiceTranscript`, STT adapter, async transcription job, `GET /api/attachments/{id}/transcript`, `POST .../transcription/retry`, transcript UI |
| **SAFE-01** | `Contact`, `BlockedUser`, `Notification`, `background_tasks.py` | `CheckIn`, `CheckInRecipient`, `LocationShareGrant`, create/acknowledge/cancel/expire endpoints, overdue escalation worker, Check-in UI |

---

## 3. Dependency & Phase-Wise Implementation Sequence

```
Phase 1 (Privacy & Security Foundation):  SEC-01 -> SEC-02 -> SEC-03
                                          (SEC-04 deferred to separate security/standard review)
Phase 2 (Collaboration Foundation):       COL-01, COL-02, COL-03
Phase 3 (Productivity & Sync):            COL-05 (offline sync), COL-04 (priority inbox), COL-06 (timeline - links to COL-01/02)
Phase 4 (Core AI Capabilities):           AI-01 (semantic memory), AI-02 (smart replies), AI-03 (catch-up summaries)
Phase 5 (Advanced AI Productivity):       AI-04 (tasks), AI-05 (tone/clarity), AI-06 (assistant - depends on AI-01..04)
Phase 6 (Voice Intelligence):             VOICE-01 (depends on SEC-02 + background jobs + STT provider)
Phase 7 (Safety & Location):              SAFE-01 (depends on notifications + SEC-03 privacy dashboard)
Phase 8 (Final Verification):             Full regression, security, load, and Docker verification
```

---

## 4. Database Impact & Migration Plan (Alembic)

All schema changes will be managed via **incremental, reversible Alembic migrations** in `backend/alembic/versions/`, preserving all existing user, conversation, message, and attachment records:
- **Phase 1 Migration (`0002_security_permissions`):** `message_permissions`, `attachment_access`, `security_activities` + indexes on `message_id`, `attachment_id`, `user_id`, `expires_at`, `revoked_at`.
- **Phase 2 Migration (`0003_collaboration`):** `chat_workspaces`, `workspace_items`, `workspace_activities`, `decision_proposals`, `decision_options`, `decision_votes`, `decision_records`, `vault_items`, `vault_tags`, `vault_item_tags` (with GIN full-text index on `vault_items`).
- **Phase 3 Migration (`0004_productivity_sync`):** `user_inbox_rules`, `message_categories`, `conversation_events` (reusing existing `uq_messages_client_idempotency` for COL-05).
- **Phase 4–5 Migration (`0005_ai_features`):** `user_ai_settings`, `ai_usage`, `message_embeddings` (with `pgvector` if approved, or JSONB/float array fallback), `conversation_summaries`, `user_tasks`, `user_assistant_settings`.
- **Phase 6 Migration (`0006_voice_transcripts`):** `voice_transcripts` (`attachment_id` unique FK, `status`, `transcript_text`, `language`, `model_version`).
- **Phase 7 Migration (`0007_safety_checkins`):** `check_ins`, `check_in_recipients`, `location_share_grants` (time-limited, revocable).

---

## 5. External Integration Assessment & Decisions Required

| Integration | Used By | Options / Provider-Independent Boundary | Decision / Credential Needed |
|---|---|---|---|
| **LLM Provider** | AI-02, AI-03, AI-04 (optional), AI-05, AI-06, VOICE-01 (summary) | Abstract `LLMProvider` interface in `app/services/ai_provider.py` supporting OpenAI-compatible HTTP APIs, Gemini API, or local Ollama (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`) | Choose provider & supply API key in `.env` (or local Ollama); app falls back gracefully when unconfigured |
| **Embeddings & Vector Store** | AI-01 | `pgvector` extension in PostgreSQL (`pgvector/pgvector:pg17` Docker image) via `EmbeddingProvider` | Approve switching `docker-compose.yml` image from `postgres:17-alpine` to `pgvector/pgvector:pg17` (data-compatible with PG17) |
| **Speech-to-Text (STT)** | VOICE-01 | Abstract `STTProvider` interface (OpenAI Whisper API / Deepgram / local `faster-whisper`) | Choose STT provider & credentials in `.env` |
| **Digital Credentials Standard** | SEC-04 | JWS / W3C Verifiable Credentials (`Ed25519` via Python `cryptography`) + trusted issuer registry | Separate security & standard review before Phase 1B/SEC-04 implementation |

---

## 6. Testing Strategy

- **Backend (`unittest` / `pytest`):** Unit + PostgreSQL integration tests for every task covering:
  - Happy paths, boundary inputs, and invalid payloads (`422`).
  - Authorization & IDOR checks (non-participants, non-senders, blocked users, removed group members).
  - Lifecycle & concurrency (expired/deleted messages, revoked attachments, concurrent votes, idempotent offline sync retries, duplicate background job prevention).
  - External provider outage simulation (mocked LLM/STT timeouts & 5xx errors ensuring core chat stays unaffected).
- **Frontend:** Vite production build (`npm run build`), component & state tests for loading/empty/error states, IndexedDB queue persistence, and auth expiration handling.
- **Security & Regression:** Re-run full `app.test_exceptions` + `app.test_features` + new phase test suites after every phase.

---

**Next Step:** Review this roadmap and confirm approval to begin **Phase 1 (SEC-01, SEC-02, SEC-03)** — and confirm your preference for **LLM / STT / `pgvector`** when we reach Phases 4–6.
