"""Owner session HTTP endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.auth.dependencies import (
    SESSION_COOKIE_NAME,
    AuthDep,
    OptionalTokenDep,
    require_owner,
)
from app.auth.schemas import AuthStatusResponse, SessionResponse, SignIn

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _is_https(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").lower()
    return forwarded == "https" or request.url.scheme == "https"


@router.get("/status", response_model=AuthStatusResponse)
def auth_status(auth: AuthDep, token: OptionalTokenDep) -> AuthStatusResponse:
    """Report whether owner auth is active and whether the current session is valid."""
    enforced = auth.is_enforced()
    return AuthStatusResponse(
        auth_enforced=enforced,
        owner_provisioned=auth.is_provisioned(),
        authenticated=(not enforced) or auth.is_token_valid(token),
    )


@router.post("/sign-in", response_model=SessionResponse)
def sign_in(
    payload: SignIn, auth: AuthDep, request: Request, response: Response
) -> SessionResponse:
    """Start an owner session (returns Bearer token and sets HttpOnly cookie for media/downloads)."""
    token = auth.sign_in(payload.password.get_secret_value())
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=auth.session_seconds,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/api",
    )
    return SessionResponse(
        access_token=token,
        expires_in=auth.session_seconds,
    )


@router.post("/sign-out", status_code=204, dependencies=[Depends(require_owner)])
def sign_out(auth: AuthDep, token: OptionalTokenDep, response: Response) -> None:
    """End the current owner session and clear the session cookie."""
    if token:
        auth.sign_out(token)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/api")
