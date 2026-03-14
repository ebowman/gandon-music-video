"""Build the resolved timeline from config + asset metadata."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from pipeline.config_loader import ProjectConfig, SectionConfig
from pipeline.asset_registry import AssetRegistry


@dataclass
class ResolvedClip:
    source_path: str
    clip_type: str  # video, image, audio_visual
    start_in_section: float  # seconds from section start
    duration: float
    trim: Optional[tuple[float, float]] = None
    ken_burns: Optional[dict] = None
    portrait_treatment: Optional[str] = None
    background_image: Optional[str] = None
    is_freeze_frame: bool = False


@dataclass
class ResolvedSection:
    section_id: str
    label: str
    section_number: str
    ib_section: int
    actual_duration: float
    declared_duration: Optional[float]
    narration_path: Optional[str]
    clips: list[ResolvedClip]
    abs_start: float = 0.0
    track_listing: Optional[list[str]] = None


@dataclass
class ResolvedSegment:
    segment_type: str  # narration or music
    actual_duration: float
    abs_start: float
    narration_path: Optional[str] = None
    music_path: Optional[str] = None
    background_image: Optional[str] = None
    label: Optional[str] = None
    clips: list[ResolvedClip] = field(default_factory=list)
    ken_burns: Optional[dict] = None


@dataclass
class Timeline:
    sections: list[ResolvedSection]
    total_duration: float
    section1_duration: float
    section2_duration: float
    section2_start: float
    resolution: tuple[int, int] = (1280, 720)
    # Section 2 segments (if any)
    section2_segments: list[ResolvedSegment] = field(default_factory=list)


def _kb_to_dict(kb) -> dict:
    """Convert a KenBurnsConfig to a plain dict for passing through the pipeline."""
    return {
        "start_scale": kb.start_scale,
        "end_scale": kb.end_scale,
        "start_anchor": kb.start_anchor,
        "end_anchor": kb.end_anchor,
        "easing": kb.easing,
    }


def _resolve_section1_clips(section: SectionConfig, narration_duration: float) -> list[ResolvedClip]:
    """Lay out clips for a Section 1 section, padding/trimming to match narration."""
    resolved = []
    current_t = 0.0

    if not section.clips:
        return resolved

    for clip_cfg in section.clips:
        if clip_cfg.type == "video":
            clip_dur = (clip_cfg.trim[1] - clip_cfg.trim[0]) if clip_cfg.trim else 30.0
        elif clip_cfg.type == "image":
            clip_dur = clip_cfg.duration or 10.0
        elif clip_cfg.type == "audio_visual":
            clip_dur = clip_cfg.duration or 30.0
        else:
            clip_dur = 10.0

        resolved.append(ResolvedClip(
            source_path=clip_cfg.file,
            clip_type=clip_cfg.type,
            start_in_section=current_t,
            duration=clip_dur,
            trim=clip_cfg.trim,
            ken_burns=_kb_to_dict(clip_cfg.ken_burns) if clip_cfg.ken_burns else None,
            portrait_treatment=clip_cfg.portrait_treatment,
            background_image=clip_cfg.background_image,
        ))
        current_t += clip_dur

    # Pad or trim to match narration duration
    total_clip_dur = sum(c.duration for c in resolved)

    if total_clip_dur < narration_duration and resolved:
        # Freeze-frame: extend last clip
        gap = narration_duration - total_clip_dur
        last = resolved[-1]
        resolved.append(ResolvedClip(
            source_path=last.source_path,
            clip_type=last.clip_type,
            start_in_section=current_t,
            duration=gap,
            trim=last.trim,
            is_freeze_frame=True,
            background_image=last.background_image,
        ))
    elif total_clip_dur > narration_duration and resolved:
        # Trim last clip
        overshoot = total_clip_dur - narration_duration
        last = resolved[-1]
        new_dur = last.duration - overshoot
        if new_dur > 0:
            # Adjust trim range to match shortened duration
            new_trim = last.trim
            if new_trim:
                new_trim = (new_trim[0], new_trim[0] + new_dur)
            resolved[-1] = ResolvedClip(
                source_path=last.source_path,
                clip_type=last.clip_type,
                start_in_section=last.start_in_section,
                duration=new_dur,
                trim=new_trim,
                ken_burns=last.ken_burns,
                portrait_treatment=last.portrait_treatment,
                background_image=last.background_image,
            )
        else:
            resolved.pop()

    return resolved


def _resolve_section2(section: SectionConfig, narration_durations: dict[str, float]) -> tuple[list[ResolvedSegment], float]:
    """Resolve Section 2 segments. Returns (segments, total_duration)."""
    if not section.segments:
        return [], 0.0

    resolved = []
    current_t = 0.0

    for i, seg in enumerate(section.segments):
        key = f"{section.id}:seg{i}"

        if seg.type == "narration":
            dur = narration_durations.get(key, seg.trim[1] - seg.trim[0] if seg.trim else 30.0)
            clips = []
            if seg.clips:
                for clip_cfg in seg.clips:
                    clip_dur = dur  # fill narration duration
                    clips.append(ResolvedClip(
                        source_path=clip_cfg.file,
                        clip_type=clip_cfg.type,
                        start_in_section=0.0,
                        duration=clip_dur,
                        trim=clip_cfg.trim,
                        ken_burns=_kb_to_dict(clip_cfg.ken_burns) if clip_cfg.ken_burns else None,
                        portrait_treatment=clip_cfg.portrait_treatment,
                        background_image=clip_cfg.background_image,
                    ))

            resolved.append(ResolvedSegment(
                segment_type="narration",
                actual_duration=dur,
                abs_start=current_t,
                narration_path=seg.narration,
                clips=clips,
                label=seg.label,
            ))
        elif seg.type == "music":
            dur = (seg.trim[1] - seg.trim[0]) if seg.trim else 60.0
            seg_kb = _kb_to_dict(seg.ken_burns) if seg.ken_burns else None
            resolved.append(ResolvedSegment(
                segment_type="music",
                actual_duration=dur,
                abs_start=current_t,
                music_path=seg.file,
                background_image=seg.background_image,
                label=seg.label,
                ken_burns=seg_kb,
            ))

        current_t += dur

    return resolved, current_t


def validate_timing(project: ProjectConfig, registry: Optional[AssetRegistry]) -> tuple[list[str], list[str]]:
    """Validate timing constraints. Returns (errors, warnings)."""
    errors = []
    warnings = []

    section1_total = 0.0
    section2_total = 0.0

    for section in project.sections:
        if section.ib_section == 1:
            if section.narration and registry:
                meta = registry.get(section.narration)
                if meta and meta.duration:
                    dur = meta.duration
                    if section.duration and abs(dur - section.duration) > 5:
                        warnings.append(
                            f"[{section.id}] Narration ({_fmt_time(dur)}) differs from "
                            f"config target ({_fmt_time(section.duration)}) by "
                            f"{_fmt_delta(dur - section.duration)}"
                        )
                    section1_total += dur
                elif section.duration:
                    section1_total += section.duration
            elif section.duration:
                section1_total += section.duration
            else:
                errors.append(f"[{section.id}] No narration file and no duration specified.")

        elif section.ib_section == 2:
            if section.segments:
                for i, seg in enumerate(section.segments):
                    if seg.type == "narration":
                        if seg.narration:
                            # Trim on narration segment overrides probed duration
                            if seg.trim:
                                section2_total += seg.trim[1] - seg.trim[0]
                            elif registry:
                                meta = registry.get(seg.narration)
                                if meta and meta.duration:
                                    section2_total += meta.duration
                                else:
                                    section2_total += 30.0  # estimate
                            else:
                                section2_total += 30.0  # no registry, estimate
                        else:
                            errors.append(f"[{section.id}:seg{i}] Narration segment missing narration file.")
                    elif seg.type == "music":
                        if seg.trim:
                            section2_total += seg.trim[1] - seg.trim[0]
                        else:
                            errors.append(f"[{section.id}:seg{i}] Music segment missing trim range.")
            elif section.duration:
                section2_total += section.duration

    if section2_total > 420:
        errors.append(f"Section 2 total ({_fmt_time(section2_total)}) exceeds IB maximum of 7:00 (420s).")

    total = section1_total + section2_total
    if total > 905:
        errors.append(
            f"Total duration ({_fmt_time(total)}) exceeds maximum 15:05 (905s). "
            f"Section 1: {_fmt_time(section1_total)}, Section 2: {_fmt_time(section2_total)}."
        )
    elif total < 895:
        gap = 900 - total
        if gap > project.style.max_closing_card_hold:
            warnings.append(
                f"Total ({_fmt_time(total)}) is {_fmt_time(gap)} short. "
                f"Closing card can absorb max {project.style.max_closing_card_hold:.0f}s."
            )

    return errors, warnings


def timing_report(project: ProjectConfig, narration_durations: dict[str, float]) -> str:
    """Generate timing report text."""
    lines = ["TIMING REPORT\n"]
    lines.append("  Section 1: Process Evidence")

    section1_total = 0.0
    section2_total = 0.0

    for section in project.sections:
        if section.ib_section == 1:
            narr_dur = narration_durations.get(section.id)
            config_dur = section.duration

            if narr_dur is not None:
                section1_total += narr_dur
                if config_dur:
                    delta = narr_dur - config_dur
                    marker = "✓" if abs(delta) <= 5 else "⚠"
                    lines.append(
                        f"    {section.id:<20s} narration: {_fmt_time(narr_dur)}  "
                        f"config: {_fmt_time(config_dur)}  "
                        f"delta: {_fmt_delta(delta)}  {marker}"
                    )
                else:
                    lines.append(f"    {section.id:<20s} narration: {_fmt_time(narr_dur)}")
            elif config_dur:
                section1_total += config_dur
                lines.append(f"    {section.id:<20s} config: {_fmt_time(config_dur)}  (no narration file)")

    lines.append(f"    Section 1 total:  {_fmt_time(section1_total)}\n")

    # Section 2
    for section in project.sections:
        if section.ib_section == 2:
            lines.append("  Section 2: Final Product")
            if section.segments:
                for i, seg in enumerate(section.segments):
                    key = f"{section.id}:seg{i}"
                    dur = narration_durations.get(key)
                    if dur is not None:
                        section2_total += dur
                        seg_label = seg.label or seg.type
                        if seg.type == "narration":
                            lines.append(f"    {seg_label:<20s} narration: {_fmt_time(dur)}")
                        else:
                            lines.append(f"    {seg_label:<20s} trim: {_fmt_time(dur)}")

            max_marker = "✓" if section2_total <= 420 else "✗ OVER"
            lines.append(f"    Section 2 total:  {_fmt_time(section2_total)}  (max 7:00) {max_marker}\n")

    total = section1_total + section2_total
    total_marker = "✓" if 895 <= total <= 905 else "⚠"
    lines.append(f"  TOTAL: {_fmt_time(total)}  (target: 15:00 ±5s) {total_marker}")

    return "\n".join(lines)


def text_plan(project: ProjectConfig) -> str:
    """Generate text-based timeline plan (no ffprobe, instant)."""
    lines = ["TIMELINE PLAN\n"]

    for section in project.sections:
        dur = section.duration or 0
        clip_count = len(section.clips) if section.clips else 0
        seg_count = len(section.segments) if section.segments else 0

        ib_label = "Process Evidence" if section.ib_section == 1 else "Final Product"
        lines.append(f"  [{section.section_number}] {section.label}  ({_fmt_time(dur)})  IB Section {section.ib_section}: {ib_label}")

        if clip_count:
            lines.append(f"       clips: {clip_count}")
        if seg_count:
            lines.append(f"       segments: {seg_count}")
            if section.segments:
                for seg in section.segments:
                    seg_label = seg.label or seg.type
                    if seg.type == "music" and seg.trim:
                        lines.append(f"         {seg.type}: {seg_label}  trim: {_fmt_time(seg.trim[1] - seg.trim[0])}")
                    else:
                        lines.append(f"         {seg.type}: {seg_label}")

        narr = "✓" if section.narration else ("✓" if section.segments else "✗")
        lines.append(f"       narration: {narr}")
        lines.append("")

    return "\n".join(lines)


def build_timeline(
    project: ProjectConfig,
    registry: AssetRegistry,
    resolution: tuple[int, int] = (1280, 720),
    section_filter: Optional[str] = None,
) -> Timeline:
    """Build the full resolved timeline."""
    from pipeline.asset_registry import probe_narration_durations

    narration_durations = probe_narration_durations(project)
    sections_to_build = project.sections
    if section_filter:
        sections_to_build = [s for s in project.sections if s.id == section_filter]
        if not sections_to_build:
            valid_ids = [s.id for s in project.sections]
            raise ValueError(f"Unknown section '{section_filter}'. Valid: {valid_ids}")

    title_card_dur = project.style.title_card_duration

    resolved_sections = []
    current_t = 0.0
    section1_total = 0.0
    section2_total = 0.0
    section2_start = 0.0
    section2_segments = []

    for section in sections_to_build:
        # Title card occupies time at the start of each section
        current_t += title_card_dur

        if section.ib_section == 1:
            narr_dur = narration_durations.get(section.id, section.duration or 60.0)
            # Clip content fills the remainder after title card
            content_dur = narr_dur - title_card_dur
            clips = _resolve_section1_clips(section, max(content_dur, 0))

            rs = ResolvedSection(
                section_id=section.id,
                label=section.label,
                section_number=section.section_number,
                ib_section=1,
                actual_duration=narr_dur,
                declared_duration=section.duration,
                narration_path=section.narration,
                clips=clips,
                abs_start=current_t,
            )
            resolved_sections.append(rs)
            section1_total += narr_dur
            current_t += content_dur

        elif section.ib_section == 2:
            section2_start = current_t
            segments, seg_total = _resolve_section2(section, narration_durations)
            section2_segments = segments

            rs = ResolvedSection(
                section_id=section.id,
                label=section.label,
                section_number=section.section_number,
                ib_section=2,
                actual_duration=seg_total,
                declared_duration=section.duration,
                narration_path=None,
                clips=[],
                abs_start=current_t,
                track_listing=section.track_listing,
            )
            resolved_sections.append(rs)
            section2_total = seg_total
            current_t += seg_total

    return Timeline(
        sections=resolved_sections,
        total_duration=current_t,
        section1_duration=section1_total,
        section2_duration=section2_total,
        section2_start=section2_start,
        resolution=resolution,
        section2_segments=section2_segments,
    )


def _fmt_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def _fmt_delta(delta: float) -> str:
    sign = "+" if delta >= 0 else "-"
    return f"{sign}{abs(int(delta))}s"
