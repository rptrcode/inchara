# Inchara Tunes — Issues, Root Causes & Fixes Log

A running log of real issues encountered during development and testing, why they happened, and how they were fixed. Refer here when debugging transcription quality, Colab GPU runs, or Web UI playback behavior.

---

## 1. Colab `pip install` Failure When Bundling `basic-pitch` with `demucs`

- **Symptom:** `colab exec -s inchara` failed during package installation with `/usr/bin/python3 -m pip install -q demucs basic-pitch mido`.
- **Root Cause:** Spotify's `basic-pitch` pins older TensorFlow/NumPy dependency versions that conflict with Google Colab's newer Python (`3.12`/`3.13`) and preinstalled `numpy`/`torch` stack. Installing all packages in one `pip install` call caused the resolver conflict to abort `demucs` and `mido` as well.
- **Fix ([`colab/worker.py`](colab/worker.py)):**
  - Install core packages (`mido`, `soundfile`, `librosa`, `music21`) and `demucs` separately from `basic-pitch`.
  - Install `basic-pitch` with `--no-deps` and use its lightweight **ONNX runtime** (`onnxruntime`) instead of TensorFlow.
  - Stream `pip` output live (without `-q`) so any future package error is immediately visible in **🧾 Logs**.

---

## 2. Only `C3` / `C4` Notes Shown on Polyphonic Instrumental Music (`19.3s – 29.7s`)

- **Symptom:** On *Mounam Pesiyadhe Theme Music*, `19.3s – 29.7s` only produced repeated `C3` (`MIDI 48`) and `C4` (`MIDI 60`) notes, missing all moving melody notes (`D, Eb, F, G, Ab, Bb`).
- **Root Cause:** Verbose logs revealed:
  ```text
  [inchara-colab] basic-pitch ONNX failed (No module named 'mir_eval'); trying torchcrepe GPU...
  ```
  1. Installing `basic-pitch` with `--no-deps` omitted `mir_eval` (and `resampy`), causing `basic-pitch` ONNX to fail at import and fall back to **`torchcrepe`**.
  2. **`torchcrepe` is strictly monophonic** (1 pitch per frame). Because the theme has a sustained `C3`/`C4` string/pad chord underneath the lead melody, `torchcrepe` locked onto the loud `C3`/`C4` drone and ignored the higher melody playing on top.
- **Fix ([`colab/worker.py`](colab/worker.py)):**
  - Explicitly install `onnxruntime`, `pretty_midi`, `mir_eval`, and `resampy` before `basic-pitch --no-deps` so **polyphonic `basic-pitch` ONNX** runs cleanly on Colab Python 3.12/3.13.
  - Log the exact number of notes extracted by `basic-pitch` ONNX in Colab logs.
  - **Tip:** Once polyphonic notes are extracted, **Melody Only** keeps the top lead note, while unchecking it shows full chords + melody.

---

## 3. Single Long `C2` Note Across Fast Instrumental Passages (`25.8s – 28.5s`)

- **Symptom:** A 2.7-second segment with multiple note changes collapsed into a single `C2` (`MIDI 36`, 65.4 Hz) note with low confidence (`0.433`).
- **Root Cause:**
  1. Running Demucs with `--two-stems=vocals` mixed **drums + bass + melody** together into `instrumental.flac`.
  2. Fallback `librosa.pyin` with `fmin=C2` (65 Hz) locked onto the loud bass/kick drone and had no onset-based note splitting, merging repeated beats into one long slab.
- **Fix ([`colab/worker.py`](colab/worker.py)):**
  - Switched Demucs to full **4-stem `htdemucs`** (`vocals`, `drums`, `bass`, `other`).
  - Playback still receives the full karaoke mix (`drums + bass + other` → `instrumental.flac`), while instrumental note extraction runs on the **drum-free, bass-free `other.wav` stem** (keys, strings, flute, guitar, synth).
  - Added onset splitting (`librosa.onset.onset_detect`) and raised `minimum_frequency=110 Hz (A2)` to reject bass rumble.

---

## 4. Local Fallback Pitch Detector Octave-Down Errors

- **Symptom:** Synthetic `C4` / `E4` / `G4` test tones were detected 1–2 octaves too low (`C3` / `C2`) in Local Fallback mode.
- **Root Cause:** Standard autocorrelation has equal peak height at integer multiples of the true period (`2×lag`, `3×lag`). Taking the global maximum across all lags picked subharmonics (octaves too low).
- **Fix ([`app/services/local_processor.py`](app/services/local_processor.py)):**
  - Select the **first local autocorrelation peak `>= 90%` of the global maximum** (shortest lag = true fundamental, McLeod/YIN rule) with parabolic sub-sample interpolation.

---

## 5. `colab exec` Idle Timeout & Blind Waiting During Long GPU Steps

- **Symptom:** Long Demucs / `pip` steps on Colab can stay quiet for 30+ seconds, risking `colab exec`'s default 30-second idle timeout and making the UI appear stuck.
- **Root Cause:** `google-colab-cli`'s `colab exec` defaults to `--timeout 30.0` seconds without output, and buffered `subprocess.run` hid live progress until exit.
- **Fix ([`app/services/colab_runner.py`](app/services/colab_runner.py)):**
  - Pass `--timeout 0` to `colab exec`.
  - Stream stdout/stderr line-by-line via `subprocess.Popen` into SQLite (`jobs.logs`) and the toggleable **🧾 Logs** Web UI drawer.
  - Emit a **10-second heartbeat** (`[heartbeat] Stage: ... — elapsed Xs`) and log **`colab usage`** compute-unit balance at job start and end.

