from __future__ import annotations

import math
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import Element, SubElement, ElementTree

import mido

NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MUSICXML_PITCH = [
    ("C", 0),
    ("C", 1),
    ("D", 0),
    ("D", 1),
    ("E", 0),
    ("F", 0),
    ("F", 1),
    ("G", 0),
    ("G", 1),
    ("A", 0),
    ("A", 1),
    ("B", 0),
]

# Indian Sargam (relative to selectable tonic pitch class; lowercase = komal/tivra variants)
SARGAM_NAMES = ["Sa", "re", "Re", "ga", "Ga", "Ma", "ma", "Pa", "dha", "Dha", "ni", "Ni"]

# Krumhansl-Schmuckler major & minor key profiles for simple key estimation
MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def midi_to_note_name(midi_pitch: int) -> str:
    p = max(0, min(127, int(midi_pitch)))
    octave = (p // 12) - 1
    return f"{NOTE_NAMES_SHARP[p % 12]}{octave}"


def midi_to_sargam(midi_pitch: int, tonic_pc: int = 0) -> str:
    p = max(0, min(127, int(midi_pitch)))
    rel = (p - tonic_pc) % 12
    octave = (p // 12) - 1
    base = SARGAM_NAMES[rel]
    # Mark lower/upper octaves relative to middle octave (4)
    if octave < 4:
        return f".{base}"
    if octave > 4:
        return f"{base}'"
    return base


def estimate_key_from_notes(notes: list[dict[str, Any]]) -> str:
    if not notes:
        return "C Major"
    hist = [0.0] * 12
    for n in notes:
        dur = max(0.05, float(n["end_sec"]) - float(n["start_sec"]))
        hist[int(n["midi_pitch"]) % 12] += dur
    total = sum(hist)
    if total <= 0:
        return "C Major"

    best_score = -1e9
    best_label = "C Major"
    for root in range(12):
        maj_score = sum(hist[(root + i) % 12] * MAJOR_PROFILE[i] for i in range(12))
        if maj_score > best_score:
            best_score = maj_score
            best_label = f"{NOTE_NAMES_SHARP[root]} Major"
        min_score = sum(hist[(root + i) % 12] * MINOR_PROFILE[i] for i in range(12))
        if min_score > best_score:
            best_score = min_score
            best_label = f"{NOTE_NAMES_SHARP[root]} Minor"
    return best_label


def parse_midi_file(midi_path: Path) -> tuple[list[dict[str, Any]], float]:
    """Parse a Standard MIDI File (.mid) into absolute-time note dicts and BPM."""
    mid = mido.MidiFile(str(midi_path))
    tempo_us = 500_000  # 120 BPM default
    first_tempo_us: int | None = None

    merged = mido.merge_tracks(mid.tracks)
    current_sec = 0.0
    active: dict[tuple[int, int], list[tuple[float, int]]] = {}
    notes: list[dict[str, Any]] = []

    for msg in merged:
        if msg.time:
            current_sec += mido.tick2second(msg.time, mid.ticks_per_beat, tempo_us)
        if msg.type == "set_tempo":
            tempo_us = msg.tempo
            if first_tempo_us is None:
                first_tempo_us = msg.tempo
        elif msg.type == "note_on" and msg.velocity > 0:
            key = (getattr(msg, "channel", 0), msg.note)
            active.setdefault(key, []).append((current_sec, msg.velocity))
        elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            key = (getattr(msg, "channel", 0), msg.note)
            stack = active.get(key)
            if stack:
                start_sec, vel = stack.pop(0)
                end_sec = max(start_sec + 0.02, current_sec)
                notes.append(
                    {
                        "start_sec": round(start_sec, 4),
                        "end_sec": round(end_sec, 4),
                        "midi_pitch": int(msg.note),
                        "velocity": int(vel),
                        "confidence": round(min(1.0, max(0.2, vel / 127.0)), 3),
                    }
                )

    # Close any hanging notes
    for (_, pitch), stack in active.items():
        for start_sec, vel in stack:
            notes.append(
                {
                    "start_sec": round(start_sec, 4),
                    "end_sec": round(max(start_sec + 0.25, current_sec), 4),
                    "midi_pitch": int(pitch),
                    "velocity": int(vel),
                    "confidence": round(min(1.0, max(0.2, vel / 127.0)), 3),
                }
            )

    notes.sort(key=lambda n: (n["start_sec"], -n["midi_pitch"]))
    bpm = round(mido.tempo2bpm(first_tempo_us or tempo_us), 1)
    return notes, bpm


def write_midi_file(
    notes: list[dict[str, Any]],
    midi_path: Path,
    *,
    bpm: float = 120.0,
    transpose_semitones: int = 0,
    time_offset_sec: float = 0.0,
    program: int = 0,
) -> Path:
    """Write note events to a Standard MIDI File (.mid)."""
    midi_path.parent.mkdir(parents=True, exist_ok=True)
    ticks_per_beat = 480
    tempo_us = int(mido.bpm2tempo(max(30.0, min(260.0, float(bpm)))))

    mid = mido.MidiFile(ticks_per_beat=ticks_per_beat)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=tempo_us, time=0))
    track.append(mido.Message("program_change", program=max(0, min(127, int(program))), time=0))

    events: list[tuple[int, int, str, int, int]] = []
    for n in notes:
        pitch = max(0, min(127, int(n["midi_pitch"]) + int(transpose_semitones)))
        start_s = max(0.0, float(n["start_sec"]) - time_offset_sec)
        end_s = max(start_s + 0.04, float(n["end_sec"]) - time_offset_sec)
        start_tick = int(round(mido.second2tick(start_s, ticks_per_beat, tempo_us)))
        end_tick = max(start_tick + 12, int(round(mido.second2tick(end_s, ticks_per_beat, tempo_us))))
        vel = max(20, min(127, int(n.get("velocity", 90))))
        # Sort note_off (priority 0) before note_on (priority 1) at the same tick
        events.append((start_tick, 1, "note_on", pitch, vel))
        events.append((end_tick, 0, "note_off", pitch, 0))

    events.sort(key=lambda e: (e[0], e[1], e[3]))
    last_tick = 0
    for tick, _, etype, pitch, vel in events:
        delta = max(0, tick - last_tick)
        track.append(mido.Message(etype, note=pitch, velocity=vel, time=delta))
        last_tick = tick

    track.append(mido.MetaMessage("end_of_track", time=0))
    mid.save(str(midi_path))
    return midi_path


