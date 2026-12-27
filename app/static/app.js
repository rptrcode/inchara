import {
  INSTRUMENT_PRESETS,
  LAYER_OPTIONS,
  REVERB_OPTIONS,
  TONE_CATEGORIES,
  TONE_VARIATIONS,
  getTonePatch,
  synthEngine,
} from "/static/synth.js?v=3";

const AUTH_TOKEN_KEY = "inchara_auth_token";
let authEnforced = false;
let appBooted = false;

function getAuthToken() {
  try {
    return sessionStorage.getItem(AUTH_TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

function setAuthToken(token) {
  try {
    if (token) {
      sessionStorage.setItem(AUTH_TOKEN_KEY, token);
    } else {
      sessionStorage.removeItem(AUTH_TOKEN_KEY);
    }
  } catch {}
}

function showAuthOverlay(errorMsg = "", ownerProvisioned = true) {
  const overlay = $("authOverlay");
  const errEl = $("authError");
  const hintEl = $("authHint");
  const pwdEl = $("authPassword");
  if (!overlay) return;
  overlay.classList.remove("hidden");
  if (errorMsg) {
    errEl.textContent = errorMsg;
    errEl.classList.remove("hidden");
  } else {
    errEl.textContent = "";
    errEl.classList.add("hidden");
  }
  if (!ownerProvisioned) {
    hintEl.innerHTML =
      "Owner password not set yet. Run on the host:<br><code>cd ~/code/inchara-tunes &amp;&amp; .venv/bin/python -m app.auth provision</code>";
    hintEl.classList.remove("hidden");
  } else {
    hintEl.classList.add("hidden");
  }
  if (pwdEl) {
    pwdEl.value = "";
    setTimeout(() => pwdEl.focus(), 30);
  }
}

function hideAuthOverlay() {
  const overlay = $("authOverlay");
  if (overlay) overlay.classList.add("hidden");
}

const state = {
  songs: [],
  tags: [],
  activeTag: null,
  currentSong: null,
  sections: [],
  snippets: [],
  stem: "original",
  notationMode: "western",
  transpose: 0,
  notes: [],
  printableText: "",
  wavesurfer: null,
  wsRegions: null,
  activeRegion: null,
  osmd: null,
  pollTimer: null,
  ingestMode: "upload",
  logsOpen: false,
  logTab: "job",
  currentJobLogs: "",
  systemLogs: "",
  logPollTimer: null,
  keyToMidi: {},
  midiToKey: {},
  keyMapOctaveShift: 0,
  audioCtx: null,
  pianoPlaybackTimers: [],
  pianoPlaying: false,
  pianoStepIndex: 0,
  appliedStartSec: 0,
  appliedEndSec: 30,
  zoomPxPerSec: 0,
  playbackRafId: null,
  suppressPauseRewind: false,
  showAllChips: false,
  noteBarMap: [],
  lastActiveSig: "",
  settings: {
    theme: "dark",
    auto_open_logs: false,
    default_backend: "local",
    colab_gpu: "T4",
    colab_session: "inchara",
    colab_heartbeat_sec: 10,
    default_transcribe_source: "vocals",
    keyboard_layout: "61",
    keyboard_map_mode: "auto_song",
    keyboard_key_map: "asdfghjkl;",
    piano_play_speed: "sync",
    piano_play_mode: "original_timing",
    piano_practice_bpm: 80,
    tone_category: "piano",
    tone_variation: "standard",
    tone_layer: "off",
    tone_reverb: "room",
    default_notation_mode: "western",
    default_min_duration_ms: 80,
    default_monophonic: true,
    default_clip_format: "flac",
    default_slice_sec: 30,
  },
};

const KEYBOARD_LAYOUTS = {
  "37": { start: 48, end: 84, label: "37-key Keyboard (C3 – C6)" },
  "49": { start: 36, end: 84, label: "49-key Keyboard (C2 – C6)" },
  "61": { start: 36, end: 96, label: "61-key Keyboard (C2 – C7)" },
  "76": { start: 28, end: 103, label: "76-key Keyboard (E1 – G7)" },
  "88": { start: 21, end: 108, label: "88-key Full Piano (A0 – C8)" },
};

const $ = (id) => document.getElementById(id);

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add("hidden"), 3200);
}

async function api(url, opts = {}) {
  const headers = new Headers(opts.headers || {});
  const token = getAuthToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(url, {
    credentials: "same-origin",
    ...opts,
    headers,
  });
  if (res.status === 401 && url !== "/api/auth/sign-in") {
    setAuthToken("");
    showAuthOverlay("Session expired. Please sign in again.", true);
    throw new Error("Valid owner session required");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = data.detail || JSON.stringify(data);
    } catch {}
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return res.json();
  return res;
}

function fmtSec(sec) {
  const s = Math.max(0, Number(sec || 0));
  const m = Math.floor(s / 60);
  const r = (s % 60).toFixed(1).padStart(4, "0");
  return `${m}:${r}`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

// --- Built-in Casio CT-S1 Multi-Instrument Synth (Option 1: 100% offline) ---
function playPianoNote(midi, durationSec = 0.75, velocity = 95) {
  synthEngine.playNote(midi, durationSec, velocity, {
    category: state.settings.tone_category || "piano",
    variation: state.settings.tone_variation || "standard",
    layer: state.settings.tone_layer || "off",
    reverb: state.settings.tone_reverb || "room",
  });
}

function updateMidiDownloadHref() {
  if (!state.currentSong) return;
  const params = getSliceParams();
  const patch = getTonePatch(state.settings.tone_category, state.settings.tone_variation);
  params.set("program", String(patch.gmProgram ?? 0));
  $("btnDownloadMidi").href = `/api/songs/${state.currentSong.id}/export/midi?${params.toString()}`;
}

function renderCTS1TonePanel() {
  const catBox = $("toneCategoryBtns");
  const varBox = $("toneVariationBtns");
  const presetSel = $("selInstrumentPreset");
  const layerSel = $("selToneLayer");
  const reverbSel = $("selToneReverb");
  if (!catBox || !varBox) return;

  const curCat = state.settings.tone_category || "piano";
  const curVar = state.settings.tone_variation || "standard";
  const curLayer = state.settings.tone_layer || "off";
  const curReverb = state.settings.tone_reverb || "room";
  const patch = getTonePatch(curCat, curVar);

  const matchedPreset = INSTRUMENT_PRESETS.find(
    (p) =>
      p.category === curCat &&
      p.variation === curVar &&
      p.layer === curLayer &&
      p.reverb === curReverb
  );

  if ($("activeToneName")) {
    const layerInfo = curLayer !== "off" ? ` + ${LAYER_OPTIONS.find((l) => l.id === curLayer)?.label.replace("Layer: ", "") || ""}` : "";
    const presetTag = matchedPreset ? ` (${matchedPreset.label})` : "";
    $("activeToneName").textContent = `${patch.name}${layerInfo}${presetTag}`;
  }

  if (presetSel && !presetSel.options.length) {
    const defOpt = document.createElement("option");
    defOpt.value = "";
    defOpt.textContent = "🎵 Preset: Custom";
    presetSel.appendChild(defOpt);
    for (const p of INSTRUMENT_PRESETS) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = `🎵 ${p.label}`;
      presetSel.appendChild(opt);
    }
    presetSel.onchange = () => {
      presetSel.blur();
      const p = INSTRUMENT_PRESETS.find((x) => x.id === presetSel.value);
      if (!p) return;
      state.settings.tone_category = p.category;
      state.settings.tone_variation = p.variation;
      state.settings.tone_layer = p.layer;
      state.settings.tone_reverb = p.reverb;
      synthEngine.setReverb(p.reverb);

      // Apply recommended octave transpose for the preset
      state.transpose = p.transpose;
      if ($("transposeVal")) {
        $("transposeVal").textContent = `${state.transpose >= 0 ? "+" : ""}${state.transpose} st`;
      }
      syncTargetNoteSelect();
      renderCTS1TonePanel();
      updateMidiDownloadHref();
      playPianoNote(p.previewMidi || 60, 0.7, 94);
      showToast(`Applied preset: ${p.label}`);
      if (state.currentSong?.status === "ready") {
        refreshNotes();
      }
    };
  }
  if (presetSel) presetSel.value = matchedPreset ? matchedPreset.id : "";

  catBox.innerHTML = "";
  for (const c of TONE_CATEGORIES) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `cts1-btn ${c.id === curCat ? "active" : ""}`;
    btn.textContent = c.label;
    btn.onclick = () => {
      state.settings.tone_category = c.id;
      renderCTS1TonePanel();
      updateMidiDownloadHref();
      playPianoNote(60, 0.55, 92);
    };
    catBox.appendChild(btn);
  }

  varBox.innerHTML = "";
  for (const v of TONE_VARIATIONS) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `cts1-btn cts1-var-btn ${v.id === curVar ? "active" : ""}`;
    btn.textContent = v.label;
    btn.title = getTonePatch(curCat, v.id).name;
    btn.onclick = () => {
      state.settings.tone_variation = v.id;
      renderCTS1TonePanel();
      updateMidiDownloadHref();
      playPianoNote(60, 0.55, 92);
    };
    varBox.appendChild(btn);
  }

  if (layerSel && !layerSel.options.length) {
    for (const l of LAYER_OPTIONS) {
      const opt = document.createElement("option");
      opt.value = l.id;
      opt.textContent = l.label;
      layerSel.appendChild(opt);
    }
    layerSel.onchange = () => {
      layerSel.blur();
      state.settings.tone_layer = layerSel.value;
      renderCTS1TonePanel();
      playPianoNote(60, 0.65, 92);
    };
  }
  if (layerSel) layerSel.value = curLayer;

  if (reverbSel && !reverbSel.options.length) {
    for (const r of REVERB_OPTIONS) {
      const opt = document.createElement("option");
      opt.value = r.id;
      opt.textContent = r.label;
      reverbSel.appendChild(opt);
    }
    reverbSel.onchange = () => {
      reverbSel.blur();
      state.settings.tone_reverb = reverbSel.value;
      synthEngine.setReverb(reverbSel.value);
      playPianoNote(60, 0.65, 92);
    };
  }
  if (reverbSel) reverbSel.value = curReverb;
}

