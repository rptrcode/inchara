# ಇಂಚರ (Inchara)

A local web application for extracting keyboard music notes, separating vocals and instruments, and practicing songs from uploaded audio files (MP3/MPEG/WAV/FLAC) or YouTube links.

> **ಇಂಚರ** (*Inchara*, Kannada) means *melodious sound*.

---

## Screenshots

### 1. Studio Overview & Stem Player
Upload a song or paste a YouTube link to manage your library, switch between **Original**, **Instrumental Only**, and **Vocals Only** stems, adjust speed, loop ranges, and save sections.

![Studio Overview](docs/screenshots/01-studio-overview.png)

### 2. Keyboard Notes, Virtual Piano & Synth Tones
View extracted notes in Western letters or Sargam (`Sa Re Ga Ma`), transpose keys, preview notes on the interactive virtual keyboard (37–88 keys), and switch between 28 offline Casio CT-S1–inspired synth tones.

![Keyboard Notes and Virtual Piano](docs/screenshots/02-keyboard-notes.png)

### 3. Sheet Music View (`.musicxml`)
Switch to standard staff notation rendered via OpenSheetMusicDisplay, and export any full track or sliced range as `.mid` or `.musicxml` for MuseScore, Synthesia, or DAWs.

![Sheet Music View](docs/screenshots/03-sheet-music.png)

### 4. Printable Songbook Builder
Save favorite note slices across songs and bundle them into a clean multi-page printable songbook.

![Printable Songbook Builder](docs/screenshots/04-songbook-modal.png)

### 5. Settings & Light/Dark Theme
Configure theme, default Colab GPU / local processing backend, keyboard layout, key mappings, and playback preferences.

![Settings and Light Theme](docs/screenshots/05-settings-light-theme.png)

---

## Simulating Indian & Classic Instruments (CT-S1 Tone Recipes)

Use these combinations in the **CT-S1 Tone Panel** above the virtual piano (works with mouse clicks, `A S D F G H...` keys, and **`🎹 Play Notes`**):

| Target Sound | Category → Variation | Layer | Reverb | Octave / Range Tip |
| :--- | :--- | :--- | :--- | :--- |
| **Flute / Indian Bansuri** | `Organ` → `Standard` *(Jazz Drawbar)* or `Casio Retro` → `Vintage` *(CT-201)* | `Off` *(or `Slow Lush Pad`)* | `Hall` | **`+1 Oct`** (`C5 – C6`) |
| **Sitar / Veena** *(plucked metallic twang)* | `Casio Retro` → `Modern` *(VZ-1 PD/FM)* or `E. Piano` → `Modern` *(FM EP)* | `Off` | `Hall` | `0` (`C4 – C5`) |
| **Harmonium** *(reedy sustain)* | `Organ` → `Vintage` *(60s Combo)* or `Organ` → `Advanced` *(Church Pipe)* | `Off` | `Room` | `0` (`C4 – C5`) |
| **Santoor / Jal Tarang** *(shimmering plucked)* | `Synth` → `Advanced` *(Bell Pad)* or `Piano` → `Modern` *(Bright Pop)* | `FM Digital EP` | `Hall` | **`+1 Oct`** (`C5 – C6`) |
| **Violin / Carnatic Film Strings** | `Strings` → `Standard` *(Warm Ensemble)* or `Strings` → `Vintage` *(Tape)* | `Off` *(or `Slow Lush Pad`)* | `Hall` | **`+1 Oct`** (`C5 – C6`) |
| **Shehnai / Nadaswaram** *(bright reed wind)* | `Brass` → `Advanced` *(Solo Trumpet)* or `Casio Retro` → `Advanced` *(CZ-101)* | `Off` | `Hall` | `0` or **`+1 Oct`** |
| **Tanpura-Style Drone Pad** | `Strings` → `Advanced` *(Slow Lush Pad)* | `Church Organ` | `Hall` | **`−1 Oct`** (`C3`) |
| **Film Piano + Strings Ballad** | `Piano` → `Standard` *(German Concert Grand)* | `Warm Strings` | `Hall` | `0` (`C4`) |

> **Tip:** Switch the notation tab to **Sargam (`Sa Re Ga`)** and use the **`C4 → [Target Note]`** selector (e.g., `G4` / `A4` / `C#4`) to match common Indian vocal & keyboard scales. Dedicated sampled Indian instruments (Bansuri, Sitar, Harmonium, Santoor) can also be added later via GM SoundFonts (`.sf2`).

---

## Architecture

```text
[Local Machine: FastAPI + SQLite (WAL) + Vanilla HTML/CSS/JS]
  1. Upload MP3/WAV/FLAC or YouTube link (yt-dlp) ──▶ local ffmpeg ──▶ lossless .flac
  2. Process via Local Fallback (CPU/DSP, instant) OR Google Colab GPU (google-colab-cli)
  3. Colab GPU runs 4-stem Demucs + Basic Pitch ONNX + music21
     ──▶ outputs vocals.flac, instrumental.flac, notes.mid, notes.musicxml
  4. Index notes in SQLite ──▶ instant slicing, transposing, playback & printing
```