def _duration_to_type_and_dots(divs: int, divisions: int = 4) -> tuple[str, bool]:
    """Map MusicXML divisions (4 = quarter note) to a standard note type."""
    mapping = [
        (divisions * 4, "whole", False),
        (divisions * 3, "half", True),
        (divisions * 2, "half", False),
        (int(divisions * 1.5), "quarter", True),
        (divisions, "quarter", False),
        (max(1, int(divisions * 0.75)), "eighth", True),
        (max(1, divisions // 2), "eighth", False),
        (1, "16th", False),
    ]
    for target, ntype, dotted in mapping:
        if divs >= target:
            return ntype, dotted
    return "16th", False


def _split_into_standard_durations(total_divs: int, divisions: int = 4) -> list[int]:
    """Split an arbitrary integer division count into clean MusicXML-valid durations."""
    allowed = [divisions * 4, divisions * 3, divisions * 2, divisions, max(1, divisions // 2), 1]
    parts: list[int] = []
    rem = max(0, int(total_divs))
    while rem > 0:
        picked = 1
        for a in allowed:
            if a <= rem:
                picked = a
                break
        parts.append(picked)
        rem -= picked
    return parts


def write_musicxml_file(
    notes: list[dict[str, Any]],
    xml_path: Path,
    *,
    title: str = "Inchara",
    bpm: float = 120.0,
    transpose_semitones: int = 0,
    time_offset_sec: float = 0.0,
) -> Path:
    """
    Generate a clean, standard MusicXML 4.0 score (.musicxml) readable by
    OpenSheetMusicDisplay (OSMD), MuseScore, Finale, Sibelius, and Dorico.
    """
    xml_path.parent.mkdir(parents=True, exist_ok=True)
    bpm = max(30.0, min(260.0, float(bpm)))
    divisions = 4  # 4 divisions per quarter note -> 16th-note resolution
    measure_divs = divisions * 4  # 4/4 time signature = 16 divisions per measure
    sec_per_div = 60.0 / bpm / divisions

    score = Element("score-partwise", version="4.0")
    work = SubElement(score, "work")
    SubElement(work, "work-title").text = title or "Inchara"

    ident = SubElement(score, "identification")
    encoding = SubElement(ident, "encoding")
    SubElement(encoding, "software").text = "Inchara"

    part_list = SubElement(score, "part-list")
    score_part = SubElement(part_list, "score-part", id="P1")
    SubElement(score_part, "part-name").text = "Keyboard"

    part = SubElement(score, "part", id="P1")

    # Quantize notes onto a 16th-note grid grouped by onset slot
    slot_map: dict[int, list[tuple[int, int]]] = {}
    max_div = measure_divs
    for n in notes:
        pitch = max(21, min(108, int(n["midi_pitch"]) + int(transpose_semitones)))
        start_s = max(0.0, float(n["start_sec"]) - time_offset_sec)
        end_s = max(start_s + sec_per_div, float(n["end_sec"]) - time_offset_sec)
        start_div = int(round(start_s / sec_per_div))
        dur_div = max(1, int(round((end_s - start_s) / sec_per_div)))
        slot_map.setdefault(start_div, []).append((pitch, dur_div))
        max_div = max(max_div, start_div + dur_div)

    num_measures = max(1, int(math.ceil(max_div / measure_divs)))
    sorted_starts = sorted(slot_map.keys())

    for m_idx in range(num_measures):
        m_start = m_idx * measure_divs
        m_end = m_start + measure_divs
        measure = SubElement(part, "measure", number=str(m_idx + 1))

        if m_idx == 0:
            attrs = SubElement(measure, "attributes")
            SubElement(attrs, "divisions").text = str(divisions)
            key_el = SubElement(attrs, "key")
            SubElement(key_el, "fifths").text = "0"
            time_el = SubElement(attrs, "time")
            SubElement(time_el, "beats").text = "4"
            SubElement(time_el, "beat-type").text = "4"
            clef = SubElement(attrs, "clef")
            SubElement(clef, "sign").text = "G"
            SubElement(clef, "line").text = "2"

            direction = SubElement(measure, "direction", placement="above")
            dir_type = SubElement(direction, "direction-type")
            metro = SubElement(dir_type, "metronome")
            SubElement(metro, "beat-unit").text = "quarter"
            SubElement(metro, "per-minute").text = str(int(round(bpm)))
            SubElement(direction, "sound", tempo=str(round(bpm, 1)))

        m_slots = [s for s in sorted_starts if m_start <= s < m_end]
        cursor = m_start

        for i, slot in enumerate(m_slots):
            if slot > cursor:
                for r_div in _split_into_standard_durations(slot - cursor, divisions):
                    rest_el = SubElement(measure, "note")
                    SubElement(rest_el, "rest")
                    SubElement(rest_el, "duration").text = str(r_div)
                    rtype, rdotted = _duration_to_type_and_dots(r_div, divisions)
                    SubElement(rest_el, "type").text = rtype
                    if rdotted:
                        SubElement(rest_el, "dot")
                cursor = slot

            next_boundary = m_slots[i + 1] if i + 1 < len(m_slots) else m_end
            chord_notes = sorted(slot_map[slot], key=lambda item: item[0])
            # Deduplicate identical pitches in the same onset slot
            dedup: dict[int, int] = {}
            for p, d in chord_notes:
                dedup[p] = max(dedup.get(p, 0), d)
            ordered = sorted(dedup.items(), key=lambda item: item[0])

            raw_dur = min(max(d for _, d in ordered), next_boundary - slot)
            snapped_dur = _split_into_standard_durations(max(1, raw_dur), divisions)[0]
            ntype, ndotted = _duration_to_type_and_dots(snapped_dur, divisions)

            for idx_in_chord, (pitch, _) in enumerate(ordered):
                note_el = SubElement(measure, "note")
                if idx_in_chord > 0:
                    SubElement(note_el, "chord")
                step, alter = MUSICXML_PITCH[pitch % 12]
                octave = (pitch // 12) - 1
                pitch_el = SubElement(note_el, "pitch")
                SubElement(pitch_el, "step").text = step
                if alter != 0:
                    SubElement(pitch_el, "alter").text = str(alter)
                SubElement(pitch_el, "octave").text = str(octave)
                SubElement(note_el, "duration").text = str(snapped_dur)
                SubElement(note_el, "type").text = ntype
                if ndotted:
                    SubElement(note_el, "dot")

            cursor = slot + snapped_dur

        if cursor < m_end:
            for r_div in _split_into_standard_durations(m_end - cursor, divisions):
                rest_el = SubElement(measure, "note")
                SubElement(rest_el, "rest")
                SubElement(rest_el, "duration").text = str(r_div)
                rtype, rdotted = _duration_to_type_and_dots(r_div, divisions)
                SubElement(rest_el, "type").text = rtype
                if rdotted:
                    SubElement(rest_el, "dot")

    tree = ElementTree(score)
    xml_bytes = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n'
    )
    with open(xml_path, "wb") as f:
        f.write(xml_bytes.encode("utf-8"))
        tree.write(f, encoding="utf-8", xml_declaration=False)
    return xml_path


def slice_and_transpose_notes(
    notes: list[dict[str, Any]],
    *,
    start_sec: float | None = None,
    end_sec: float | None = None,
    transpose_semitones: int = 0,
    min_duration_sec: float = 0.0,
    min_confidence: float = 0.0,
    monophonic: bool = False,
    tonic_pc: int = 0,
) -> list[dict[str, Any]]:
    filtered: list[dict[str, Any]] = []
    for n in notes:
        s = float(n["start_sec"])
        e = float(n["end_sec"])
        dur = e - s
        conf = float(n.get("confidence", 1.0))
        if start_sec is not None and s < start_sec:
            continue
        if end_sec is not None and s > end_sec:
            continue
        if end_sec is not None and e > end_sec:
            e = end_sec
            dur = max(0.0, e - s)
        if dur < min_duration_sec:
            continue
        if conf < min_confidence:
            continue

        shifted_pitch = max(0, min(127, int(n["midi_pitch"]) + int(transpose_semitones)))
        filtered.append(
            {
                "start_sec": round(s, 3),
                "end_sec": round(e, 3),
                "duration_sec": round(dur, 3),
                "midi_pitch": shifted_pitch,
                "note_name": midi_to_note_name(shifted_pitch),
                "sargam": midi_to_sargam(shifted_pitch, tonic_pc=tonic_pc),
                "velocity": int(n.get("velocity", 90)),
                "confidence": round(conf, 3),
            }
        )

    filtered.sort(key=lambda x: (x["start_sec"], -x["midi_pitch"]))

    if monophonic and filtered:
        # Keep the highest/strongest melody note within overlapping 60ms onset buckets
        mono: list[dict[str, Any]] = []
        for item in filtered:
            if not mono:
                mono.append(item)
                continue
            prev = mono[-1]
            if item["start_sec"] - prev["start_sec"] < 0.06:
                if item["midi_pitch"] > prev["midi_pitch"]:
                    mono[-1] = item
            else:
                if prev["end_sec"] > item["start_sec"]:
                    prev["end_sec"] = item["start_sec"]
                    prev["duration_sec"] = round(max(0.02, prev["end_sec"] - prev["start_sec"]), 3)
                mono.append(item)
        filtered = mono

    return filtered


def format_printable_keyboard_notes(
    notes: list[dict[str, Any]],
    *,
    bpm: float = 120.0,
    mode: str = "western",
) -> str:
    """Format notes into clean measure-grouped lines suitable for printing on paper."""
    if not notes:
        return "(No notes in selected time range)"
    sec_per_bar = (60.0 / max(30.0, float(bpm))) * 4.0
    base_start = notes[0]["start_sec"]

    bars: dict[int, list[str]] = {}
    for n in notes:
        bar_idx = int((n["start_sec"] - base_start) // sec_per_bar) + 1
        label = n["sargam"] if mode == "sargam" else n["note_name"]
        bars.setdefault(bar_idx, []).append(label)

    lines: list[str] = []
    for bar_num in sorted(bars.keys()):
        tokens = "  ".join(bars[bar_num])
        lines.append(f"Bar {bar_num:02d} | {tokens}")
    return "\n".join(lines)
