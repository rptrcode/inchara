"""CLI for provisioning the Inchara Tunes single-owner password."""

from __future__ import annotations

import getpass
import sys

from app import config
from app.auth.dependencies import configure_auth
from app.auth.models import AuthenticationError


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] != "provision":
        print("Usage: python -m app.auth provision", file=sys.stderr)
        return 2

    auth = configure_auth(
        config.DB_PATH,
        enabled=config.is_auth_enabled(),
        session_seconds=config.get_session_hours() * 3600,
    )
    password = getpass.getpass("New Inchara owner password (15–128 chars): ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    try:
        auth.provision(password)
    except AuthenticationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Owner provisioned for {config.DB_PATH} (.auth.db updated).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