---

## 6. Applied-Range Playback Overshoot, Stem-Switch Reset & Range Drift in Web UI

- **Symptom:**
  - Pressing Play continued past the applied range end instead of stopping and rewinding to the range start.
  - Short 2–3s clips overshot the stop/loop boundary by ~250ms.
  - Switching stems (`Original` / `Instrumental` / `Vocals`) jumped back to `0:00`.
  - Editing `Start`/`End` boxes without clicking **Apply Range** caused audio, notes, exports, and printing to disagree.
  - Song audio and **`🎹 Play Notes`** piano synth could play over each other simultaneously.
- **Root Cause:**
  - Browser `timeupdate` only fires ~4 times/sec (~250ms jitter).
  - Setting `audioEl.currentTime` immediately after changing `audioEl.src` is ignored before `loadedmetadata`.
  - Multiple handlers read raw input boxes instead of `state.appliedStartSec` / `state.appliedEndSec`.
- **Fix ([`app/static/app.js`](app/static/app.js)):**
  - Added a `requestAnimationFrame` monitor (~16ms precision) strictly bounded to `[appliedStartSec, appliedEndSec]`, automatically stopping and rewinding to `appliedStartSec` on stop/end (or looping seamlessly when A-B Loop is checked).
  - Restored stem-switch position inside a one-shot `loadedmetadata` listener.
  - Unified all actions (playback, notes, Save Section, Export Clip, Save Notes, Print) to `appliedStartSec` / `appliedEndSec`.
  - Mutually pause song audio and `🎹 Play Notes` synth so they never clash, and reset state cleanly on song switch.

---

## 7. Stale ES Module Browser Cache Breaking UI Controls & Suspended `AudioContext` on First Click

- **Symptoms:**
  - Newly added UI controls (such as the Instrument Preset dropdown) didn't apply, and clicking virtual piano keys produced no response/sound after updating frontend JS files.
- **Root Cause:**
  1. FastAPI's `StaticFiles` allowed browsers to cache `/static/synth.js` and `/static/app.js` independently. When `app.js` imported a new named export (`INSTRUMENT_PRESETS`) from a stale cached `synth.js`, the ES module failed to load and aborted `init()` before event listeners attached.
  2. Calling `AudioContext.resume()` without waiting for it when the context starts `"suspended"` can drop the first scheduled note on click.
- **Fix ([`app/main.py`](app/main.py), [`app/static/synth.js`](app/static/synth.js), [`app/static/index.html`](app/static/index.html)):**
  - Added a FastAPI middleware setting `Cache-Control: no-store, max-age=0` on `/` and `/static/*` plus versioned module URLs (`?v=2`).
  - Awaited `ctx.resume().then(...)` in `synthEngine.playNote()` when suspended, and used `pointerdown` listeners on virtual piano keys.
- **Prevention / Verification:** Verified `Cache-Control: no-store` header on `/static/app.js` in `tests/test_app.py`. If a browser tab was open before the server middleware existed, do one hard refresh (`Ctrl+Shift+R`).

---

## 8. Computer Keyboard (`A S D F G H` / `Z` / `X`) Ignored Immediately After Picking an Instrument Preset

- **Symptoms:** Selecting a preset from `#selInstrumentPreset` (or Layer / Reverb / Target Note) showed the `Applied preset` toast and mouse clicks on virtual piano keys worked, but pressing `A S D F G H` or `Z`/`X` on the computer keyboard had no effect until clicking elsewhere.
- **Root Cause:** After choosing an option from a `<select>` dropdown, the browser keeps focus on that `<select>`. The global `keydown` handler skipped all events when `ev.target.tagName === "SELECT"`, and `ev.preventDefault()` on virtual piano `pointerdown` prevented mouse clicks on keys from blurring the dropdown.
- **Fix ([`app/static/app.js`](app/static/app.js)):**
  - Call `.blur()` immediately inside `onchange` for all workspace toolbar `<select>` controls (`selInstrumentPreset`, `selToneLayer`, `selToneReverb`, `selTargetNote`, `pianoSpeedSelect`, `selZoomFit`) and on virtual piano `pointerdown`.
  - In the global `keydown` handler, only block shortcuts when an input/textarea is focused or a modal is open, auto-blurring any focused toolbar `<select>`.
- **Prevention / Verification:** Always `.blur()` non-modal toolbar `<select>` controls on `change` when global keyboard shortcuts are active.

---

## Quick Debugging Checklist for Future Issues

1. **Check `meta.json` in `data/songs/<song_id>/meta.json`:** Confirm `"transcribe_engine": "basic-pitch-onnx"` and `"transcribe_stem_file"` (`other.wav` for instrumental, `vocals.flac` for vocals).
2. **Open `🧾 Logs` in the Web UI:** Look for `[STAGE 1/4]`–`[STAGE 4/4]`, any fallback warnings, and `[colab-usage]` start/end compute units.
3. **Inspect SQLite directly:**
   ```bash
   .venv/bin/python -c "import sqlite3; c=sqlite3.connect('data/inchara.db'); print(c.execute('SELECT id,title,status,backend_used,transcribe_source FROM songs').fetchall())"
   ```
4. **Run the automated test suite:**
   ```bash
   .venv/bin/pytest -v
   ```