function flashPianoKey(midi, ms = 260) {
  const el = document.querySelector(`#virtualPiano [data-midi="${midi}"]`);
  if (!el) return;
  el.classList.add("active");
  clearTimeout(el._flashTimer);
  el._flashTimer = setTimeout(() => el.classList.remove("active"), ms);
}

function stopPianoPlayback() {
  for (const t of state.pianoPlaybackTimers) clearTimeout(t);
  state.pianoPlaybackTimers = [];
  state.pianoPlaying = false;
  highlightPianoKeys([]);
  highlightActiveNoteIndices([]);
  const btn = $("btnPlayPianoNotes");
  if (btn) btn.textContent = "🎹 Play Notes";
}

function highlightActiveNoteIndices(indices) {
  const sig = indices.join(",");
  if (sig === state.lastActiveSig) return;
  state.lastActiveSig = sig;

  const idxSet = new Set(indices);
  const activeBars = new Set();
  const isSargam = state.notationMode === "sargam";
  const labels = [];

  for (const idx of indices) {
    const n = state.notes[idx];
    if (!n) continue;
    const barNum = state.noteBarMap[idx];
    if (barNum) activeBars.add(barNum);
    const keyHint = state.midiToKey[n.midi_pitch] ? ` [${state.midiToKey[n.midi_pitch]}]` : "";
    const txt = isSargam ? `${n.sargam} (${n.note_name})` : n.note_name;
    labels.push(`${txt}${keyHint}`);
  }

  // Update Now Playing strip
  const npBar = $("nowPlayingBar");
  const npText = $("nowPlayingText");
  if (npBar && npText) {
    if (labels.length) {
      const barTag = activeBars.size ? `Bar ${String(Math.min(...activeBars)).padStart(2, "0")} · ` : "";
      npText.textContent = `${barTag}${labels.join(", ")}`;
      npBar.classList.add("playing");
    } else {
      npText.textContent = "—";
      npBar.classList.remove("playing");
    }
  }

  // Highlight active note chips
  document.querySelectorAll("#noteChips .note-chip").forEach((el) => {
    el.classList.toggle("active", idxSet.has(Number(el.dataset.noteIdx)));
  });

  // Highlight active Bar 01 / Bar 02 row + exact note tokens inside it
  let firstActiveRow = null;
  document.querySelectorAll("#printableBars .bar-line").forEach((row) => {
    const isRowActive = activeBars.has(Number(row.dataset.bar));
    row.classList.toggle("active", isRowActive);
    if (isRowActive && !firstActiveRow) firstActiveRow = row;
  });

  document.querySelectorAll("#printableBars .bar-note").forEach((el) => {
    el.classList.toggle("active", idxSet.has(Number(el.dataset.noteIdx)));
  });

  if (firstActiveRow) {
    const container = $("printableBars");
    if (container) {
      const rowTop = firstActiveRow.offsetTop - container.offsetTop;
      const rowBottom = rowTop + firstActiveRow.offsetHeight;
      if (rowTop < container.scrollTop || rowBottom > container.scrollTop + container.clientHeight) {
        container.scrollTo({ top: Math.max(0, rowTop - 36), behavior: "smooth" });
      }
    }
  }
}

function getEffectivePianoSpeed() {
  const sel = $("pianoSpeedSelect")?.value || state.settings.piano_play_speed || "sync";
  if (sel === "sync") {
    return Number($("speedSlider")?.value || 1.0);
  }
  return Math.max(0.25, Math.min(2.0, Number(sel) || 1.0));
}

function stepPianoNote() {
  if (!state.notes.length) {
    showToast("No extracted notes in the selected time range.");
    return;
  }
  if (state.pianoStepIndex >= state.notes.length) {
    state.pianoStepIndex = 0;
  }
  const idx = state.pianoStepIndex;
  const n = state.notes[idx];
  const keyHint = state.midiToKey[n.midi_pitch] ? ` [${state.midiToKey[n.midi_pitch]}]` : "";
  playPianoNote(n.midi_pitch, Math.max(0.4, n.duration_sec || 0.5), n.velocity || 95);
  flashPianoKey(n.midi_pitch, 450);
  highlightActiveNoteIndices([idx]);
  showToast(`Note ${idx + 1}/${state.notes.length}: ${n.note_name}${keyHint}`);
  state.pianoStepIndex = (idx + 1) % state.notes.length;
}

function togglePlayNotesOnPiano() {
  const mode = state.settings.piano_play_mode || "original_timing";
  if (mode === "step") {
    stepPianoNote();
    return;
  }
  if (state.pianoPlaying) {
    stopPianoPlayback();
    return;
  }
  if (!state.notes.length) {
    showToast("No extracted notes in the selected time range.");
    return;
  }
  stopPianoPlayback();
  const audioEl = $("audioEl");
  if (audioEl && !audioEl.paused) {
    state.suppressPauseRewind = true;
    audioEl.pause();
    state.suppressPauseRewind = false;
  }
  state.pianoPlaying = true;
  $("btnPlayPianoNotes").textContent = "⏹ Stop Piano";

  const speed = getEffectivePianoSpeed();
  const practiceBpm = Math.max(40, Math.min(180, Number(state.settings.piano_practice_bpm || 80)));
  const evenStepSec = (60.0 / practiceBpm) / speed;
  const baseStart = state.notes[0].start_sec;
  let maxEndMs = 0;

  state.notes.forEach((n, idx) => {
    const delayMs =
      mode === "even_bpm"
        ? idx * evenStepSec * 1000
        : Math.max(0, ((n.start_sec - baseStart) / speed) * 1000);
    const durSec =
      mode === "even_bpm"
        ? Math.max(0.2, evenStepSec * 0.9)
        : Math.max(0.18, (n.duration_sec || 0.35) / speed);
    const durMs = durSec * 1000;
    maxEndMs = Math.max(maxEndMs, delayMs + durMs);

    const tid = setTimeout(() => {
      if (!state.pianoPlaying) return;
      playPianoNote(n.midi_pitch, durSec, n.velocity || 95);
      flashPianoKey(n.midi_pitch, Math.min(800, durMs));
      highlightActiveNoteIndices([idx]);
    }, delayMs);
    state.pianoPlaybackTimers.push(tid);
  });

  const endTid = setTimeout(() => stopPianoPlayback(), maxEndMs + 250);
  state.pianoPlaybackTimers.push(endTid);
}

// --- Computer Key Mapping (Option 2: Auto-Fit Song Notes or Standard C4-E5 + Octave Shift) ---
function updatePianoLayoutLabel() {
  const layoutKey = state.settings.keyboard_layout || "61";
  const layout = KEYBOARD_LAYOUTS[String(layoutKey)] || KEYBOARD_LAYOUTS["61"];
  const labelEl = $("pianoLayoutLabel");
  if (!labelEl) return;
  const mapPreview = String(state.settings.keyboard_key_map || "asdfghjkl;").toUpperCase();
  const octTag =
    state.keyMapOctaveShift === 0
      ? "Oct 0"
      : `Oct ${state.keyMapOctaveShift > 0 ? "+" : ""}${state.keyMapOctaveShift}`;
  labelEl.textContent = `${layout.label} · Click keys or press [${mapPreview}] (${octTag}) · Shift Oct: Z / X or [ / ]`;
}

function shiftKeyMapOctave(delta) {
  const next = delta === 0 ? 0 : Math.max(-2, Math.min(2, state.keyMapOctaveShift + delta));
  state.keyMapOctaveShift = next;
  recomputeKeyMapping();
  if (state.notes.length && state.notationMode !== "sheet") {
    renderTextNotes();
  }
  const tag = next === 0 ? "0" : `${next > 0 ? "+" : ""}${next}`;
  showToast(`Keyboard key-map octave: ${tag}`);
}

function recomputeKeyMapping() {
  const rawKeys = String(state.settings.keyboard_key_map || "asdfghjkl;").toLowerCase();
  const keys = Array.from(new Set(rawKeys.split("").filter((c) => c.trim().length > 0)));
  const mode = state.settings.keyboard_map_mode || "auto_song";
  const layout = KEYBOARD_LAYOUTS[String(state.settings.keyboard_layout || "61")] || KEYBOARD_LAYOUTS["61"];
  const octOffset = state.keyMapOctaveShift * 12;

  let targetMidis = [];
  if (mode === "auto_song" && state.notes.length > 0) {
    const uniquePitches = Array.from(new Set(state.notes.map((n) => Number(n.midi_pitch)))).sort((a, b) => a - b);
    targetMidis = uniquePitches.slice(0, keys.length).map((m) => m + octOffset);
  } else {
    // Standard C4 white keys ascending + octave shift
    const whiteOffsets = [0, 2, 4, 5, 7, 9, 11];
    let oct = 4 + state.keyMapOctaveShift;
    let idx = 0;
    while (targetMidis.length < keys.length) {
      targetMidis.push((oct + 1) * 12 + whiteOffsets[idx % 7]);
      idx++;
      if (idx % 7 === 0) oct++;
    }
  }

  state.keyToMidi = {};
  state.midiToKey = {};
  for (let i = 0; i < Math.min(keys.length, targetMidis.length); i++) {
    const clampedMidi = Math.max(layout.start, Math.min(layout.end, targetMidis[i]));
    state.keyToMidi[keys[i]] = clampedMidi;
    state.midiToKey[clampedMidi] = keys[i].toUpperCase();
  }
  updatePianoKeyBadges();
  updatePianoLayoutLabel();
}

