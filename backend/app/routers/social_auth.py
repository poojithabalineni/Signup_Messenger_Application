import asyncio
import hashlib
import secrets
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from jose import jwt
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import AuthProviderIdentity, OAuthState, User
from app.security import create_access_token, create_refresh_token, hash_password
from app.utils import public_user

router = APIRouter(prefix="/api/auth", tags=["AUTHENTICATION"])
STATE_COOKIE = "lan_social_oauth_state"
TICKET_TTL = 120


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    import base64
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _jwks_key(jwks: dict, kid: str) -> dict:
    for key in jwks.get("keys", []):
        if key.get("kid") == kid:
            return key
    raise HTTPException(status_code=401, detail={"code": "INVALID_OAUTH_TOKEN", "message": "The provider signing key is invalid or unavailable."})


def _origin(request: Request) -> str:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
    origin = f"{proto}://{host}"
    if origin.startswith(("http://", "https://")):
        return origin
    return settings.lan_public_url or settings.cors_origins[0]


def _set_cookie(response: Response, request: Request, name: str, value: str) -> None:
    response.set_cookie(
        name,
        value,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=(request.headers.get("x-forwarded-proto") or request.url.scheme) == "https",
        path="/api/auth",
    )


async def _unique_username(db: AsyncSession, email: str, name: str) -> str:
    base = "".join(ch for ch in (email.split("@")[0] or name).lower() if ch.isalnum() or ch in "_.-")[:20] or "user"
    candidate = base
    for _ in range(10):
        exists = (await db.execute(select(User.id).where(func.lower(User.username) == candidate.lower()))).scalar_one_or_none()
        if not exists:
            return candidate
        candidate = f"{base[:18]}_{secrets.token_hex(2)}"
    return f"user_{secrets.token_hex(4)}"


async def _resolve_provider_user(db: AsyncSession, provider: str, subject: str, email: Optional[str], name: str, picture: Optional[str]) -> tuple[User, bool]:
    now = datetime.now(timezone.utc)
    identity = (await db.execute(select(AuthProviderIdentity).where(
        AuthProviderIdentity.provider == provider,
        AuthProviderIdentity.provider_subject == subject,
        AuthProviderIdentity.removed_at.is_(None),
    ))).scalar_one_or_none()
    if identity:
        user = await db.get(User, identity.user_id)
        if not user:
            raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found."})
        user.status = "online"
        user.last_seen = now
        await db.commit()
        return user, False

    if email:
        existing = (await db.execute(select(User).where(func.lower(User.email) == email.lower()))).scalar_one_or_none()
        if existing:
            if not existing.email_verified:
                raise HTTPException(status_code=409, detail={"code": "EMAIL_UNVERIFIED_LINK_BLOCKED", "message": "Verify the existing account before linking this provider."})
            db.add(AuthProviderIdentity(user_id=existing.id, provider=provider, provider_subject=subject, email=email.lower(), verified=True, linked_at=now))
            existing.status = "online"
            existing.last_seen = now
            await db.commit()
            return existing, False

    if not email:
        raise HTTPException(status_code=400, detail={"code": "EMAIL_REQUIRED", "message": "The provider did not provide a verified email address."})
    email = email.lower()
    username = await _unique_username(db, email, name)
    given = name.strip().split(" ")[0][:50] or "User"
    user = User(
        first_name=given,
        last_name=(name.strip().split(" ", 1)[1][:50] if " " in name.strip() else ""),
        full_name=name.strip()[:100] or username,
        username=username,
        email=email,
        email_verified=True,
        auth_provider=provider,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        profile_picture=picture if picture and picture.startswith("https://") else None,
        status="online",
        last_seen=now,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    await db.flush()
    db.add(AuthProviderIdentity(user_id=user.id, provider=provider, provider_subject=subject, email=email, verified=True, linked_at=now))
    await db.commit()
    await db.refresh(user)
    return user, True


def _provider_config(provider: str) -> tuple[str, str, str]:
    if provider == "apple":
        if not settings.apple_client_id or not settings.apple_team_id or not settings.apple_key_id or not settings.apple_private_key:
            raise HTTPException(status_code=503, detail={"code": "APPLE_UNAVAILABLE", "message": "Apple Sign-In is not configured."})
        return settings.apple_client_id, "https://appleid.apple.com/auth/authorize", "https://appleid.apple.com/auth/token"
    if provider == "microsoft":
        if not settings.microsoft_client_id or not settings.microsoft_client_secret:
            raise HTTPException(status_code=503, detail={"code": "MICROSOFT_UNAVAILABLE", "message": "Microsoft Sign-In is not configured."})
        tenant = settings.microsoft_tenant
        return settings.microsoft_client_id, f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize", f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
    if provider == "github":
        if not settings.github_client_id or not settings.github_client_secret:
            raise HTTPException(status_code=503, detail={"code": "GITHUB_UNAVAILABLE", "message": "GitHub Sign-In is not configured."})
        return settings.github_client_id, "https://github.com/login/oauth/authorize", "https://github.com/login/oauth/access_token"
    raise HTTPException(status_code=404, detail={"code": "UNKNOWN_PROVIDER", "message": "Unknown authentication provider."})


@router.get("/{provider}/login")
async def provider_login(provider: str, request: Request, intent: str = Query("login"), db: AsyncSession = Depends(get_db)):
    if provider not in {"apple", "microsoft"}:
        raise HTTPException(status_code=404, detail={"code": "UNKNOWN_PROVIDER", "message": "Unknown authentication provider."})
    client_id, authorize_url, _ = _provider_config(provider)
    now = datetime.now(timezone.utc)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    frontend = settings.lan_public_url or _origin(request)
    redirect_uri = {
        "apple": settings.apple_redirect_uri,
        "microsoft": settings.microsoft_redirect_uri,
        "github": settings.github_redirect_uri,
    }[provider] or f"{frontend}/api/auth/{provider}/callback"
    db.add(OAuthState(
        state=state,
        nonce=nonce,
        code_verifier=verifier,
        redirect_uri=redirect_uri,
        frontend_origin=frontend,
        intent="signup" if intent == "signup" else "login",
        provider=provider,
        expires_at=now + timedelta(minutes=10),
        created_at=now,
    ))
    await db.commit()

    params = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "state": state}
    if provider == "apple":
        params.update({"scope": "name email", "nonce": nonce, "response_mode": "form_post"})
    elif provider == "microsoft":
        params.update({"scope": "openid profile email", "nonce": nonce, "response_mode": "query", "code_challenge": _pkce_challenge(verifier), "code_challenge_method": "S256"})
    else:
        params.update({"scope": "read:user user:email"})
    response = RedirectResponse(f"{authorize_url}?{urllib.parse.urlencode(params)}", status_code=302)
    _set_cookie(response, request, STATE_COOKIE, state)
    return response


