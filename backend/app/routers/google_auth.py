"""Google OAuth 2.0 / OpenID Connect authentication router.

Implements both:
1. Standard OAuth 2.0 Authorization Code flow with PKCE (S256), CSRF state, OIDC nonce,
   server-side token exchange, and one-time exchange ticket (matches ChatGPT/Canva UX).
2. Direct ID-token verification endpoint (POST /api/auth/google) using Google's official
   `google-auth` library for RS256 signature, issuer, audience, and expiration checks.

Security guarantees:
- Client secret stays strictly on the backend.
- Never auto-links an existing local account unless its email is verified.
- Never exposes configuration instructions or internal secrets to end users.
- Prevents open redirects, CSRF, token replay, and duplicate accounts.
"""

import asyncio
import base64
import hashlib
import logging
import re
import secrets
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import OAuthState, User
from app.routers.auth import _client_ip, _enforce_rate_limit
from app.security import create_access_token, create_refresh_token, hash_password
from app.utils import public_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["AUTHENTICATION"])

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
VALID_GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
STATE_COOKIE_NAME = "lan_oauth_state"
REFRESH_COOKIE_NAME = "lan_refresh_token"
STATE_TTL_SECONDS = 600
TICKET_TTL_SECONDS = 120


class GoogleAuthRequest(BaseModel):
    credential: str = Field(min_length=20, max_length=4096)


class GoogleExchangeRequest(BaseModel):
    ticket: str = Field(min_length=20, max_length=256)


def _hash_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _request_scheme(request: Request) -> str:
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if proto in {"http", "https"}:
        return proto
    return request.url.scheme or "http"


def _request_origin(request: Request) -> str:
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc).split(",")[0].strip()
    scheme = _request_scheme(request)
    if host:
        return f"{scheme}://{host}"
    if settings.lan_public_url:
        return settings.lan_public_url
    return settings.cors_origins[0] if settings.cors_origins else "http://localhost:5173"


def _is_safe_origin(origin: str) -> bool:
    if not origin:
        return False
    parsed = urllib.parse.urlparse(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    normalized = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    allowed = {o.rstrip("/") for o in settings.cors_origins}
    if settings.lan_public_url:
        allowed.add(settings.lan_public_url.rstrip("/"))
    if normalized in allowed:
        return True
    hostname = (parsed.hostname or "").lower()
    # Allow localhost and private RFC1918 LAN addresses for LAN Messenger deployments.
    if hostname in {"localhost", "127.0.0.1"} or hostname.endswith(".local"):
        return True
    if re.match(r"^(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})$", hostname):
        return True
    return False


def _resolve_frontend_origin(request: Request) -> str:
    origin = _request_origin(request)
    if _is_safe_origin(origin):
        return origin.rstrip("/")
    if settings.lan_public_url:
        return settings.lan_public_url.rstrip("/")
    return settings.cors_origins[0].rstrip("/") if settings.cors_origins else "http://localhost:5173"


def _resolve_redirect_uri(request: Request, frontend_origin: str) -> str:
    if settings.google_redirect_uri:
        return settings.google_redirect_uri
    return f"{frontend_origin}/api/auth/google/callback"


def _is_oauth_code_configured() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def _error_redirect(frontend_origin: str, code: str, intent: str = "login") -> RedirectResponse:
    path = "/register" if intent == "signup" else "/login"
    response = RedirectResponse(url=f"{frontend_origin}{path}?auth_error={urllib.parse.quote(code)}", status_code=302)
    response.delete_cookie(STATE_COOKIE_NAME, path="/api/auth/google")
    return response


def _verify_google_id_token_sync(raw_id_token: str, expected_nonce: Optional[str] = None) -> dict:
    """Verify RS256 signature, issuer, audience, expiration, and optional nonce via google-auth."""
    claims = google_id_token.verify_oauth2_token(
        raw_id_token,
        google_requests.Request(),
        settings.google_client_id,
    )
    if claims.get("iss") not in VALID_GOOGLE_ISSUERS:
        raise ValueError("Invalid Google token issuer")
    if claims.get("aud") != settings.google_client_id:
        raise ValueError("Invalid Google token audience")
    exp = int(claims.get("exp") or 0)
    if exp <= int(datetime.now(timezone.utc).timestamp()):
        raise ValueError("Google token expired")
    if expected_nonce is not None:
        token_nonce = claims.get("nonce") or ""
        if not token_nonce or not secrets.compare_digest(str(token_nonce), str(expected_nonce)):
            raise ValueError("Invalid OIDC nonce")
    return claims


async def verify_google_id_token(id_token: str, expected_nonce: Optional[str] = None) -> dict:
    """Async wrapper for verifying a Google ID token using Google's official library."""
    if not settings.google_client_id:
        logger.warning("Google Sign-In requested but GOOGLE_CLIENT_ID is not configured.")
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GOOGLE_AUTH_UNAVAILABLE",
                "message": "Google sign-in is temporarily unavailable. Please use email and password.",
            },
        )
    try:
        claims = await asyncio.to_thread(_verify_google_id_token_sync, id_token, expected_nonce)
    except (ValueError, GoogleAuthError, requests.RequestException) as exc:
        logger.warning("Google ID token verification failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_GOOGLE_TOKEN", "message": "Invalid or expired Google credential."},
        )

    if str(claims.get("email_verified", "")).lower() != "true":
        raise HTTPException(
            status_code=403,
            detail={"code": "GOOGLE_EMAIL_UNVERIFIED", "message": "Your Google email address must be verified."},
        )
    return claims


