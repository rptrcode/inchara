/**
 * Casio CT-S1–inspired Offline Web Audio Multi-Instrument Synth (Option 1)
 *
 * 7 Tone Categories × 4 Variations (Standard, Advanced, Modern, Vintage) = 28 voices,
 * including German Concert Grand, Honky-Tonk, E. Pianos, Organs, Strings, Brass,
 * Synths, and Classic Casio Retro (VL-1, CZ-101, VZ-1, Casiotone 201),
 * plus Dual-Tone Layering and Offline Stereo Convolution Reverb.
 */

export const TONE_CATEGORIES = [
  { id: "piano", label: "Piano" },
  { id: "epiano", label: "E. Piano" },
  { id: "organ", label: "Organ" },
  { id: "strings", label: "Strings" },
  { id: "brass", label: "Brass" },
  { id: "synth", label: "Synth" },
  { id: "casio_retro", label: "Casio Retro" },
];

export const TONE_VARIATIONS = [
  { id: "standard", label: "Standard" },
  { id: "advanced", label: "Advanced" },
  { id: "modern", label: "Modern" },
  { id: "vintage", label: "Vintage" },
];

export const LAYER_OPTIONS = [
  { id: "off", label: "Layer: Off" },
  { id: "strings:standard", label: "Layer: Warm Strings" },
  { id: "strings:advanced", label: "Layer: Slow Lush Pad" },
  { id: "organ:advanced", label: "Layer: Church Organ" },
  { id: "epiano:modern", label: "Layer: FM Digital EP" },
  { id: "synth:advanced", label: "Layer: Bell Pad" },
];

export const REVERB_OPTIONS = [
  { id: "off", label: "Reverb: Off" },
  { id: "room", label: "Reverb: Room" },
  { id: "hall", label: "Reverb: Hall" },
];

export const INSTRUMENT_PRESETS = [
  {
    id: "flute",
    label: "Flute / Indian Bansuri",
    category: "organ",
    variation: "standard",
    layer: "off",
    reverb: "hall",
    transpose: 12,
    previewMidi: 72,
  },
  {
    id: "sitar",
    label: "Sitar / Veena",
    category: "casio_retro",
    variation: "modern",
    layer: "off",
    reverb: "hall",
    transpose: 0,
    previewMidi: 60,
  },
  {
    id: "harmonium",
    label: "Harmonium",
    category: "organ",
    variation: "vintage",
    layer: "off",
    reverb: "room",
    transpose: 0,
    previewMidi: 60,
  },
  {
    id: "santoor",
    label: "Santoor / Jal Tarang",
    category: "synth",
    variation: "advanced",
    layer: "epiano:modern",
    reverb: "hall",
    transpose: 12,
    previewMidi: 72,
  },
  {
    id: "violin",
    label: "Violin / Film Strings",
    category: "strings",
    variation: "standard",
    layer: "strings:advanced",
    reverb: "hall",
    transpose: 12,
    previewMidi: 72,
  },
  {
    id: "shehnai",
    label: "Shehnai / Nadaswaram",
    category: "brass",
    variation: "advanced",
    layer: "off",
    reverb: "hall",
    transpose: 12,
    previewMidi: 72,
  },
  {
    id: "tanpura",
    label: "Tanpura Drone Pad",
    category: "strings",
    variation: "advanced",
    layer: "organ:advanced",
    reverb: "hall",
    transpose: -12,
    previewMidi: 48,
  },
  {
    id: "film_ballad",
    label: "Film Piano + Strings Ballad",
    category: "piano",
    variation: "standard",
    layer: "strings:standard",
    reverb: "hall",
    transpose: 0,
    previewMidi: 60,
  },
];

