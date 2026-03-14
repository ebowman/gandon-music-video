"""Probe all assets with ffprobe, classify, and cache metadata."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from pipeline.config_loader import ProjectConfig, SectionConfig, ClipConfig, SegmentConfig


class AssetError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(f"{len(errors)} asset error(s)")


@dataclass(frozen=True)
class AssetMetadata:
    path: str
    duration: Optional[float]
    width: Optional[int]
    height: Optional[int]
    fps: Optional[float]
    has_video_stream: bool
    has_audio_stream: bool
    sample_rate: Optional[int]
    is_portrait: bool
    is_image: bool
    mtime: float
    file_size: int


class AssetRegistry:
    """Registry of probed asset metadata, keyed by absolute path."""

    def __init__(self):
        self._assets: dict[str, AssetMetadata] = {}

    def get(self, path: str) -> Optional[AssetMetadata]:
        return self._assets.get(path)

    def register(self, meta: AssetMetadata):
        self._assets[meta.path] = meta

    def all_assets(self) -> list[AssetMetadata]:
        return list(self._assets.values())


def _ffprobe(path: str) -> dict:
    """Run ffprobe and return parsed JSON."""
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_format", "-show_streams",
        path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {result.stderr[:200]}")
    return json.loads(result.stdout)


def _probe_asset(path: str) -> AssetMetadata:
    """Probe a single asset file."""
    stat = os.stat(path)

    # Check if it's an image (skip ffprobe for images)
    ext = Path(path).suffix.lower()
    if ext in (".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"):
        from PIL import Image
        with Image.open(path) as img:
            w, h = img.size
        return AssetMetadata(
            path=path,
            duration=None,
            width=w,
            height=h,
            fps=None,
            has_video_stream=False,
            has_audio_stream=False,
            sample_rate=None,
            is_portrait=h > w,
            is_image=True,
            mtime=stat.st_mtime,
            file_size=stat.st_size,
        )

    # Probe with ffprobe
    data = _ffprobe(path)
    fmt = data.get("format", {})
    streams = data.get("streams", [])

    duration = float(fmt["duration"]) if "duration" in fmt else None

    video_stream = None
    audio_stream = None
    for s in streams:
        if s.get("codec_type") == "video" and s.get("width", 0) > 128:
            if video_stream is None:
                video_stream = s
        elif s.get("codec_type") == "audio":
            if audio_stream is None:
                audio_stream = s

    width = int(video_stream["width"]) if video_stream else None
    height = int(video_stream["height"]) if video_stream else None
    fps = None
    if video_stream and "r_frame_rate" in video_stream:
        parts = video_stream["r_frame_rate"].split("/")
        if len(parts) == 2 and int(parts[1]) > 0:
            fps = int(parts[0]) / int(parts[1])

    sample_rate = int(audio_stream["sample_rate"]) if audio_stream and "sample_rate" in audio_stream else None
    is_portrait = (height or 0) > (width or 0) if video_stream else False

    return AssetMetadata(
        path=path,
        duration=duration,
        width=width,
        height=height,
        fps=fps,
        has_video_stream=video_stream is not None,
        has_audio_stream=audio_stream is not None,
        sample_rate=sample_rate,
        is_portrait=is_portrait,
        is_image=False,
        mtime=stat.st_mtime,
        file_size=stat.st_size,
    )


_FONT_EXTENSIONS = {".ttf", ".otf", ".woff", ".woff2", ".ttc"}


def _collect_paths(project: ProjectConfig) -> set[str]:
    """Collect all asset paths referenced in the config (excluding fonts)."""
    paths: set[str] = set()

    # Fonts are validated for existence but not probed (not media files)

    for section in project.sections:
        if section.narration:
            paths.add(section.narration)
        if section.subtitle_file:
            paths.add(section.subtitle_file)

        if section.clips:
            for clip in section.clips:
                paths.add(clip.file)
                if clip.background_image:
                    paths.add(clip.background_image)

        if section.segments:
            for seg in section.segments:
                if seg.narration:
                    paths.add(seg.narration)
                if seg.file:
                    paths.add(seg.file)
                if seg.background_image:
                    paths.add(seg.background_image)
                if seg.clips:
                    for clip in seg.clips:
                        paths.add(clip.file)
                        if clip.background_image:
                            paths.add(clip.background_image)

    return paths


def probe_all_assets(project: ProjectConfig) -> AssetRegistry:
    """Probe all referenced assets. Raises AssetError if any are missing."""
    paths = _collect_paths(project)
    registry = AssetRegistry()
    errors = []

    # Also check font files exist (but don't probe them)
    font_paths = set()
    if project.style.font_heading:
        font_paths.add(project.style.font_heading)
    if project.style.font_body:
        font_paths.add(project.style.font_body)

    all_check = paths | font_paths

    # Check all files exist first (fail-all-before-stop)
    missing = [p for p in all_check if not os.path.exists(p)]
    if missing:
        errors = [f"Asset not found: {p}" for p in sorted(missing)]
        raise AssetError(errors)

    # Probe all existing files
    for path in sorted(paths):
        try:
            meta = _probe_asset(path)
            registry.register(meta)
        except Exception as e:
            errors.append(f"Failed to probe {path}: {e}")

    if errors:
        raise AssetError(errors)

    return registry


def probe_narration_durations(project: ProjectConfig) -> dict[str, float]:
    """Probe only narration files for the timing command. Returns {section_id: duration_seconds}."""
    durations: dict[str, float] = {}

    for section in project.sections:
        if section.ib_section == 1 and section.narration:
            if os.path.exists(section.narration):
                meta = _probe_asset(section.narration)
                if meta.duration is not None:
                    durations[section.id] = meta.duration

        if section.ib_section == 2 and section.segments:
            for i, seg in enumerate(section.segments):
                if seg.type == "narration" and seg.narration:
                    if os.path.exists(seg.narration):
                        meta = _probe_asset(seg.narration)
                        if meta.duration is not None:
                            key = f"{section.id}:seg{i}"
                            # Respect trim on narration segments
                            if seg.trim:
                                durations[key] = seg.trim[1] - seg.trim[0]
                            else:
                                durations[key] = meta.duration
                elif seg.type == "music" and seg.trim:
                    key = f"{section.id}:seg{i}"
                    durations[key] = seg.trim[1] - seg.trim[0]

    return durations


def list_assets_report(project: ProjectConfig) -> str:
    """Generate a text report of all assets."""
    paths = _collect_paths(project)
    lines = ["ASSETS\n"]

    for path in sorted(paths):
        exists = os.path.exists(path)
        if exists:
            try:
                meta = _probe_asset(path)
                info_parts = []
                if meta.is_image:
                    info_parts.append(f"{meta.width}x{meta.height}")
                else:
                    if meta.duration:
                        m, s = divmod(int(meta.duration), 60)
                        info_parts.append(f"{m}:{s:02d}")
                    if meta.width and meta.height:
                        info_parts.append(f"{meta.width}x{meta.height}")
                info = "  ".join(info_parts)
                lines.append(f"  {path}  {info}")
            except Exception as e:
                lines.append(f"  {path}  [ERROR: {e}]")
        else:
            lines.append(f"  {path}  [MISSING]")

    return "\n".join(lines)
