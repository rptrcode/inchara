from __future__ import annotations

import os
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("INCHARA_DATA_DIR", str(BASE_DIR / "data"))).resolve()
SONGS_DIR = DATA_DIR / "songs"
EXPORTS_DIR = DATA_DIR / "exports"
DB_PATH = DATA_DIR / "inchara.db"
COLAB_WORKER_SCRIPT = BASE_DIR / "colab" / "worker.py"

DEFAULT_COLAB_GPU = os.environ.get("INCHARA_COLAB_GPU", "T4")
DEFAULT_COLAB_SESSION = os.environ.get("INCHARA_COLAB_SESSION", "inchara")


def is_auth_enabled() -> bool:
    raw = os.environ.get("INCHARA_AUTH_ENABLED", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def get_session_hours() -> int:
    raw = os.environ.get("INCHARA_SESSION_HOURS", "8").strip()
    try:
        hours = int(raw)
        return max(1, hours)
    except ValueError:
        return 8


def ensure_directories() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SONGS_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)


def get_colab_bin() -> str | None:
    env_bin = os.environ.get("INCHARA_COLAB_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    venv_bin = BASE_DIR / ".venv" / "bin" / "colab"
    if venv_bin.exists():
        return str(venv_bin)
    return shutil.which("colab")
