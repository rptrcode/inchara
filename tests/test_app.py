from __future__ import annotations

import array
import json
import math
import time
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import mido
import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.services import audio, colab_runner, local_processor, notation


def _make_melody_wav(path: Path) -> Path:
    """Create a 1.8s stereo WAV containing C4 (261.63Hz), E4 (329.63Hz), G4 (392.00Hz)."""
    sr = 44100
    freqs = [(261.63, 0.55), (329.63, 0.55), (392.00, 0.55)]
    samples = array.array("h")
    for freq, dur in freqs:
        n = int(sr * dur)
        for i in range(n):
            val = int(14000 * math.sin(2.0 * math.pi * freq * i / sr))
            # Slightly panned so stereo side channel also has signal
            samples.append(val)
            samples.append(int(val * 0.85))
        # Short 50ms silence gap between notes
        for _ in range(int(sr * 0.05)):
            samples.append(0)
            samples.append(0)

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    return path


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "SONGS_DIR", data_dir / "songs")
    monkeypatch.setattr(config, "EXPORTS_DIR", data_dir / "exports")
    monkeypatch.setattr(config, "DB_PATH", data_dir / "inchara.db")
    config.ensure_directories()
    db.init_db()
    return tmp_path


def test_audio_flac_conversion_trim_and_youtube_hash(tmp_path: Path):
    wav_path = _make_melody_wav(tmp_path / "melody.wav")
    flac_path = audio.convert_to_flac(wav_path, tmp_path / "melody.flac")
    assert flac_path.exists()
    dur = audio.probe_audio_duration(flac_path)
    assert 1.5 <= dur <= 2.1

    clip = audio.export_audio_clip(
        flac_path,
        tmp_path / "clip.flac",
        start_sec=0.1,
        end_sec=1.0,
        fmt="flac",
        speed=0.75,
        transpose_semitones=2,
    )
    assert clip.exists()
    assert audio.probe_audio_duration(clip) > 0.8

    assert audio.extract_youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert audio.extract_youtube_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert audio.youtube_source_hash("https://youtu.be/dQw4w9WgXcQ") == "yt:dQw4w9WgXcQ"


def test_midi_musicxml_and_transposition(tmp_path: Path):
    sample_notes = [
        {"start_sec": 0.0, "end_sec": 0.5, "midi_pitch": 60, "velocity": 95, "confidence": 0.95},
        {"start_sec": 0.5, "end_sec": 1.0, "midi_pitch": 64, "velocity": 90, "confidence": 0.92},
        {"start_sec": 1.0, "end_sec": 1.5, "midi_pitch": 67, "velocity": 92, "confidence": 0.94},
    ]

    mid_path = notation.write_midi_file(sample_notes, tmp_path / "test.mid", bpm=120.0)
    parsed, bpm = notation.parse_midi_file(mid_path)
    assert len(parsed) == 3
    assert [n["midi_pitch"] for n in parsed] == [60, 64, 67]
    assert abs(bpm - 120.0) < 1.0

    xml_path = notation.write_musicxml_file(
        parsed, tmp_path / "test.musicxml", title="C Major Triad", bpm=120.0, transpose_semitones=2
    )
    root = ET.parse(xml_path).getroot()
    assert root.tag == "score-partwise"
    steps = [el.text for el in root.findall(".//pitch/step")]
    # Transposed +2 semitones: C->D, E->F#, G->A
    assert steps == ["D", "F", "A"]

    sliced = notation.slice_and_transpose_notes(
        parsed, start_sec=0.45, end_sec=1.2, transpose_semitones=2, tonic_pc=0
    )
    assert [n["note_name"] for n in sliced] == ["F#4", "A4"]
    assert notation.estimate_key_from_notes(parsed) == "C Major"


def test_local_processor_extracts_real_pitches(tmp_path: Path):
    wav_path = _make_melody_wav(tmp_path / "melody.wav")
    flac_path = audio.convert_to_flac(wav_path, tmp_path / "original.flac")

    result = local_processor.process_song_local(
        flac_path, tmp_path / "out", title="Synthetic Triad", transcribe_source="vocals"
    )
    assert Path(result["vocals_path"]).exists()
    assert Path(result["instrumental_path"]).exists()
    assert Path(result["midi_path"]).exists()
    assert Path(result["musicxml_path"]).exists()

    pitches = {n["midi_pitch"] for n in result["notes"]}
    # Should detect C4 (60), E4 (64), G4 (67) within ±1 semitone
    assert any(abs(p - 60) <= 1 for p in pitches)
    assert any(abs(p - 64) <= 1 for p in pitches)
    assert any(abs(p - 67) <= 1 for p in pitches)


