from __future__ import annotations

import shutil
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config, db
from app.auth import (
    AuthenticationError,
    SignInThrottledError,
    auth_router,
    configure_auth,
)
from app.auth.dependencies import optional_session_token
from app.schemas import (
    ClipExportRequest,
    ColabSessionRequest,
    ReprocessRequest,
    SectionCreateRequest,
    SettingsUpdateRequest,
    SnippetCreateRequest,
    SongUpdateRequest,
    YouTubeIngestRequest,
)
from app.services.audio import (
    compute_file_sha256,
    export_audio_clip,
    youtube_source_hash,
)
from app.services.colab_runner import (
    ColabCLIError,
    get_colab_status,
    get_colab_usage,
    start_colab_session,
    stop_colab_session,
)
from app.services.log_store import clear_system_logs, get_system_logs
from app.services.notation import (
    format_printable_keyboard_notes,
    slice_and_transpose_notes,
    write_midi_file,
    write_musicxml_file,
)
from app.services.pipeline import submit_song_pipeline

STATIC_DIR = Path(__file__).resolve().parent / "static"
PUBLIC_API_PATHS = frozenset({"/api/health", "/api/auth/status", "/api/auth/sign-in"})


def _ensure_auth(target_app: FastAPI):
    desired_db = config.DB_PATH
    desired_enabled = config.is_auth_enabled()
    desired_seconds = config.get_session_hours() * 3600
    current_sig = getattr(target_app.state, "_auth_sig", None)
    desired_sig = (str(desired_db), desired_enabled, desired_seconds)
    if current_sig != desired_sig or not hasattr(target_app.state, "auth"):
        target_app.state.auth = configure_auth(
            desired_db,
            enabled=desired_enabled,
            session_seconds=desired_seconds,
        )
        target_app.state._auth_sig = desired_sig
    return target_app.state.auth


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.ensure_directories()
    db.init_db()
    _ensure_auth(_app)
    yield


app = FastAPI(title="ಇಂಚರ (Inchara)", version="1.0.0", lifespan=lifespan)


@app.exception_handler(AuthenticationError)
async def _handle_auth_error(_request: Request, exc: AuthenticationError):
    return JSONResponse(status_code=401, content={"detail": str(exc)})


@app.exception_handler(SignInThrottledError)
async def _handle_throttle_error(_request: Request, exc: SignInThrottledError):
    return JSONResponse(status_code=429, content={"detail": str(exc)})


@app.middleware("http")
async def require_owner_api_auth(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/"):
        auth = _ensure_auth(request.app)
        if path not in PUBLIC_API_PATHS and auth.is_enforced():
            token = optional_session_token(request)
            if not token or not auth.is_token_valid(token):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Valid owner session required"},
                )
    return await call_next(request)


@app.middleware("http")
async def disable_static_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


app.include_router(auth_router)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _safe_filename(name: str, fallback: str = "inchara") -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in (name or ""))
    cleaned = "_".join(cleaned.strip().split())
    return cleaned[:60] or fallback


def _get_song_or_404(song_id: str) -> dict[str, Any]:
    song = db.get_song(song_id)
    if not song:
        raise HTTPException(status_code=404, detail="Song not found.")
    return song


def _resolve_stem_path(song: dict[str, Any], stem: str) -> Path:
    mapping = {
        "original": song.get("original_path", ""),
        "vocals": song.get("vocals_path", ""),
        "instrumental": song.get("instrumental_path", ""),
    }
    raw = mapping.get(stem)
    if not raw:
        raise HTTPException(status_code=404, detail=f"Stem '{stem}' is not available yet.")
    path = Path(raw)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Audio file for '{stem}' is missing on disk.")
    return path


@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "yt_dlp": bool(shutil.which("yt-dlp")),
        "colab_cli": bool(config.get_colab_bin()),
        "default_gpu": config.DEFAULT_COLAB_GPU,
        "default_session": config.DEFAULT_COLAB_SESSION,
    }


@app.get("/api/logs")
def api_get_logs() -> dict[str, Any]:
    return {"logs": get_system_logs()}


@app.delete("/api/logs")
def api_clear_logs() -> dict[str, Any]:
    clear_system_logs()
    return {"cleared": True}


@app.get("/api/settings")
def api_get_settings() -> dict[str, Any]:
    return {"settings": db.get_settings()}


