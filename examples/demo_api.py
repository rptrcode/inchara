"""
End-to-end API usage example for ಇಂಚರ (Inchara).

Generates a short synthetic C-major melody WAV (no copyrighted audio required),
uploads it to a running local server, polls the job until completion, fetches
transposed Western + Sargam notes, and saves `.mid` and `.musicxml` exports.

Usage:
    # 1. Start the server in another terminal:
    uvicorn app.main:app --port 8000

    # 2. Run this script:
    python examples/demo_api.py
"""

from __future__ import annotations

import array
import math
import tempfile
import time
import wave
from pathlib import Path

import httpx

BASE_URL = "http://127.0.0.1:8000"


def generate_demo_melody_wav(path: Path) -> Path:
    """Create a 4-second stereo WAV playing a simple C-major phrase (C4-D4-E4-F4-G4-A4-G4-E4-C4)."""
    sr = 44100
    phrase = [
        (261.63, 0.35),  # C4
        (293.66, 0.35),  # D4
        (329.63, 0.35),  # E4
        (349.23, 0.35),  # F4
        (392.00, 0.50),  # G4
        (440.00, 0.35),  # A4
        (392.00, 0.45),  # G4
        (329.63, 0.35),  # E4
        (261.63, 0.60),  # C4
    ]
    samples = array.array("h")
    for freq, dur in phrase:
        n = int(sr * dur)
        for i in range(n):
            env = min(1.0, i / 400.0, (n - i) / 800.0)
            val = int(14000 * env * math.sin(2.0 * math.pi * freq * i / sr))
            samples.append(val)
            samples.append(int(val * 0.9))
        for _ in range(int(sr * 0.05)):
            samples.append(0)
            samples.append(0)

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    return path


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="inchara_example_") as tmp:
        tmp_dir = Path(tmp)
        wav_path = generate_demo_melody_wav(tmp_dir / "c_major_demo.wav")
        print(f"Generated synthetic demo audio: {wav_path}")

        with httpx.Client(base_url=BASE_URL, timeout=60.0) as client:
            health = client.get("/api/health").raise_for_status().json()
            print("Server health:", health)

            with open(wav_path, "rb") as f:
                upload = client.post(
                    "/api/songs/upload",
                    files={"file": (wav_path.name, f, "audio/wav")},
                    data={
                        "title": "C Major Scale Demo",
                        "backend": "local",
                        "transcribe_source": "vocals",
                        "difficulty": "easy",
                        "tags": "demo, piano, practice",
                    },
                ).raise_for_status().json()

            song_id = upload["song"]["id"]
            job_id = upload["job"]["id"]
            print(f"Uploaded song_id={song_id}, cached={upload['cached']}")

            if not upload["cached"]:
                while True:
                    jr = client.get(f"/api/jobs/{job_id}").raise_for_status().json()
                    status = jr["job"]["status"]
                    print(f"  Job [{jr['job']['progress']}%] {jr['job']['step']}")
                    if status in {"completed", "error"}:
                        if status == "error":
                            raise RuntimeError(jr["job"]["message"])
                        break
                    time.sleep(0.3)

            # Fetch extracted notes transposed +2 semitones (D Major)
            notes = client.get(
                f"/api/songs/{song_id}/notes",
                params={"start_sec": 0, "end_sec": 4.5, "transpose": 2, "monophonic": "true"},
            ).raise_for_status().json()
            print(f"\nExtracted {notes['count']} notes (+2 semitones):")
            print(notes["printable_text"])

            # Export standard MIDI and MusicXML files
            out_dir = Path("example_outputs")
            out_dir.mkdir(exist_ok=True)
            mid_resp = client.get(f"/api/songs/{song_id}/export/midi", params={"transpose": 2}).raise_for_status()
            xml_resp = client.get(f"/api/songs/{song_id}/export/musicxml", params={"transpose": 2}).raise_for_status()

            mid_file = out_dir / "c_major_demo_plus2.mid"
            xml_file = out_dir / "c_major_demo_plus2.musicxml"
            mid_file.write_bytes(mid_resp.content)
            xml_file.write_bytes(xml_resp.content)
            print(f"\nSaved exports:\n  - {mid_file}\n  - {xml_file}")


if __name__ == "__main__":
    main()
