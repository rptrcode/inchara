from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from app import config
from app.services.log_store import log_system
from app.services.notation import (
    estimate_key_from_notes,
    parse_midi_file,
    write_musicxml_file,
)


class ColabCLIError(RuntimeError):
    pass


def _colab_bin() -> str:
    binary = config.get_colab_bin()
    if not binary:
        raise ColabCLIError(
            "google-colab-cli (`colab`) not found. Install it in .venv with `pip install google-colab-cli`."
        )
    return binary


def _run_colab(
    args: list[str],
    *,
    timeout: int = 1800,
    stage: str = "Colab CLI",
    session_name: str | None = None,
    gpu: str | None = None,
    heartbeat_sec: float = 10.0,
    log_cb: Callable[[str], None] | None = None,
) -> str:
    """
    Execute a `colab` CLI command, streaming combined stdout/stderr line-by-line
    and emitting a periodic heartbeat while the command is active.
    """
    cmd = [_colab_bin(), *args]
    cmd_preview = " ".join(args[:4])

    def emit(source: str, msg: str) -> None:
        line = log_system(source, msg)
        if log_cb:
            log_cb(line)

    emit("colab", f"$ colab {cmd_preview} ...")
    start_ts = time.monotonic()
    stop_hb = threading.Event()

    def heartbeat_loop() -> None:
        ctx = []
        if session_name:
            ctx.append(f"session={session_name}")
        if gpu:
            ctx.append(f"gpu={gpu}")
        ctx_str = f" ({', '.join(ctx)})" if ctx else ""
        while not stop_hb.wait(heartbeat_sec):
            elapsed = int(time.monotonic() - start_ts)
            emit("heartbeat", f"Stage: {stage}{ctx_str} — still running, elapsed {elapsed}s")

    hb_thread = threading.Thread(target=heartbeat_loop, daemon=True)
    hb_thread.start()

    lines: list[str] = []
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            clean = raw_line.rstrip("\r\n")
            if clean:
                lines.append(clean)
                emit("colab", clean)
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        raise ColabCLIError(f"colab {args[0]} timed out after {timeout}s") from exc
    finally:
        stop_hb.set()
        hb_thread.join(timeout=1.0)

    output = "\n".join(lines).strip()
    elapsed = int(time.monotonic() - start_ts)
    if rc != 0:
        emit("colab", f"Command failed (exit={rc}) after {elapsed}s")
        raise ColabCLIError(f"colab {' '.join(args[:2])} failed: {output[-600:]}")
    emit("colab", f"Stage '{stage}' finished in {elapsed}s")
    return output


