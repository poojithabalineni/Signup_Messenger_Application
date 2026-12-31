# LAN Messenger — Centralized Test Case Register (`TEST_CASES.md`)

> Results recorded from actual Pytest execution (`33 passed in 11.25s`, coverage `35.8%`) against the isolated `lan_messenger_test` PostgreSQL database.

| Test Case ID | Feature Name | Test Scenario | Expected Result | Actual Result | Status | Remarks |
| --- | --- | --- | --- | --- | --- | --- |
| TC-AUTH-01 | Authentication | Login with valid credentials & fetch `/api/users/me` | HTTP 200 with tokens & matching user | HTTP 200, tokens returned & email matched | Pass | `test_authentication.py` |
| TC-AUTH-02 | Authentication | Login with wrong password | HTTP 401 rejected | HTTP 401 returned | Pass | `test_authentication.py` |
| TC-AUTH-03 | Authentication | Check available username | HTTP 200 `available: true` | HTTP 200 `available: true` | Pass | `test_authentication.py` |
| TC-AUTH-04 | JWT | Encode & decode access token roundtrip | Matching `sub` claim | Returned matching `user_id` via `decode_access_token` | Pass | `test_authentication.py` |
| TC-AUTH-05 | Authentication | Logout revokes refresh token | HTTP 200 | HTTP 200 returned | Pass | `test_authentication.py` |
| TC-AUTH-06 | Password Recovery | Forgot password for nonexistent email | HTTP 200, SMTP not called | HTTP 200, mock SMTP not awaited | Pass | `test_authentication.py` |
| TC-AUTH-07 | Google OAuth | Check `/api/auth/google/status` | HTTP 200 `flow: oauth2_code` | HTTP 200 `flow: oauth2_code` | Pass | `test_authentication.py` |
| TC-PROF-01 | Profile | Get `/api/users/me` | HTTP 200, no `password_hash` exposed | HTTP 200, `password_hash` absent | Pass | `test_user_profile.py` |
| TC-PROF-02 | Profile | Update `full_name` and `about` | HTTP 200, fields persisted | HTTP 200, updated fields returned | Pass | `test_user_profile.py` |
| TC-PROF-03 | Profile | Search peer via `GET /api/users/?search=` | Peer returned in results | Peer ID found in response | Pass | `test_user_profile.py` |
| TC-PROF-04 | Profile | Unauthenticated profile access | HTTP 401/403 | Rejected without auth | Pass | `test_user_profile.py` |
| TC-MSG-01 | Messaging | Send (`POST /api/messages/`), edit, and list | Message edited & visible to peer | HTTP 201/200, `is_edited: true` | Pass | `test_messaging.py` |
| TC-MSG-02 | Avatar Stickers | Send `[[STICKER:...]]` token message | Persists verbatim in DB | Token persisted verbatim | Pass | `test_messaging.py` |
| TC-MSG-03 | Messaging | Delete message with `delete_type: for_me` | Preserved for peer | Peer still sees message | Pass | `test_messaging.py` |
| TC-MSG-04 | Disappearing Msgs | Enable 24h disappearing timer | HTTP 200 `duration_seconds: 86400` | HTTP 200 `86400` | Pass | `test_messaging.py` |
| TC-CHAT-01 | Groups & Archive | Create group (`POST /api/groups/`) & archive toggle | HTTP 201/200 | Group created, archived & restored | Pass | `test_chat_management.py` |
| TC-CHAT-02 | Swipe Actions | Lock PIN, mute, favourite, clear, report | All persist & wrong PIN rejected (403) | All passed | Pass | `test_chat_management.py` |
| TC-UPL-01 | File Uploads | Upload PNG (`POST /api/attachments/upload`) with download disabled | Download returns 403; preview returns 200 | Download 403; preview 200 | Pass | `test_file_uploads.py` |
| TC-UPL-02 | File Validation | Upload `.exe` executable | Rejected with 400/415 | Rejected | Pass | `test_file_uploads.py` |
| TC-VOI-01 | Voice Messages | Upload WebM voice note (`POST /api/attachments/voice`) | HTTP 201, `is_voice_message: true` | HTTP 201, duration matched `4.5s` | Pass | `test_voice_messages.py` |
| TC-VOI-02 | Voice Messages | Reject empty voice file | HTTP 400 | HTTP 400 returned | Pass | `test_voice_messages.py` |
| TC-CALL-01 | Video Calls | Fetch ICE server config (authenticated) | HTTP 200 with `ice_servers` | HTTP 200 with `ice_servers` | Pass | `test_video_calls.py` |
| TC-CALL-02 | Video Calls | 1:1 video call start/accept/dup/end/history | Duplicate accept rejected; recorded in history | All lifecycle assertions passed | Pass | `test_video_calls.py` |
| TC-CALL-03 | Group Calls | Initiate group voice call (3 members) | HTTP 201 `is_group: true`, count 3 | HTTP 201 `is_group: true`, count 3 | Pass | `test_video_calls.py` |
| TC-WS-01 | WebSockets | Issue WS ticket for conversation member | HTTP 200 with ticket & TTL | HTTP 200 with ticket & TTL > 0 | Pass | `test_websockets.py` |
| TC-WS-02 | WebSockets | Reject WS ticket for non-member | HTTP 401/403 | Rejected | Pass | `test_websockets.py` |
| TC-SEC-01 | Security | Reject tampered Bearer token | HTTP 401 | HTTP 401 returned | Pass | `test_security.py` |
| TC-SEC-02 | Security | Blocked user cannot message or call | HTTP 403 for both | HTTP 403 for both | Pass | `test_security.py` |
| TC-SEC-03 | E2EE Security | Reject JWK containing private key `"d"` (`PUT /api/e2ee/keys`) | HTTP 400 | HTTP 400 returned | Pass | `test_security.py` |
| TC-EXC-01 | Health | GET `/api/health` | HTTP 200 `status: healthy` | HTTP 200 `status: healthy` | Pass | `test_exception_handling.py` |
| TC-EXC-02 | Exceptions | Invalid UUID on conversation GET | HTTP 400/422 (never 500) | Handled safely without 500 | Pass | `test_exception_handling.py` |
| TC-EXC-03 | Exceptions | Nonexistent conversation UUID | HTTP 403/404 | Handled safely | Pass | `test_exception_handling.py` |
| TC-EXC-04 | Exceptions | Google auth error hides secrets | No `GOOGLE_CLIENT_SECRET` in response | No secret leaked | Pass | `test_exception_handling.py` |