function updatePianoKeyBadges() {
  document.querySelectorAll("#virtualPiano [data-midi]").forEach((el) => {
    const midi = Number(el.dataset.midi);
    const existing = el.querySelector(".key-bind");
    if (existing) existing.remove();
    const bound = state.midiToKey[midi];
    if (bound) {
      const badge = document.createElement("span");
      badge.className = "key-bind";
      badge.textContent = bound;
      el.prepend(badge);
    }
  });
}

function populateTargetNoteSelect() {
  const sel = $("selTargetNote");
  if (!sel) return;
  const names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
  sel.innerHTML = "";
  for (let shift = -12; shift <= 12; shift++) {
    const midi = 60 + shift; // 60 = C4
    const oct = Math.floor(midi / 12) - 1;
    const note = `${names[midi % 12]}${oct}`;
    const opt = document.createElement("option");
    opt.value = String(shift);
    opt.textContent = shift === 0 ? "C4 (0)" : `${note} (${shift > 0 ? "+" : ""}${shift})`;
    if (shift === 0) opt.selected = true;
    sel.appendChild(opt);
  }
}

function syncTargetNoteSelect() {
  const sel = $("selTargetNote");
  if (!sel) return;
  if (state.transpose >= -12 && state.transpose <= 12) {
    sel.value = String(state.transpose);
  }
}

// --- Virtual Piano Keyboard (37 / 49 / 61 / 76 / 88 keys) ---
function buildVirtualPiano(layoutKey = state.settings.keyboard_layout || "61") {
  const layout = KEYBOARD_LAYOUTS[String(layoutKey)] || KEYBOARD_LAYOUTS["61"];

  const container = $("virtualPiano");
  container.innerHTML = "";
  const names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
  const blackSet = new Set([1, 3, 6, 8, 10]);

  for (let midi = layout.start; midi <= layout.end; midi++) {
    const pc = midi % 12;
    const oct = Math.floor(midi / 12) - 1;
    const label = `${names[pc]}${oct}`;
    const key = document.createElement("div");
    key.className = blackSet.has(pc) ? "key-black" : "key-white";
    key.dataset.midi = String(midi);
    key.textContent = pc === 0 ? label : (blackSet.has(pc) ? "" : names[pc]);
    key.title = label;
    key.addEventListener("pointerdown", (ev) => {
      ev.preventDefault();
      if (document.activeElement && typeof document.activeElement.blur === "function") {
        document.activeElement.blur();
      }
      playPianoNote(midi, 0.75, 100);
      flashPianoKey(midi, 260);
    });
    container.appendChild(key);
  }
  recomputeKeyMapping();
}

function applySettingsToUI(s) {
  state.settings = { ...state.settings, ...s };
  document.documentElement.dataset.theme = state.settings.theme === "light" ? "light" : "dark";
  try { localStorage.setItem("inchara_theme", state.settings.theme); } catch {}

  buildVirtualPiano(state.settings.keyboard_layout);
  $("newBackend").value = state.settings.default_backend;
  $("newTranscribeSource").value = state.settings.default_transcribe_source;
  $("minDurMs").value = String(state.settings.default_min_duration_ms);
  $("chkMono").checked = Boolean(state.settings.default_monophonic);
  $("clipFmt").value = state.settings.default_clip_format;
  if ($("pianoSpeedSelect")) $("pianoSpeedSelect").value = state.settings.piano_play_speed || "sync";
  synthEngine.setReverb(state.settings.tone_reverb || "room");
  renderCTS1TonePanel();
  $("btnColabStart").textContent = `Start ${state.settings.colab_gpu}`;
}

async function loadSettings() {
  try {
    const savedTheme = localStorage.getItem("inchara_theme");
    if (savedTheme) document.documentElement.dataset.theme = savedTheme;
  } catch {}
  try {
    const data = await api("/api/settings");
    applySettingsToUI(data.settings || {});
    state.notationMode = state.settings.default_notation_mode || "western";
    document.querySelectorAll("#notationTabs .tab").forEach((t) => {
      t.classList.toggle("active", t.dataset.mode === state.notationMode);
    });
  } catch {}
}

function openSettingsModal() {
  const s = state.settings;
  $("setTheme").value = s.theme;
  $("setAutoOpenLogs").checked = Boolean(s.auto_open_logs);
  $("setDefaultBackend").value = s.default_backend;
  $("setColabGpu").value = s.colab_gpu;
  $("setColabSession").value = s.colab_session;
  $("setHeartbeatSec").value = String(s.colab_heartbeat_sec);
  $("setDefaultTranscribe").value = s.default_transcribe_source;
  $("setKeyboardLayout").value = String(s.keyboard_layout);
  $("setKeyboardMapMode").value = s.keyboard_map_mode || "auto_song";
  $("setKeyboardKeyMap").value = s.keyboard_key_map || "asdfghjkl;";
  $("setPianoPlaySpeed").value = s.piano_play_speed || "sync";
  $("setPianoPlayMode").value = s.piano_play_mode || "original_timing";
  $("setPianoPracticeBpm").value = String(s.piano_practice_bpm || 80);
  $("setToneCategory").value = s.tone_category || "piano";
  $("setToneVariation").value = s.tone_variation || "standard";
  $("setToneLayer").value = s.tone_layer || "off";
  $("setToneReverb").value = s.tone_reverb || "room";
  $("setDefaultNotation").value = s.default_notation_mode;
  $("setMinDurMs").value = String(s.default_min_duration_ms);
  $("setDefaultMono").checked = Boolean(s.default_monophonic);
  $("setClipFmt").value = s.default_clip_format;
  $("setSliceSec").value = String(s.default_slice_sec);
  $("settingsModal").classList.remove("hidden");
}

function highlightPianoKeys(midiPitches) {
  const active = new Set(midiPitches.map(Number));
  document.querySelectorAll("#virtualPiano [data-midi]").forEach((el) => {
    el.classList.toggle("active", active.has(Number(el.dataset.midi)));
  });
}

// --- Colab GPU Session Bar ---
async function refreshColabStatus() {
  try {
    const data = await api("/api/colab/status");
    const dot = $("colabDot");
    const txt = $("colabStatusText");
    dot.classList.toggle("active", Boolean(data.active));
    if (!data.installed) {
      txt.textContent = "Colab CLI: not installed";
    } else if (data.active) {
      txt.textContent = `Colab GPU (${data.session_name}): Active`;
    } else {
      txt.textContent = `Colab GPU (${data.session_name}): Idle`;
    }
  } catch {
    $("colabStatusText").textContent = "Colab GPU: unavailable";
  }
}

async function startColab() {
  const gpu = state.settings.colab_gpu || "T4";
  const session = state.settings.colab_session || "inchara";
  $("colabStatusText").textContent = `Starting ${gpu} GPU...`;
  try {
    await api("/api/colab/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ gpu, session_name: session }),
    });
    showToast(`Colab ${gpu} GPU session (${session}) is ready!`);
  } catch (err) {
    showToast(`Colab start failed: ${err.message}`);
  }
  await refreshColabStatus();
}

async function stopColab() {
  const session = state.settings.colab_session || "inchara";
  try {
    await api("/api/colab/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_name: session }),
    });
    showToast(`Colab GPU session (${session}) stopped.`);
  } catch (err) {
    showToast(`Colab stop failed: ${err.message}`);
  }
  await refreshColabStatus();
}

// --- Library ---
async function loadLibrary() {
  const params = new URLSearchParams();
  const q = $("searchInput").value.trim();
  if (q) params.set("search", q);
  if (state.activeTag) params.set("tag", state.activeTag);
  if ($("filterFav").checked) params.set("favorite", "true");

  const data = await api(`/api/songs?${params.toString()}`);
  state.songs = data.songs || [];
  state.tags = data.tags || [];
  renderTagFilters();
  renderSongList();
}

function renderTagFilters() {
  const bar = $("tagFilterBar");
  bar.innerHTML = "";
  if (!state.tags.length) return;

  const allChip = document.createElement("button");
  allChip.className = `tag-chip ${state.activeTag === null ? "active" : ""}`;
  allChip.textContent = "All";
  allChip.onclick = () => {
    state.activeTag = null;
    loadLibrary();
  };
  bar.appendChild(allChip);

  for (const tag of state.tags) {
    const chip = document.createElement("button");
    chip.className = `tag-chip ${state.activeTag === tag ? "active" : ""}`;
    chip.textContent = `#${tag}`;
    chip.onclick = () => {
      state.activeTag = state.activeTag === tag ? null : tag;
      loadLibrary();
    };
    bar.appendChild(chip);
  }
}

