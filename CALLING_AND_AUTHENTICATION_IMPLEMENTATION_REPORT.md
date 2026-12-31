# Calling and Authentication Implementation Report

## Root Causes Identified
1. **Incoming calls missed on recipient device:** `calls.py` previously called `manager.broadcast(conv.id, {"event": "call.incoming", ...})`, which only delivered to WebSockets joined to that specific `conversation_id` room. If User B was viewing another chat (or no chat), `call.incoming` never reached them.
2. **No automatic ringing timeout or missed-call records:** Unanswered ringing calls stayed in `ringing` indefinitely and never emitted `"Missed voice call from <Name>."` / `"Missed video call from <Name>."` system messages or `Notification` rows.
3. **Multi-device race condition:** `accept_call` and `decline_call` did not use atomic `UPDATE ... WHERE status IN ('initiating', 'ringing')` guards or broadcast globally to dismiss ringing on other devices.
4. **Call UI gaps:** `CallOverlay.jsx` lacked caller avatar and incoming ringtone; `CallHistoryDialog.jsx` lacked a call-back button.

## Changes Implemented

### Backend
- **`backend/app/config.py`:** Added `CALL_RING_TIMEOUT_SECONDS` (default `45`).
- **`backend/app/websocket_manager.py`:** Added `send_to_user_global(user_id, event)` to deliver events across **all** active authenticated WebSocket connections for a user regardless of which conversation room is open.
- **`backend/app/routers/calls.py`:**
  - Enforced atomic conditional `UPDATE` claims on `accept_call`, `decline_call`, and `end_call` to prevent duplicate acceptance or conflicting states across devices.
  - Added `record_missed_call_notice(db, rec)` creating exactly one system message (`"Missed voice call from <Name>."` / `"Missed video call from <Name>."`) and a `Notification` row, plus global `call.missed` WS event.
  - Added `POST /api/calls/{call_id}/state` for validated WebRTC state transitions (`connecting`, `connected`, `failed`).
  - Delivered `call.incoming`, `call.accepted`, `call.declined`, `call.state`, and `call.ended` globally via `send_to_user_global`.
- **`backend/app/background_tasks.py`:** Added `expire_ringing_calls(db)` in the 5-second background loop to mark unanswered calls older than `call_ring_timeout_seconds` as `missed` exactly once.
- **`backend/app/main.py`:** Updated `call.offer`, `call.answer`, `call.ice`, and `call.ringing` WebSocket relay to route globally to the peer across all active sessions.

### Frontend
- **`frontend/src/components/CallOverlay.jsx`:** Added peer `Avatar` display and Web Audio API incoming ringtone (safe against browser autoplay blocks, cleaned up on accept/decline/end/unmount).
- **`frontend/src/components/CallHistoryDialog.jsx`:** Added contact `Avatar` and **Call back** button (voice/video) to initiate calls directly from call history.
- **`frontend/src/pages/Messenger.jsx`:** Added `call.missed` toast handler, `call.state` handler, and `onCallBack` wiring.

### Token Lifecycle & Voice Messages (Verified Existing)
- **`backend/app/routers/auth.py` & `backend/app/security.py`:** Refresh-token rotation with family-wide reuse detection verified via automated test (`test_4_refresh_token_rotation_and_reuse_detection`).
- **`frontend/src/services/api.ts`:** Automatic 401 refresh with `refreshPromise` deduplication and original-request retry verified in code.
- **Voice messages:** Server-side persistence and attachment permissions verified in `test_bug_fixes.py` / `test_features.py`.

## Verification Results

| Test Scenario | Status | Notes |
|---|---|---|
| Global multi-device WS delivery across different rooms | **PASS** | `test_calling_and_auth` (`test_1`) |
| Missed-call timeout & zero duplicate notices/messages | **PASS** | `test_calling_and_auth` (`test_2`) |
| Atomic accept prevents duplicate accept (`409`) & state transitions | **PASS** | `test_calling_and_auth` (`test_3`) |
| Refresh-token rotation & family revocation on reuse | **PASS** | `test_calling_and_auth` (`test_4`) |
| Full existing regression suite (48 previous tests) | **PASS** | All passing |
| Live two-device WebRTC audio/video media stream over TURN | **NOT VERIFIED** | Requires manual test on two browsers; configure `TURN_URL`/`TURN_USERNAME`/`TURN_CREDENTIAL` for cross-NAT |
| Web Push wake-up for completely closed browsers | **NOT VERIFIED** | Documented limitation; WebSockets alone cannot wake a closed browser |