def _exchange_code_sync(code: str, redirect_uri: str, code_verifier: str) -> dict:
    resp = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": code_verifier,
        },
        timeout=10,
    )
    if resp.status_code != 200:
        logger.warning("Google token exchange returned HTTP %s", resp.status_code)
        raise ValueError("Token exchange failed")
    return resp.json()


async def _unique_username(db: AsyncSession, email: str, name: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_.-]", "", (email.split("@")[0] or name).lower())[:20] or "user"
    candidate = base
    for _ in range(10):
        exists = (await db.execute(select(User.id).where(func.lower(User.username) == candidate.lower()))).scalar_one_or_none()
        if not exists:
            return candidate
        candidate = f"{base[:18]}_{secrets.token_hex(2)}"
    return f"user_{secrets.token_hex(4)}"


async def _resolve_or_create_google_user(db: AsyncSession, claims: dict) -> tuple[User, bool]:
    """Authenticate an existing Google user, safely link a verified local user, or create a new user."""
    google_sub = str(claims["sub"])
    email = str(claims["email"]).lower().strip()
    given = (claims.get("given_name") or claims.get("name") or email.split("@")[0]).strip()[:50]
    family = (claims.get("family_name") or "").strip()[:50]
    full_name = (claims.get("name") or f"{given} {family}".strip()).strip()[:100]
    picture = str(claims.get("picture") or "").strip()
    safe_picture = picture[:500] if picture.startswith("https://") else None
    now = datetime.now(timezone.utc)

    # 1. Existing user linked by immutable Google subject identifier
    user = (await db.execute(select(User).where(User.google_sub == google_sub))).scalar_one_or_none()
    if user:
        user.status = "online"
        user.last_seen = now
        if safe_picture and not user.profile_picture:
            user.profile_picture = safe_picture
        await db.commit()
        await db.refresh(user)
        return user, False

    # 2. Existing user matched by email: ONLY link if the existing local email is verified
    existing_by_email = (await db.execute(select(User).where(func.lower(User.email) == email))).scalar_one_or_none()
    if existing_by_email:
        if not existing_by_email.email_verified:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EMAIL_UNVERIFIED_LINK_BLOCKED",
                    "message": "An account with this email already exists and is not yet verified. Sign in with your password and verify your email first.",
                },
            )
        existing_by_email.google_sub = google_sub
        if existing_by_email.auth_provider == "local":
            existing_by_email.auth_provider = "both"
        if safe_picture and not existing_by_email.profile_picture:
            existing_by_email.profile_picture = safe_picture
        existing_by_email.status = "online"
        existing_by_email.last_seen = now
        await db.commit()
        await db.refresh(existing_by_email)
        return existing_by_email, False

    # 3. Create new verified Google user (no password prompt needed)
    username = await _unique_username(db, email, full_name)
    user = User(
        first_name=given or "User",
        last_name=family or "",
        full_name=full_name or username,
        username=username,
        email=email,
        email_verified=True,
        auth_provider="google",
        google_sub=google_sub,
        profile_picture=safe_picture,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        status="online",
        last_seen=now,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user, True


def _set_refresh_cookie(response: Response, request: Request, refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        samesite="lax",
        secure=_request_scheme(request) == "https",
        path="/api/auth",
    )


@router.get("/google/status", summary="Check whether Google OAuth 2.0 is available")
async def google_auth_status():
    return {
        "enabled": _is_oauth_code_configured(),
        "flow": "oauth2_code",
    }


@router.get("/google/login", summary="Start Google OAuth 2.0 Authorization Code flow with PKCE")
async def google_login(
    request: Request,
    intent: str = Query(default="login"),
    db: AsyncSession = Depends(get_db),
):
    safe_intent = "signup" if intent == "signup" else "login"
    frontend_origin = _resolve_frontend_origin(request)

    if not _is_oauth_code_configured():
        logger.warning(
            "Google OAuth login attempted but GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are not both set in .env."
        )
        return _error_redirect(frontend_origin, "google_unavailable", safe_intent)

    now = datetime.now(timezone.utc)
    # Opportunistic cleanup of expired state rows
    await db.execute(delete(OAuthState).where(OAuthState.expires_at < now))

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(48)
    redirect_uri = _resolve_redirect_uri(request, frontend_origin)

    db.add(
        OAuthState(
            state=state,
            nonce=nonce,
            code_verifier=code_verifier,
            redirect_uri=redirect_uri,
            frontend_origin=frontend_origin,
            intent=safe_intent,
            expires_at=now + timedelta(seconds=STATE_TTL_SECONDS),
            created_at=now,
        )
    )
    await db.commit()

    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": _pkce_challenge(code_verifier),
        "code_challenge_method": "S256",
        "prompt": "select_account",
        "access_type": "online",
    }
    auth_url = f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"
    response = RedirectResponse(url=auth_url, status_code=302)
    response.set_cookie(
        key=STATE_COOKIE_NAME,
        value=state,
        max_age=STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_request_scheme(request) == "https",
        path="/api/auth/google",
    )
    return response