def get_colab_usage() -> dict[str, Any]:
    """Query `colab usage` for compute-unit balance, hourly burn rate, and active assignments."""
    binary = config.get_colab_bin()
    if not binary:
        return {"available": False, "error": "google-colab-cli is not installed."}
    try:
        proc = subprocess.run(
            [binary, "usage"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        raw = (proc.stdout or proc.stderr or "").strip()
        if proc.returncode != 0:
            return {"available": False, "raw": raw, "error": raw}

        bal_m = re.search(r"Current balance:\s*([0-9]+(?:\.[0-9]+)?)", raw, re.IGNORECASE)
        rate_m = re.search(r"Usage rate:\s*([0-9]+(?:\.[0-9]+)?)", raw, re.IGNORECASE)
        asgn_m = re.search(r"Active assignments:\s*([0-9]+)", raw, re.IGNORECASE)
        return {
            "available": bal_m is not None,
            "balance": float(bal_m.group(1)) if bal_m else None,
            "rate_per_hour": float(rate_m.group(1)) if rate_m else None,
            "active_assignments": int(asgn_m.group(1)) if asgn_m else None,
            "raw": raw,
        }
    except Exception as exc:
        return {"available": False, "error": str(exc)}


def get_colab_status(session_name: str | None = None) -> dict[str, Any]:
    target = session_name or config.DEFAULT_COLAB_SESSION
    binary = config.get_colab_bin()
    if not binary:
        return {
            "installed": False,
            "session_name": target,
            "active": False,
            "sessions_output": "",
            "message": "google-colab-cli is not installed.",
        }
    try:
        proc = subprocess.run(
            [binary, "sessions"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        active = proc.returncode == 0 and f"[{target}]" in output
        return {
            "installed": True,
            "session_name": target,
            "active": active,
            "sessions_output": output,
            "message": "Warm Colab session active" if active else "No active session yet",
        }
    except Exception as exc:
        return {
            "installed": True,
            "session_name": target,
            "active": False,
            "sessions_output": "",
            "message": str(exc),
        }


def start_colab_session(
    gpu: str | None = None,
    session_name: str | None = None,
    log_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    target = session_name or config.DEFAULT_COLAB_SESSION
    gpu_type = gpu or config.DEFAULT_COLAB_GPU
    status = get_colab_status(target)
    if status.get("active"):
        line = log_system("colab", f"Reusing active Colab session '{target}' ({gpu_type})")
        if log_cb:
            log_cb(line)
        return {
            "session_name": target,
            "gpu": gpu_type,
            "started": True,
            "already_running": True,
            "output": status.get("sessions_output", ""),
        }
    out = _run_colab(
        ["new", "-s", target, "--gpu", gpu_type],
        timeout=180,
        stage=f"Provisioning Colab {gpu_type} runtime",
        session_name=target,
        gpu=gpu_type,
        log_cb=log_cb,
    )
    return {
        "session_name": target,
        "gpu": gpu_type,
        "started": True,
        "already_running": False,
        "output": out,
    }


def stop_colab_session(session_name: str | None = None) -> dict[str, Any]:
    target = session_name or config.DEFAULT_COLAB_SESSION
    out = _run_colab(
        ["stop", "-s", target],
        timeout=60,
        stage="Stopping Colab session",
        session_name=target,
    )
    return {
        "session_name": target,
        "stopped": True,
        "output": out,
    }


def process_song_colab(
    input_flac: Path,
    out_dir: Path,
    *,
    job_id: str,
    title: str,
    transcribe_source: str = "vocals",
    gpu: str | None = None,
    session_name: str | None = None,
    progress_cb: Callable[[str, int], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Option B direct transfer via official google-colab-cli:
      1. Ensure warm Colab GPU session exists (`colab new -s inchara --gpu T4`)
      2. Upload input FLAC directly (`colab upload`)
      3. Execute `colab/worker.py` on Colab GPU (`colab exec --timeout 0 --env ... -f colab/worker.py`)
      4. Download vocals.flac, instrumental.flac, notes.mid, notes.musicxml, meta.json (`colab download`)
    """
    target = session_name or config.DEFAULT_COLAB_SESSION
    gpu_type = gpu or config.DEFAULT_COLAB_GPU
    out_dir.mkdir(parents=True, exist_ok=True)

    def emit_usage(msg: str) -> None:
        line = log_system("colab-usage", msg)
        if log_cb:
            log_cb(line)

    job_start_ts = time.monotonic()
    usage_before = get_colab_usage()
    if usage_before.get("available"):
        emit_usage(
            f"START | Available: {usage_before['balance']:.2f} compute units | "
            f"Rate: {usage_before.get('rate_per_hour') or 0.0:.2f}/hr | "
            f"Active assignments: {usage_before.get('active_assignments') or 0}"
        )
    else:
        emit_usage(f"START | Compute-unit info unavailable ({usage_before.get('error', 'unknown')})")

    try:
        if progress_cb:
            progress_cb(f"Ensuring Colab {gpu_type} GPU session ({target})", 20)
        start_colab_session(gpu=gpu_type, session_name=target, log_cb=log_cb)

        remote_input_rel = f"content/inchara_{job_id}_input.flac"
        remote_input_abs = f"/{remote_input_rel}"
        remote_prefix_rel = f"content/inchara_{job_id}_out"
        remote_prefix_abs = f"/{remote_prefix_rel}"

        size_mb = input_flac.stat().st_size / (1024 * 1024)
        if progress_cb:
            progress_cb(f"Uploading FLAC ({size_mb:.1f} MB) directly to Colab GPU", 35)
        _run_colab(
            ["upload", "-s", target, str(input_flac), remote_input_rel],
            timeout=600,
            stage=f"Uploading FLAC ({size_mb:.1f} MB) to Colab",
            session_name=target,
            gpu=gpu_type,
            log_cb=log_cb,
        )

        if progress_cb:
            progress_cb("Running Demucs & Note Extraction on Colab GPU", 55)
        _run_colab(
            [
                "exec",
                "-s",
                target,
                "--timeout",
                "0",
                "--env",
                f"INCHARA_INPUT={remote_input_abs}",
                "--env",
                f"INCHARA_OUT_PREFIX={remote_prefix_abs}",
                "--env",
                f"INCHARA_TRANSCRIBE_SOURCE={transcribe_source}",
                "--env",
                f"INCHARA_TITLE={title}",
                "-f",
                str(config.COLAB_WORKER_SCRIPT),
            ],
            timeout=1800,
            stage="Colab GPU Worker (Demucs + Note Extraction + MusicXML)",
            session_name=target,
            gpu=gpu_type,
            log_cb=log_cb,
        )

        if progress_cb:
            progress_cb("Downloading FLAC stems, MIDI & MusicXML from Colab", 82)

        vocals_local = out_dir / "vocals.flac"
        inst_local = out_dir / "instrumental.flac"
        midi_local = out_dir / "notes.mid"
        xml_local = out_dir / "notes.musicxml"
        meta_local = out_dir / "meta.json"

        downloads = [
            (f"{remote_prefix_rel}_vocals.flac", vocals_local),
            (f"{remote_prefix_rel}_instrumental.flac", inst_local),
            (f"{remote_prefix_rel}_notes.mid", midi_local),
            (f"{remote_prefix_rel}_notes.musicxml", xml_local),
            (f"{remote_prefix_rel}_meta.json", meta_local),
        ]
        for remote_file, local_file in downloads:
            _run_colab(
                ["download", "-s", target, remote_file, str(local_file)],
                timeout=600,
                stage=f"Downloading {local_file.name} from Colab",
                session_name=target,
                gpu=gpu_type,
                log_cb=log_cb,
            )

        # Clean up remote temp files on warm session (best-effort)
        for remote_file, _ in [(remote_input_rel, None), *downloads]:
            try:
                _run_colab(
                    ["rm", "-s", target, remote_file],
                    timeout=30,
                    stage=f"Cleaning remote {remote_file}",
                    session_name=target,
                    log_cb=log_cb,
                )
            except Exception:
                pass

        notes, midi_bpm = parse_midi_file(midi_local)
        meta: dict[str, Any] = {}
        if meta_local.exists():
            try:
                meta = json.loads(meta_local.read_text(encoding="utf-8"))
            except Exception:
                meta = {}

        bpm = float(meta.get("bpm") or midi_bpm or 120.0)
        musical_key = str(meta.get("musical_key") or estimate_key_from_notes(notes))

        if not xml_local.exists() or xml_local.stat().st_size == 0:
            write_musicxml_file(notes, xml_local, title=title, bpm=bpm)

        return {
            "vocals_path": str(vocals_local),
            "instrumental_path": str(inst_local),
            "midi_path": str(midi_local),
            "musicxml_path": str(xml_local),
            "bpm": bpm,
            "musical_key": musical_key,
            "notes": notes,
        }
    finally:
        elapsed_sec = max(0.1, time.monotonic() - job_start_ts)
        usage_after = get_colab_usage()
        if usage_after.get("available"):
            after_bal = usage_after["balance"]
            rate_hr = usage_after.get("rate_per_hour") or usage_before.get("rate_per_hour") or 0.0
            est_used = rate_hr * (elapsed_sec / 3600.0)
            if usage_before.get("available") and usage_before.get("balance") is not None:
                delta = max(0.0, usage_before["balance"] - after_bal)
                emit_usage(
                    f"END | Remaining: {after_bal:.2f} compute units | "
                    f"Used (balance delta): {delta:.4f} | "
                    f"Estimated ({rate_hr:.2f}/hr × {elapsed_sec:.1f}s): {est_used:.4f} compute units"
                )
            else:
                emit_usage(
                    f"END | Remaining: {after_bal:.2f} compute units | "
                    f"Estimated ({rate_hr:.2f}/hr × {elapsed_sec:.1f}s): {est_used:.4f} compute units"
                )
        else:
            emit_usage(f"END | Elapsed {elapsed_sec:.1f}s (compute-unit info unavailable)")