---

## Quickstart

### Prerequisites
- **Python 3.10+**
- **`ffmpeg`** (and `ffprobe`) installed and available in `PATH`
- **`yt-dlp`** *(optional, required only for YouTube URL ingestion)*

### 1. Clone & Install Dependencies
```bash
git clone https://github.com/rptrcode/inchara.git
cd inchara
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Run the App
```bash
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```
Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

### 3. Optional: Enable Google Colab GPU Mode
For neural stem separation (`htdemucs`) and polyphonic transcription (`basic-pitch` ONNX) on a Colab GPU:
```bash
source .venv/bin/activate
colab new --gpu T4 -s inchara
```
The first `colab` command opens OAuth2 sign-in in your browser and caches credentials locally. You can start/stop sessions from the app header bar or stay in **Local Fallback** mode for zero-setup offline testing.

### 4. Optional Environment Variables
See [`.env.example`](.env.example) for optional settings (`INCHARA_DATA_DIR`, `INCHARA_COLAB_GPU`, `INCHARA_COLAB_SESSION`, `INCHARA_COLAB_BIN`).

---

## Usage Examples

### Runnable Python Example (No Audio File Needed)
With the server running on port `8000`, run the included demo script. It synthesizes a short C-major melody WAV, uploads it via the REST API, queries transposed notes, and saves `.mid` and `.musicxml` outputs to `example_outputs/`:

```bash
source .venv/bin/activate
python examples/demo_api.py
```

### REST API (`curl`) Examples

**Check server health & available tools:**
```bash
curl -s http://127.0.0.1:8000/api/health
```

**Upload an audio file (Local Fallback mode):**
```bash
curl -s -X POST http://127.0.0.1:8000/api/songs/upload \
  -F "file=@/path/to/song.mp3" \
  -F "title=My Practice Song" \
  -F "backend=local" \
  -F "transcribe_source=vocals" \
  -F "tags=piano,practice"
```

**Ingest a YouTube URL (Colab GPU mode):**
```bash
curl -s -X POST http://127.0.0.1:8000/api/songs/youtube \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://www.youtube.com/watch?v=VIDEO_ID",
    "backend": "colab",
    "transcribe_source": "vocals",
    "tags": ["melody"]
  }'
```

**Fetch sliced & transposed notes (e.g., 10s–25s, +2 semitones, melody only):**
```bash
curl -s "http://127.0.0.1:8000/api/songs/<SONG_ID>/notes?start_sec=10&end_sec=25&transpose=2&monophonic=true"
```

**Export MIDI, MusicXML, or a trimmed audio clip:**
```bash
# Standard MIDI (.mid)
curl -L "http://127.0.0.1:8000/api/songs/<SONG_ID>/export/midi?start_sec=10&end_sec=25&transpose=2" -o slice.mid

# MusicXML (.musicxml)
curl -L "http://127.0.0.1:8000/api/songs/<SONG_ID>/export/musicxml?start_sec=10&end_sec=25&transpose=2" -o slice.musicxml

# Trimmed instrumental clip at 0.75x speed (.mp3)
curl -X POST "http://127.0.0.1:8000/api/songs/<SONG_ID>/export-clip" \
  -H "Content-Type: application/json" \
  -d '{"stem":"instrumental","start_sec":10,"end_sec":25,"fmt":"mp3","speed":0.75}' \
  -o practice_clip.mp3
```

---

## Features & Roadmap

### Implemented
- **Audio Ingestion & Caching:** Upload MP3/MPEG/WAV/FLAC or YouTube links (`yt-dlp`), normalized to lossless `.flac` and indexed in SQLite for instant re-slicing.
- **Stem Separation:** Original, Instrumental Only (vocal removal), and Vocals Only (instrument removal), with stem-aware note transcription.
- **Notation & Exports:** Western letter notes, Indian Sargam (`Sa Re Ga Ma`), MusicXML sheet music, standard `.mid` / `.musicxml` export, and trimmed `.flac` / `.mp3` clips.
- **Practice Studio:** A-B loop, saved sections, pitch-preserved speed control, key/octave transpose, 37–88 key virtual piano with 28 offline synth tones, and printable Songbook builder.
- **Compute Modes:** Local CPU/DSP fallback for instant offline use and Google Colab GPU offload via `google-colab-cli` with live verbose logs.
- **Single-Owner Authentication:** Optional password-protected owner session (`INCHARA_AUTH_ENABLED=true`) for hosted deployments.

### Planned
- Multi-stem (4-stem / 6-stem) mixer & "minus-one" practice track exporter
- Automatic chord progression detection & manual note editor
- Sampled GM SoundFont (`.sf2`) playback & Web MIDI hardware keyboard integration
- Auto-synced karaoke lyrics & vocal pitch contour visualizer

---

## Troubleshooting

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md) for common setup, audio, Colab, and playback issues.

---

## Running Tests

```bash
source .venv/bin/activate
pytest -v
```

---

## License

This project is licensed under the [MIT License](LICENSE).
