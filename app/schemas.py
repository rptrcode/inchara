from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class YouTubeIngestRequest(BaseModel):
    url: str = Field(..., min_length=5)
    title: str | None = None
    backend: Literal["colab", "local"] = "local"
    transcribe_source: Literal["vocals", "instrumental", "full"] = "vocals"
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    tags: list[str] = Field(default_factory=list)


class SongUpdateRequest(BaseModel):
    title: str | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    favorite: bool | None = None
    practice_notes: str | None = None
    musical_key: str | None = None
    bpm: float | None = None
    tags: list[str] | None = None


class ReprocessRequest(BaseModel):
    backend: Literal["colab", "local"] = "local"
    transcribe_source: Literal["vocals", "instrumental", "full"] = "vocals"


class SectionCreateRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=80)
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)


class SnippetCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    transpose_semitones: int = Field(default=0, ge=-24, le=24)
    notation_mode: Literal["western", "sargam", "sheet"] = "western"
    notes_text: str = ""
    custom_notes: str = ""


class ClipExportRequest(BaseModel):
    stem: Literal["original", "vocals", "instrumental"] = "original"
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    fmt: Literal["flac", "mp3"] = "flac"
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    transpose_semitones: int = Field(default=0, ge=-24, le=24)


class ColabSessionRequest(BaseModel):
    gpu: str = "T4"
    session_name: str = "inchara"


class SettingsUpdateRequest(BaseModel):
    theme: Literal["dark", "light"] | None = None
    auto_open_logs: bool | None = None
    default_backend: Literal["local", "colab"] | None = None
    colab_gpu: Literal["T4", "L4", "A100", "H100"] | None = None
    colab_session: str | None = Field(default=None, min_length=1, max_length=40)
    colab_heartbeat_sec: int | None = Field(default=None, ge=3, le=120)
    default_transcribe_source: Literal["vocals", "instrumental", "full"] | None = None
    keyboard_layout: Literal["37", "49", "61", "76", "88"] | None = None
    keyboard_map_mode: Literal["auto_song", "standard"] | None = None
    keyboard_key_map: str | None = Field(default=None, min_length=3, max_length=26)
    piano_play_speed: Literal["sync", "0.25", "0.5", "0.75", "1.0", "1.25", "1.5", "2.0"] | None = None
    piano_play_mode: Literal["original_timing", "even_bpm", "step"] | None = None
    piano_practice_bpm: int | None = Field(default=None, ge=40, le=180)
    tone_category: Literal["piano", "epiano", "organ", "strings", "brass", "synth", "casio_retro"] | None = None
    tone_variation: Literal["standard", "advanced", "modern", "vintage"] | None = None
    tone_layer: str | None = Field(default=None, max_length=40)
    tone_reverb: Literal["off", "room", "hall"] | None = None
    default_notation_mode: Literal["western", "sargam", "sheet"] | None = None
    default_min_duration_ms: int | None = Field(default=None, ge=0, le=1000)
    default_monophonic: bool | None = None
    default_clip_format: Literal["flac", "mp3"] | None = None
    default_slice_sec: int | None = Field(default=None, ge=5, le=600)
