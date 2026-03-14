"""YAML config parsing into typed dataclasses."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional

import yaml


class ConfigError(Exception):
    """Raised when config is invalid."""
    pass


@dataclass(frozen=True)
class StyleConfig:
    font_heading: str
    font_body: str
    background_color: str = "#0D0F12"
    text_color: str = "#F0EDE8"
    accent_color: str = "#C4612A"
    title_card_duration: float = 4.0
    crossfade_duration: float = 1.0
    section_fade_duration: float = 0.5
    max_closing_card_hold: float = 30.0


@dataclass(frozen=True)
class AudioConfig:
    narration_level_db: float = 0.0
    music_under_narration_db: float = -18.0
    music_solo_db: float = -6.0
    duck_ramp_duration: float = 1.5


@dataclass(frozen=True)
class KenBurnsConfig:
    start_scale: float = 1.0
    end_scale: float = 1.06
    start_anchor: tuple[float, float] = (0.5, 0.5)  # focal point (0-1, 0-1)
    end_anchor: tuple[float, float] = (0.5, 0.5)
    easing: str = "ease_in_out"  # linear, ease_in, ease_out, ease_in_out


@dataclass(frozen=True)
class ClipConfig:
    type: Literal["video", "image", "audio_visual"]
    file: str
    trim: Optional[tuple[float, float]] = None
    duration: Optional[float] = None
    ken_burns: Optional[KenBurnsConfig] = None
    portrait_treatment: Optional[str] = None
    background_image: Optional[str] = None


@dataclass(frozen=True)
class LowerThirdConfig:
    text: str
    at: float
    duration: float


@dataclass(frozen=True)
class SegmentConfig:
    type: Literal["narration", "music"]
    narration: Optional[str] = None
    clips: Optional[list[ClipConfig]] = None
    label: Optional[str] = None
    file: Optional[str] = None
    background_image: Optional[str] = None
    trim: Optional[tuple[float, float]] = None
    ken_burns: Optional[KenBurnsConfig] = None


@dataclass(frozen=True)
class SectionConfig:
    id: str
    label: str
    section_number: str
    ib_section: Literal[1, 2]
    duration: Optional[float] = None
    narration: Optional[str] = None
    subtitle_file: Optional[str] = None
    clips: Optional[list[ClipConfig]] = None
    lower_thirds: Optional[list[LowerThirdConfig]] = None
    segments: Optional[list[SegmentConfig]] = None
    track_listing: Optional[list[str]] = None


@dataclass(frozen=True)
class ProjectConfig:
    title: str
    subtitle: str
    student_name: str
    candidate_number: str
    output_file: str
    resolution: tuple[int, int]
    fps: int
    style: StyleConfig
    audio: AudioConfig
    sections: list[SectionConfig]
    config_dir: str  # absolute path to directory containing video.yaml


def _resolve_path(path: str, config_dir: str) -> str:
    """Resolve a path relative to the config file directory."""
    if os.path.isabs(path):
        return path
    return os.path.normpath(os.path.join(config_dir, path))


def _parse_clip(raw: dict, config_dir: str) -> ClipConfig:
    clip_type = raw.get("type")
    if clip_type not in ("video", "image", "audio_visual"):
        raise ConfigError(f"Invalid clip type: {clip_type}. Must be video, image, or audio_visual.")

    file_path = raw.get("file")
    if not file_path:
        raise ConfigError("Clip missing required 'file' field.")

    trim = None
    if "trim" in raw:
        t = raw["trim"]
        if not isinstance(t, (list, tuple)) or len(t) != 2:
            raise ConfigError(f"Clip trim must be [start, end], got: {t}")
        trim = (float(t[0]), float(t[1]))
        if trim[0] >= trim[1]:
            raise ConfigError(f"Clip trim start ({trim[0]}) must be less than end ({trim[1]}).")

    kb = None
    if "ken_burns" in raw:
        kbr = raw["ken_burns"]
        end_scale = float(kbr.get("end_scale", 1.06))
        if end_scale > 1.20:
            end_scale = 1.20  # clamp to avoid excessive zoom
        start_scale = float(kbr.get("start_scale", 1.0))
        if start_scale > 1.20:
            start_scale = 1.20

        start_anchor = (0.5, 0.5)
        if "start_anchor" in kbr:
            a = kbr["start_anchor"]
            start_anchor = (float(a[0]), float(a[1]))

        end_anchor = (0.5, 0.5)
        if "end_anchor" in kbr:
            a = kbr["end_anchor"]
            end_anchor = (float(a[0]), float(a[1]))

        easing = kbr.get("easing", "ease_in_out")
        if easing not in ("linear", "ease_in", "ease_out", "ease_in_out"):
            raise ConfigError(f"Invalid ken_burns easing: {easing}")

        kb = KenBurnsConfig(
            start_scale=start_scale,
            end_scale=end_scale,
            start_anchor=start_anchor,
            end_anchor=end_anchor,
            easing=easing,
        )

    bg_image = raw.get("background_image")
    if bg_image:
        bg_image = _resolve_path(bg_image, config_dir)

    return ClipConfig(
        type=clip_type,
        file=_resolve_path(file_path, config_dir),
        trim=trim,
        duration=float(raw["duration"]) if "duration" in raw else None,
        ken_burns=kb,
        portrait_treatment=raw.get("portrait_treatment"),
        background_image=bg_image,
    )


def _parse_segment(raw: dict, config_dir: str) -> SegmentConfig:
    seg_type = raw.get("type")
    if seg_type not in ("narration", "music"):
        raise ConfigError(f"Invalid segment type: {seg_type}. Must be narration or music.")

    narration = raw.get("narration")
    if narration:
        narration = _resolve_path(narration, config_dir)

    clips = None
    if "clips" in raw and raw["clips"]:
        clips = [_parse_clip(c, config_dir) for c in raw["clips"]]

    file_path = raw.get("file")
    if file_path:
        file_path = _resolve_path(file_path, config_dir)

    bg_image = raw.get("background_image")
    if bg_image:
        bg_image = _resolve_path(bg_image, config_dir)

    trim = None
    if "trim" in raw:
        t = raw["trim"]
        if not isinstance(t, (list, tuple)) or len(t) != 2:
            raise ConfigError(f"Segment trim must be [start, end], got: {t}")
        trim = (float(t[0]), float(t[1]))
        if trim[0] >= trim[1]:
            raise ConfigError(f"Segment trim start ({trim[0]}) must be less than end ({trim[1]}).")

    seg_kb = None
    if "ken_burns" in raw:
        kbr = raw["ken_burns"]
        seg_kb = KenBurnsConfig(
            start_scale=float(kbr.get("start_scale", 1.0)),
            end_scale=float(kbr.get("end_scale", 1.06)),
            start_anchor=tuple(float(x) for x in kbr.get("start_anchor", [0.5, 0.5])),
            end_anchor=tuple(float(x) for x in kbr.get("end_anchor", [0.5, 0.5])),
            easing=kbr.get("easing", "ease_in_out"),
        )

    return SegmentConfig(
        type=seg_type,
        narration=narration,
        clips=clips,
        label=raw.get("label"),
        file=file_path,
        background_image=bg_image,
        trim=trim,
        ken_burns=seg_kb,
    )


def _parse_section(raw: dict, config_dir: str, seen_ids: set) -> SectionConfig:
    section_id = raw.get("id")
    if not section_id:
        raise ConfigError("Section missing required 'id' field.")
    if section_id in seen_ids:
        raise ConfigError(f"Duplicate section id: '{section_id}'.")
    seen_ids.add(section_id)

    label = raw.get("label")
    if not label:
        raise ConfigError(f"Section '{section_id}' missing required 'label' field.")

    section_number = raw.get("section_number", "")
    ib_section = raw.get("ib_section")
    if ib_section not in (1, 2):
        raise ConfigError(f"Section '{section_id}': ib_section must be 1 or 2, got {ib_section}.")

    narration = raw.get("narration")
    if narration:
        narration = _resolve_path(narration, config_dir)

    subtitle_file = raw.get("subtitle_file")
    if subtitle_file:
        subtitle_file = _resolve_path(subtitle_file, config_dir)

    clips = None
    if "clips" in raw and raw["clips"]:
        clips = [_parse_clip(c, config_dir) for c in raw["clips"]]

    lower_thirds = None
    if "lower_thirds" in raw and raw["lower_thirds"]:
        lower_thirds = [
            LowerThirdConfig(
                text=lt["text"],
                at=float(lt["at"]),
                duration=float(lt["duration"]),
            )
            for lt in raw["lower_thirds"]
        ]

    segments = None
    if "segments" in raw and raw["segments"]:
        segments = [_parse_segment(s, config_dir) for s in raw["segments"]]

    track_listing = raw.get("track_listing")

    return SectionConfig(
        id=section_id,
        label=label,
        section_number=section_number,
        ib_section=ib_section,
        duration=float(raw["duration"]) if "duration" in raw else None,
        narration=narration,
        subtitle_file=subtitle_file,
        clips=clips,
        lower_thirds=lower_thirds,
        segments=segments,
        track_listing=track_listing,
    )


def load_config(path: str) -> ProjectConfig:
    """Load and validate a video.yaml config file."""
    config_path = Path(path).resolve()
    if not config_path.exists():
        raise ConfigError(f"Config file not found: {path}")

    config_dir = str(config_path.parent)

    with open(config_path) as f:
        try:
            raw = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ConfigError(f"YAML parse error: {e}")

    if not isinstance(raw, dict):
        raise ConfigError("Config must be a YAML mapping (dict).")

    # Project
    project = raw.get("project", {})
    title = project.get("title", "Untitled")
    subtitle = project.get("subtitle", "")
    student_name = project.get("student_name", "")
    candidate_number = project.get("candidate_number", "")

    # Output
    output = raw.get("output", {})
    output_file = _resolve_path(output.get("file", "output/submission.mp4"), config_dir)
    resolution = tuple(output.get("resolution", [1280, 720]))
    fps = int(output.get("fps", 30))

    # Style
    style_raw = raw.get("style", {})
    font_heading = style_raw.get("font_heading", "")
    font_body = style_raw.get("font_body", "")
    if font_heading:
        font_heading = _resolve_path(font_heading, config_dir)
    if font_body:
        font_body = _resolve_path(font_body, config_dir)

    style = StyleConfig(
        font_heading=font_heading,
        font_body=font_body,
        background_color=style_raw.get("background_color", "#0D0F12"),
        text_color=style_raw.get("text_color", "#F0EDE8"),
        accent_color=style_raw.get("accent_color", "#C4612A"),
        title_card_duration=float(style_raw.get("title_card_duration", 4.0)),
        crossfade_duration=float(style_raw.get("crossfade_duration", 1.0)),
        section_fade_duration=float(style_raw.get("section_fade_duration", 0.5)),
        max_closing_card_hold=float(style_raw.get("max_closing_card_hold", 30.0)),
    )

    # Audio
    audio_raw = raw.get("audio", {})
    audio = AudioConfig(
        narration_level_db=float(audio_raw.get("narration_level_db", 0.0)),
        music_under_narration_db=float(audio_raw.get("music_under_narration_db", -18.0)),
        music_solo_db=float(audio_raw.get("music_solo_db", -6.0)),
        duck_ramp_duration=float(audio_raw.get("duck_ramp_duration", 1.5)),
    )

    # Sections
    sections_raw = raw.get("sections", [])
    if not sections_raw:
        raise ConfigError("Config must have at least one section.")

    seen_ids: set[str] = set()
    sections = [_parse_section(s, config_dir, seen_ids) for s in sections_raw]

    return ProjectConfig(
        title=title,
        subtitle=subtitle,
        student_name=student_name,
        candidate_number=candidate_number,
        output_file=output_file,
        resolution=resolution,
        fps=fps,
        style=style,
        audio=audio,
        sections=sections,
        config_dir=config_dir,
    )