@app.patch("/api/settings")
def api_update_settings(req: SettingsUpdateRequest) -> dict[str, Any]:
    updates = req.model_dump(exclude_none=True)
    return {"settings": db.update_settings(updates)}


# --- Colab GPU Session Controls (Option B) ---


@app.get("/api/colab/status")
def colab_status(session_name: str | None = None) -> dict[str, Any]:
    return get_colab_status(session_name)


@app.get("/api/colab/usage")
def colab_usage() -> dict[str, Any]:
    return get_colab_usage()


@app.post("/api/colab/start")
def colab_start(req: ColabSessionRequest) -> dict[str, Any]:
    try:
        return start_colab_session(gpu=req.gpu, session_name=req.session_name)
    except ColabCLIError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/colab/stop")
def colab_stop(req: ColabSessionRequest) -> dict[str, Any]:
    try:
        return stop_colab_session(session_name=req.session_name)
    except ColabCLIError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Songs & Ingestion ---


@app.get("/api/songs")
def api_list_songs(
    search: str | None = None,
    tag: str | None = None,
    favorite: bool = False,
) -> dict[str, Any]:
    songs = db.list_songs(search=search, tag=tag, favorite_only=favorite)
    return {"songs": songs, "tags": db.list_all_tags()}


@app.get("/api/tags")
def api_list_tags() -> dict[str, Any]:
    return {"tags": db.list_all_tags()}