function renderSongList() {
  const list = $("songList");
  if (!state.songs.length) {
    list.innerHTML = '<div class="empty-hint">No matching songs. Click <b>+ Add Song</b> to start.</div>';
    return;
  }
  list.innerHTML = "";
  for (const song of state.songs) {
    const item = document.createElement("div");
    item.className = `song-item ${state.currentSong?.id === song.id ? "active" : ""}`;
    const star = song.favorite ? "★" : "";
    const dur = song.duration_sec ? fmtSec(song.duration_sec) : "--:--";
    const statusTag = song.status === "ready" ? (song.musical_key || "Ready") : song.status;
    item.innerHTML = `
      <div class="song-item-title">
        <span>${escapeHtml(song.title)}</span>
        <span style="color: var(--warn)">${star}</span>
      </div>
      <div class="song-item-meta">
        <span>${escapeHtml(statusTag)} · ${escapeHtml(song.backend_used)}</span>
        <span>${dur}</span>
      </div>
    `;
    item.onclick = () => selectSong(song.id);
    list.appendChild(item);
  }
}

// --- Song Workspace ---
async function selectSong(songId) {
  clearInterval(state.pollTimer);
  stopPianoPlayback();
  stopRangePlaybackMonitor();
  const audioEl = $("audioEl");
  if (audioEl && !audioEl.paused) {
    state.suppressPauseRewind = true;
    audioEl.pause();
    state.suppressPauseRewind = false;
  }

  const data = await api(`/api/songs/${songId}`);
  state.currentSong = data.song;
  state.sections = data.sections || [];
  state.snippets = data.snippets || [];
  state.transpose = 0;
  state.zoomPxPerSec = 0;
  state.showAllChips = false;
  $("transposeVal").textContent = "0 st";
  syncTargetNoteSelect();
  if ($("zoomSlider")) $("zoomSlider").value = "0";
  if ($("zoomVal")) $("zoomVal").textContent = "Fit";
  if ($("selZoomFit")) $("selZoomFit").value = "whole";

  $("welcomePanel").classList.add("hidden");
  $("songWorkspace").classList.remove("hidden");

  renderSongHeader(data.song, data.job);
  state.currentJobLogs = data.job?.logs || "";
  renderLogsView();
  renderSections();
  renderSongSnippets();
  renderSongList();

  const dur = Math.max(1, Number(data.song.duration_sec || 30));
  const defaultSlice = Number(state.settings.default_slice_sec || 30);
  const initEnd = Math.min(dur, defaultSlice);
  $("startSec").value = "0";
  $("endSec").value = String(initEnd.toFixed(1));
  state.appliedStartSec = 0;
  state.appliedEndSec = initEnd;
  state.pianoStepIndex = 0;

  if (data.song.status === "ready") {
    loadStemAudio(state.stem, false);
    await refreshNotes();
  } else if (data.job && ["queued", "running"].includes(data.job.status)) {
    startJobPolling(data.job.id);
  }
}

function renderSongHeader(song, job) {
  $("songTitle").textContent = song.title;
  $("btnFavSong").textContent = song.favorite ? "★ Favorited" : "☆ Favorite";
  $("selDifficulty").value = song.difficulty || "medium";
  $("editTagsInput").value = (song.tags || []).join(", ");
  $("practiceNotes").value = song.practice_notes || "";

  const statusCls = song.status === "ready" ? "ok" : (song.status === "error" ? "err" : "warn");
  $("songMetaPills").innerHTML = `
    <span class="badge ${statusCls}">${escapeHtml(song.status.toUpperCase())}</span>
    <span class="badge">${escapeHtml(song.backend_used === "colab" ? "Colab GPU" : "Local DSP")}</span>
    <span class="badge">Stem: ${escapeHtml(song.transcribe_source)}</span>
    ${song.musical_key ? `<span class="badge">Key: ${escapeHtml(song.musical_key)}</span>` : ""}
    ${song.bpm ? `<span class="badge">${Math.round(song.bpm)} BPM</span>` : ""}
    ${song.duration_sec ? `<span class="badge">${fmtSec(song.duration_sec)}</span>` : ""}
  `;

  const banner = $("jobBanner");
  if (song.status === "queued" || song.status === "processing") {
    banner.classList.remove("hidden");
    $("jobStep").textContent = job?.step || "Processing...";
    $("jobPct").textContent = `${job?.progress ?? 10}%`;
    $("jobFill").style.width = `${job?.progress ?? 10}%`;
    $("jobMsg").textContent = job?.message || "";
  } else if (song.status === "error") {
    banner.classList.remove("hidden");
    $("jobStep").textContent = "Processing Failed";
    $("jobPct").textContent = "Error";
    $("jobFill").style.width = "100%";
    $("jobMsg").textContent = song.error_message || job?.message || "Unknown error";
  } else {
    banner.classList.add("hidden");
  }
}

function startJobPolling(jobId) {
  clearInterval(state.pollTimer);
  state.pollTimer = setInterval(async () => {
    try {
      const data = await api(`/api/jobs/${jobId}`);
      if (state.currentSong && data.song && data.song.id === state.currentSong.id) {
        state.currentSong = data.song;
        renderSongHeader(data.song, data.job);
        state.currentJobLogs = data.job?.logs || "";
        renderLogsView();
      }
      if (data.job.status === "completed") {
        clearInterval(state.pollTimer);
        showToast("Song ready! Notes & stems extracted.");
        await loadLibrary();
        if (state.currentSong?.id === data.job.song_id) {
          await selectSong(data.job.song_id);
        }
      } else if (data.job.status === "error") {
        clearInterval(state.pollTimer);
        showToast(`Processing failed: ${data.job.message}`);
        await loadLibrary();
      }
    } catch {
      clearInterval(state.pollTimer);
    }
  }, 1500);
}

// --- Audio & WaveSurfer ---
function loadStemAudio(stem, preservePosition = false) {
  state.stem = stem;
  document.querySelectorAll("#stemTabs .tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.stem === stem);
  });

  if (!state.currentSong) return;
  const audioUrl = `/api/songs/${state.currentSong.id}/audio/${stem}?t=${Date.now()}`;
  $("btnDownloadStem").href = `/api/songs/${state.currentSong.id}/audio/${stem}?download=1`;

  const audioEl = $("audioEl");
  const wasPlaying = !audioEl.paused;
  const prevTime = audioEl.currentTime || 0;
  const targetTime =
    preservePosition && prevTime >= state.appliedStartSec && prevTime < state.appliedEndSec
      ? prevTime
      : state.appliedStartSec;

  state.suppressPauseRewind = true;
  audioEl.pause();
  audioEl.src = audioUrl;
  audioEl.preservesPitch = true;
  audioEl.playbackRate = Number($("speedSlider").value || 1.0);
  audioEl.addEventListener(
    "loadedmetadata",
    () => {
      const clamped = Math.max(0, Math.min(targetTime, audioEl.duration || targetTime));
      audioEl.currentTime = clamped;
      state.suppressPauseRewind = false;
      updatePlayheadVisuals(clamped);
      if (wasPlaying && preservePosition) {
        audioEl.play().catch(() => {});
      }
    },
    { once: true }
  );

  if (state.wavesurfer) {
    try { state.wavesurfer.destroy(); } catch {}
    state.wavesurfer = null;
    state.wsRegions = null;
    state.activeRegion = null;
  }

  const wfBox = $("waveform");
  wfBox.innerHTML = "";

  if (window.WaveSurfer) {
    const plugins = [];
    if (window.WaveSurfer.Regions) {
      state.wsRegions = window.WaveSurfer.Regions.create();
      plugins.push(state.wsRegions);
    }
    state.wavesurfer = window.WaveSurfer.create({
      container: "#waveform",
      media: audioEl,
      waveColor: "#4b5a7d",
      progressColor: "#6c8cff",
      cursorColor: "#2dd4bf",
      height: 68,
      plugins,
    });
    state.wavesurfer.on("ready", () => {
      if (state.zoomPxPerSec > 0) {
        try { state.wavesurfer.zoom(state.zoomPxPerSec); } catch {}
      }
      syncWaveformRegion();
      renderNoteTimeline();
    });
    state.wavesurfer.on("scroll", (_startTime, _endTime, scrollLeft) => {
      const wrap = $("noteTimelineWrap");
      if (wrap && typeof scrollLeft === "number") wrap.scrollLeft = scrollLeft;
    });
    if (state.wsRegions) {
      state.wsRegions.on("region-updated", (region) => {
        $("startSec").value = region.start.toFixed(1);
        $("endSec").value = region.end.toFixed(1);
        applyCurrentRange();
      });
    }
  } else {
    wfBox.innerHTML = '<div class="muted-sm" style="padding:1rem;text-align:center;">Waveform preview uses native audio player in offline mode.</div>';
  }
}

function syncWaveformRegion() {
  if (!state.wsRegions || !state.currentSong) return;
  state.wsRegions.clearRegions();
  const s = Math.max(0, Number(state.appliedStartSec || 0));
  const e = Math.max(s + 0.5, Number(state.appliedEndSec || state.currentSong.duration_sec || 30));
  state.activeRegion = state.wsRegions.addRegion({
    start: s,
    end: e,
    color: "rgba(45, 212, 191, 0.22)",
    drag: true,
    resize: true,
  });
}

