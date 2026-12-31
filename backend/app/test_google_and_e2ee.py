import unittest
import urllib.parse
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException, Response
from sqlalchemy import func, select

from app.database import AsyncSessionLocal, connect_db
from app.models import OAuthState, User
from app.routers.google_auth import (
    GoogleAuthRequest,
    GoogleExchangeRequest,
    google_auth,
    google_callback,
    google_exchange,
    google_login,
    verify_google_id_token,
)


class _FakeURL:
    def __init__(self, scheme="https", netloc="localhost:5443"):
        self.scheme = scheme
        self.netloc = netloc


class _FakeRequest:
    def __init__(self, headers=None, cookies=None, scheme="https", netloc="localhost:5443"):
        self.headers = headers or {"user-agent": "TestBrowser/1.0", "host": netloc, "x-forwarded-proto": scheme}
        self.cookies = cookies or {}
        self.url = _FakeURL(scheme=scheme, netloc=netloc)
        self.client = type("Client", (), {"host": "127.0.0.1"})()


class GoogleOAuthAndE2EETests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await connect_db()

    async def test_google_unconfigured_behavior(self):
        # ID token endpoint returns 503 without leaking env var instructions
        with patch("app.routers.google_auth.settings.google_client_id", ""):
            with self.assertRaises(HTTPException) as ctx:
                await verify_google_id_token("fake-token-123456789012345")
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertNotIn("GOOGLE_CLIENT_ID", str(ctx.exception.detail))

        # OAuth redirect flow redirects cleanly with generic unavailable error
        async with AsyncSessionLocal() as db:
            with patch("app.routers.google_auth.settings.google_client_id", ""), patch(
                "app.routers.google_auth.settings.google_client_secret", ""
            ):
                resp = await google_login(_FakeRequest(), intent="login", db=db)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("auth_error=google_unavailable", resp.headers["location"])

    async def test_oauth_code_pkce_state_nonce_and_ticket_exchange(self):
        suffix = uuid.uuid4().hex[:8]
        email = f"oauth_{suffix}@example.com"
        sub = f"google-oauth-{suffix}"
        pic_url = f"https://lh3.googleusercontent.com/a/{suffix}"

        async with AsyncSessionLocal() as db:
            with patch("app.routers.google_auth.settings.google_client_id", "test-client-id"), patch(
                "app.routers.google_auth.settings.google_client_secret", "test-client-secret"
            ), patch("app.routers.google_auth.settings.google_redirect_uri", "https://localhost:5443/api/auth/google/callback"):
                # 1. Start login -> redirects to accounts.google.com with prompt=select_account & PKCE S256
                start_resp = await google_login(_FakeRequest(), intent="login", db=db)
                self.assertEqual(start_resp.status_code, 302)
                location = start_resp.headers["location"]
                self.assertTrue(location.startswith("https://accounts.google.com/o/oauth2/v2/auth?"))
                query = urllib.parse.parse_qs(urllib.parse.urlparse(location).query)
                self.assertEqual(query["prompt"][0], "select_account")
                self.assertEqual(query["code_challenge_method"][0], "S256")
                state = query["state"][0]
                nonce = query["nonce"][0]

                # Verify state stored in DB
                row = (await db.execute(select(OAuthState).where(OAuthState.state == state))).scalar_one()
                self.assertEqual(row.nonce, nonce)

                # 2. Cancelled auth redirects cleanly
                cancel_resp = await google_callback(
                    _FakeRequest(cookies={"lan_oauth_state": state}),
                    code=None,
                    state=state,
                    error="access_denied",
                    db=db,
                )
                self.assertEqual(cancel_resp.status_code, 302)
                self.assertIn("auth_error=cancelled", cancel_resp.headers["location"])

                # 3. Invalid CSRF state rejected
                csrf_resp = await google_callback(
                    _FakeRequest(cookies={"lan_oauth_state": "wrong-state"}),
                    code="fake-code",
                    state=state,
                    error=None,
                    db=db,
                )
                self.assertEqual(csrf_resp.status_code, 302)
                self.assertIn("auth_error=invalid_state", csrf_resp.headers["location"])

                # 4. Valid callback creates user, stores profile pic, redirects with one-time ticket (no JWT in URL)
                fake_claims = {
                    "sub": sub,
                    "email": email,
                    "email_verified": "true",
                    "name": "OAuth User",
                    "given_name": "OAuth",
                    "family_name": "User",
                    "picture": pic_url,
                    "nonce": nonce,
                }
                with patch(
                    "app.routers.google_auth._exchange_code_sync",
                    return_value={"id_token": "fake.jwt.token"},
                ), patch(
                    "app.routers.google_auth.verify_google_id_token",
                    new=AsyncMock(return_value=fake_claims),
                ):
                    cb_resp = await google_callback(
                        _FakeRequest(cookies={"lan_oauth_state": state}),
                        code="valid-code",
                        state=state,
                        error=None,
                        db=db,
                    )
                self.assertEqual(cb_resp.status_code, 302)
                cb_loc = cb_resp.headers["location"]
                self.assertIn("oauth_ticket=", cb_loc)
                self.assertNotIn("access_token", cb_loc)
                ticket = urllib.parse.parse_qs(urllib.parse.urlparse(cb_loc).query)["oauth_ticket"][0]

                # 5. Exchange ticket for real JWT + refresh token + HttpOnly cookie
                ex_response = Response()
                tokens = await google_exchange(GoogleExchangeRequest(ticket=ticket), _FakeRequest(), ex_response, db=db)
                self.assertTrue(tokens["is_new_user"])
                self.assertEqual(tokens["user"]["email"], email)
                self.assertEqual(tokens["user"]["profile_picture"], pic_url)
                self.assertIn("lan_refresh_token=", ex_response.headers.get("set-cookie", ""))

                # 6. Ticket replay is strictly rejected
                with self.assertRaises(HTTPException) as replay_ctx:
                    await google_exchange(GoogleExchangeRequest(ticket=ticket), _FakeRequest(), Response(), db=db)
                self.assertEqual(replay_ctx.exception.status_code, 401)

    async def test_google_duplicate_prevention_and_safe_verified_linking(self):
        suffix = uuid.uuid4().hex[:8]
        email = f"guser_{suffix}@example.com"
        sub = f"google-sub-{suffix}"
        fake_claims = {
            "sub": sub,
            "email": email,
            "email_verified": "true",
            "name": "Google Tester",
            "given_name": "Google",
            "family_name": "Tester",
        }

        async with AsyncSessionLocal() as db:
            # 1. First login creates user
            with patch("app.routers.google_auth.verify_google_id_token", new=AsyncMock(return_value=fake_claims)):
                res1 = await google_auth(GoogleAuthRequest(credential="x" * 30), _FakeRequest(), Response(), db=db)
            self.assertTrue(res1["is_new_user"])

            # 2. Second login reuses exact same account
            with patch("app.routers.google_auth.verify_google_id_token", new=AsyncMock(return_value=fake_claims)):
                res2 = await google_auth(GoogleAuthRequest(credential="y" * 30), _FakeRequest(), Response(), db=db)
            self.assertFalse(res2["is_new_user"])
            self.assertEqual(res1["user"]["id"], res2["user"]["id"])
            count = (await db.execute(select(func.count(User.id)).where(User.email == email))).scalar()
            self.assertEqual(count, 1)

            # 3. Unverified local email is BLOCKED from auto-linking (anti-hijack)
            unverified_email = f"unver_{suffix}@example.com"
            db.add(
                User(
                    first_name="Unver",
                    last_name="User",
                    full_name="Unver User",
                    username=f"unv_{suffix}",
                    email=unverified_email,
                    email_verified=False,
                    auth_provider="local",
                    password_hash="hashed",
                )
            )
            await db.commit()
            with patch(
                "app.routers.google_auth.verify_google_id_token",
                new=AsyncMock(return_value={"sub": f"sub-unv-{suffix}", "email": unverified_email, "email_verified": "true"}),
            ):
                with self.assertRaises(HTTPException) as ctx:
                    await google_auth(GoogleAuthRequest(credential="z" * 30), _FakeRequest(), Response(), db=db)
                self.assertEqual(ctx.exception.status_code, 409)

            # 4. Verified local email links safely
            verified_email = f"ver_{suffix}@example.com"
            verified_sub = f"sub-ver-{suffix}"
            db.add(
                User(
                    first_name="Ver",
                    last_name="User",
                    full_name="Ver User",
                    username=f"ver_{suffix}",
                    email=verified_email,
                    email_verified=True,
                    auth_provider="local",
                    password_hash="hashed",
                )
            )
            await db.commit()
            with patch(
                "app.routers.google_auth.verify_google_id_token",
                new=AsyncMock(return_value={"sub": verified_sub, "email": verified_email, "email_verified": "true"}),
            ):
                res3 = await google_auth(GoogleAuthRequest(credential="w" * 30), _FakeRequest(), Response(), db=db)
            self.assertFalse(res3["is_new_user"])
            linked = (await db.execute(select(User).where(User.email == verified_email))).scalar_one()
            self.assertEqual(linked.google_sub, verified_sub)
            self.assertEqual(linked.auth_provider, "both")
