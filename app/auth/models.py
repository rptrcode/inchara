"""Domain models and exceptions for single-owner authentication."""

from __future__ import annotations

from dataclasses import dataclass


class AuthenticationError(Exception):
    """Raised when owner credentials or session tokens are invalid."""


class SignInThrottledError(Exception):
    """Raised when too many sign-in attempts occur within the rate-limit window."""


@dataclass(frozen=True)
class Owner:
    salt: bytes
    verifier: bytes
