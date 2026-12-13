from __future__ import annotations

import array
import math
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Callable

from app.services.notation import (
    estimate_key_from_notes,
    write_midi_file,
    write_musicxml_file,
)


def _run_ffmpeg(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {(proc.stderr or proc.stdout).strip()[-400:]}")


def separate_stems_local(input_flac: Path, out_dir: Path) -> tuple[Path, Path]:
    """
    Lightweight local fallback stem separation using ffmpeg stereo/bandpass DSP:
    - instrumental.flac: stereo center-channel vocal suppression (L - R side + low bass preserve)
    - vocals.flac: center-channel mono vocal-band isolation (200 Hz - 4200 Hz)
    For studio-grade neural separation, run with backend='colab' (Demucs on Colab GPU).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    instrumental_path = out_dir / "instrumental.flac"
    vocals_path = out_dir / "vocals.flac"

    # Instrumental approximation: preserve low bass (<200Hz) + stereo side (L-R) to reduce centered vocals
    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_flac),
            "-filter_complex",
            (
                "[0:a]asplit=2[a1][a2];"
                "[a1]lowpass=f=200[bass];"
                "[a2]pan=stereo|c0=c0-c1|c1=c1-c0,highpass=f=200[side];"
                "[bass][side]amix=inputs=2:normalize=0,alimiter=limit=0.95[out]"
            ),
            "-map",
            "[out]",
            "-c:a",
            "flac",
            str(instrumental_path),
        ]
    )

    # Vocals approximation: center sum (0.5*L + 0.5*R) filtered to primary human vocal range
    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_flac),
            "-af",
            "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=180,lowpass=f=4200,alimiter=limit=0.95",
            "-c:a",
            "flac",
            str(vocals_path),
        ]
    )
    return vocals_path, instrumental_path


def _detect_frame_pitch_autocorr(
    samples: list[float], sample_rate: int, min_hz: float = 80.0, max_hz: float = 1100.0
) -> tuple[float | None, float]:
    """
    Normalized autocorrelation pitch detector for a single audio frame.
    Returns (frequency_hz or None, clarity_score in [0, 1]).
    """
    n = len(samples)
    if n < 256:
        return None, 0.0

    # Remove DC offset & check RMS energy
    mean = sum(samples) / n
    centered = [x - mean for x in samples]
    energy = sum(x * x for x in centered)
    rms = math.sqrt(energy / n)
    if rms < 0.015 or energy <= 1e-9:
        return None, 0.0

    min_lag = max(2, int(sample_rate / max_hz))
    max_lag = min(n // 2, int(sample_rate / min_hz))
    if max_lag <= min_lag:
        return None, 0.0

    # Compute normalized autocorrelation curve across candidate lags.
    # Picking the *first* local peak >= 90% of the global maximum avoids
    # octave-down subharmonic errors (McLeod / YIN fundamental selection).
    corrs: list[tuple[int, float]] = []
    max_corr = 0.0
    for lag in range(min_lag, max_lag + 1):
        dot = 0.0
        e1 = 0.0
        e2 = 0.0
        limit = n - lag
        for i in range(0, limit, 2):
            a = centered[i]
            b = centered[i + lag]
            dot += a * b
            e1 += a * a
            e2 += b * b
        denom = math.sqrt(e1 * e2) + 1e-9
        corr = dot / denom
        corrs.append((lag, corr))
        if corr > max_corr:
            max_corr = corr

    if max_corr < 0.62:
        return None, max_corr

    threshold = max(0.62, max_corr * 0.90)
    chosen_lag = corrs[0][0]
    chosen_corr = max_corr

    # Find the first local maximum above threshold (shortest lag = true fundamental)
    found_peak = False
    for idx in range(1, len(corrs) - 1):
        lag, c = corrs[idx]
        if c >= threshold and c >= corrs[idx - 1][1] and c >= corrs[idx + 1][1]:
            chosen_lag = lag
            chosen_corr = c
            found_peak = True
            break

    if not found_peak:
        chosen_lag, chosen_corr = max(corrs, key=lambda x: x[1])

    # Parabolic interpolation around chosen_lag for sub-sample frequency accuracy
    best_lag_f = float(chosen_lag)
    idx_map = chosen_lag - min_lag
    if 0 < idx_map < len(corrs) - 1:
        y0 = corrs[idx_map - 1][1]
        y1 = corrs[idx_map][1]
        y2 = corrs[idx_map + 1][1]
        denom = y0 - 2.0 * y1 + y2
        if abs(denom) > 1e-9:
            delta = 0.5 * (y0 - y2) / denom
            if abs(delta) < 1.0:
                best_lag_f += delta

    return sample_rate / best_lag_f, min(1.0, chosen_corr)


def extract_notes_local(
    audio_path: Path,
    *,
    max_analyze_sec: float = 300.0,
) -> list[dict[str, Any]]:
    """
    Lightweight pure-Python pitch tracker for local fallback mode.
    Downsamples audio to 8kHz mono PCM via ffmpeg and segments stable pitched frames into MIDI notes.
    """
    sample_rate = 8000
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
        _run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-t",
                f"{max_analyze_sec:.1f}",
                "-i",
                str(audio_path),
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-c:a",
                "pcm_s16le",
                tmp.name,
            ]
        )
        with wave.open(tmp.name, "rb") as wf:
            raw = wf.readframes(wf.getnframes())

    pcm = array.array("h")
    pcm.frombytes(raw)
    total_samples = len(pcm)
    if total_samples == 0:
        return []

    frame_size = 512  # 64ms window at 8kHz
    hop_size = 256    # 32ms hop
    hop_sec = hop_size / float(sample_rate)

    frames: list[tuple[float, int | None, float]] = []
    scale = 1.0 / 32768.0
    for pos in range(0, total_samples - frame_size + 1, hop_size):
        chunk = [pcm[pos + i] * scale for i in range(frame_size)]
        freq, clarity = _detect_frame_pitch_autocorr(chunk, sample_rate)
        t = pos / float(sample_rate)
        if freq is not None:
            midi = int(round(69 + 12 * math.log2(freq / 440.0)))
            if 36 <= midi <= 96:
                frames.append((t, midi, clarity))
                continue
        frames.append((t, None, 0.0))

    # Median-smooth isolated single-frame spikes and merge contiguous identical pitches
    notes: list[dict[str, Any]] = []
    cur_pitch: int | None = None
    cur_start = 0.0
    cur_confs: list[float] = []

    def flush(end_t: float) -> None:
        nonlocal cur_pitch, cur_confs
        if cur_pitch is not None and (end_t - cur_start) >= 0.08:
            avg_conf = sum(cur_confs) / max(1, len(cur_confs))
            notes.append(
                {
                    "start_sec": round(cur_start, 3),
                    "end_sec": round(end_t, 3),
                    "midi_pitch": int(cur_pitch),
                    "velocity": int(max(55, min(115, round(avg_conf * 115)))),
                    "confidence": round(avg_conf, 3),
                }
            )
        cur_pitch = None
        cur_confs = []

    for idx, (t, pitch, conf) in enumerate(frames):
        # Smooth single-frame dip
        if pitch is None and cur_pitch is not None and idx + 1 < len(frames) and frames[idx + 1][1] == cur_pitch:
            pitch = cur_pitch
            conf = frames[idx + 1][2]

        if pitch == cur_pitch:
            if pitch is not None:
                cur_confs.append(conf)
        else:
            flush(t)
            if pitch is not None:
                cur_pitch = pitch
                cur_start = t
                cur_confs = [conf]

    if frames:
        flush(frames[-1][0] + hop_sec)

    return notes


def process_song_local(
    input_flac: Path,
    out_dir: Path,
    *,
    title: str = "Inchara",
    transcribe_source: str = "vocals",
    progress_cb: Callable[[str, int], None] | None = None,
) -> dict[str, Any]:
    """Run local fallback separation + note extraction, writing .flac stems, .mid, and .musicxml."""
    if progress_cb:
        progress_cb("Separating vocals & instruments (local DSP)", 35)
    vocals_path, instrumental_path = separate_stems_local(input_flac, out_dir)

    if progress_cb:
        progress_cb(f"Extracting keyboard notes from {transcribe_source} (local DSP)", 65)
    target_audio = {
        "vocals": vocals_path,
        "instrumental": instrumental_path,
        "full": input_flac,
    }.get(transcribe_source, input_flac)

    notes = extract_notes_local(target_audio)
    # If chosen stem was too quiet (e.g., pure instrumental track when vocals selected), fall back to full mix
    if not notes and target_audio != input_flac:
        notes = extract_notes_local(input_flac)

    if progress_cb:
        progress_cb("Writing standard MIDI (.mid) & MusicXML (.musicxml)", 85)
    bpm = 120.0
    musical_key = estimate_key_from_notes(notes)
    midi_path = write_midi_file(notes, out_dir / "notes.mid", bpm=bpm)
    musicxml_path = write_musicxml_file(notes, out_dir / "notes.musicxml", title=title, bpm=bpm)

    return {
        "vocals_path": str(vocals_path),
        "instrumental_path": str(instrumental_path),
        "midi_path": str(midi_path),
        "musicxml_path": str(musicxml_path),
        "bpm": bpm,
        "musical_key": musical_key,
        "notes": notes,
    }
