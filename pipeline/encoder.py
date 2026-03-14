"""Final video assembly and encoding via FFmpeg."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

from pipeline.timeline_builder import Timeline, ResolvedClip, ResolvedSection, ResolvedSegment
from pipeline.clip_factory import (
    normalize_video,
    normalize_image,
    create_audio_visual_clip,
    create_freeze_frame,
)
from pipeline.asset_registry import AssetMetadata, AssetRegistry
from pipeline.text_renderer import render_title_card, render_section2_title_card
from pipeline.config_loader import ProjectConfig


def encode_final(
    timeline: Timeline,
    audio_path: str,
    output_path: str,
    resolution: tuple[int, int] = (1280, 720),
    draft: bool = False,
    project: Optional[ProjectConfig] = None,
    registry: Optional[AssetRegistry] = None,
) -> str:
    """
    Assemble all video segments + mixed audio into the final MP4.

    Strategy:
    1. Generate normalized video clips for each section
    2. Concatenate all clips with transitions
    3. Mux with the mixed audio track
    4. Encode to H.264/AAC

    Returns the output file path.
    """
    config_dir = project.config_dir if project else "."
    out_dir = Path(output_path).parent
    out_dir.mkdir(parents=True, exist_ok=True)

    # Phase 1: Generate all video segments as individual files
    segment_files = []

    for section in timeline.sections:
        # Title card for each section
        if project:
            if section.ib_section == 2 and section.track_listing:
                card_path = render_section2_title_card(
                    section_number=section.section_number,
                    label=section.label,
                    track_listing=section.track_listing,
                    resolution=resolution,
                    style=project.style,
                    config_dir=config_dir,
                )
            else:
                card_path = render_title_card(
                    section_number=section.section_number,
                    label=section.label,
                    resolution=resolution,
                    style=project.style,
                    config_dir=config_dir,
                )

            # Convert title card image to video
            card_duration = project.style.title_card_duration
            card_video = _image_to_video(card_path, card_duration, resolution, config_dir)
            segment_files.append(card_video)

        # Section clips
        if section.ib_section == 1:
            clips = _render_section1_clips(
                section, resolution, config_dir, registry
            )
            segment_files.extend(clips)
        elif section.ib_section == 2:
            seg_clips = _render_section2_segments(
                timeline.section2_segments, resolution, config_dir, registry
            )
            segment_files.extend(seg_clips)

    if not segment_files:
        raise RuntimeError("No video segments to encode")

    # Phase 2: Concatenate all segments
    concat_path = _concatenate_segments(segment_files, config_dir)

    # Phase 3: Mux video + audio and encode
    _final_encode(concat_path, audio_path, output_path, resolution, draft)

    return output_path


def _render_section1_clips(
    section: ResolvedSection,
    resolution: tuple[int, int],
    config_dir: str,
    registry: Optional[AssetRegistry],
) -> list[str]:
    """Render all clips for a Section 1 section."""
    rendered = []

    for clip in section.clips:
        meta = registry.get(clip.source_path) if registry else None
        video_path = _render_clip(clip, meta, resolution, config_dir)
        if video_path:
            rendered.append(video_path)

    return rendered


def _render_section2_segments(
    segments: list[ResolvedSegment],
    resolution: tuple[int, int],
    config_dir: str,
    registry: Optional[AssetRegistry],
) -> list[str]:
    """Render all Section 2 segments."""
    rendered = []

    for seg in segments:
        if seg.segment_type == "narration":
            # Render narration segment clips
            for clip in seg.clips:
                meta = registry.get(clip.source_path) if registry else None
                video_path = _render_clip(clip, meta, resolution, config_dir)
                if video_path:
                    rendered.append(video_path)

            # If no clips, generate a dark background for the narration duration
            if not seg.clips:
                bg = _generate_color_clip(resolution, seg.actual_duration, config_dir)
                rendered.append(bg)

        elif seg.segment_type == "music":
            if seg.background_image:
                # Music segment with album art background
                video = create_audio_visual_clip(
                    audio_path=seg.music_path,
                    background_image=seg.background_image,
                    resolution=resolution,
                    config_dir=config_dir,
                    duration=seg.actual_duration,
                    ken_burns=seg.ken_burns,
                )
                rendered.append(video)
            else:
                bg = _generate_color_clip(resolution, seg.actual_duration, config_dir)
                rendered.append(bg)

    return rendered


def _render_clip(
    clip: ResolvedClip,
    meta: Optional[AssetMetadata],
    resolution: tuple[int, int],
    config_dir: str,
) -> Optional[str]:
    """Render a single resolved clip to a normalized video file."""
    if clip.is_freeze_frame:
        return create_freeze_frame(
            source_path=clip.source_path,
            resolution=resolution,
            config_dir=config_dir,
            duration=clip.duration,
            trim=clip.trim,
        )

    if clip.clip_type == "image":
        return normalize_image(
            source_path=clip.source_path,
            resolution=resolution,
            config_dir=config_dir,
            duration=clip.duration,
            ken_burns=clip.ken_burns,
        )

    if clip.clip_type == "audio_visual":
        bg = clip.background_image or clip.source_path
        return create_audio_visual_clip(
            audio_path=clip.source_path,
            background_image=bg,
            resolution=resolution,
            config_dir=config_dir,
            duration=clip.duration,
            trim=clip.trim,
        )

    if clip.clip_type == "video":
        if meta is None:
            # Fallback: create a basic AssetMetadata
            meta = AssetMetadata(
                path=clip.source_path,
                duration=clip.duration,
                width=None, height=None, fps=None,
                has_video_stream=True, has_audio_stream=False,
                sample_rate=None, is_portrait=False, is_image=False,
                mtime=os.stat(clip.source_path).st_mtime,
                file_size=os.stat(clip.source_path).st_size,
            )
        return normalize_video(
            source_path=clip.source_path,
            meta=meta,
            resolution=resolution,
            config_dir=config_dir,
            trim=clip.trim,
            portrait_treatment=clip.portrait_treatment,
        )

    return None


def _image_to_video(
    image_path: str,
    duration: float,
    resolution: tuple[int, int],
    config_dir: str,
) -> str:
    """Convert a static image (title card) to a video clip."""
    return normalize_image(
        source_path=image_path,
        resolution=resolution,
        config_dir=config_dir,
        duration=duration,
    )


def _generate_color_clip(
    resolution: tuple[int, int],
    duration: float,
    config_dir: str,
) -> str:
    """Generate a solid dark background video clip."""
    w, h = resolution
    cache_dir = Path(config_dir) / "cache" / "generated"
    cache_dir.mkdir(parents=True, exist_ok=True)
    output = cache_dir / f"bg-{w}x{h}-{duration:.1f}s.mp4"

    if output.exists():
        return str(output)

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-f", "lavfi", "-i", f"color=c=0x0D0F12:s={w}x{h}:d={duration}:r=30",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p",
        str(output),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"Failed to generate color clip: {result.stderr[:300]}")

    return str(output)


def _concatenate_segments(segment_files: list[str], config_dir: str) -> str:
    """Concatenate video segments using FFmpeg concat demuxer."""
    cache_dir = Path(config_dir) / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    concat_list = cache_dir / "concat_list.txt"
    concat_output = cache_dir / "concat_video.mp4"

    # Write concat file
    with open(concat_list, "w") as f:
        for seg_file in segment_files:
            # Escape single quotes in paths
            safe_path = seg_file.replace("'", "'\\''")
            f.write(f"file '{safe_path}'\n")

    # Re-encode during concat to ensure consistent keyframes and timestamps.
    # Using -c copy is faster but causes seeking/display issues when clips
    # have different GOP structures (e.g., image-to-video vs real footage).
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-g", "30",  # keyframe every 1s at 30fps
        "-an",
        str(concat_output),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg concat failed: {result.stderr[:500]}")

    return str(concat_output)


def _final_encode(
    video_path: str,
    audio_path: str,
    output_path: str,
    resolution: tuple[int, int],
    draft: bool,
) -> None:
    """Final encode: mux video + audio into output MP4."""
    preset = "ultrafast" if draft else "medium"
    crf = "23" if draft else "18"

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-i", video_path,
        "-i", audio_path,
        "-c:v", "libx264", "-preset", preset, "-crf", crf,
        "-c:a", "aac", "-b:a", "192k",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-shortest",
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"Final encode failed: {result.stderr[:500]}")