function setWaveformZoom(pxPerSec, scrollToSec = null) {
  const val = Math.max(0, Math.min(200, Math.round(Number(pxPerSec) || 0)));
  state.zoomPxPerSec = val;
  if ($("zoomSlider")) $("zoomSlider").value = String(val);
  if ($("zoomVal")) $("zoomVal").textContent = val === 0 ? "Fit" : `${val}px/s`;
  if (state.wavesurfer) {
    try { state.wavesurfer.zoom(val); } catch {}
    if (scrollToSec !== null && val > 0) {
      try { state.wavesurfer.setScrollTime(scrollToSec); } catch {}
    }
  }
  renderNoteTimeline();
  if (scrollToSec !== null && val > 0) {
    const wrap = $("noteTimelineWrap");
    if (wrap) wrap.scrollLeft = Math.max(0, Math.round(scrollToSec * val));
  }
}

function applyZoomFitPreset(preset) {
  const wrap = $("noteTimelineWrap") || $("waveform");
  const viewportWidth = Math.max(300, wrap?.clientWidth || 700);
  const start = Math.max(0, Number(state.appliedStartSec || 0));
  const end = Math.max(start + 1, Number(state.appliedEndSec || start + 10));

  if (preset === "whole") {
    setWaveformZoom(0, 0);
    return;
  }
  if (preset === "range") {
    const span = Math.max(1, end - start);
    const pxPerSec = Math.min(200, Math.max(5, viewportWidth / span));
    setWaveformZoom(pxPerSec, start);
    return;
  }
  const windowSec = Number(preset);
  if (windowSec > 0) {
    const pxPerSec = Math.min(200, Math.max(5, viewportWidth / windowSec));
    setWaveformZoom(pxPerSec, start);
  }
}

function renderNoteTimeline() {
  const track = $("noteTimeline");
  const wrap = $("noteTimelineWrap");
  if (!track || !wrap || !state.currentSong) return;

  const totalDur = Math.max(1, Number(state.currentSong.duration_sec || state.appliedEndSec || 30));
  const baseWidth = Math.max(wrap.clientWidth || 600, 300);
  const trackWidth = state.zoomPxPerSec > 0 ? Math.max(baseWidth, Math.round(totalDur * state.zoomPxPerSec)) : baseWidth;
  track.style.width = `${trackWidth}px`;
  track.innerHTML = "";

  // Playhead line
  const ph = document.createElement("div");
  ph.className = "timeline-playhead";
  ph.id = "timelinePlayhead";
  const curT = $("audioEl")?.currentTime || 0;
  ph.style.left = `${Math.min(100, (curT / totalDur) * 100)}%`;
  track.appendChild(ph);

  const isSargam = state.notationMode === "sargam";
  for (const n of state.notes) {
    const leftPx = (n.start_sec / totalDur) * trackWidth;
    const widthPx = Math.max(24, ((n.end_sec - n.start_sec) / totalDur) * trackWidth);
    const chip = document.createElement("div");
    chip.className = "timeline-note";
    chip.style.left = `${leftPx}px`;
    chip.style.width = `${widthPx}px`;
    chip.textContent = isSargam ? n.sargam : n.note_name;
    chip.title = `${n.note_name} (${fmtSec(n.start_sec)} – ${fmtSec(n.end_sec)})`;
    chip.onclick = () => {
      playPianoNote(n.midi_pitch, Math.max(0.35, n.duration_sec || 0.45), n.velocity || 95);
      flashPianoKey(n.midi_pitch, 320);
      $("audioEl").currentTime = n.start_sec;
    };
    track.appendChild(chip);
  }
}

function updatePlayheadVisuals(t) {
  const ph = $("timelinePlayhead");
  const totalDur = Math.max(1, Number(state.currentSong?.duration_sec || 30));
  if (ph) ph.style.left = `${Math.min(100, Math.max(0, (t / totalDur) * 100))}%`;
}

function stopRangePlaybackMonitor() {
  if (state.playbackRafId !== null) {
    cancelAnimationFrame(state.playbackRafId);
    state.playbackRafId = null;
  }
}

function startRangePlaybackMonitor() {
  stopRangePlaybackMonitor();
  const audioEl = $("audioEl");
  const tick = () => {
    if (!audioEl || audioEl.paused) {
      state.playbackRafId = null;
      return;
    }
    const t = audioEl.currentTime;
    const start = state.appliedStartSec;
    const end = state.appliedEndSec;

    if (end > start && t >= end) {
      if ($("chkLoop").checked) {
        audioEl.currentTime = start;
        updatePlayheadVisuals(start);
      } else {
        audioEl.pause();
        return;
      }
    } else {
      updatePlayheadVisuals(t);
      const activeIndices = [];
      const activePitches = [];
      for (let i = 0; i < state.notes.length; i++) {
        const n = state.notes[i];
        if (t >= n.start_sec && t <= n.end_sec) {
          activeIndices.push(i);
          activePitches.push(n.midi_pitch);
        }
      }
      highlightPianoKeys(activePitches);
      highlightActiveNoteIndices(activeIndices);
    }
    state.playbackRafId = requestAnimationFrame(tick);
  };
  state.playbackRafId = requestAnimationFrame(tick);
}

// Live playback sync: strict applied-range bounds + rewind to range start on stop/pause
function setupAudioListeners() {
  const audioEl = $("audioEl");
  audioEl.addEventListener("timeupdate", () => {
    updatePlayheadVisuals(audioEl.currentTime);
  });

  audioEl.addEventListener("play", () => {
    stopPianoPlayback();
    const start = state.appliedStartSec;
    const end = state.appliedEndSec;
    if (end > start && (audioEl.currentTime < start - 0.05 || audioEl.currentTime >= end - 0.05)) {
      audioEl.currentTime = start;
    }
    $("btnPlayPause").textContent = "⏹ Stop";
    startRangePlaybackMonitor();
  });

  audioEl.addEventListener("pause", () => {
    stopRangePlaybackMonitor();
    $("btnPlayPause").textContent = "▶ Play";
    highlightPianoKeys([]);
    highlightActiveNoteIndices([]);
    if (!state.suppressPauseRewind && state.currentSong) {
      audioEl.currentTime = state.appliedStartSec;
      updatePlayheadVisuals(state.appliedStartSec);
    }
  });

  audioEl.addEventListener("ended", () => {
    stopRangePlaybackMonitor();
    $("btnPlayPause").textContent = "▶ Play";
    highlightPianoKeys([]);
    highlightActiveNoteIndices([]);
    if ($("chkLoop").checked && state.appliedEndSec > state.appliedStartSec) {
      audioEl.currentTime = state.appliedStartSec;
      audioEl.play().catch(() => {});
    } else {
      audioEl.currentTime = state.appliedStartSec;
      updatePlayheadVisuals(state.appliedStartSec);
    }
  });
}

// --- Notes, Sheet Music & Transposition ---
function applyCurrentRange() {
  const start = Math.max(0, Number($("startSec").value || 0));
  const maxDur = Number(state.currentSong?.duration_sec || 0);
  let end = Number($("endSec").value || 0);
  if (maxDur > 0 && end > maxDur) {
    end = maxDur;
    $("endSec").value = end.toFixed(1);
  }
  if (end <= start) {
    end = maxDur > start ? maxDur : start + 5;
    $("endSec").value = end.toFixed(1);
  }
  state.appliedStartSec = start;
  state.appliedEndSec = end;
  state.pianoStepIndex = 0;
  state.showAllChips = false;
  stopPianoPlayback();

  const audioEl = $("audioEl");
  if (audioEl) {
    if (!audioEl.paused) {
      state.suppressPauseRewind = true;
      audioEl.pause();
      state.suppressPauseRewind = false;
    }
    if (audioEl.readyState >= 1) {
      audioEl.currentTime = start;
    }
    updatePlayheadVisuals(start);
  }

  syncWaveformRegion();
  refreshNotes();
}

function getSliceParams() {
  const params = new URLSearchParams();
  params.set("start_sec", String(state.appliedStartSec));
  params.set("end_sec", String(state.appliedEndSec));
  params.set("transpose", String(state.transpose));
  params.set("tonic_pc", String(((state.transpose % 12) + 12) % 12));
  params.set("min_duration", String(Number($("minDurMs").value || 0) / 1000));
  params.set("monophonic", $("chkMono").checked ? "true" : "false");
  params.set("mode", state.notationMode === "sargam" ? "sargam" : "western");
  return params;
}

async function refreshNotes() {
  if (!state.currentSong || state.currentSong.status !== "ready") return;
  const rangeBadge = $("appliedRangeBadge");
  if (rangeBadge) {
    rangeBadge.textContent = `Range: ${fmtSec(state.appliedStartSec)} – ${fmtSec(state.appliedEndSec)}`;
  }
  const params = getSliceParams();
  const data = await api(`/api/songs/${state.currentSong.id}/notes?${params.toString()}`);
  state.notes = data.notes || [];
  state.printableText = data.printable_text || "";
  state.pianoStepIndex = 0;

  $("noteCountBadge").textContent = `${data.count} notes`;
  updateMidiDownloadHref();
  $("btnDownloadXml").href = `/api/songs/${state.currentSong.id}/export/musicxml?${params.toString()}&download=1`;
  recomputeKeyMapping();
  renderNoteTimeline();

  if (state.notationMode === "sheet") {
    $("textNotesView").classList.add("hidden");
    $("sheetMusicView").classList.remove("hidden");
    await renderSheetMusic(params);
  } else {
    $("sheetMusicView").classList.add("hidden");
    $("textNotesView").classList.remove("hidden");
    renderTextNotes();
  }
}

