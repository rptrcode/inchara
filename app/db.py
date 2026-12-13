from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app import config


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with db_session(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS songs (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_ref TEXT NOT NULL,
                source_hash TEXT NOT NULL UNIQUE,
                duration_sec REAL DEFAULT 0.0,
                bpm REAL DEFAULT 120.0,
                musical_key TEXT DEFAULT '',
                difficulty TEXT DEFAULT 'medium',
                favorite INTEGER DEFAULT 0,
                practice_notes TEXT DEFAULT '',
                backend_used TEXT DEFAULT 'local',
                transcribe_source TEXT DEFAULT 'vocals',
                status TEXT DEFAULT 'queued',
                error_message TEXT DEFAULT '',
                original_path TEXT DEFAULT '',
                vocals_path TEXT DEFAULT '',
                instrumental_path TEXT DEFAULT '',
                midi_path TEXT DEFAULT '',
                musicxml_path TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS song_tags (
                song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
                tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                PRIMARY KEY (song_id, tag_id)
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
                track TEXT NOT NULL DEFAULT 'melody',
                start_sec REAL NOT NULL,
                end_sec REAL NOT NULL,
                midi_pitch INTEGER NOT NULL,
                velocity INTEGER DEFAULT 90,
                confidence REAL DEFAULT 1.0
            );
            CREATE INDEX IF NOT EXISTS idx_notes_song_time
                ON notes (song_id, start_sec, end_sec);

            CREATE TABLE IF NOT EXISTS sections (
                id TEXT PRIMARY KEY,
                song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
                label TEXT NOT NULL,
                start_sec REAL NOT NULL,
                end_sec REAL NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS note_snippets (
                id TEXT PRIMARY KEY,
                song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                start_sec REAL NOT NULL,
                end_sec REAL NOT NULL,
                transpose_semitones INTEGER DEFAULT 0,
                notation_mode TEXT DEFAULT 'western',
                notes_text TEXT NOT NULL,
                custom_notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
                backend TEXT NOT NULL,
                status TEXT NOT NULL,
                step TEXT NOT NULL,
                progress INTEGER DEFAULT 0,
                message TEXT DEFAULT '',
                logs TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        # Lightweight migration for existing databases created before jobs.logs existed
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        if "logs" not in cols:
            conn.execute("ALTER TABLE jobs ADD COLUMN logs TEXT DEFAULT ''")


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def _attach_tags(conn: sqlite3.Connection, song: dict[str, Any]) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT t.name
        FROM tags t
        JOIN song_tags st ON st.tag_id = t.id
        WHERE st.song_id = ?
        ORDER BY t.name ASC
        """,
        (song["id"],),
    ).fetchall()
    song["tags"] = [r["name"] for r in rows]
    song["favorite"] = bool(song["favorite"])
    return song


def find_song_by_hash(source_hash: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM songs WHERE source_hash = ?", (source_hash,)).fetchone()
        if not row:
            return None
        return _attach_tags(conn, dict(row))


def get_song(song_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
        if not row:
            return None
        return _attach_tags(conn, dict(row))


def list_songs(
    search: str | None = None,
    tag: str | None = None,
    favorite_only: bool = False,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    query = "SELECT DISTINCT s.* FROM songs s"
    params: list[Any] = []
    clauses: list[str] = []

    if tag:
        query += " JOIN song_tags st ON st.song_id = s.id JOIN tags t ON t.id = st.tag_id"
        clauses.append("LOWER(t.name) = LOWER(?)")
        params.append(tag.strip())

    if search:
        like = f"%{search.strip()}%"
        clauses.append("(s.title LIKE ? OR s.musical_key LIKE ? OR s.practice_notes LIKE ?)")
        params.extend([like, like, like])

    if favorite_only:
        clauses.append("s.favorite = 1")

    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY s.created_at DESC"

    with db_session(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [_attach_tags(conn, dict(r)) for r in rows]


def create_song(
    *,
    title: str,
    source_type: str,
    source_ref: str,
    source_hash: str,
    backend_used: str = "local",
    transcribe_source: str = "vocals",
    difficulty: str = "medium",
    tags: list[str] | None = None,
    song_id: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    sid = song_id or uuid.uuid4().hex[:12]
    now = utc_now()
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO songs (
                id, title, source_type, source_ref, source_hash,
                difficulty, backend_used, transcribe_source, status,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
            """,
            (
                sid,
                title,
                source_type,
                source_ref,
                source_hash,
                difficulty,
                backend_used,
                transcribe_source,
                now,
                now,
            ),
        )
        if tags:
            _set_song_tags_in_tx(conn, sid, tags)
        row = conn.execute("SELECT * FROM songs WHERE id = ?", (sid,)).fetchone()
        return _attach_tags(conn, dict(row))


def _set_song_tags_in_tx(conn: sqlite3.Connection, song_id: str, tags: list[str]) -> None:
    conn.execute("DELETE FROM song_tags WHERE song_id = ?", (song_id,))
    cleaned = sorted({t.strip().lower() for t in tags if t and t.strip()})
    for name in cleaned:
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        tag_row = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
        if tag_row:
            conn.execute(
                "INSERT OR IGNORE INTO song_tags (song_id, tag_id) VALUES (?, ?)",
                (song_id, tag_row["id"]),
            )


def update_song(
    song_id: str,
    fields: dict[str, Any],
    tags: list[str] | None = None,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    allowed = {
        "title",
        "duration_sec",
        "bpm",
        "musical_key",
        "difficulty",
        "favorite",
        "practice_notes",
        "backend_used",
        "transcribe_source",
        "status",
        "error_message",
        "original_path",
        "vocals_path",
        "instrumental_path",
        "midi_path",
        "musicxml_path",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if "favorite" in updates:
        updates["favorite"] = 1 if updates["favorite"] else 0
    updates["updated_at"] = utc_now()

    with db_session(db_path) as conn:
        exists = conn.execute("SELECT id FROM songs WHERE id = ?", (song_id,)).fetchone()
        if not exists:
            return None
        if updates:
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(
                f"UPDATE songs SET {set_clause} WHERE id = ?",
                [*updates.values(), song_id],
            )
        if tags is not None:
            _set_song_tags_in_tx(conn, song_id, tags)
        row = conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
        return _attach_tags(conn, dict(row))


def delete_song(song_id: str, db_path: Path | None = None) -> bool:
    with db_session(db_path) as conn:
        cur = conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
        return cur.rowcount > 0


def list_all_tags(db_path: Path | None = None) -> list[str]:
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT t.name
            FROM tags t
            JOIN song_tags st ON st.tag_id = t.id
            ORDER BY t.name ASC
            """
        ).fetchall()
        return [r["name"] for r in rows]


def replace_song_notes(
    song_id: str,
    notes: list[dict[str, Any]],
    track: str = "melody",
    db_path: Path | None = None,
) -> int:
    with db_session(db_path) as conn:
        conn.execute("DELETE FROM notes WHERE song_id = ?", (song_id,))
        rows = [
            (
                song_id,
                n.get("track", track),
                float(n["start_sec"]),
                float(n["end_sec"]),
                int(n["midi_pitch"]),
                int(n.get("velocity", 90)),
                float(n.get("confidence", 1.0)),
            )
            for n in notes
        ]
        conn.executemany(
            """
            INSERT INTO notes (song_id, track, start_sec, end_sec, midi_pitch, velocity, confidence)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        return len(rows)


def query_song_notes(
    song_id: str,
    start_sec: float | None = None,
    end_sec: float | None = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM notes WHERE song_id = ?"
    params: list[Any] = [song_id]
    if start_sec is not None:
        query += " AND start_sec >= ?"
        params.append(float(start_sec))
    if end_sec is not None:
        query += " AND start_sec <= ?"
        params.append(float(end_sec))
    query += " ORDER BY start_sec ASC, midi_pitch DESC"
    with db_session(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


# --- Sections (A-B Loop bookmarks) ---


def create_section(
    song_id: str,
    label: str,
    start_sec: float,
    end_sec: float,
    db_path: Path | None = None,
) -> dict[str, Any]:
    sec_id = uuid.uuid4().hex[:10]
    now = utc_now()
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO sections (id, song_id, label, start_sec, end_sec, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (sec_id, song_id, label.strip(), float(start_sec), float(end_sec), now),
        )
        row = conn.execute("SELECT * FROM sections WHERE id = ?", (sec_id,)).fetchone()
        return dict(row)


def list_sections(song_id: str, db_path: Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM sections WHERE song_id = ? ORDER BY start_sec ASC",
            (song_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def delete_section(section_id: str, db_path: Path | None = None) -> bool:
    with db_session(db_path) as conn:
        cur = conn.execute("DELETE FROM sections WHERE id = ?", (section_id,))
        return cur.rowcount > 0


# --- Saved Note Snippets (for Print & Songbook Builder) ---


def create_snippet(
    *,
    song_id: str,
    title: str,
    start_sec: float,
    end_sec: float,
    transpose_semitones: int,
    notation_mode: str,
    notes_text: str,
    custom_notes: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    snip_id = uuid.uuid4().hex[:10]
    now = utc_now()
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO note_snippets (
                id, song_id, title, start_sec, end_sec,
                transpose_semitones, notation_mode, notes_text, custom_notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snip_id,
                song_id,
                title.strip(),
                float(start_sec),
                float(end_sec),
                int(transpose_semitones),
                notation_mode,
                notes_text,
                custom_notes,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM note_snippets WHERE id = ?", (snip_id,)).fetchone()
        return dict(row)


def list_snippets(song_id: str | None = None, db_path: Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        if song_id:
            rows = conn.execute(
                """
                SELECT ns.*, s.title AS song_title, s.bpm, s.musical_key
                FROM note_snippets ns
                JOIN songs s ON s.id = ns.song_id
                WHERE ns.song_id = ?
                ORDER BY ns.created_at DESC
                """,
                (song_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT ns.*, s.title AS song_title, s.bpm, s.musical_key
                FROM note_snippets ns
                JOIN songs s ON s.id = ns.song_id
                ORDER BY ns.created_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]


def delete_snippet(snippet_id: str, db_path: Path | None = None) -> bool:
    with db_session(db_path) as conn:
        cur = conn.execute("DELETE FROM note_snippets WHERE id = ?", (snippet_id,))
        return cur.rowcount > 0


# --- Background Jobs ---


def create_job(
    song_id: str,
    backend: str,
    step: str = "Queued",
    db_path: Path | None = None,
) -> dict[str, Any]:
    job_id = uuid.uuid4().hex[:12]
    now = utc_now()
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO jobs (id, song_id, backend, status, step, progress, message, logs, created_at, updated_at)
            VALUES (?, ?, ?, 'queued', ?, 0, '', '', ?, ?)
            """,
            (job_id, song_id, backend, step, now, now),
        )
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row)


def append_job_log(
    job_id: str,
    line: str,
    *,
    max_chars: int = 150_000,
    db_path: Path | None = None,
) -> None:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT logs FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return
        existing = row["logs"] or ""
        combined = f"{existing}\n{line}" if existing else line
        if len(combined) > max_chars:
            combined = combined[-max_chars:]
        conn.execute(
            "UPDATE jobs SET logs = ?, updated_at = ? WHERE id = ?",
            (combined, utc_now(), job_id),
        )


def update_job(
    job_id: str,
    *,
    status: str | None = None,
    step: str | None = None,
    progress: int | None = None,
    message: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    updates: dict[str, Any] = {"updated_at": utc_now()}
    if status is not None:
        updates["status"] = status
    if step is not None:
        updates["step"] = step
    if progress is not None:
        updates["progress"] = progress
    if message is not None:
        updates["message"] = message
    with db_session(db_path) as conn:
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE jobs SET {set_clause} WHERE id = ?", [*updates.values(), job_id])
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _row_to_dict(row)


def get_job(job_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _row_to_dict(row)


def get_latest_job_for_song(song_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM jobs WHERE song_id = ? ORDER BY created_at DESC LIMIT 1",
            (song_id,),
        ).fetchone()
        return _row_to_dict(row)


# --- User Settings (Single-User App Preferences) ---

DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "dark",
    "auto_open_logs": False,
    "default_backend": "local",
    "colab_gpu": "T4",
    "colab_session": "inchara",
    "colab_heartbeat_sec": 10,
    "default_transcribe_source": "vocals",
    "keyboard_layout": "61",
    "keyboard_map_mode": "auto_song",
    "keyboard_key_map": "asdfghjkl;",
    "piano_play_speed": "sync",
    "piano_play_mode": "original_timing",
    "piano_practice_bpm": 80,
    "tone_category": "piano",
    "tone_variation": "standard",
    "tone_layer": "off",
    "tone_reverb": "room",
    "default_notation_mode": "western",
    "default_min_duration_ms": 80,
    "default_monophonic": True,
    "default_clip_format": "flac",
    "default_slice_sec": 30,
}


def get_settings(db_path: Path | None = None) -> dict[str, Any]:
    import json

    merged = dict(DEFAULT_SETTINGS)
    with db_session(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        for r in rows:
            if r["key"] in DEFAULT_SETTINGS:
                try:
                    merged[r["key"]] = json.loads(r["value"])
                except Exception:
                    merged[r["key"]] = r["value"]
    return merged


def update_settings(updates: dict[str, Any], db_path: Path | None = None) -> dict[str, Any]:
    import json

    with db_session(db_path) as conn:
        for k, v in updates.items():
            if k in DEFAULT_SETTINGS:
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, json.dumps(v)),
                )
    return get_settings(db_path)
