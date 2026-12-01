"""Auth & guest-session middleware for Net.ai.

Supports valid Supabase Bearer JWTs when provided, and falls back cleanly to a
guest session identifier (via optional X-Client-Id header or default guest ID)
so students can use the app directly without a login screen.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import settings

logger = logging.getLogger("net_ai.auth")
_bearer_scheme = HTTPBearer(auto_error=False)
_SAFE_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


@dataclass
class AuthenticatedUser:
    user_id: str
    email: str = ""
    is_guest: bool = False


def _auth_headers() -> dict[str, str]:
    api_key = settings.supabase_anon_key or settings.supabase_service_role_key
    if not settings.supabase_url or not api_key:
        raise HTTPException(
            status_code=500,
            detail="Supabase Auth is not configured on the server.",
        )
    return {"apikey": api_key, "Content-Type": "application/json"}


async def signup_with_email(email: str, password: str, full_name: str = "") -> dict[str, Any]:
    """Optional account registration helper via Supabase Auth."""
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/signup"
    payload: dict[str, Any] = {"email": email.strip(), "password": password}
    if full_name.strip():
        payload["data"] = {"full_name": full_name.strip()}

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, headers=_auth_headers(), json=payload)

    data = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        msg = data.get("msg") or data.get("error_description") or data.get("message") or "Signup failed."
        raise HTTPException(status_code=resp.status_code, detail=msg)

    user = data.get("user") or {}
    return {
        "access_token": data.get("access_token"),
        "refresh_token": data.get("refresh_token"),
        "expires_in": data.get("expires_in"),
        "email_confirmation_required": data.get("access_token") is None,
        "user": {
            "id": user.get("id"),
            "email": user.get("email"),
        },
    }


async def login_with_email(email: str, password: str) -> dict[str, Any]:
    """Optional sign-in helper via Supabase Auth password grant."""
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/token?grant_type=password"
    payload = {"email": email.strip(), "password": password}

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, headers=_auth_headers(), json=payload)

    data = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        msg = data.get("error_description") or data.get("msg") or "Invalid email or password."
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=msg)

    user = data.get("user") or {}
    return {
        "access_token": data.get("access_token"),
        "refresh_token": data.get("refresh_token"),
        "expires_in": data.get("expires_in"),
        "user": {
            "id": user.get("id"),
            "email": user.get("email"),
        },
    }


async def refresh_session(refresh_token: str) -> dict[str, Any]:
    """Optional session refresh helper via Supabase Auth."""
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/token?grant_type=refresh_token"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, headers=_auth_headers(), json={"refresh_token": refresh_token})

    data = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please log in again.")

    user = data.get("user") or {}
    return {
        "access_token": data.get("access_token"),
        "refresh_token": data.get("refresh_token"),
        "expires_in": data.get("expires_in"),
        "user": {
            "id": user.get("id"),
            "email": user.get("email"),
        },
    }


async def verify_jwt_token(token: str) -> AuthenticatedUser:
    """Verify a Supabase JWT locally (if secret set) or via Supabase Auth API."""
    if settings.supabase_jwt_secret:
        try:
            payload = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
            sub = payload.get("sub")
            if not sub:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject.")
            return AuthenticatedUser(user_id=str(sub), email=str(payload.get("email", "")), is_guest=False)
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid JWT.") from exc

    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/user"
    headers = _auth_headers()
    headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url, headers=headers)
    if resp.status_code != 200:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session token.")
    data = resp.json()
    return AuthenticatedUser(user_id=str(data["id"]), email=str(data.get("email", "")), is_guest=False)


def _resolve_guest_id(client_id: str | None) -> str:
    if client_id:
        cleaned = client_id.strip()
        if _SAFE_CLIENT_ID_RE.match(cleaned):
            return f"guest_{cleaned}"
    return "guest_student"


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
) -> AuthenticatedUser:
    """Resolve authenticated JWT user if supplied, otherwise return a guest user."""
    if credentials and credentials.credentials:
        return await verify_jwt_token(credentials.credentials)
    return AuthenticatedUser(user_id=_resolve_guest_id(x_client_id), email="", is_guest=True)