function renderTextNotes() {
  const chips = $("noteChips");
  const barsEl = $("printableBars");
  chips.innerHTML = "";
  barsEl.innerHTML = "";
  state.noteBarMap = [];
  state.lastActiveSig = "";

  const isSargam = state.notationMode === "sargam";
  const limit = state.showAllChips ? state.notes.length : 250;

  for (let i = 0; i < Math.min(limit, state.notes.length); i++) {
    const n = state.notes[i];
    const btn = document.createElement("button");
    btn.className = "note-chip";
    btn.dataset.noteIdx = String(i);
    const keyHint = state.midiToKey[n.midi_pitch] ? ` [${state.midiToKey[n.midi_pitch]}]` : "";
    btn.textContent = (isSargam ? `${n.sargam} (${n.note_name})` : n.note_name) + keyHint;
    btn.title = `${fmtSec(n.start_sec)} – ${fmtSec(n.end_sec)} | MIDI ${n.midi_pitch}`;
    btn.onmouseenter = () => highlightPianoKeys([n.midi_pitch]);
    btn.onclick = () => {
      playPianoNote(n.midi_pitch, Math.max(0.35, n.duration_sec || 0.45), n.velocity || 95);
      flashPianoKey(n.midi_pitch, 320);
      highlightActiveNoteIndices([i]);
      const audioEl = $("audioEl");
      audioEl.currentTime = n.start_sec;
      updatePlayheadVisuals(n.start_sec);
    };
    chips.appendChild(btn);
  }

  if (!state.showAllChips && state.notes.length > 250) {
    const moreBtn = document.createElement("button");
    moreBtn.className = "btn btn-xs btn-secondary";
    moreBtn.textContent = `Show all ${state.notes.length} notes`;
    moreBtn.onclick = () => {
      state.showAllChips = true;
      renderTextNotes();
    };
    chips.appendChild(moreBtn);
  }

  // Render interactive Bar 01 / Bar 02 rows aligned with backend format_printable_keyboard_notes
  if (!state.notes.length) {
    barsEl.innerHTML = '<div class="empty-hint">(No notes in selected time range)</div>';
    highlightActiveNoteIndices([]);
    return;
  }

  const bpm = Math.max(30, Number(state.currentSong?.bpm || 120));
  const secPerBar = (60.0 / bpm) * 4.0;
  const baseStart = state.notes[0].start_sec;
  const barGroups = new Map();

  for (let i = 0; i < state.notes.length; i++) {
    const n = state.notes[i];
    const barNum = Math.floor((n.start_sec - baseStart) / secPerBar) + 1;
    state.noteBarMap[i] = barNum;
    if (!barGroups.has(barNum)) barGroups.set(barNum, []);
    barGroups.get(barNum).push({ idx: i, note: n });
  }

  for (const [barNum, items] of barGroups.entries()) {
    const row = document.createElement("div");
    row.className = "bar-line";
    row.dataset.bar = String(barNum);

    const lbl = document.createElement("span");
    lbl.className = "bar-label";
    lbl.textContent = `Bar ${String(barNum).padStart(2, "0")}`;
    row.appendChild(lbl);

    const sep = document.createElement("span");
    sep.className = "bar-sep";
    sep.textContent = "|";
    row.appendChild(sep);

    for (const { idx, note } of items) {
      const tok = document.createElement("span");
      tok.className = "bar-note";
      tok.dataset.noteIdx = String(idx);
      tok.textContent = isSargam ? note.sargam : note.note_name;
      tok.title = `${note.note_name} (${fmtSec(note.start_sec)} – ${fmtSec(note.end_sec)})`;
      tok.onclick = () => {
        playPianoNote(note.midi_pitch, Math.max(0.35, note.duration_sec || 0.45), note.velocity || 95);
        flashPianoKey(note.midi_pitch, 320);
        highlightActiveNoteIndices([idx]);
        const audioEl = $("audioEl");
        audioEl.currentTime = note.start_sec;
        updatePlayheadVisuals(note.start_sec);
      };
      row.appendChild(tok);
    }

    barsEl.appendChild(row);
  }
  highlightActiveNoteIndices([]);
}

async function renderSheetMusic(params) {
  const container = $("osmdContainer");
  if (!window.opensheetmusicdisplay) {
    container.innerHTML =
      '<p style="color:#333;">OpenSheetMusicDisplay CDN is offline. You can still download the standard <code>.musicxml</code> file above and open it in MuseScore or Finale.</p>';
    return;
  }
  container.innerHTML = "<p style='color:#444;'>Rendering MusicXML sheet music...</p>";
  try {
    const res = await fetch(`/api/songs/${state.currentSong.id}/export/musicxml?${params.toString()}`);
    const xmlText = await res.text();
    container.innerHTML = "";
    state.osmd = new window.opensheetmusicdisplay.OpenSheetMusicDisplay(container, {
      autoResize: true,
      drawTitle: true,
    });
    await state.osmd.load(xmlText);
    state.osmd.render();
  } catch (err) {
    container.innerHTML = `<p style="color:#b91c1c;">Could not render MusicXML: ${escapeHtml(err.message)}</p>`;
  }
}

// --- Sections & Snippets ---
function renderSections() {
  const el = $("sectionsList");
  el.innerHTML = "";
  for (const sec of state.sections) {
    const pill = document.createElement("div");
    pill.className = "section-pill";
    pill.innerHTML = `
      <span>${escapeHtml(sec.label)} (${fmtSec(sec.start_sec)}–${fmtSec(sec.end_sec)})</span>
      <button title="Delete section">✕</button>
    `;
    pill.querySelector("span").onclick = () => {
      $("startSec").value = sec.start_sec.toFixed(1);
      $("endSec").value = sec.end_sec.toFixed(1);
      applyCurrentRange();
      $("audioEl").currentTime = sec.start_sec;
      showToast(`Jumped to section "${sec.label}"`);
    };
    pill.querySelector("button").onclick = async (ev) => {
      ev.stopPropagation();
      await api(`/api/sections/${sec.id}`, { method: "DELETE" });
      state.sections = state.sections.filter((s) => s.id !== sec.id);
      renderSections();
    };
    el.appendChild(pill);
  }
}

function renderSongSnippets() {
  const el = $("songSnippetsList");
  if (!state.snippets.length) {
    el.innerHTML = '<div class="empty-hint">No saved note sheets yet. Select a range and click <b>Save Notes</b>.</div>';
    return;
  }
  el.innerHTML = "";
  for (const sn of state.snippets) {
    const card = document.createElement("div");
    card.className = "snippet-card";
    card.innerHTML = `
      <div>
        <strong>${escapeHtml(sn.title)}</strong>
        <div class="muted-sm">${fmtSec(sn.start_sec)}–${fmtSec(sn.end_sec)} · ${escapeHtml(sn.notation_mode)} · ${sn.transpose_semitones >= 0 ? "+" : ""}${sn.transpose_semitones} st</div>
      </div>
      <div style="display:flex;gap:0.35rem;">
        <button class="btn btn-xs" data-act="print">🖨</button>
        <button class="btn btn-xs btn-danger" data-act="del">✕</button>
      </div>
    `;
    card.querySelector('[data-act="print"]').onclick = () => printPages([sn]);
    card.querySelector('[data-act="del"]').onclick = async () => {
      await api(`/api/snippets/${sn.id}`, { method: "DELETE" });
      state.snippets = state.snippets.filter((x) => x.id !== sn.id);
      renderSongSnippets();
    };
    el.appendChild(card);
  }
}

// --- Printing & Songbook Builder ---
function printPages(items, includeToc = false) {
  const area = $("printArea");
  let html = "";
  if (includeToc && items.length > 1) {
    html += `<div class="print-toc">
      <h1>ಇಂಚರ (Inchara) — Keyboard Songbook</h1>
      <p>${items.length} saved note sheets</p>
      <ol>${items.map((it) => `<li><strong>${escapeHtml(it.song_title || state.currentSong?.title || "")}</strong> — ${escapeHtml(it.title)} (${fmtSec(it.start_sec)}–${fmtSec(it.end_sec)})</li>`).join("")}</ol>
    </div>`;
  }
  for (const it of items) {
    html += `<div class="print-page">
      <div class="print-header">
        <h1>${escapeHtml(it.song_title || state.currentSong?.title || "ಇಂಚರ (Inchara)")}</h1>
        <div class="print-meta">
          Section: <strong>${escapeHtml(it.title)}</strong> |
          Range: ${fmtSec(it.start_sec)} – ${fmtSec(it.end_sec)} |
          Key: ${escapeHtml(it.musical_key || state.currentSong?.musical_key || "—")} |
          BPM: ${Math.round(it.bpm || state.currentSong?.bpm || 120)} |
          Transpose: ${it.transpose_semitones >= 0 ? "+" : ""}${it.transpose_semitones || 0} st
        </div>
      </div>
      <pre class="print-notes">${escapeHtml(it.notes_text)}</pre>
      ${it.custom_notes ? `<p><strong>Practice Notes:</strong> ${escapeHtml(it.custom_notes)}</p>` : ""}
    </div>`;
  }
  area.innerHTML = html;
  window.print();
}

async function openSongbookModal() {
  const data = await api("/api/snippets");
  const all = data.snippets || [];
  const list = $("songbookChecklist");
  if (!all.length) {
    list.innerHTML = '<div class="empty-hint">Save at least one note sheet from a song first to build a printable songbook.</div>';
  } else {
    list.innerHTML = "";
    for (const sn of all) {
      const row = document.createElement("label");
      row.className = "snippet-card";
      row.innerHTML = `
        <span style="display:flex;align-items:center;gap:0.5rem;">
          <input type="checkbox" checked data-snip-id="${sn.id}" />
          <span>
            <strong>${escapeHtml(sn.song_title)} — ${escapeHtml(sn.title)}</strong>
            <span class="muted-sm"> (${fmtSec(sn.start_sec)}–${fmtSec(sn.end_sec)}, ${escapeHtml(sn.notation_mode)})</span>
          </span>
        </span>
      `;
      list.appendChild(row);
    }
  }
  list._allSnippets = all;
  $("songbookModal").classList.remove("hidden");
}