@router.get("/google/callback", summary="Handle Google OAuth 2.0 redirect callback")
async def google_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    fallback_origin = _resolve_frontend_origin(request)
    if error:
        err_code = "cancelled" if error == "access_denied" else "oauth_failed"
        return _error_redirect(fallback_origin, err_code)

    if not code or not state:
        return _error_redirect(fallback_origin, "invalid_state")

    now = datetime.now(timezone.utc)
    oauth_state = (await db.execute(select(OAuthState).where(OAuthState.state == state))).scalar_one_or_none()
    if not oauth_state or oauth_state.used_at is not None or oauth_state.expires_at < now:
        return _error_redirect(fallback_origin, "invalid_state")

    cookie_state = request.cookies.get(STATE_COOKIE_NAME)
    if cookie_state and not secrets.compare_digest(cookie_state, state):
        return _error_redirect(oauth_state.frontend_origin, "invalid_state", oauth_state.intent)

    if not _is_oauth_code_configured():
        return _error_redirect(oauth_state.frontend_origin, "google_unavailable", oauth_state.intent)

    try:
        token_payload = await asyncio.to_thread(
            _exchange_code_sync,
            code,
            oauth_state.redirect_uri,
            oauth_state.code_verifier,
        )
        raw_id_token = token_payload.get("id_token")
        if not raw_id_token:
            return _error_redirect(oauth_state.frontend_origin, "oauth_failed", oauth_state.intent)
        claims = await verify_google_id_token(raw_id_token, expected_nonce=oauth_state.nonce)
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        err_code = "email_unverified" if detail.get("code") == "GOOGLE_EMAIL_UNVERIFIED" else "oauth_failed"
        return _error_redirect(oauth_state.frontend_origin, err_code, oauth_state.intent)
    except (ValueError, requests.RequestException):
        return _error_redirect(oauth_state.frontend_origin, "oauth_failed", oauth_state.intent)

    try:
        user, is_new_user = await _resolve_or_create_google_user(db, claims)
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        if detail.get("code") == "EMAIL_UNVERIFIED_LINK_BLOCKED":
            return _error_redirect(oauth_state.frontend_origin, "email_unverified_link", oauth_state.intent)
        return _error_redirect(oauth_state.frontend_origin, "oauth_failed", oauth_state.intent)

    # Issue a short-lived, single-use opaque ticket (never place JWTs in URL query strings).
    ticket = secrets.token_urlsafe(32)
    oauth_state.ticket_hash = _hash_token(ticket)
    oauth_state.user_id = user.id
    oauth_state.is_new_user = is_new_user
    oauth_state.expires_at = now + timedelta(seconds=TICKET_TTL_SECONDS)
    await db.commit()

    response = RedirectResponse(
        url=f"{oauth_state.frontend_origin}/login?oauth_ticket={urllib.parse.quote(ticket)}",
        status_code=302,
    )
    response.delete_cookie(STATE_COOKIE_NAME, path="/api/auth/google")
    return response