export const TONE_CATALOG = {
  piano: {
    standard: {
      name: "German Concert Grand",
      gmProgram: 0,
      attack: 0.006,
      decay: 0.22,
      sustain: 0.36,
      release: 0.45,
      cutoffStart: 5600,
      cutoffEnd: 1100,
      harmonics: [
        { mult: 1.0, type: "triangle", amp: 1.0, detune: 0 },
        { mult: 2.0, type: "sine", amp: 0.42, detune: 1.5 },
        { mult: 3.0, type: "sine", amp: 0.16, detune: -1.5 },
        { mult: 4.0, type: "sine", amp: 0.08, detune: 0 },
      ],
    },
    advanced: {
      name: "Mellow Grand Piano",
      gmProgram: 0,
      attack: 0.012,
      decay: 0.28,
      sustain: 0.32,
      release: 0.55,
      cutoffStart: 2600,
      cutoffEnd: 700,
      harmonics: [
        { mult: 1.0, type: "sine", amp: 1.0, detune: 0 },
        { mult: 1.0, type: "triangle", amp: 0.45, detune: 2.0 },
        { mult: 2.0, type: "sine", amp: 0.25, detune: 0 },
        { mult: 3.0, type: "sine", amp: 0.08, detune: 0 },
      ],
    },
    modern: {
      name: "Bright Pop Piano",
      gmProgram: 1,
      attack: 0.004,
      decay: 0.18,
      sustain: 0.40,
      release: 0.35,
      cutoffStart: 7800,
      cutoffEnd: 2200,
      harmonics: [
        { mult: 1.0, type: "triangle", amp: 0.9, detune: 0 },
        { mult: 2.0, type: "triangle", amp: 0.50, detune: 2 },
        { mult: 3.0, type: "sine", amp: 0.28, detune: -2 },
        { mult: 5.0, type: "sine", amp: 0.12, detune: 0 },
      ],
    },
    vintage: {
      name: "Honky-Tonk Piano",
      gmProgram: 3,
      attack: 0.005,
      decay: 0.18,
      sustain: 0.34,
      release: 0.30,
      cutoffStart: 6200,
      cutoffEnd: 1600,
      // Classic detuned double-string chorus for Honky-Tonk character
      harmonics: [
        { mult: 1.0, type: "triangle", amp: 0.75, detune: -11 },
        { mult: 1.0, type: "triangle", amp: 0.75, detune: +11 },
        { mult: 2.0, type: "sawtooth", amp: 0.24, detune: -14 },
        { mult: 2.0, type: "sine", amp: 0.28, detune: +12 },
        { mult: 3.0, type: "sine", amp: 0.15, detune: 0 },
      ],
    },
  },

  epiano: {
    standard: {
      name: "Stage Tine E. Piano",
      gmProgram: 4,
      attack: 0.007,
      decay: 0.30,
      sustain: 0.42,
      release: 0.45,
      cutoffStart: 4200,
      cutoffEnd: 950,
      fm: { ratio: 7.0, index: 0.55, decay: 0.08 },
      harmonics: [
        { mult: 1.0, type: "sine", amp: 1.0, detune: 0 },
        { mult: 2.0, type: "sine", amp: 0.22, detune: 1 },
        { mult: 3.0, type: "sine", amp: 0.09, detune: -1 },
      ],
    },
    advanced: {
      name: "Wurlitzer Reed EP",
      gmProgram: 4,
      attack: 0.006,
      decay: 0.24,
      sustain: 0.38,
      release: 0.30,
      cutoffStart: 3600,
      cutoffEnd: 1200,
      tremoloHz: 5.2,
      tremoloDepth: 0.18,
      harmonics: [
        { mult: 1.0, type: "triangle", amp: 0.95, detune: 0 },
        { mult: 2.0, type: "square", amp: 0.16, detune: 0 },
        { mult: 3.0, type: "sine", amp: 0.18, detune: 0 },
      ],
    },
    modern: {
      name: "FM Digital E. Piano",
      gmProgram: 5,
      attack: 0.004,
      decay: 0.28,
      sustain: 0.35,
      release: 0.50,
      cutoffStart: 7500,
      cutoffEnd: 1900,
      fm: { ratio: 14.0, index: 1.1, decay: 0.14 },
      harmonics: [
        { mult: 1.0, type: "sine", amp: 1.0, detune: -3 },
        { mult: 1.0, type: "sine", amp: 0.55, detune: +3 },
        { mult: 2.0, type: "sine", amp: 0.18, detune: 0 },
      ],
    },
    vintage: {
      name: "60s Tremolo E. Piano",
      gmProgram: 4,
      attack: 0.009,
      decay: 0.32,
      sustain: 0.45,
      release: 0.45,
      cutoffStart: 2900,
      cutoffEnd: 850,
      tremoloHz: 6.2,
      tremoloDepth: 0.34,
      harmonics: [
        { mult: 1.0, type: "sine", amp: 1.0, detune: 0 },
        { mult: 2.0, type: "triangle", amp: 0.28, detune: 2 },
        { mult: 4.0, type: "sine", amp: 0.08, detune: 0 },
      ],
    },
  },

  organ: {
    standard: {
      name: "Jazz Drawbar Organ",
      gmProgram: 16,
      attack: 0.012,
      decay: 0.05,
      sustain: 0.88,
      release: 0.12,
      cutoffStart: 4200,
      cutoffEnd: 3800,
      tremoloHz: 5.8,
      tremoloDepth: 0.12,
      harmonics: [
        { mult: 0.5, type: "sine", amp: 0.45, detune: 0 },
        { mult: 1.0, type: "sine", amp: 0.85, detune: 0 },
        { mult: 2.0, type: "sine", amp: 0.55, detune: 0 },
        { mult: 3.0, type: "sine", amp: 0.38, detune: 0 },
        { mult: 4.0, type: "sine", amp: 0.22, detune: 0 },
      ],
    },
    advanced: {
      name: "Church Pipe Organ",
      gmProgram: 19,
      attack: 0.035,
      decay: 0.08,
      sustain: 0.92,
      release: 0.45,
      cutoffStart: 5000,
      cutoffEnd: 4200,
      harmonics: [
        { mult: 0.5, type: "triangle", amp: 0.50, detune: -2 },
        { mult: 1.0, type: "sawtooth", amp: 0.42, detune: 0 },
        { mult: 2.0, type: "triangle", amp: 0.48, detune: +3 },
        { mult: 4.0, type: "sine", amp: 0.30, detune: -3 },
        { mult: 6.0, type: "sine", amp: 0.15, detune: 0 },
      ],
    },
    modern: {
      name: "Rock Rotary Organ",
      gmProgram: 18,
      attack: 0.008,
      decay: 0.05,
      sustain: 0.90,
      release: 0.14,
      cutoffStart: 6200,
      cutoffEnd: 4800,
      tremoloHz: 7.4,
      tremoloDepth: 0.22,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.60, detune: -4 },
        { mult: 1.0, type: "square", amp: 0.35, detune: +4 },
        { mult: 2.0, type: "triangle", amp: 0.45, detune: 0 },
        { mult: 3.0, type: "sine", amp: 0.35, detune: 0 },
      ],
    },
    vintage: {
      name: "60s Combo Organ",
      gmProgram: 17,
      attack: 0.006,
      decay: 0.04,
      sustain: 0.86,
      release: 0.09,
      cutoffStart: 5400,
      cutoffEnd: 4600,
      tremoloHz: 6.0,
      tremoloDepth: 0.16,
      harmonics: [
        { mult: 1.0, type: "square", amp: 0.48, detune: 0 },
        { mult: 2.0, type: "square", amp: 0.32, detune: 3 },
        { mult: 4.0, type: "triangle", amp: 0.22, detune: -3 },
      ],
    },
  },

  strings: {
    standard: {
      name: "Warm Ensemble Strings",
      gmProgram: 48,
      attack: 0.14,
      decay: 0.20,
      sustain: 0.80,
      release: 0.55,
      cutoffStart: 2800,
      cutoffEnd: 2200,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.48, detune: -9 },
        { mult: 1.0, type: "sawtooth", amp: 0.48, detune: +9 },
        { mult: 2.0, type: "triangle", amp: 0.28, detune: +4 },
      ],
    },
    advanced: {
      name: "Slow Lush String Pad",
      gmProgram: 49,
      attack: 0.26,
      decay: 0.25,
      sustain: 0.85,
      release: 0.85,
      cutoffStart: 1900,
      cutoffEnd: 1500,
      harmonics: [
        { mult: 0.5, type: "triangle", amp: 0.35, detune: -5 },
        { mult: 1.0, type: "sawtooth", amp: 0.42, detune: -12 },
        { mult: 1.0, type: "sawtooth", amp: 0.42, detune: +12 },
        { mult: 2.0, type: "sine", amp: 0.20, detune: 0 },
      ],
    },
    modern: {
      name: "Bright Staccato Strings",
      gmProgram: 48,
      attack: 0.035,
      decay: 0.18,
      sustain: 0.55,
      release: 0.25,
      cutoffStart: 4600,
      cutoffEnd: 2400,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.55, detune: -6 },
        { mult: 1.0, type: "sawtooth", amp: 0.55, detune: +6 },
        { mult: 2.0, type: "sawtooth", amp: 0.22, detune: 0 },
      ],
    },
    vintage: {
      name: "Vintage Tape Strings",
      gmProgram: 50,
      attack: 0.11,
      decay: 0.18,
      sustain: 0.78,
      release: 0.48,
      cutoffStart: 2200,
      cutoffEnd: 1700,
      tremoloHz: 4.6,
      tremoloDepth: 0.10,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.45, detune: -14 },
        { mult: 1.0, type: "square", amp: 0.22, detune: +10 },
        { mult: 2.0, type: "triangle", amp: 0.26, detune: -6 },
      ],
    },
  },

  brass: {
    standard: {
      name: "Orchestral Brass Section",
      gmProgram: 61,
      attack: 0.065,
      decay: 0.18,
      sustain: 0.78,
      release: 0.22,
      cutoffStart: 600,
      cutoffPeak: 3800,
      cutoffEnd: 2100,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.65, detune: -7 },
        { mult: 1.0, type: "sawtooth", amp: 0.65, detune: +7 },
        { mult: 2.0, type: "triangle", amp: 0.25, detune: 0 },
      ],
    },
    advanced: {
      name: "Solo Concert Trumpet",
      gmProgram: 56,
      attack: 0.045,
      decay: 0.14,
      sustain: 0.80,
      release: 0.18,
      cutoffStart: 800,
      cutoffPeak: 4600,
      cutoffEnd: 2800,
      tremoloHz: 5.5,
      tremoloDepth: 0.08,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.85, detune: 0 },
        { mult: 2.0, type: "triangle", amp: 0.35, detune: 1.5 },
        { mult: 3.0, type: "sine", amp: 0.18, detune: 0 },
      ],
    },
    modern: {
      name: "Pop Synth Brass",
      gmProgram: 62,
      attack: 0.025,
      decay: 0.16,
      sustain: 0.72,
      release: 0.22,
      cutoffStart: 1200,
      cutoffPeak: 5800,
      cutoffEnd: 2400,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.65, detune: -11 },
        { mult: 1.0, type: "sawtooth", amp: 0.65, detune: +11 },
        { mult: 0.5, type: "square", amp: 0.22, detune: 0 },
      ],
    },
    vintage: {
      name: "80s Analog Brass",
      gmProgram: 63,
      attack: 0.085,
      decay: 0.22,
      sustain: 0.74,
      release: 0.30,
      cutoffStart: 500,
      cutoffPeak: 3200,
      cutoffEnd: 1500,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.60, detune: -13 },
        { mult: 1.0, type: "sawtooth", amp: 0.60, detune: +13 },
        { mult: 1.0, type: "triangle", amp: 0.35, detune: 0 },
      ],
    },
  },

  synth: {
    standard: {
      name: "Warm Analog Lead",
      gmProgram: 81,
      attack: 0.012,
      decay: 0.18,
      sustain: 0.74,
      release: 0.25,
      cutoffStart: 4200,
      cutoffEnd: 1800,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.65, detune: -5 },
        { mult: 1.0, type: "triangle", amp: 0.55, detune: +5 },
        { mult: 0.5, type: "sine", amp: 0.25, detune: 0 },
      ],
    },
    advanced: {
      name: "Dreamy Bell Pad",
      gmProgram: 88,
      attack: 0.06,
      decay: 0.35,
      sustain: 0.62,
      release: 0.75,
      cutoffStart: 6200,
      cutoffEnd: 1900,
      fm: { ratio: 3.5, index: 0.9, decay: 0.22 },
      harmonics: [
        { mult: 1.0, type: "sine", amp: 0.85, detune: -4 },
        { mult: 1.0, type: "triangle", amp: 0.45, detune: +4 },
        { mult: 2.0, type: "sine", amp: 0.28, detune: 0 },
      ],
    },
    modern: {
      name: "SuperSaw Modern Lead",
      gmProgram: 81,
      attack: 0.008,
      decay: 0.14,
      sustain: 0.78,
      release: 0.28,
      cutoffStart: 7200,
      cutoffEnd: 3400,
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.46, detune: -16 },
        { mult: 1.0, type: "sawtooth", amp: 0.52, detune: 0 },
        { mult: 1.0, type: "sawtooth", amp: 0.46, detune: +16 },
        { mult: 2.0, type: "sawtooth", amp: 0.20, detune: +8 },
      ],
    },
    vintage: {
      name: "Retro Square Synth",
      gmProgram: 80,
      attack: 0.006,
      decay: 0.16,
      sustain: 0.68,
      release: 0.18,
      cutoffStart: 3800,
      cutoffEnd: 1600,
      harmonics: [
        { mult: 1.0, type: "square", amp: 0.65, detune: -3 },
        { mult: 1.0, type: "square", amp: 0.35, detune: +3 },
        { mult: 0.5, type: "triangle", amp: 0.30, detune: 0 },
      ],
    },
  },

  casio_retro: {
    standard: {
      name: "Casio VL-1 (Classic Tone)",
      gmProgram: 80,
      attack: 0.005,
      decay: 0.12,
      sustain: 0.62,
      release: 0.12,
      cutoffStart: 3600,
      cutoffEnd: 2800,
      // Iconic lo-fi miniature calculator-synth square/pulse timbre
      harmonics: [
        { mult: 1.0, type: "square", amp: 0.68, detune: 0 },
        { mult: 2.0, type: "square", amp: 0.20, detune: 0 },
      ],
    },
    advanced: {
      name: "Casio CZ-101 (Phase Distortion)",
      gmProgram: 81,
      attack: 0.010,
      decay: 0.24,
      sustain: 0.58,
      release: 0.32,
      cutoffStart: 6400,
      cutoffEnd: 1500,
      // Crisp resonant CZ-series phase-distortion inspired character
      fm: { ratio: 2.0, index: 1.35, decay: 0.20 },
      harmonics: [
        { mult: 1.0, type: "sawtooth", amp: 0.62, detune: -6 },
        { mult: 1.0, type: "triangle", amp: 0.58, detune: +6 },
        { mult: 3.0, type: "sine", amp: 0.18, detune: 0 },
      ],
    },
    modern: {
      name: "Casio VZ-1 (Interactive PD/FM)",
      gmProgram: 5,
      attack: 0.006,
      decay: 0.26,
      sustain: 0.48,
      release: 0.44,
      cutoffStart: 7800,
      cutoffEnd: 2000,
      fm: { ratio: 5.0, index: 1.45, decay: 0.18 },
      harmonics: [
        { mult: 1.0, type: "sine", amp: 0.85, detune: -4 },
        { mult: 2.0, type: "triangle", amp: 0.36, detune: +4 },
        { mult: 4.0, type: "sine", amp: 0.14, detune: 0 },
      ],
    },
    vintage: {
      name: "Casiotone 201 (1980 Classic)",
      gmProgram: 16,
      attack: 0.010,
      decay: 0.18,
      sustain: 0.72,
      release: 0.26,
      cutoffStart: 3100,
      cutoffEnd: 1700,
      tremoloHz: 5.0,
      tremoloDepth: 0.10,
      // Warm consonant-vowel inspired vintage Casiotone 201 voice
      harmonics: [
        { mult: 1.0, type: "triangle", amp: 0.82, detune: 0 },
        { mult: 2.0, type: "sine", amp: 0.42, detune: 2 },
        { mult: 3.0, type: "square", amp: 0.12, detune: -2 },
        { mult: 4.0, type: "sine", amp: 0.14, detune: 0 },
      ],
    },
  },
};