// --- Optional Verbose Logs Drawer ---
function renderLogsView() {
  if (!state.logsOpen) return;
  const el = $("logsContent");
  const text = state.logTab === "job" ? state.currentJobLogs : state.systemLogs;
  el.textContent = text || "No logs yet. Start a Colab session or process a song to see live output and 10s heartbeats.";
  if ($("chkLogAutoScroll").checked) {
    el.scrollTop = el.scrollHeight;
  }
}

async function refreshSystemLogs() {
  try {
    const data = await api("/api/logs");
    state.systemLogs = data.logs || "";
    renderLogsView();
  } catch {}
}

function setLogsOpen(open) {
  state.logsOpen = open;
  $("logsDrawer").classList.toggle("hidden", !open);
  clearInterval(state.logPollTimer);
  if (open) {
    refreshSystemLogs();
    renderLogsView();
    state.logPollTimer = setInterval(() => {
      if (state.logTab === "system") refreshSystemLogs();
    }, 2000);
  }
}

// --- Event Wiring ---
function bindEvents() {
  $("btnOpenSettings").onclick = openSettingsModal;
  const closeSettings = () => $("settingsModal").classList.add("hidden");
  $("btnCloseSettings").onclick = closeSettings;
  $("btnCancelSettings").onclick = closeSettings;
  $("settingsForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const payload = {
      theme: $("setTheme").value,
      auto_open_logs: $("setAutoOpenLogs").checked,
      default_backend: $("setDefaultBackend").value,
      colab_gpu: $("setColabGpu").value,
      colab_session: $("setColabSession").value.trim() || "inchara",
      colab_heartbeat_sec: Number($("setHeartbeatSec").value || 10),
      default_transcribe_source: $("setDefaultTranscribe").value,
      keyboard_layout: $("setKeyboardLayout").value,
      keyboard_map_mode: $("setKeyboardMapMode").value,
      keyboard_key_map: $("setKeyboardKeyMap").value.trim() || "asdfghjkl;",
      piano_play_speed: $("setPianoPlaySpeed").value,
      piano_play_mode: $("setPianoPlayMode").value,
      piano_practice_bpm: Number($("setPianoPracticeBpm").value || 80),
      tone_category: $("setToneCategory").value,
      tone_variation: $("setToneVariation").value,
      tone_layer: $("setToneLayer").value,
      tone_reverb: $("setToneReverb").value,
      default_notation_mode: $("setDefaultNotation").value,
      default_min_duration_ms: Number($("setMinDurMs").value || 80),
      default_monophonic: $("setDefaultMono").checked,
      default_clip_format: $("setClipFmt").value,
      default_slice_sec: Number($("setSliceSec").value || 30),
    };
    try {
      const res = await api("/api/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      applySettingsToUI(res.settings);
      closeSettings();
      showToast("Settings saved!");
      if (state.currentSong?.status === "ready") {
        await refreshNotes();
      }
    } catch (err) {
      showToast(`Settings error: ${err.message}`);
    }
  };

  $("btnPlayPianoNotes").onclick = togglePlayNotesOnPiano;
  $("btnStepPianoNote").onclick = stepPianoNote;

  // Computer keyboard playback (A S D F G H ... configured in Settings) + Octave Shift (Z / X or [ / ])
  window.addEventListener("keydown", (ev) => {
    if (ev.repeat || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const tag = (ev.target && ev.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA") return;
    // Block keys inside modals; for toolbar <select>s, release focus so playing keys work immediately
    const modalOpen =
      !$("addModal").classList.contains("hidden") ||
      !$("settingsModal").classList.contains("hidden") ||
      !$("songbookModal").classList.contains("hidden");
    if (modalOpen) return;
    if (tag === "SELECT" && ev.target && typeof ev.target.blur === "function") {
      ev.target.blur();
    }
    const k = ev.key.toLowerCase();

    if (k === "[") {
      ev.preventDefault();
      shiftKeyMapOctave(-1);
      return;
    }
    if (k === "]") {
      ev.preventDefault();
      shiftKeyMapOctave(1);
      return;
    }
    if (k === "\\") {
      ev.preventDefault();
      shiftKeyMapOctave(0);
      return;
    }

    const midi = state.keyToMidi[k];
    if (midi !== undefined) {
      ev.preventDefault();
      playPianoNote(midi, 0.75, 100);
      flashPianoKey(midi, 260);
      return;
    }

    // Z / X shift octave when not bound as playing keys in custom key map
    if (k === "z") {
      ev.preventDefault();
      shiftKeyMapOctave(-1);
    } else if (k === "x") {
      ev.preventDefault();
      shiftKeyMapOctave(1);
    }
  });

  $("btnToggleLogs").onclick = () => setLogsOpen(!state.logsOpen);
  $("btnJobShowLogs").onclick = () => {
    state.logTab = "job";
    document.querySelectorAll("#logsDrawer .tab").forEach((t) => t.classList.toggle("active", t.dataset.logtab === "job"));
    setLogsOpen(true);
  };
  $("btnCloseLogs").onclick = () => setLogsOpen(false);
  document.querySelectorAll("#logsDrawer .tab").forEach((tab) => {
    tab.onclick = () => {
      state.logTab = tab.dataset.logtab;
      document.querySelectorAll("#logsDrawer .tab").forEach((t) => t.classList.toggle("active", t === tab));
      if (state.logTab === "system") refreshSystemLogs();
      else renderLogsView();
    };
  });
  $("btnCopyLogs").onclick = async () => {
    try {
      await navigator.clipboard.writeText($("logsContent").textContent || "");
      showToast("Logs copied to clipboard.");
    } catch {
      showToast("Could not copy logs.");
    }
  };
  $("btnClearLogs").onclick = async () => {
    if (state.logTab === "system") {
      await api("/api/logs", { method: "DELETE" });
      state.systemLogs = "";
    } else {
      state.currentJobLogs = "";
    }
    renderLogsView();
  };

  $("btnColabStart").onclick = startColab;
  $("btnColabStop").onclick = stopColab;

  $("searchInput").oninput = () => loadLibrary();
  $("filterFav").onchange = () => loadLibrary();

  const openAdd = () => $("addModal").classList.remove("hidden");
  const closeAdd = () => $("addModal").classList.add("hidden");
  $("btnOpenAdd").onclick = openAdd;
  $("btnWelcomeAdd").onclick = openAdd;
  $("btnCloseAdd").onclick = closeAdd;
  $("btnCancelAdd").onclick = closeAdd;

  document.querySelectorAll(".modal-tabs .tab").forEach((tab) => {
    tab.onclick = () => {
      state.ingestMode = tab.dataset.ingest;
      document.querySelectorAll(".modal-tabs .tab").forEach((t) => t.classList.toggle("active", t === tab));
      $("ingestUploadFields").classList.toggle("hidden", state.ingestMode !== "upload");
      $("ingestYoutubeFields").classList.toggle("hidden", state.ingestMode !== "youtube");
    };
  });

  $("addSongForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const btn = $("btnSubmitAdd");
    btn.disabled = true;
    btn.textContent = "Submitting...";
    try {
      let res;
      if (state.ingestMode === "upload") {
        const file = $("audioFileInput").files[0];
        if (!file) throw new Error("Please select an audio file.");
        const fd = new FormData();
        fd.append("file", file);
        fd.append("title", $("newTitleInput").value.trim());
        fd.append("backend", $("newBackend").value);
        fd.append("transcribe_source", $("newTranscribeSource").value);
        fd.append("difficulty", $("newDifficulty").value);
        fd.append("tags", $("newTags").value.trim());
        res = await api("/api/songs/upload", { method: "POST", body: fd });
      } else {
        const url = $("ytUrlInput").value.trim();
        if (!url) throw new Error("Please enter a YouTube URL.");
        const tags = $("newTags").value.split(",").map((t) => t.trim()).filter(Boolean);
        res = await api("/api/songs/youtube", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            url,
            title: $("newTitleInput").value.trim() || null,
            backend: $("newBackend").value,
            transcribe_source: $("newTranscribeSource").value,
            difficulty: $("newDifficulty").value,
            tags,
          }),
        });
      }
      closeAdd();
      $("addSongForm").reset();
      showToast(res.cached ? "Loaded instantly from SQLite cache!" : "Processing started...");
      await loadLibrary();
      await selectSong(res.song.id);
    } catch (err) {
      showToast(`Error: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "Process Song";
    }
  };

  // Song header controls
  $("btnFavSong").onclick = async () => {
    if (!state.currentSong) return;
    const res = await api(`/api/songs/${state.currentSong.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ favorite: !state.currentSong.favorite }),
    });
    state.currentSong = res.song;
    renderSongHeader(res.song, null);
    await loadLibrary();
  };

  $("btnSaveMeta").onclick = async () => {
    if (!state.currentSong) return;
    const tags = $("editTagsInput").value.split(",").map((t) => t.trim()).filter(Boolean);
    const res = await api(`/api/songs/${state.currentSong.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ difficulty: $("selDifficulty").value, tags }),
    });
    state.currentSong = res.song;
    showToast("Song info saved.");
    await loadLibrary();
  };

  $("btnSavePracticeNotes").onclick = async () => {
    if (!state.currentSong) return;
    await api(`/api/songs/${state.currentSong.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ practice_notes: $("practiceNotes").value }),
    });
    showToast("Practice notes saved.");
  };

  $("btnReprocessColab").onclick = async () => {
    if (!state.currentSong) return;
    const res = await api(`/api/songs/${state.currentSong.id}/reprocess`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        backend: "colab",
        transcribe_source: state.currentSong.transcribe_source || "vocals",
      }),
    });
    showToast("Reprocessing cached FLAC on Colab T4 GPU...");
    renderSongHeader(res.song, res.job);
    startJobPolling(res.job.id);
  };

  $("btnDeleteSong").onclick = async () => {
    if (!state.currentSong) return;
    if (!confirm(`Delete "${state.currentSong.title}" and its cached files?`)) return;
    await api(`/api/songs/${state.currentSong.id}`, { method: "DELETE" });
    state.currentSong = null;
    $("songWorkspace").classList.add("hidden");
    $("welcomePanel").classList.remove("hidden");
    showToast("Song deleted.");
    await loadLibrary();
  };

  // Stems & playback
  document.querySelectorAll("#stemTabs .tab").forEach((tab) => {
    tab.onclick = () => loadStemAudio(tab.dataset.stem, true);
  });

  $("btnPlayPause").onclick = () => {
    const audioEl = $("audioEl");
    if (audioEl.paused) {
      audioEl.currentTime = state.appliedStartSec;
      audioEl.play().catch(() => {});
    } else {
      audioEl.pause();
    }
  };

  $("speedSlider").oninput = () => {
    const val = Number($("speedSlider").value);
    $("speedVal").textContent = `${val.toFixed(2)}x`;
    const audioEl = $("audioEl");
    audioEl.preservesPitch = true;
    audioEl.playbackRate = val;
  };

  $("zoomSlider").oninput = () => setWaveformZoom($("zoomSlider").value);
  $("btnZoomIn").onclick = () => setWaveformZoom((state.zoomPxPerSec || 20) + 30);
  $("btnZoomOut").onclick = () => setWaveformZoom(state.zoomPxPerSec - 30);
  $("selZoomFit").onchange = () => {
    $("selZoomFit").blur();
    applyZoomFitPreset($("selZoomFit").value);
  };
  if ($("pianoSpeedSelect")) {
    $("pianoSpeedSelect").onchange = () => $("pianoSpeedSelect").blur();
  }

  $("btnFullRange").onclick = () => {
    if (!state.currentSong) return;
    $("startSec").value = "0";
    $("endSec").value = String(Number(state.currentSong.duration_sec || 30).toFixed(1));
    applyCurrentRange();
  };

  $("btnApplySlice").onclick = () => {
    applyCurrentRange();
    showToast(`Applied range ${fmtSec(state.appliedStartSec)} – ${fmtSec(state.appliedEndSec)}`);
  };

  $("btnSaveSection").onclick = async () => {
    if (!state.currentSong) return;
    const label = $("sectionLabel").value.trim() || `Section ${state.sections.length + 1}`;
    const start_sec = state.appliedStartSec;
    const end_sec = state.appliedEndSec;
    try {
      const res = await api(`/api/songs/${state.currentSong.id}/sections`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label, start_sec, end_sec }),
      });
      state.sections.push(res.section);
      $("sectionLabel").value = "";
      renderSections();
      showToast(`Saved section "${label}"`);
    } catch (err) {
      showToast(err.message);
    }
  };

  $("btnExportClip").onclick = async () => {
    if (!state.currentSong) return;
    const start_sec = state.appliedStartSec;
    const end_sec = state.appliedEndSec;
    const fmt = $("clipFmt").value;
    const speed = Number($("speedSlider").value || 1.0);
    showToast("Exporting trimmed clip...");
    try {
      const res = await api(`/api/songs/${state.currentSong.id}/export-clip`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          stem: state.stem,
          start_sec,
          end_sec,
          fmt,
          speed,
          transpose_semitones: state.transpose,
        }),
      });
      const blob = await res.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${state.currentSong.title}_${state.stem}_${Math.round(start_sec)}s-${Math.round(end_sec)}s.${fmt}`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (err) {
      showToast(`Clip export failed: ${err.message}`);
    }
  };

  // Notation controls
  document.querySelectorAll("#notationTabs .tab").forEach((tab) => {
    tab.onclick = () => {
      state.notationMode = tab.dataset.mode;
      document.querySelectorAll("#notationTabs .tab").forEach((t) => t.classList.toggle("active", t === tab));
      refreshNotes();
    };
  });

  const setTranspose = (val) => {
    state.transpose = Math.max(-24, Math.min(24, val));
    $("transposeVal").textContent = `${state.transpose >= 0 ? "+" : ""}${state.transpose} st`;
    syncTargetNoteSelect();
    refreshNotes();
  };
  $("btnOctDown").onclick = () => setTranspose(state.transpose - 12);
  $("btnTransDown").onclick = () => setTranspose(state.transpose - 1);
  $("btnTransUp").onclick = () => setTranspose(state.transpose + 1);
  $("btnOctUp").onclick = () => setTranspose(state.transpose + 12);
  $("selTargetNote").onchange = () => {
    $("selTargetNote").blur();
    setTranspose(Number($("selTargetNote").value || 0));
  };
  $("btnTransReset").onclick = () => setTranspose(0);
  $("minDurMs").onchange = () => refreshNotes();
  $("chkMono").onchange = () => refreshNotes();

  $("btnSaveSnippet").onclick = async () => {
    if (!state.currentSong) return;
    const start_sec = state.appliedStartSec;
    const end_sec = state.appliedEndSec;
    const title = prompt("Name this note sheet:", `Range ${fmtSec(start_sec)}–${fmtSec(end_sec)}`);
    if (!title) return;
    try {
      const res = await api(`/api/songs/${state.currentSong.id}/snippets`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title,
          start_sec,
          end_sec,
          transpose_semitones: state.transpose,
          notation_mode: state.notationMode,
          notes_text: state.printableText,
          custom_notes: $("practiceNotes").value,
        }),
      });
      state.snippets.unshift(res.snippet);
      renderSongSnippets();
      showToast("Note sheet saved to SQLite!");
    } catch (err) {
      showToast(err.message);
    }
  };

  $("btnPrintCurrent").onclick = () => {
    if (!state.currentSong) return;
    printPages([
      {
        song_title: state.currentSong.title,
        title: `Selected Range (${state.notationMode})`,
        start_sec: state.appliedStartSec,
        end_sec: state.appliedEndSec,
        musical_key: state.currentSong.musical_key,
        bpm: state.currentSong.bpm,
        transpose_semitones: state.transpose,
        notes_text: state.printableText,
        custom_notes: $("practiceNotes").value,
      },
    ]);
  };

  // Songbook modal
  $("btnOpenSongbook").onclick = openSongbookModal;
  const closeSb = () => $("songbookModal").classList.add("hidden");
  $("btnCloseSongbook").onclick = closeSb;
  $("btnCancelSongbook").onclick = closeSb;
  $("btnPrintSongbook").onclick = () => {
    const list = $("songbookChecklist");
    const all = list._allSnippets || [];
    const checkedIds = new Set(
      Array.from(list.querySelectorAll("input:checked")).map((el) => el.dataset.snipId)
    );
    const selected = all.filter((s) => checkedIds.has(s.id));
    if (!selected.length) {
      showToast("Select at least one note sheet to print.");
      return;
    }
    closeSb();
    printPages(selected, true);
  };
}

async function bootAuthenticatedApp() {
  if (!appBooted) {
    appBooted = true;
    populateTargetNoteSelect();
    await loadSettings();
    renderCTS1TonePanel();
    buildVirtualPiano(state.settings.keyboard_layout);
    setupAudioListeners();
    bindEvents();
  } else {
    await loadSettings();
  }
  await Promise.all([refreshColabStatus(), loadLibrary()]);
}

function bindAuthEvents() {
  const form = $("authForm");
  if (form) {
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const pwd = $("authPassword").value;
      const btn = $("btnAuthSubmit");
      const errEl = $("authError");
      btn.disabled = true;
      errEl.classList.add("hidden");
      try {
        const res = await api("/api/auth/sign-in", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: pwd }),
        });
        setAuthToken(res.access_token);
        hideAuthOverlay();
        $("btnSignOut")?.classList.remove("hidden");
        await bootAuthenticatedApp();
      } catch (err) {
        errEl.textContent = err.message || "Sign-in failed";
        errEl.classList.remove("hidden");
        $("authPassword").select();
      } finally {
        btn.disabled = false;
      }
    });
  }

  const signOutBtn = $("btnSignOut");
  if (signOutBtn) {
    signOutBtn.addEventListener("click", async () => {
      try {
        await api("/api/auth/sign-out", { method: "POST" });
      } catch {}
      setAuthToken("");
      state.songs = [];
      state.currentSong = null;
      showAuthOverlay("", true);
    });
  }
}

async function init() {
  bindAuthEvents();
  try {
    const status = await api("/api/auth/status");
    authEnforced = Boolean(status.auth_enforced);
    if (authEnforced) {
      $("btnSignOut")?.classList.remove("hidden");
    }
    if (authEnforced && !status.authenticated) {
      showAuthOverlay("", Boolean(status.owner_provisioned));
      return;
    }
  } catch (err) {
    console.warn("Auth status check failed:", err);
  }
  await bootAuthenticatedApp();
}

init();
