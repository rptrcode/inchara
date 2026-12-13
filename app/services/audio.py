from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse


YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_youtube_id(url: str) -> str | None:
    parsed = urlparse(url.strip())
    host = (parsed.netloc or "").lower()
    if "youtu.be" in host:
        cand = parsed.path.strip("/").split("/")[0]
        return cand if YOUTUBE_ID_RE.match(cand) else None
    if "youtube.com" in host or "music.youtube.com" in host:
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            cand = qs["v"][0]
            if YOUTUBE_ID_RE.match(cand):
                return cand
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
            cand = parts[1]
            if YOUTUBE_ID_RE.match(cand):
                return cand
    return None


def youtube_source_hash(url: str) -> str:
    vid = extract_youtube_id(url)
    if vid:
        return f"yt:{vid}"
    return "yt:" + hashlib.sha256(url.strip().encode("utf-8")).hexdigest()[:24]


def _run_cmd(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Command failed ({cmd[0]}): {err[-500:]}")
    return proc


def download_youtube_audio(url: str, out_dir: Path) -> tuple[Path, str]:
    """Download best audio from YouTube via yt-dlp and return (audio_path, title)."""
    if not shutil.which("yt-dlp"):
        raise RuntimeError("yt-dlp is not installed or not in PATH.")

    out_dir.mkdir(parents=True, exist_ok=True)
    # Fetch title first (fast JSON metadata)
    meta_proc = _run_cmd(["yt-dlp", "--dump-single-json", "--no-playlist", url], timeout=120)
    title = "YouTube Track"
    try:
        meta = json.loads(meta_proc.stdout)
        if meta.get("title"):
            title = str(meta["title"]).strip()
    except Exception:
        pass

    out_template = str(out_dir / "yt_source.%(ext)s")
    _run_cmd(
        [
            "yt-dlp",
            "--no-playlist",
            "-f",
            "bestaudio/best",
            "-o",
            out_template,
            url,
        ],
        timeout=600,
    )
    candidates = sorted(out_dir.glob("yt_source.*"))
    if not candidates:
        raise RuntimeError("yt-dlp finished but no audio file was found.")
    return candidates[0], title


def convert_to_flac(input_path: Path, output_flac: Path) -> Path:
    """Convert any ffmpeg-supported audio/video file (mp3, mpeg, wav, webm, m4a) to lossless FLAC."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not installed or not in PATH.")
    output_flac.parent.mkdir(parents=True, exist_ok=True)
    _run_cmd(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "flac",
            str(output_flac),
        ],
        timeout=300,
    )
    return output_flac


def probe_audio_duration(path: Path) -> float:
    if not shutil.which("ffprobe"):
        return 0.0
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    try:
        return max(0.0, float(proc.stdout.strip()))
    except Exception:
        return 0.0


def _build_atempo_chain(factor: float) -> list[str]:
    """Build chained ffmpeg atempo filters supporting values outside [0.5, 2.0]."""
    filters: list[str] = []
    remaining = float(factor)
    while remaining > 2.0:
        filters.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        filters.append("atempo=0.5")
        remaining /= 0.5
    if abs(remaining - 1.0) > 1e-3:
        filters.append(f"atempo={remaining:.5f}")
    return filters


def export_audio_clip(
    input_path: Path,
    output_path: Path,
    *,
    start_sec: float,
    end_sec: float,
    fmt: str = "flac",
    speed: float = 1.0,
    transpose_semitones: int = 0,
) -> Path:
    """Trim an audio file to [start_sec, end_sec] with optional speed & pitch shift."""
    if end_sec <= start_sec:
        raise ValueError("end_sec must be greater than start_sec.")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    filters: list[str] = []
    # Pitch shift using asetrate + aresample + inverse atempo (always available in stock ffmpeg)
    if transpose_semitones != 0:
        pitch_ratio = 2.0 ** (transpose_semitones / 12.0)
        filters.append(f"asetrate=44100*{pitch_ratio:.6f}")
        filters.append("aresample=44100")
        filters.extend(_build_atempo_chain(1.0 / pitch_ratio))

    if abs(speed - 1.0) > 1e-3:
        filters.extend(_build_atempo_chain(speed))

    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-to",
        f"{end_sec:.3f}",
        "-i",
        str(input_path),
        "-vn",
    ]
    if filters:
        cmd.extend(["-filter:a", ",".join(filters)])

    if fmt == "mp3":
        cmd.extend(["-c:a", "libmp3lame", "-q:a", "2"])
    else:
        cmd.extend(["-c:a", "flac"])

    cmd.append(str(output_path))
    _run_cmd(cmd, timeout=300)
    return output_path