@router.get("/{provider}/callback")
@router.post("/{provider}/callback")
async def provider_callback(
    provider: str,
    request: Request,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    if provider not in {"apple", "microsoft"}:
        raise HTTPException(status_code=404, detail={"code": "UNKNOWN_PROVIDER", "message": "Unknown authentication provider."})
    if request.method == "POST":
        form = await request.form()
        code = code or form.get("code")
        state = state or form.get("state")
        error = error or form.get("error")
    fallback = settings.lan_public_url or _origin(request)
    if error:
        return RedirectResponse(f"{fallback}/login?auth_error=cancelled", status_code=302)
    if not code or not state:
        return RedirectResponse(f"{fallback}/login?auth_error=invalid_state", status_code=302)
    oauth = (await db.execute(select(OAuthState).where(OAuthState.state == state, OAuthState.provider == provider))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not oauth or oauth.used_at or oauth.expires_at <= now:
        return RedirectResponse(f"{fallback}/login?auth_error=invalid_state", status_code=302)
    cookie = request.cookies.get(STATE_COOKIE)
    if cookie and not secrets.compare_digest(cookie, state):
        return RedirectResponse(f"{oauth.frontend_origin}/login?auth_error=invalid_state", status_code=302)

    try:
        _, _, token_url = _provider_config(provider)
        if provider == "apple":
            secret = jwt.encode(
                {"iss": settings.apple_team_id, "iat": now, "exp": now + timedelta(minutes=5), "aud": "https://appleid.apple.com", "sub": settings.apple_client_id},
                settings.apple_private_key,
                algorithm="ES256",
                headers={"kid": settings.apple_key_id},
            )
            token_resp = await asyncio.to_thread(requests.post, token_url, data={
                "client_id": settings.apple_client_id,
                "client_secret": secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": oauth.redirect_uri,
            }, timeout=10)
            token_resp.raise_for_status()
            id_token = token_resp.json().get("id_token")
            if not id_token:
                raise ValueError("Missing Apple ID token")
            header = jwt.get_unverified_header(id_token)
            jwks_resp = await asyncio.to_thread(requests.get, "https://appleid.apple.com/auth/keys", timeout=10)
            jwks_resp.raise_for_status()
            signing_key = _jwks_key(jwks_resp.json(), header["kid"])
            claims = jwt.decode(
                id_token,
                signing_key,
                algorithms=["RS256"],
                audience=settings.apple_client_id,
                issuer="https://appleid.apple.com",
            )
            if claims.get("nonce") and claims["nonce"] != oauth.nonce:
                raise ValueError("Invalid Apple OIDC nonce")
            subject = str(claims["sub"])
            email = str(claims.get("email")).lower() if claims.get("email") else None
            name = str(claims.get("name") or email.split("@")[0] if email else "Apple User")
            picture = None
        elif provider == "microsoft":
            token_resp = await asyncio.to_thread(requests.post, token_url, data={
                "client_id": settings.microsoft_client_id,
                "client_secret": settings.microsoft_client_secret,
                "code": code,
                "redirect_uri": oauth.redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": oauth.code_verifier,
            }, timeout=10)
            token_resp.raise_for_status()
            token_payload = token_resp.json()
            id_token = token_payload.get("id_token")
            if not id_token:
                raise ValueError("Missing Microsoft ID token")
            header = jwt.get_unverified_header(id_token)
            tenant = settings.microsoft_tenant
            jwks_resp = await asyncio.to_thread(requests.get, f"https://login.microsoftonline.com/{tenant}/discovery/v2.0/keys", timeout=10)
            jwks_resp.raise_for_status()
            signing_key = _jwks_key(jwks_resp.json(), header["kid"])
            ms_claims = jwt.decode(
                id_token,
                signing_key,
                algorithms=["RS256"],
                audience=settings.microsoft_client_id,
                issuer=None,
            )
            if not str(ms_claims.get("iss", "")).startswith("https://login.microsoftonline.com/"):
                raise ValueError("Invalid Microsoft token issuer")
            if ms_claims.get("nonce") and ms_claims["nonce"] != oauth.nonce:
                raise ValueError("Invalid Microsoft OIDC nonce")
            user_resp = await asyncio.to_thread(requests.get, "https://graph.microsoft.com/v1.0/me", headers={"Authorization": f"Bearer {token_payload['access_token']}"}, timeout=10)
            user_resp.raise_for_status()
            claims = user_resp.json()
            subject = str(claims["id"])
            email = claims.get("mail") or claims.get("userPrincipalName")
            email = str(email).lower() if email else None
            name = str(claims.get("displayName") or "Microsoft User")
            picture = None
        else:
            token_resp = await asyncio.to_thread(requests.post, token_url, data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
                "redirect_uri": oauth.redirect_uri,
            }, headers={"Accept": "application/json"}, timeout=10)
            token_resp.raise_for_status()
            access_token = token_resp.json().get("access_token")
            if not access_token:
                raise ValueError("Missing GitHub access token")
            headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json"}
            user_resp = await asyncio.to_thread(requests.get, "https://api.github.com/user", headers=headers, timeout=10)
            user_resp.raise_for_status()
            claims = user_resp.json()
            subject = str(claims["id"])
            email = claims.get("email")
            if not email:
                email_resp = await asyncio.to_thread(requests.get, "https://api.github.com/user/emails", headers=headers, timeout=10)
                email_resp.raise_for_status()
                email = next((str(item["email"]).lower() for item in email_resp.json() if item.get("primary") and item.get("verified")), None)
            name = str(claims.get("name") or claims.get("login") or "GitHub User")
            picture = claims.get("avatar_url")
        user, is_new = await _resolve_provider_user(db, provider, subject, email, name, picture)
    except HTTPException as exc:
        code_name = exc.detail.get("code") if isinstance(exc.detail, dict) else "oauth_failed"
        return RedirectResponse(f"{fallback}/login?auth_error={urllib.parse.quote(code_name)}", status_code=302)
    except Exception:
        return RedirectResponse(f"{fallback}/login?auth_error=oauth_failed", status_code=302)

    ticket = secrets.token_urlsafe(32)
    oauth.ticket_hash = _hash(ticket)
    oauth.user_id = user.id
    oauth.is_new_user = is_new
    oauth.used_at = None
    oauth.expires_at = now + timedelta(seconds=TICKET_TTL)
    await db.commit()
    return RedirectResponse(f"{oauth.frontend_origin}/login?oauth_ticket={urllib.parse.quote(ticket)}&provider={provider}", status_code=302)


@router.post("/{provider}/exchange")
async def provider_exchange(
    provider: str,
    payload: dict,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    ticket = payload.get("ticket")
    if not ticket:
        raise HTTPException(status_code=400, detail={"code": "INVALID_OAUTH_TICKET", "message": "Missing sign-in ticket."})
    now = datetime.now(timezone.utc)
    oauth = (await db.execute(select(OAuthState).where(OAuthState.ticket_hash == _hash(ticket), OAuthState.provider == provider))).scalar_one_or_none()
    if not oauth or oauth.used_at is not None or oauth.expires_at <= now or not oauth.user_id:
        raise HTTPException(status_code=401, detail={"code": "INVALID_OAUTH_TICKET", "message": "Sign-in session expired."})
    user = await db.get(User, oauth.user_id)
    if not user:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found."})
    ip_address = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else None)
    access = create_access_token(str(user.id))
    refresh = await create_refresh_token(db, str(user.id), user_agent=request.headers.get("user-agent"), ip_address=ip_address)
    response.set_cookie("lan_refresh_token", refresh, max_age=settings.refresh_token_days * 86400, httponly=True, samesite="lax", secure=(request.headers.get("x-forwarded-proto") or request.url.scheme) == "https", path="/api/auth")
    oauth.used_at = now
    oauth.expires_at = now
    await db.commit()
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer", "expires_in": settings.access_token_minutes * 60, "is_new_user": oauth.is_new_user, "user": public_user(user, include_email=True)}
