"""
Standalone GPU worker script executed on Google Colab via `google-colab-cli`.

Environment variables passed by `colab exec --env ... -f colab/worker.py`:
  INCHARA_INPUT             : Path to uploaded input FLAC (e.g. /content/inchara_<id>_input.flac)
  INCHARA_OUT_PREFIX        : Output file prefix (e.g. /content/inchara_<id>_out)
  INCHARA_TRANSCRIBE_SOURCE : 'vocals' | 'instrumental' | 'full'
  INCHARA_TITLE             : Song title for MusicXML header

Produces:
  <OUT_PREFIX>_vocals.flac
  <OUT_PREFIX>_instrumental.flac
  <OUT_PREFIX>_notes.mid
  <OUT_PREFIX>_notes.musicxml
  <OUT_PREFIX>_meta.json
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path


def run(cmd: list[str], *, check: bool = True) -> int:
    print(f"[inchara-colab] $ {' '.join(cmd)}", flush=True)
    # Stream output directly to Colab kernel stdout so local `colab exec` receives live progress
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0 and check:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}")
    return proc.returncode


def _pip_install(packages: list[str], *, required: bool = True, no_deps: bool = False) -> bool:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
    if no_deps:
        cmd.append("--no-deps")
    cmd.extend(packages)
    rc = run(cmd, check=False)
    if rc != 0:
        if required:
            raise RuntimeError(f"pip install failed ({rc}) for {packages}")
        print(f"[inchara-colab] Optional install skipped for {packages} (exit={rc})", flush=True)
        return False
    return True


def ensure_packages() -> dict[str, bool]:
    """Install required packages separately to avoid resolver conflicts on Colab Python 3.12."""
    core = [
        ("mido", "mido"),
        ("soundfile", "soundfile"),
        ("librosa", "librosa"),
        ("music21", "music21"),
    ]
    missing_core = [pkg for mod, pkg in core if importlib.util.find_spec(mod) is None]
    if missing_core:
        print(f"[inchara-colab] Installing core packages: {missing_core}", flush=True)
        _pip_install(missing_core, required=True)

    if importlib.util.find_spec("demucs") is None:
        print("[inchara-colab] Installing demucs...", flush=True)
        _pip_install(["demucs"], required=True)

    # Install basic-pitch using ONNX runtime (--no-deps avoids old TensorFlow pins on Python 3.12/3.13)
    bp_deps = [
        ("onnxruntime", "onnxruntime"),
        ("pretty_midi", "pretty_midi"),
        ("mir_eval", "mir_eval"),
        ("resampy", "resampy"),
    ]
    missing_bp_deps = [pkg for mod, pkg in bp_deps if importlib.util.find_spec(mod) is None]
    if missing_bp_deps:
        print(f"[inchara-colab] Installing basic-pitch ONNX deps: {missing_bp_deps}", flush=True)
        _pip_install(missing_bp_deps, required=False)

    if importlib.util.find_spec("basic_pitch") is None:
        print("[inchara-colab] Installing basic-pitch (ONNX mode, --no-deps)...", flush=True)
        _pip_install(["basic-pitch"], required=False, no_deps=True)

    # High-resolution GPU neural pitch tracker fallback (10ms / 100 Hz on CUDA)
    if importlib.util.find_spec("torchcrepe") is None:
        print("[inchara-colab] Installing torchcrepe (GPU pitch tracker)...", flush=True)
        _pip_install(["torchcrepe"], required=False)

    return {
        "basic_pitch_onnx": all(
            importlib.util.find_spec(m) is not None
            for m in ("basic_pitch", "onnxruntime", "pretty_midi", "mir_eval", "resampy")
        ),
        "torchcrepe": importlib.util.find_spec("torchcrepe") is not None,
    }


def encode_flac(src: Path, dst: Path) -> None:
    run(["ffmpeg", "-y", "-i", str(src), "-c:a", "flac", str(dst)])


def mix_stems_to_flac(inputs: list[Path], dst: Path) -> None:
    cmd = ["ffmpeg", "-y"]
    for p in inputs:
        cmd.extend(["-i", str(p)])
    n = len(inputs)
    cmd.extend(
        [
            "-filter_complex",
            f"amix=inputs={n}:duration=longest:normalize=0,alimiter=limit=0.95",
            "-c:a",
            "flac",
            str(dst),
        ]
    )
    run(cmd)


def separate_with_demucs_4stem(
    input_flac: Path,
    work_dir: Path,
    vocals_out: Path,
    inst_out: Path,
) -> tuple[str, Path]:
    """
    Run 4-stem Demucs (vocals, drums, bass, other):
      - vocals.flac       = vocals.wav
      - instrumental.flac = drums.wav + bass.wav + other.wav (full karaoke mix)
      - returns (device, melody_other_wav) so instrumental transcription runs on
        the drum-free, bass-free 'other' stem (keys, flute, strings, guitar, synth).
    """
    import torch

    device = "cuda" if torch.cuda.is_available() else "cpu"
    gpu_name = torch.cuda.get_device_name(0) if device == "cuda" else "CPU"
    size_mb = input_flac.stat().st_size / (1024 * 1024)
    print(
        f"[inchara-colab] [STAGE 2/4] Demucs 4-stem separation on {device} ({gpu_name}) | input={size_mb:.2f} MB",
        flush=True,
    )
    demucs_dir = work_dir / "demucs_out"
    demucs_dir.mkdir(parents=True, exist_ok=True)
    run(
        [
            sys.executable,
            "-m",
            "demucs",
            "-n",
            "htdemucs",
            "-d",
            device,
            "-o",
            str(demucs_dir),
            str(input_flac),
        ]
    )
    stem_dir = demucs_dir / "htdemucs" / input_flac.stem
    vocals_wav = stem_dir / "vocals.wav"
    drums_wav = stem_dir / "drums.wav"
    bass_wav = stem_dir / "bass.wav"
    other_wav = stem_dir / "other.wav"

    for p in (vocals_wav, drums_wav, bass_wav, other_wav):
        if not p.exists():
            raise FileNotFoundError(f"Demucs 4-stem output missing: {p}")

    encode_flac(vocals_wav, vocals_out)
    mix_stems_to_flac([drums_wav, bass_wav, other_wav], inst_out)
    return device, other_wav


def _write_notes_to_midi(
    notes: list[tuple[float, float, int, int]],
    midi_out: Path,
    bpm: float = 120.0,
) -> None:
    import mido

    ticks_per_beat = 480
    tempo_us = int(mido.bpm2tempo(max(40.0, min(240.0, float(bpm)))))
    mid = mido.MidiFile(ticks_per_beat=ticks_per_beat)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=tempo_us, time=0))
    track.append(mido.Message("program_change", program=0, time=0))

    events: list[tuple[int, int, str, int, int]] = []
    for start_s, end_s, pitch, vel in notes:
        s_tick = int(round(mido.second2tick(max(0.0, start_s), ticks_per_beat, tempo_us)))
        e_tick = max(s_tick + 12, int(round(mido.second2tick(max(start_s + 0.04, end_s), ticks_per_beat, tempo_us))))
        events.append((s_tick, 1, "note_on", max(21, min(108, pitch)), max(35, min(127, vel))))
        events.append((e_tick, 0, "note_off", max(21, min(108, pitch)), 0))

    events.sort(key=lambda e: (e[0], e[1], e[3]))
    last_tick = 0
    for tick, _, etype, pitch, vel in events:
        track.append(mido.Message(etype, note=pitch, velocity=vel, time=max(0, tick - last_tick)))
        last_tick = tick
    track.append(mido.MetaMessage("end_of_track", time=0))
    mid.save(str(midi_out))


def _segment_f0_with_onsets(
    times,
    freqs,
    confidences,
    onset_times: set[int],
    *,
    hop_sec: float,
    min_conf: float = 0.45,
    min_note_sec: float = 0.06,
) -> list[tuple[float, float, int, int]]:
    """
    Convert high-resolution frame pitch track into crisp MIDI notes,
    splitting whenever pitch changes OR a musical onset occurs.
    """
    notes: list[tuple[float, float, int, int]] = []
    cur_pitch: int | None = None
    cur_start = 0.0
    cur_confs: list[float] = []

    def flush(end_t: float) -> None:
        nonlocal cur_pitch, cur_confs
        if cur_pitch is not None and (end_t - cur_start) >= min_note_sec:
            avg_c = sum(cur_confs) / max(1, len(cur_confs))
            vel = int(max(55, min(120, round(avg_c * 120))))
            notes.append((cur_start, end_t, cur_pitch, vel))
        cur_pitch = None
        cur_confs = []

    for idx, (t, freq, conf) in enumerate(zip(times, freqs, confidences)):
        t_val = float(t)
        c_val = float(conf) if conf is not None and not math.isnan(float(conf)) else 0.0
        f_val = float(freq) if freq is not None and not math.isnan(float(freq)) else 0.0

        is_voiced = f_val > 0.0 and c_val >= min_conf
        if is_voiced:
            midi = max(21, min(108, int(round(69 + 12 * math.log2(f_val / 440.0)))))
            is_onset = idx in onset_times and (t_val - cur_start) >= min_note_sec
            if midi == cur_pitch and not is_onset:
                cur_confs.append(c_val)
            else:
                flush(t_val)
                cur_pitch = midi
                cur_start = t_val
                cur_confs = [c_val]
        else:
            flush(t_val)

    if len(times) > 0:
        flush(float(times[-1]) + hop_sec)
    return notes


def _detect_bpm_and_onsets(y, sr: int, hop_length: int) -> tuple[float, set[int]]:
    import librosa
    import numpy as np

    bpm = 120.0
    try:
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        tempo_val = float(np.asarray(tempo).reshape(-1)[0])
        if 40.0 <= tempo_val <= 240.0:
            bpm = round(tempo_val, 1)
    except Exception:
        pass

    onset_frames = librosa.onset.onset_detect(
        y=y,
        sr=sr,
        hop_length=hop_length,
        backtrack=False,
        delta=0.08,
    )
    return bpm, {int(f) for f in onset_frames}


def _transcribe_with_basic_pitch_onnx(audio_path: Path, midi_out: Path) -> None:
    import basic_pitch
    from basic_pitch.inference import predict

    bp_dir = Path(basic_pitch.__file__).resolve().parent
    onnx_candidates = list(bp_dir.glob("saved_models/**/nmp.onnx"))
    model_path = str(onnx_candidates[0]) if onnx_candidates else basic_pitch.ICASSP_2022_MODEL_PATH
    print(f"[inchara-colab] Running Basic Pitch (ONNX: {Path(model_path).name}) on {audio_path.name}...", flush=True)
    _, midi_data, note_events = predict(
        str(audio_path),
        model_or_model_path=model_path,
        onset_threshold=0.45,
        frame_threshold=0.30,
        minimum_note_length=58.0,
        minimum_frequency=110.0,   # A2 — avoids low bass rumble
        maximum_frequency=2093.0,  # C7
    )
    print(f"[inchara-colab] Basic Pitch ONNX extracted {len(note_events)} polyphonic notes!", flush=True)
    midi_data.write(str(midi_out))


def _transcribe_with_torchcrepe(audio_path: Path, midi_out: Path) -> float:
    import librosa
    import torch
    import torchcrepe

    device = "cuda" if torch.cuda.is_available() else "cpu"
    sr = 16000
    hop_length = 160  # 10ms resolution = 100 samples/sec!
    print(f"[inchara-colab] Running torchcrepe (10ms / 100Hz) on {device} for {audio_path.name}...", flush=True)

    y, _ = librosa.load(str(audio_path), sr=sr, mono=True)
    bpm, onset_frames = _detect_bpm_and_onsets(y, sr, hop_length)

    audio_tensor = torch.tensor(y, dtype=torch.float32).unsqueeze(0)
    f0, periodicity = torchcrepe.predict(
        audio_tensor,
        sr,
        hop_length=hop_length,
        fmin=110.0,   # A2
        fmax=1760.0,  # A6
        model="full",
        batch_size=512,
        device=device,
        return_periodicity=True,
    )
    # Mild median smoothing (3 frames = 30ms) to suppress single-frame glitches while keeping fast runs crisp
    periodicity = torchcrepe.filter.median(periodicity, 3)
    f0 = torchcrepe.filter.median(f0, 3)

    freqs = f0.squeeze(0).cpu().numpy()
    confs = periodicity.squeeze(0).cpu().numpy()
    times = [i * (hop_length / float(sr)) for i in range(len(freqs))]

    notes = _segment_f0_with_onsets(
        times,
        freqs,
        confs,
        onset_frames,
        hop_sec=hop_length / float(sr),
        min_conf=0.45,
        min_note_sec=0.06,
    )
    print(f"[inchara-colab] torchcrepe extracted {len(notes)} notes (BPM={bpm})", flush=True)
    _write_notes_to_midi(notes, midi_out, bpm=bpm)
    return bpm


def _transcribe_with_librosa_pyin_fine(audio_path: Path, midi_out: Path) -> float:
    """High-resolution librosa.pyin fallback (hop=128 ~6ms, fmin=C3 + onset splitting)."""
    import librosa

    sr = 22050
    hop_length = 128  # ~5.8ms = ~172 samples/sec
    print(f"[inchara-colab] Running fine librosa.pyin (hop=128 + onsets) on {audio_path.name}...", flush=True)
    y, _ = librosa.load(str(audio_path), sr=sr, mono=True)
    bpm, onset_frames = _detect_bpm_and_onsets(y, sr, hop_length)

    f0, voiced_flag, voiced_prob = librosa.pyin(
        y,
        fmin=librosa.note_to_hz("C3"),  # 130.8 Hz — avoids low bass drone
        fmax=librosa.note_to_hz("C7"),
        sr=sr,
        hop_length=hop_length,
    )
    times = librosa.times_like(f0, sr=sr, hop_length=hop_length)
    confs = [float(p) if v else 0.0 for v, p in zip(voiced_flag, voiced_prob)]

    notes = _segment_f0_with_onsets(
        times,
        f0,
        confs,
        onset_frames,
        hop_sec=hop_length / float(sr),
        min_conf=0.35,
        min_note_sec=0.06,
    )
    print(f"[inchara-colab] fine librosa.pyin extracted {len(notes)} notes (BPM={bpm})", flush=True)
    _write_notes_to_midi(notes, midi_out, bpm=bpm)
    return bpm


def transcribe_to_midi(
    audio_path: Path,
    midi_out: Path,
    *,
    caps: dict[str, bool],
) -> tuple[str, float | None]:
    if caps.get("basic_pitch_onnx"):
        try:
            _transcribe_with_basic_pitch_onnx(audio_path, midi_out)
            return "basic-pitch-onnx", None
        except Exception as exc:
            print(f"[inchara-colab] basic-pitch ONNX failed ({exc}); trying torchcrepe GPU...", flush=True)

    if caps.get("torchcrepe"):
        try:
            bpm = _transcribe_with_torchcrepe(audio_path, midi_out)
            return "torchcrepe-10ms", bpm
        except Exception as exc:
            print(f"[inchara-colab] torchcrepe failed ({exc}); falling back to fine librosa.pyin...", flush=True)

    bpm = _transcribe_with_librosa_pyin_fine(audio_path, midi_out)
    return "librosa.pyin-fine", bpm


def convert_midi_to_musicxml(
    midi_path: Path,
    xml_out: Path,
    title: str,
    fallback_bpm: float | None = None,
) -> tuple[float, str]:
    print("[inchara-colab] Converting MIDI -> MusicXML via music21...", flush=True)
    import music21

    score = music21.converter.parse(str(midi_path))
    score.insert(0, music21.metadata.Metadata())
    score.metadata.title = title
    score.metadata.composer = "Inchara (Colab GPU)"

    bpm = fallback_bpm or 120.0
    try:
        marks = score.metronomeMarkBoundaries()
        if marks:
            bpm = round(float(marks[0][2].number), 1)
    except Exception:
        pass

    musical_key = "C Major"
    try:
        analyzed = score.analyze("key")
        musical_key = f"{analyzed.tonic.name.replace('-', 'b')} {analyzed.mode.capitalize()}"
    except Exception:
        pass

    written = score.write("musicxml", fp=str(xml_out))
    written_path = Path(written)
    if written_path != xml_out and written_path.exists():
        shutil.move(str(written_path), str(xml_out))
    return bpm, musical_key


def main() -> None:
    input_path = Path(os.environ.get("INCHARA_INPUT", "/content/input.flac"))
    out_prefix = os.environ.get("INCHARA_OUT_PREFIX", "/content/inchara_out")
    transcribe_source = os.environ.get("INCHARA_TRANSCRIBE_SOURCE", "vocals").lower()
    title = os.environ.get("INCHARA_TITLE", "Inchara")

    if not input_path.exists():
        raise FileNotFoundError(f"Input audio not found on Colab VM: {input_path}")

    print(f"[inchara-colab] [STAGE 1/4] Checking Python packages on Colab ({sys.version.split()[0]})...", flush=True)
    caps = ensure_packages()

    work_dir = Path(f"{out_prefix}_work")
    work_dir.mkdir(parents=True, exist_ok=True)

    vocals_flac = Path(f"{out_prefix}_vocals.flac")
    inst_flac = Path(f"{out_prefix}_instrumental.flac")
    notes_mid = Path(f"{out_prefix}_notes.mid")
    notes_xml = Path(f"{out_prefix}_notes.musicxml")
    meta_json = Path(f"{out_prefix}_meta.json")

    device, other_melody_wav = separate_with_demucs_4stem(input_path, work_dir, vocals_flac, inst_flac)

    # For instrumental transcription, use the drum-free & bass-free 'other' stem!
    target_audio = {
        "vocals": vocals_flac,
        "instrumental": other_melody_wav,
        "full": input_path,
    }.get(transcribe_source, vocals_flac)

    print(
        f"[inchara-colab] [STAGE 3/4] Transcribing keyboard notes from '{transcribe_source}' ({target_audio.name})...",
        flush=True,
    )
    engine, detected_bpm = transcribe_to_midi(target_audio, notes_mid, caps=caps)

    print("[inchara-colab] [STAGE 4/4] Generating standard MusicXML (.musicxml)...", flush=True)
    bpm, musical_key = convert_midi_to_musicxml(notes_mid, notes_xml, title, fallback_bpm=detected_bpm)

    meta = {
        "device": device,
        "transcribe_engine": engine,
        "bpm": bpm,
        "musical_key": musical_key,
        "transcribe_source": transcribe_source,
        "transcribe_stem_file": target_audio.name,
    }
    meta_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    shutil.rmtree(work_dir, ignore_errors=True)
    print(f"[inchara-colab] Done! Meta: {meta}", flush=True)


if __name__ == "__main__":
    main()
