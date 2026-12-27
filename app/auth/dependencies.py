"""Authentication dependencies and sibling `.auth.db` configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request

from app.auth.models import AuthenticationError
from app.auth.repository import SQLiteAuthRepository
from app.auth.service import DEFAULT_SESSION_SECONDS, AuthService

SESSION_COOKIE_NAME = "inchara_session"


def configure_auth(
    core_db_path: Path,
    *,
    enabled: bool = False,
    session_seconds: int = DEFAULT_SESSION_SECONDS,
) -> AuthService:
    """Open the sibling authentication database for this instance."""
    auth_db = core_db_path.with_suffix(core_db_path.suffix + ".auth.db")
    repository = SQLiteAuthRepository(auth_db)
    repository.initialize()
    return AuthService(repository, enabled=enabled, session_seconds=session_seconds)


def get_auth(request: Request) -> AuthService:
    """Return the app's configured auth service."""
    return request.app.state.auth


def optional_session_token(request: Request) -> str | None:
    """Read a session token from Authorization: Bearer or the HttpOnly session cookie."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        return token
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    return None


def session_token(request: Request) -> str:
    """Read a required session token from Authorization header or session cookie."""
    token = optional_session_token(request)
    if not token:
        raise AuthenticationError("Valid owner session required")
    return token


AuthDep = Annotated[AuthService, Depends(get_auth)]
TokenDep = Annotated[str, Depends(session_token)]
OptionalTokenDep = Annotated[str | None, Depends(optional_session_token)]


def require_owner(auth: AuthDep, token: OptionalTokenDep) -> None:
    """Protect routes when owner auth is enabled or an owner has been provisioned."""
    if not auth.is_enforced():
        return
    if not token:
        raise AuthenticationError("Valid owner session required")
    auth.authorize(token)