@app.post("/api/songs/upload")
async def api_upload_song(
    file: UploadFile = File(...),
    title: str = Form(""),
    backend: str = Form("local"),
    transcribe_source: str = Form("vocals"),
    difficulty: str = Form("medium"),
    tags: str = Form(""),
) -> dict[str, Any]:
    if backend not in {"colab", "local"}:
        raise HTTPException(status_code=400, detail="backend must be 'colab' or 'local'.")
    if transcribe_source not in {"vocals", "instrumental", "full"}:
        raise HTTPException(status_code=400, detail="Invalid transcribe_source.")

    config.ensure_directories()
    orig_name = file.filename or "upload.mp3"
    suffix = Path(orig_name).suffix or ".mp3"
    tmp_path = config.DATA_DIR / f"upload_{uuid.uuid4().hex}{suffix}"
    try:
        with open(tmp_path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                out.write(chunk)
        source_hash = "file:" + compute_file_sha256(tmp_path)
    except Exception as exc:
        tmp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Upload failed: {exc}") from exc

    # Instant cache hit if identical audio was already uploaded!
    existing = db.find_song_by_hash(source_hash)
    if existing and existing["status"] == "ready":
        tmp_path.unlink(missing_ok=True)
        return {
            "song": existing,
            "job": db.get_latest_job_for_song(existing["id"]),
            "cached": True,
        }

    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    clean_title = title.strip() or Path(orig_name).stem

    if existing:
        song = db.update_song(
            existing["id"],
            {
                "title": clean_title,
                "backend_used": backend,
                "transcribe_source": transcribe_source,
                "difficulty": difficulty,
                "status": "queued",
                "error_message": "",
            },
            tags=tag_list if tag_list else None,
        )
        assert song is not None
    else:
        song = db.create_song(
            title=clean_title,
            source_type="upload",
            source_ref=orig_name,
            source_hash=source_hash,
            backend_used=backend,
            transcribe_source=transcribe_source,
            difficulty=difficulty,
            tags=tag_list,
        )

    song_dir = config.SONGS_DIR / song["id"]
    song_dir.mkdir(parents=True, exist_ok=True)
    raw_dest = song_dir / f"raw_upload{suffix}"
    shutil.move(str(tmp_path), str(raw_dest))

    job = db.create_job(song["id"], backend=backend, step="Queued for processing")
    submit_song_pipeline(
        song_id=song["id"],
        job_id=job["id"],
        backend=backend,
        transcribe_source=transcribe_source,
        raw_input_path=raw_dest,
    )
    return {"song": song, "job": job, "cached": False}


@app.post("/api/songs/youtube")
def api_ingest_youtube(req: YouTubeIngestRequest) -> dict[str, Any]:
    config.ensure_directories()
    url = req.url.strip()
    source_hash = youtube_source_hash(url)

    existing = db.find_song_by_hash(source_hash)
    if existing and existing["status"] == "ready":
        return {
            "song": existing,
            "job": db.get_latest_job_for_song(existing["id"]),
            "cached": True,
        }

    title = (req.title or "").strip() or "YouTube Track"
    if existing:
        song = db.update_song(
            existing["id"],
            {
                "title": title,
                "backend_used": req.backend,
                "transcribe_source": req.transcribe_source,
                "difficulty": req.difficulty,
                "status": "queued",
                "error_message": "",
            },
            tags=req.tags if req.tags else None,
        )
        assert song is not None
    else:
        song = db.create_song(
            title=title,
            source_type="youtube",
            source_ref=url,
            source_hash=source_hash,
            backend_used=req.backend,
            transcribe_source=req.transcribe_source,
            difficulty=req.difficulty,
            tags=req.tags,
        )

    job = db.create_job(song["id"], backend=req.backend, step="Queued YouTube download")
    submit_song_pipeline(
        song_id=song["id"],
        job_id=job["id"],
        backend=req.backend,
        transcribe_source=req.transcribe_source,
        youtube_url=url,
    )
    return {"song": song, "job": job, "cached": False}


@app.get("/api/songs/{song_id}")
def api_get_song(song_id: str) -> dict[str, Any]:
    song = _get_song_or_404(song_id)
    return {
        "song": song,
        "job": db.get_latest_job_for_song(song_id),
        "sections": db.list_sections(song_id),
        "snippets": db.list_snippets(song_id),
    }


@app.patch("/api/songs/{song_id}")
def api_update_song(song_id: str, req: SongUpdateRequest) -> dict[str, Any]:
    fields = req.model_dump(exclude_none=True, exclude={"tags"})
    updated = db.update_song(song_id, fields, tags=req.tags)
    if not updated:
        raise HTTPException(status_code=404, detail="Song not found.")
    return {"song": updated}


@app.post("/api/songs/{song_id}/reprocess")
def api_reprocess_song(song_id: str, req: ReprocessRequest) -> dict[str, Any]:
    song = _get_song_or_404(song_id)
    orig = Path(song["original_path"]) if song.get("original_path") else None
    if not orig or not orig.exists():
        raise HTTPException(status_code=400, detail="Cached FLAC audio not found for reprocessing.")

    db.update_song(
        song_id,
        {
            "status": "queued",
            "error_message": "",
            "backend_used": req.backend,
            "transcribe_source": req.transcribe_source,
        },
    )
    job = db.create_job(song_id, backend=req.backend, step="Queued reprocessing")
    submit_song_pipeline(
        song_id=song_id,
        job_id=job["id"],
        backend=req.backend,
        transcribe_source=req.transcribe_source,
        raw_input_path=orig,
    )
    return {"song": db.get_song(song_id), "job": job}


@app.delete("/api/songs/{song_id}")
def api_delete_song(song_id: str) -> dict[str, Any]:
    song = _get_song_or_404(song_id)
    db.delete_song(song_id)
    song_dir = config.SONGS_DIR / song_id
    if song_dir.exists():
        shutil.rmtree(song_dir, ignore_errors=True)
    return {"deleted": True, "id": song["id"]}


@app.get("/api/jobs/{job_id}")
def api_get_job(job_id: str) -> dict[str, Any]:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return {"job": job, "song": db.get_song(job["song_id"])}


# --- Stems Playback, Download & Audio Trimmer ---


@app.get("/api/songs/{song_id}/audio/{stem}")
def api_stream_stem(
    song_id: str,
    stem: str,
    download: bool = Query(default=False),
) -> FileResponse:
    if stem not in {"original", "vocals", "instrumental"}:
        raise HTTPException(status_code=400, detail="stem must be original, vocals, or instrumental.")
    song = _get_song_or_404(song_id)
    path = _resolve_stem_path(song, stem)
    filename = f"{_safe_filename(song['title'])}_{stem}{path.suffix}"
    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return FileResponse(str(path), media_type="audio/flac", headers=headers)


@app.post("/api/songs/{song_id}/export-clip")
def api_export_clip(song_id: str, req: ClipExportRequest) -> FileResponse:
    song = _get_song_or_404(song_id)
    src = _resolve_stem_path(song, req.stem)
    if req.end_sec <= req.start_sec:
        raise HTTPException(status_code=400, detail="end_sec must be greater than start_sec.")

    config.ensure_directories()
    clip_name = (
        f"{_safe_filename(song['title'])}_{req.stem}_"
        f"{int(req.start_sec)}s-{int(req.end_sec)}s.{req.fmt}"
    )
    out_path = config.EXPORTS_DIR / f"{uuid.uuid4().hex[:8]}_{clip_name}"
    try:
        export_audio_clip(
            src,
            out_path,
            start_sec=req.start_sec,
            end_sec=req.end_sec,
            fmt=req.fmt,
            speed=req.speed,
            transpose_semitones=req.transpose_semitones,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    media_type = "audio/mpeg" if req.fmt == "mp3" else "audio/flac"
    return FileResponse(
        str(out_path),
        media_type=media_type,
        filename=clip_name,
    )


# --- Notes Slicing, Transposing & Standard .mid / .musicxml Export ---


@app.get("/api/songs/{song_id}/notes")
def api_get_notes(
    song_id: str,
    start_sec: float | None = Query(default=None, ge=0.0),
    end_sec: float | None = Query(default=None, ge=0.0),
    transpose: int = Query(default=0, ge=-24, le=24),
    min_duration: float = Query(default=0.0, ge=0.0, le=2.0),
    min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
    monophonic: bool = Query(default=False),
    tonic_pc: int = Query(default=0, ge=0, le=11),
    mode: str = Query(default="western"),
) -> dict[str, Any]:
    song = _get_song_or_404(song_id)
    raw = db.query_song_notes(song_id, start_sec=start_sec, end_sec=end_sec)
    notes = slice_and_transpose_notes(
        raw,
        start_sec=start_sec,
        end_sec=end_sec,
        transpose_semitones=transpose,
        min_duration_sec=min_duration,
        min_confidence=min_confidence,
        monophonic=monophonic,
        tonic_pc=tonic_pc,
    )
    printable_text = format_printable_keyboard_notes(
        notes,
        bpm=float(song.get("bpm") or 120.0),
        mode=mode,
    )
    return {
        "song_id": song_id,
        "count": len(notes),
        "bpm": song.get("bpm", 120.0),
        "musical_key": song.get("musical_key", ""),
        "transpose": transpose,
        "notes": notes,
        "printable_text": printable_text,
    }


@app.get("/api/songs/{song_id}/export/midi")
def api_export_midi(
    song_id: str,
    start_sec: float | None = Query(default=None, ge=0.0),
    end_sec: float | None = Query(default=None, ge=0.0),
    transpose: int = Query(default=0, ge=-24, le=24),
    min_duration: float = Query(default=0.0, ge=0.0, le=2.0),
    monophonic: bool = Query(default=False),
    program: int = Query(default=0, ge=0, le=127),
) -> FileResponse:
    song = _get_song_or_404(song_id)
    is_full_unmodified = (
        start_sec is None
        and end_sec is None
        and transpose == 0
        and min_duration == 0.0
        and not monophonic
        and program == 0
    )
    if is_full_unmodified and song.get("midi_path") and Path(song["midi_path"]).exists():
        return FileResponse(
            song["midi_path"],
            media_type="audio/midi",
            filename=f"{_safe_filename(song['title'])}.mid",
        )

    raw = db.query_song_notes(song_id, start_sec=start_sec, end_sec=end_sec)
    notes = slice_and_transpose_notes(
        raw,
        start_sec=start_sec,
        end_sec=end_sec,
        transpose_semitones=0,  # write_midi_file applies transpose cleanly
        min_duration_sec=min_duration,
        monophonic=monophonic,
    )
    offset = start_sec if start_sec is not None else 0.0
    out_path = Path(tempfile.gettempdir()) / f"inchara_{song_id}_{uuid.uuid4().hex[:8]}.mid"
    write_midi_file(
        notes,
        out_path,
        bpm=float(song.get("bpm") or 120.0),
        transpose_semitones=transpose,
        time_offset_sec=offset,
        program=program,
    )
    return FileResponse(
        str(out_path),
        media_type="audio/midi",
        filename=f"{_safe_filename(song['title'])}_slice.mid",
    )


@app.get("/api/songs/{song_id}/export/musicxml")
def api_export_musicxml(
    song_id: str,
    start_sec: float | None = Query(default=None, ge=0.0),
    end_sec: float | None = Query(default=None, ge=0.0),
    transpose: int = Query(default=0, ge=-24, le=24),
    min_duration: float = Query(default=0.0, ge=0.0, le=2.0),
    monophonic: bool = Query(default=False),
    download: bool = Query(default=False),
) -> FileResponse:
    song = _get_song_or_404(song_id)
    is_full_unmodified = (
        start_sec is None
        and end_sec is None
        and transpose == 0
        and min_duration == 0.0
        and not monophonic
    )
    headers = {}
    fname = f"{_safe_filename(song['title'])}.musicxml"
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{fname}"'

    if is_full_unmodified and song.get("musicxml_path") and Path(song["musicxml_path"]).exists():
        return FileResponse(
            song["musicxml_path"],
            media_type="application/vnd.recordare.musicxml+xml",
            headers=headers,
        )

    raw = db.query_song_notes(song_id, start_sec=start_sec, end_sec=end_sec)
    notes = slice_and_transpose_notes(
        raw,
        start_sec=start_sec,
        end_sec=end_sec,
        transpose_semitones=0,
        min_duration_sec=min_duration,
        monophonic=monophonic,
    )
    offset = start_sec if start_sec is not None else 0.0
    out_path = Path(tempfile.gettempdir()) / f"inchara_{song_id}_{uuid.uuid4().hex[:8]}.musicxml"
    write_musicxml_file(
        notes,
        out_path,
        title=song["title"],
        bpm=float(song.get("bpm") or 120.0),
        transpose_semitones=transpose,
        time_offset_sec=offset,
    )
    return FileResponse(
        str(out_path),
        media_type="application/vnd.recordare.musicxml+xml",
        headers=headers,
    )


# --- Sections (A-B Loop Bookmarks) ---


@app.post("/api/songs/{song_id}/sections")
def api_create_section(song_id: str, req: SectionCreateRequest) -> dict[str, Any]:
    _get_song_or_404(song_id)
    if req.end_sec <= req.start_sec:
        raise HTTPException(status_code=400, detail="end_sec must be greater than start_sec.")
    section = db.create_section(song_id, req.label, req.start_sec, req.end_sec)
    return {"section": section}


@app.delete("/api/sections/{section_id}")
def api_delete_section(section_id: str) -> dict[str, Any]:
    if not db.delete_section(section_id):
        raise HTTPException(status_code=404, detail="Section not found.")
    return {"deleted": True}


# --- Saved Note Snippets & Songbook ---


@app.get("/api/snippets")
def api_list_snippets(song_id: str | None = None) -> dict[str, Any]:
    return {"snippets": db.list_snippets(song_id=song_id)}


@app.post("/api/songs/{song_id}/snippets")
def api_create_snippet(song_id: str, req: SnippetCreateRequest) -> dict[str, Any]:
    song = _get_song_or_404(song_id)
    if req.end_sec <= req.start_sec:
        raise HTTPException(status_code=400, detail="end_sec must be greater than start_sec.")

    notes_text = req.notes_text.strip()
    if not notes_text:
        raw = db.query_song_notes(song_id, start_sec=req.start_sec, end_sec=req.end_sec)
        notes = slice_and_transpose_notes(
            raw,
            start_sec=req.start_sec,
            end_sec=req.end_sec,
            transpose_semitones=req.transpose_semitones,
        )
        notes_text = format_printable_keyboard_notes(
            notes,
            bpm=float(song.get("bpm") or 120.0),
            mode="sargam" if req.notation_mode == "sargam" else "western",
        )

    snippet = db.create_snippet(
        song_id=song_id,
        title=req.title,
        start_sec=req.start_sec,
        end_sec=req.end_sec,
        transpose_semitones=req.transpose_semitones,
        notation_mode=req.notation_mode,
        notes_text=notes_text,
        custom_notes=req.custom_notes,
    )
    return {"snippet": snippet}


@app.delete("/api/snippets/{snippet_id}")
def api_delete_snippet(snippet_id: str) -> dict[str, Any]:
    if not db.delete_snippet(snippet_id):
        raise HTTPException(status_code=404, detail="Snippet not found.")
    return {"deleted": True}
