# LAN Messenger — Automated Testing Guide (`TESTING.md`)

## 1. What Is Pytest and Why We Use It
**Pytest** is Python's standard automated testing framework. In LAN Messenger it acts as our regression safety net: whenever you add a feature, fix a bug, or refactor code, running `pytest` quickly confirms that authentication, messaging, uploads, voice notes, calling, security rules, and exception handling still work as expected.

## 2. Testing Architecture
- **Isolated PostgreSQL test database**: `backend/tests/conftest.py` automatically creates and uses a dedicated `lan_messenger_test` database and overrides FastAPI's `get_db` dependency so the production `lan_messenger` database is **never** modified.
- **Mocked external services**: Outbound SMTP emails (`send_otp_email`, `send_password_reset_email`, `send_account_recovery_email`, `send_invite_email`) are mocked via `pytest-mock` (`AsyncMock`).
- **Real FastAPI routing**: `fastapi.testclient.TestClient` exercises full request validation, dependencies, JWT verification, database persistence, and JSON serialization.

## 3. Folder & File Guide
```text
pytest.ini                         # Pytest discovery, asyncio mode, and markers
.coveragerc                        # Coverage source, omit rules, and HTML output config
TESTING.md                         # This guide
TEST_CASES.md                      # Centralized test case register
backend/tests/
  __init__.py                      # Package marker
  conftest.py                      # Isolated test DB, TestClient, auth & mock SMTP fixtures
  test_authentication.py           # Login, JWT roundtrip, logout, username check, OAuth status
  test_user_profile.py             # Profile read/update, user search, auth requirement
  test_messaging.py                # Text messages, edit, sticker token, delete-for-me, disappearing
  test_chat_management.py          # Groups, archive, lock/unlock PIN, mute, favourite, clear, report
  test_file_uploads.py             # Valid PNG upload, permission enforcement, executable blocking
  test_voice_messages.py           # Voice note upload + duration, empty upload rejection
  test_video_calls.py              # ICE config, 1:1 video call lifecycle, group voice call initiation
  test_websockets.py               # WebSocket ticket issuance & non-member rejection
  test_security.py                 # Invalid JWT, blocked user rules, E2EE private-key rejection
  test_exception_handling.py       # Health check, invalid UUID, missing conv, safe error text
```

## 4. How Fixtures Work (`backend/tests/conftest.py`)
- `test_engine`: Session-scoped async engine connected strictly to `lan_messenger_test` (creates all tables before the run, drops them afterwards).
- `db_session`: Per-test async SQLAlchemy session with automatic rollback.
- `mock_smtp`: Replaces outbound email senders with `AsyncMock`.
- `client`: FastAPI `TestClient` with `get_db` overridden to the isolated test DB.
- `make_user`: Factory fixture that creates unique persisted test users.
- `auth_headers`: Builds `Authorization: Bearer <jwt>` headers for any test user.

## 5. How to Run Tests
Run inside the backend Docker container:
```bash
# Run all Pytest tests
docker compose exec -T backend pytest -v

# Run a single module or marker
docker compose exec -T backend pytest tests/test_authentication.py -v
docker compose exec -T backend pytest -m security -v

# Run with terminal coverage report (missing lines)
docker compose exec -T backend pytest --cov=app --cov-report=term-missing

# Generate HTML coverage report (saved to backend/htmlcov/index.html)
docker compose exec -T backend pytest --cov=app --cov-report=html
```

## 6. Debugging Failures
- Use `-vv --tb=long` for full tracebacks.
- Use `-k <test_name>` to run a single failing test.
- Use `-x` to stop at the first failure.

## 7. Adding Tests for Future Features
1. Add a marker in `pytest.ini` if introducing a new domain.
2. Create `backend/tests/test_<feature>.py`.
3. Reuse `client`, `make_user`, and `auth_headers` fixtures from `conftest.py`.
4. Add positive, negative, and edge-case assertions.
5. Update `TEST_CASES.md` with the new test case IDs and execution results.