export function getTonePatch(category = "piano", variation = "standard") {
  const cat = TONE_CATALOG[category] || TONE_CATALOG.piano;
  return cat[variation] || cat.standard;
}

class CTS1SynthEngine {
  constructor() {
    this.ctx = null;
    this.reverbConvolver = null;
    this.reverbSend = null;
    this.dryGain = null;
    this.currentReverb = "room";
  }

  _ensureContext() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      this.ctx = new AC();
      this.dryGain = this.ctx.createGain();
      this.dryGain.gain.value = 1.0;
      this.dryGain.connect(this.ctx.destination);

      this.reverbSend = this.ctx.createGain();
      this.reverbSend.gain.value = 0.22;
      this.reverbConvolver = this.ctx.createConvolver();
      this.reverbConvolver.buffer = this._buildImpulseResponse(1.4, 2.6);
      this.reverbSend.connect(this.reverbConvolver);
      this.reverbConvolver.connect(this.ctx.destination);
    }
    if (this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  _buildImpulseResponse(durationSec, decayPower) {
    const sr = this.ctx.sampleRate;
    const len = Math.floor(sr * durationSec);
    const buf = this.ctx.createBuffer(2, len, sr);
    for (let ch = 0; ch < 2; ch++) {
      const data = buf.getChannelData(ch);
      for (let i = 0; i < len; i++) {
        const env = Math.pow(1 - i / len, decayPower);
        data[i] = (Math.random() * 2 - 1) * env * 0.55;
      }
    }
    return buf;
  }

  setReverb(mode = "room") {
    this.currentReverb = mode;
    if (!this.ctx || !this.reverbSend || !this.reverbConvolver) return;
    if (mode === "off") {
      this.reverbSend.gain.value = 0.0;
    } else if (mode === "hall") {
      this.reverbConvolver.buffer = this._buildImpulseResponse(2.5, 2.0);
      this.reverbSend.gain.value = 0.36;
    } else {
      this.reverbConvolver.buffer = this._buildImpulseResponse(1.2, 2.8);
      this.reverbSend.gain.value = 0.20;
    }
  }

  _triggerVoice(ctx, patch, midi, durationSec, velocity, volumeScale = 1.0) {
    const now = ctx.currentTime;
    const freq = 440 * Math.pow(2, (Number(midi) - 69) / 12);
    const dur = Math.max(0.18, Math.min(3.0, Number(durationSec) || 0.75));
    const peakGain = Math.max(0.10, Math.min(1.0, velocity / 127)) * 0.22 * volumeScale;

    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    const startCut = Math.min(10000, Math.max(300, patch.cutoffStart || 4500));
    const endCut = Math.min(10000, Math.max(250, patch.cutoffEnd || 1200));
    filter.frequency.setValueAtTime(startCut, now);
    if (patch.cutoffPeak) {
      filter.frequency.linearRampToValueAtTime(
        Math.min(10000, patch.cutoffPeak),
        now + Math.min(patch.attack + 0.06, dur * 0.4)
      );
      filter.frequency.exponentialRampToValueAtTime(endCut, now + dur);
    } else {
      filter.frequency.exponentialRampToValueAtTime(endCut, now + dur);
    }

    const env = ctx.createGain();
    const atk = Math.min(patch.attack || 0.008, dur * 0.45);
    const dec = Math.min(patch.decay || 0.2, dur * 0.5);
    const sus = Math.max(0.05, Math.min(1.0, patch.sustain ?? 0.4));
    const rel = Math.min(patch.release || 0.35, 1.2);
    const totalStop = dur + rel;

    env.gain.setValueAtTime(0.0001, now);
    env.gain.linearRampToValueAtTime(peakGain, now + atk);
    env.gain.exponentialRampToValueAtTime(Math.max(0.0002, peakGain * sus), now + atk + dec);
    env.gain.setValueAtTime(Math.max(0.0002, peakGain * sus), now + dur);
    env.gain.exponentialRampToValueAtTime(0.0001, now + totalStop);

    filter.connect(env);

    // Optional tremolo / rotary LFO
    let outNode = env;
    if (patch.tremoloHz && patch.tremoloDepth) {
      const tremGain = ctx.createGain();
      tremGain.gain.setValueAtTime(1.0 - patch.tremoloDepth * 0.5, now);
      const lfo = ctx.createOscillator();
      const lfoDepth = ctx.createGain();
      lfo.frequency.setValueAtTime(patch.tremoloHz, now);
      lfoDepth.gain.setValueAtTime(patch.tremoloDepth * 0.5, now);
      lfo.connect(lfoDepth);
      lfoDepth.connect(tremGain.gain);
      env.connect(tremGain);
      lfo.start(now);
      lfo.stop(now + totalStop + 0.05);
      outNode = tremGain;
    }

    outNode.connect(this.dryGain);
    if (this.currentReverb !== "off" && this.reverbSend) {
      outNode.connect(this.reverbSend);
    }

    // Optional FM modulator (for Rhodes tine, FM EP, CZ-101, VZ-1, Bell Pad)
    let fmModGain = null;
    if (patch.fm) {
      const modOsc = ctx.createOscillator();
      fmModGain = ctx.createGain();
      modOsc.type = "sine";
      modOsc.frequency.setValueAtTime(freq * patch.fm.ratio, now);
      const maxDev = freq * patch.fm.index;
      fmModGain.gain.setValueAtTime(maxDev, now);
      fmModGain.gain.exponentialRampToValueAtTime(0.5, now + Math.max(0.05, patch.fm.decay || 0.15));
      modOsc.connect(fmModGain);
      modOsc.start(now);
      modOsc.stop(now + totalStop + 0.05);
    }

    const harmonics = patch.harmonics || [{ mult: 1.0, type: "triangle", amp: 1.0, detune: 0 }];
    for (let idx = 0; idx < harmonics.length; idx++) {
      const h = harmonics[idx];
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = h.type || "sine";
      osc.frequency.setValueAtTime(freq * (h.mult || 1.0), now);
      if (h.detune) osc.detune.setValueAtTime(h.detune, now);
      if (idx === 0 && fmModGain) {
        fmModGain.connect(osc.frequency);
      }
      g.gain.setValueAtTime(h.amp ?? 0.5, now);
      osc.connect(g);
      g.connect(filter);
      osc.start(now);
      osc.stop(now + totalStop + 0.05);
    }
  }

  playNote(midi, durationSec = 0.75, velocity = 95, options = {}) {
    const ctx = this._ensureContext();
    if (!ctx) return;

    const category = options.category || "piano";
    const variation = options.variation || "standard";
    const layer = options.layer || "off";
    const reverb = options.reverb || this.currentReverb || "room";
    if (reverb !== this.currentReverb) {
      this.setReverb(reverb);
    }

    const trigger = () => {
      const primaryPatch = getTonePatch(category, variation);
      this._triggerVoice(ctx, primaryPatch, midi, durationSec, velocity, 1.0);

      if (layer && layer !== "off" && layer.includes(":")) {
        const [lCat, lVar] = layer.split(":");
        const layerPatch = getTonePatch(lCat, lVar);
        this._triggerVoice(ctx, layerPatch, midi, durationSec, velocity, 0.45);
      }
    };

    if (ctx.state === "suspended") {
      ctx.resume().then(trigger).catch(trigger);
    } else {
      trigger();
    }
  }
}

export const synthEngine = new CTS1SynthEngine();