def test_colab_runner_option_b_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    flac_path = audio.convert_to_flac(_make_melody_wav(tmp_path / "m.wav"), tmp_path / "in.flac")
    out_dir = tmp_path / "colab_out"
    calls: list[list[str]] = []

    usage_calls = {"count": 0}

    def fake_run(cmd, capture_output=True, text=True, timeout=None, check=False):
        calls.append(cmd)
        if cmd[1] == "usage":
            usage_calls["count"] += 1
            bal = "100.00" if usage_calls["count"] == 1 else "99.85"
            return SimpleNamespace(
                returncode=0,
                stdout=f"Current balance: {bal} compute units\nUsage rate: 1.96/hr\nActive assignments: 1\n",
                stderr="",
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    class FakePopen:
        def __init__(self, cmd, stdout=None, stderr=None, text=True, bufsize=1):
            calls.append(cmd)
            sub = cmd[1]
            if sub == "download":
                remote = cmd[4]
                local_dest = Path(cmd[5])
                local_dest.parent.mkdir(parents=True, exist_ok=True)
                if remote.endswith(".mid"):
                    notation.write_midi_file(
                        [{"start_sec": 0.0, "end_sec": 0.5, "midi_pitch": 60, "velocity": 90}],
                        local_dest,
                    )
                elif remote.endswith(".musicxml"):
                    notation.write_musicxml_file(
                        [{"start_sec": 0.0, "end_sec": 0.5, "midi_pitch": 60}],
                        local_dest,
                        title="Colab Test",
                    )
                elif remote.endswith(".json"):
                    local_dest.write_text(json.dumps({"bpm": 110.0, "musical_key": "C Major"}))
                else:
                    local_dest.write_bytes(flac_path.read_bytes())
            self.stdout = iter(["[colab] ok\n"])

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(config, "get_colab_bin", lambda: "/fake/bin/colab")
    monkeypatch.setattr(colab_runner.subprocess, "run", fake_run)
    monkeypatch.setattr(colab_runner.subprocess, "Popen", FakePopen)

    logged_lines: list[str] = []
    res = colab_runner.process_song_colab(
        flac_path,
        out_dir,
        job_id="job123",
        title="Colab Song",
        transcribe_source="vocals",
        gpu="T4",
        session_name="inchara",
        log_cb=logged_lines.append,
    )
    assert any("[colab]" in line for line in logged_lines)
    assert any("[colab-usage] START | Available: 100.00" in line for line in logged_lines)
    assert any("[colab-usage] END | Remaining: 99.85" in line and "Used (balance delta): 0.1500" in line for line in logged_lines)

    subcommands = [c[1] for c in calls]
    assert "new" in subcommands
    assert "upload" in subcommands
    assert "exec" in subcommands
    assert subcommands.count("download") == 5
    exec_call = next(c for c in calls if c[1] == "exec")
    assert "--timeout" in exec_call and "0" in exec_call
    assert str(config.COLAB_WORKER_SCRIPT) in exec_call
    assert res["bpm"] == 110.0
    assert len(res["notes"]) == 1
    assert Path(res["midi_path"]).exists()
    assert Path(res["musicxml_path"]).exists()


def test_fastapi_end_to_end_workflow(isolated_env: Path):
    wav_path = _make_melody_wav(isolated_env / "upload_test.wav")

    with TestClient(app) as client:
        # 1. Health & UI static assets
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["ffmpeg"] is True
        assert client.get("/").status_code == 200
        app_js = client.get("/static/app.js")
        assert app_js.status_code == 200
        assert "no-store" in app_js.headers.get("cache-control", "")
        assert client.get("/static/synth.js").status_code == 200
        assert client.get("/static/styles.css").status_code == 200

        # 1b. Settings (Light/Dark theme + 61/88-key keyboard layout persistence)
        s0 = client.get("/api/settings")
        assert s0.status_code == 200
        assert s0.json()["settings"]["keyboard_layout"] == "61"
        assert s0.json()["settings"]["theme"] == "dark"

        s1 = client.patch(
            "/api/settings",
            json={
                "theme": "light",
                "keyboard_layout": "88",
                "keyboard_map_mode": "auto_song",
                "keyboard_key_map": "asdfghjkl",
                "piano_play_speed": "0.5",
                "piano_play_mode": "even_bpm",
                "piano_practice_bpm": 90,
                "tone_category": "casio_retro",
                "tone_variation": "advanced",
                "tone_layer": "strings:standard",
                "tone_reverb": "hall",
                "colab_gpu": "L4",
            },
        )
        assert s1.status_code == 200
        assert s1.json()["settings"]["theme"] == "light"
        assert s1.json()["settings"]["keyboard_layout"] == "88"
        assert s1.json()["settings"]["keyboard_key_map"] == "asdfghjkl"
        assert s1.json()["settings"]["piano_play_speed"] == "0.5"
        assert s1.json()["settings"]["piano_play_mode"] == "even_bpm"
        assert s1.json()["settings"]["piano_practice_bpm"] == 90
        assert s1.json()["settings"]["tone_category"] == "casio_retro"
        assert s1.json()["settings"]["tone_variation"] == "advanced"
        assert s1.json()["settings"]["tone_layer"] == "strings:standard"
        assert s1.json()["settings"]["tone_reverb"] == "hall"
        assert s1.json()["settings"]["colab_gpu"] == "L4"

        # 2. Upload audio -> local fallback background pipeline
        with open(wav_path, "rb") as f:
            up = client.post(
                "/api/songs/upload",
                files={"file": ("melody.wav", f, "audio/wav")},
                data={
                    "title": "Test Triad",
                    "backend": "local",
                    "transcribe_source": "vocals",
                    "difficulty": "easy",
                    "tags": "piano, practice",
                },
            )
        assert up.status_code == 200
        payload = up.json()
        assert payload["cached"] is False
        song_id = payload["song"]["id"]
        job_id = payload["job"]["id"]

        # Poll job until completed
        deadline = time.time() + 20
        status = "queued"
        while time.time() < deadline:
            jr = client.get(f"/api/jobs/{job_id}").json()
            status = jr["job"]["status"]
            if status in {"completed", "error"}:
                break
            time.sleep(0.15)
        assert status == "completed"
        assert "Starting job" in jr["job"]["logs"]
        sys_logs = client.get("/api/logs")
        assert sys_logs.status_code == 200
        assert "Starting job" in sys_logs.json()["logs"]

        # 3. Uploading identical file hits instant cache
        with open(wav_path, "rb") as f:
            up2 = client.post(
                "/api/songs/upload",
                files={"file": ("melody_copy.wav", f, "audio/wav")},
                data={"title": "Dup", "backend": "local"},
            )
        assert up2.status_code == 200
        assert up2.json()["cached"] is True
        assert up2.json()["song"]["id"] == song_id

        # 4. Library filtering (search, tag, favorite)
        patch_res = client.patch(
            f"/api/songs/{song_id}",
            json={"favorite": True, "practice_notes": "Play slowly"},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["song"]["favorite"] is True

        lib = client.get("/api/songs?search=Triad&tag=piano&favorite=true").json()
        assert len(lib["songs"]) == 1

        # 5. Stems playback (Original, Instrumental, Vocals)
        for stem in ("original", "instrumental", "vocals"):
            r = client.get(f"/api/songs/{song_id}/audio/{stem}")
            assert r.status_code == 200
            assert len(r.content) > 100

        # 6. Time-sliced & transposed notes + .mid & .musicxml exports
        notes_res = client.get(
            f"/api/songs/{song_id}/notes?start_sec=0&end_sec=1.5&transpose=2&monophonic=true"
        )
        assert notes_res.status_code == 200
        assert notes_res.json()["count"] >= 2
        assert "Bar 01" in notes_res.json()["printable_text"]

        mid_res = client.get(
            f"/api/songs/{song_id}/export/midi?start_sec=0&end_sec=1.5&transpose=2&program=48"
        )
        assert mid_res.status_code == 200
        assert mid_res.content[:4] == b"MThd"  # Standard MIDI header
        mid_check_path = isolated_env / "exported_check.mid"
        mid_check_path.write_bytes(mid_res.content)
        mid_obj = mido.MidiFile(str(mid_check_path))
        prog_msgs = [m for m in mid_obj.tracks[0] if m.type == "program_change"]
        assert prog_msgs and prog_msgs[0].program == 48

        xml_res = client.get(f"/api/songs/{song_id}/export/musicxml?start_sec=0&end_sec=1.5&transpose=2")
        assert xml_res.status_code == 200
        assert b"score-partwise" in xml_res.content

        # 7. Saved sections (A-B Loop) & Saved note snippets (Songbook)
        sec_res = client.post(
            f"/api/songs/{song_id}/sections",
            json={"label": "Intro", "start_sec": 0.0, "end_sec": 1.0},
        )
        assert sec_res.status_code == 200
        sec_id = sec_res.json()["section"]["id"]

        snip_res = client.post(
            f"/api/songs/{song_id}/snippets",
            json={
                "title": "Intro Notes",
                "start_sec": 0.0,
                "end_sec": 1.2,
                "transpose_semitones": 2,
                "notation_mode": "western",
            },
        )
        assert snip_res.status_code == 200
        snip_id = snip_res.json()["snippet"]["id"]

        all_snips = client.get("/api/snippets").json()["snippets"]
        assert any(s["id"] == snip_id for s in all_snips)

        # 8. Audio clip export
        clip_res = client.post(
            f"/api/songs/{song_id}/export-clip",
            json={
                "stem": "instrumental",
                "start_sec": 0.0,
                "end_sec": 1.0,
                "fmt": "flac",
                "speed": 0.8,
                "transpose_semitones": 0,
            },
        )
        assert clip_res.status_code == 200
        assert clip_res.content[:4] == b"fLaC"

        # 9. Clean deletion
        assert client.delete(f"/api/sections/{sec_id}").status_code == 200
        assert client.delete(f"/api/snippets/{snip_id}").status_code == 200
        assert client.delete(f"/api/songs/{song_id}").status_code == 200
        assert client.get(f"/api/songs/{song_id}").status_code == 404