@router.post("/google/exchange", summary="Exchange a one-time OAuth ticket for application tokens")
async def google_exchange(
    payload: GoogleExchangeRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    ticket_hash = _hash_token(payload.ticket)
    oauth_state = (await db.execute(select(OAuthState).where(OAuthState.ticket_hash == ticket_hash))).scalar_one_or_none()
    if not oauth_state or oauth_state.used_at is not None or oauth_state.expires_at < now or not oauth_state.user_id:
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_OAUTH_TICKET", "message": "Google sign-in session expired. Please try again."},
        )

    oauth_state.used_at = now
    user = (await db.execute(select(User).where(User.id == oauth_state.user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail={"code": "USER_NOT_FOUND", "message": "Account not found."})

    is_new_user = oauth_state.is_new_user
    await db.commit()

    ip_addr = _client_ip(request)
    user_agent = request.headers.get("user-agent") if request else None
    access = create_access_token(str(user.id))
    refresh = await create_refresh_token(db, str(user.id), user_agent=user_agent, ip_address=ip_addr)
    _set_refresh_cookie(response, request, refresh)
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "is_new_user": is_new_user,
        "user": public_user(user, include_email=True),
    }


@router.post("/google", summary="Sign in or sign up with a verified Google ID token")
async def google_auth(
    payload: GoogleAuthRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    ip_addr = _client_ip(request)
    await _enforce_rate_limit(
        db,
        f"google_ip:{ip_addr}",
        max_attempts=20,
        window_seconds=60,
        code="RATE_LIMITED",
        message="Too many Google sign-in attempts. Please wait a moment.",
    )

    claims = await verify_google_id_token(payload.credential)
    user, is_new_user = await _resolve_or_create_google_user(db, claims)

    access = create_access_token(str(user.id))
    user_agent = request.headers.get("user-agent") if request else None
    refresh = await create_refresh_token(db, str(user.id), user_agent=user_agent, ip_address=ip_addr)
    _set_refresh_cookie(response, request, refresh)
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "is_new_user": is_new_user,
        "user": public_user(user, include_email=True),
    }
