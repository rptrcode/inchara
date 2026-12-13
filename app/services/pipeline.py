from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app import config, db
from app.services.audio import (
    convert_to_flac,
    download_youtube_audio,
    probe_audio_duration,
)
from app.services.colab_runner import process_song_colab
from app.services.local_processor import process_song_local
from app.services.log_store import log_system

# Single-user app: process jobs sequentially so CPU/GPU and Colab session stay clean
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inchara-worker")


def run_song_pipeline(
    *,
    song_id: str,
    job_id: str,
    backend: str,
    transcribe_source: str,
    raw_input_path: Path | None = None,
    youtube_url: str | None = None,
    db_path: Path | None = None,
) -> None:
    song_dir = config.SONGS_DIR / song_id
    song_dir.mkdir(parents=True, exist_ok=True)
    input_flac = song_dir / "original.flac"

    def append_log(formatted_line: str) -> None:
        db.append_job_log(job_id, formatted_line, db_path=db_path)

    def log_py(msg: str) -> None:
        line = log_system("python", msg)
        append_log(line)

    def set_progress(step: str, pct: int) -> None:
        db.update_job(job_id, status="running", step=step, progress=pct, db_path=db_path)
        log_py(f"[{pct}%] {step}")

    try:
        song = db.get_song(song_id, db_path=db_path)
        if not song:
            raise RuntimeError(f"Song {song_id} not found")
        title = song["title"]
        log_py(f"Starting job {job_id} for '{title}' (backend={backend}, source={transcribe_source})")

        db.update_song(song_id, {"status": "processing", "error_message": ""}, db_path=db_path)

        # Step 1: Acquire & convert to lossless FLAC (cached if original.flac already exists!)
        if not input_flac.exists():
            if youtube_url:
                set_progress("Downloading audio from YouTube (yt-dlp)", 10)
                downloaded_path, yt_title = download_youtube_audio(youtube_url, song_dir)
                if title in {"YouTube Track", youtube_url} and yt_title:
                    title = yt_title
                    db.update_song(song_id, {"title": title}, db_path=db_path)
                set_progress("Converting to lossless FLAC (ffmpeg)", 20)
                convert_to_flac(downloaded_path, input_flac)
                try:
                    downloaded_path.unlink(missing_ok=True)
                except Exception:
                    pass
            elif raw_input_path and raw_input_path.exists():
                set_progress("Converting upload to lossless FLAC (ffmpeg)", 18)
                convert_to_flac(raw_input_path, input_flac)
                if raw_input_path.resolve() != input_flac.resolve():
                    try:
                        raw_input_path.unlink(missing_ok=True)
                    except Exception:
                        pass
            else:
                raise RuntimeError("No audio file or YouTube URL provided.")

        duration_sec = probe_audio_duration(input_flac)
        db.update_song(
            song_id,
            {"original_path": str(input_flac), "duration_sec": round(duration_sec, 3)},
            db_path=db_path,
        )

        # Step 2: Process via Colab GPU (Option B) or Local Fallback
        if backend == "colab":
            result = process_song_colab(
                input_flac,
                song_dir,
                job_id=job_id,
                title=title,
                transcribe_source=transcribe_source,
                progress_cb=set_progress,
                log_cb=append_log,
            )
        else:
            result = process_song_local(
                input_flac,
                song_dir,
                title=title,
                transcribe_source=transcribe_source,
                progress_cb=set_progress,
            )

        # Step 3: Index extracted notes in SQLite for instant re-slicing
        set_progress("Indexing notes in SQLite cache", 94)
        db.replace_song_notes(song_id, result["notes"], track=transcribe_source, db_path=db_path)
        db.update_song(
            song_id,
            {
                "status": "ready",
                "error_message": "",
                "backend_used": backend,
                "transcribe_source": transcribe_source,
                "vocals_path": result["vocals_path"],
                "instrumental_path": result["instrumental_path"],
                "midi_path": result["midi_path"],
                "musicxml_path": result["musicxml_path"],
                "bpm": result["bpm"],
                "musical_key": result["musical_key"],
            },
            db_path=db_path,
        )
        db.update_job(
            job_id,
            status="completed",
            step="Done",
            progress=100,
            message=f"Extracted {len(result['notes'])} keyboard notes ({result['musical_key']}, {result['bpm']} BPM)",
            db_path=db_path,
        )
    except Exception as exc:
        err_msg = str(exc)
        log_py(f"ERROR: {err_msg}")
        db.update_song(song_id, {"status": "error", "error_message": err_msg}, db_path=db_path)
        db.update_job(
            job_id,
            status="error",
            step="Failed",
            progress=100,
            message=err_msg,
            db_path=db_path,
        )


def submit_song_pipeline(**kwargs) -> None:
    _EXECUTOR.submit(run_song_pipeline, **kwargs)
