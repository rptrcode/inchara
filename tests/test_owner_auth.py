from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.auth.dependencies import SESSION_COOKIE_NAME, configure_auth
from app.main import app


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    songs_dir = data_dir / "songs"
    exports_dir = data_dir / "exports"
    db_path = data_dir / "inchara.db"
    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "SONGS_DIR", songs_dir)
    monkeypatch.setattr(config, "EXPORTS_DIR", exports_dir)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setenv("INCHARA_AUTH_ENABLED", "true")
    config.ensure_directories()
    db.init_db()
    return db_path


def test_auth_fail_closed_before_provision(isolated_env: Path):
    with TestClient(app) as client:
        status = client.get("/api/auth/status")
        assert status.status_code == 200
        assert status.json() == {
            "auth_enforced": True,
            "owner_provisioned": False,
            "authenticated": False,
        }

        assert client.get("/api/health").status_code == 200
        assert client.get("/api/songs").status_code == 401
        assert client.get("/api/settings").status_code == 401
        assert client.get("/api/colab/status").status_code == 401


def test_provision_sign_in_bearer_cookie_and_sign_out(isolated_env: Path):
    auth = configure_auth(isolated_env, enabled=True)
    auth.provision("correct-horse-battery-staple-123")

    with TestClient(app) as client:
        assert client.get("/api/songs").status_code == 401

        bad = client.post("/api/auth/sign-in", json={"password": "wrong-password-12345"})
        assert bad.status_code == 401

        ok = client.post(
            "/api/auth/sign-in",
            json={"password": "correct-horse-battery-staple-123"},
        )
        assert ok.status_code == 200
        body = ok.json()
        token = body["access_token"]
        assert len(token) == 43
        assert body["token_type"] == "bearer"
        assert SESSION_COOKIE_NAME in ok.cookies

        # Cookie auth works automatically (needed for <audio> & download links)
        assert client.get("/api/songs").status_code == 200
        assert client.get("/api/auth/status").json()["authenticated"] is True

        # Sign out revokes session and clears cookie
        sign_out = client.post("/api/auth/sign-out")
        assert sign_out.status_code == 204

        # Both cookie and Bearer token are now rejected
        assert client.get("/api/songs").status_code == 401
        assert (
            client.get("/api/songs", headers={"Authorization": f"Bearer {token}"}).status_code
            == 401
        )


def test_bearer_header_auth_without_cookies(isolated_env: Path):
    auth = configure_auth(isolated_env, enabled=True)
    auth.provision("another-strong-passphrase-456")

    with TestClient(app) as client:
        ok = client.post(
            "/api/auth/sign-in",
            json={"password": "another-strong-passphrase-456"},
        )
        token = ok.json()["access_token"]
        client.cookies.clear()

        assert client.get("/api/songs").status_code == 401
        assert (
            client.get("/api/songs", headers={"Authorization": f"Bearer {token}"}).status_code
            == 200
        )


def test_sign_in_throttling_after_five_attempts(isolated_env: Path):
    auth = configure_auth(isolated_env, enabled=True)
    auth.provision("throttled-owner-passphrase-789")

    with TestClient(app) as client:
        for _ in range(5):
            resp = client.post("/api/auth/sign-in", json={"password": "wrong-attempt-password"})
            assert resp.status_code == 401

        sixth = client.post(
            "/api/auth/sign-in",
            json={"password": "throttled-owner-passphrase-789"},
        )
        assert sixth.status_code == 429
