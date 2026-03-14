"""Normalize clips to target resolution via FFmpeg subprocess."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Optional

from pipeline.asset_registry import AssetMetadata


CACHE_DIR = "cache/normalized"


def _ensure_cache_dir(config_dir: str) -> Path:
    cache = Path(config_dir) / CACHE_DIR
    cache.mkdir(parents=True, exist_ok=True)
    return cache


def _cache_key(source_path: str, resolution: tuple[int, int], treatment: Optional[str]) -> str:
    """Deterministic cache key from source path + params."""
    mtime = os.stat(source_path).st_mtime
    raw = f"{source_path}:{mtime}:{resolution}:{treatment}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _is_cached(cache_path: Path, source_path: str) -> bool:
    """Check if cached file exists and source hasn't changed."""
    if not cache_path.exists():
        return False
    return cache_path.stat().st_mtime >= os.stat(source_path).st_mtime


def normalize_video(
    source_path: str,
    meta: AssetMetadata,
    resolution: tuple[int, int],
    config_dir: str,
    trim: Optional[tuple[float, float]] = None,
    portrait_treatment: Optional[str] = None,
) -> str:
    """Normalize a video clip to target resolution. Returns path to normalized file."""
    w, h = resolution
    cache_dir = _ensure_cache_dir(config_dir)
    key = _cache_key(source_path, resolution, portrait_treatment)
    cache_path = cache_dir / f"{key}.mp4"

    if _is_cached(cache_path, source_path):
        return str(cache_path)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]

    # Input with optional trim
    if trim:
        cmd += ["-ss", str(trim[0]), "-t", str(trim[1] - trim[0])]
    cmd += ["-i", source_path]

    # Build filtergraph
    if meta.is_portrait and (portrait_treatment == "blur_zoom" or portrait_treatment is None):
        # Portrait: blur-mirror-panel treatment
        # Center strip = original scaled to height, flanking = blurred fill
        vf = (
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},boxblur=40:5[blurred];"
            f"[fg]scale=-2:{h}[center];"
            f"[blurred][center]overlay=(W-w)/2:(H-h)/2"
        )
    else:
        # Landscape or unknown: scale + pad to exact resolution
        vf = (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0D0F12"
        )

    cmd += [
        "-filter_complex" if meta.is_portrait else "-vf",
        vf,
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-an",  # strip audio from video normalization
        str(cache_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg normalize failed for {source_path}: {result.stderr[:500]}")

    return str(cache_path)


def normalize_image(
    source_path: str,
    resolution: tuple[int, int],
    config_dir: str,
    duration: float,
    ken_burns: Optional[dict] = None,
) -> str:
    """Convert a still image to a video clip at target resolution. Returns path to video file."""
    w, h = resolution
    cache_dir = _ensure_cache_dir(config_dir)
    kb_tag = f"kb{ken_burns['start_scale']}-{ken_burns['end_scale']}" if ken_burns else "static"
    key = _cache_key(source_path, resolution, kb_tag)
    cache_path = cache_dir / f"{key}-{duration:.1f}s.mp4"

    if _is_cached(cache_path, source_path):
        return str(cache_path)

    fps = 30
    total_frames = int(duration * fps)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    cmd += ["-loop", "1", "-i", source_path, "-t", str(duration)]

    if ken_burns:
        start_z = int(ken_burns["start_scale"] * 100)
        end_z = int(ken_burns["end_scale"] * 100)
        # zoompan: zoom linearly from start to end over all frames
        vf = (
            f"zoompan=z='if(eq(on,0),{start_z}/100,"
            f"{start_z}/100+on*({end_z}-{start_z})/100/{total_frames})':"
            f"d={total_frames}:s={w}x{h}:fps={fps},"
            f"format=yuv420p"
        )
    else:
        # Static image → video
        vf = (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0D0F12,"
            f"format=yuv420p"
        )

    cmd += [
        "-vf", vf,
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-r", str(fps),
        "-t", str(duration),
        str(cache_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg image-to-video failed for {source_path}: {result.stderr[:500]}")

    return str(cache_path)


def create_audio_visual_clip(
    audio_path: str,
    background_image: str,
    resolution: tuple[int, int],
    config_dir: str,
    duration: float,
    trim: Optional[tuple[float, float]] = None,
) -> str:
    """Create a video from audio + background image with progress bar. Returns video path."""
    w, h = resolution
    cache_dir = _ensure_cache_dir(config_dir)
    key = _cache_key(audio_path, resolution, f"av-{background_image}")
    cache_path = cache_dir / f"{key}-av.mp4"

    if _is_cached(cache_path, audio_path):
        return str(cache_path)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]

    # Audio input with optional trim
    if trim:
        cmd += ["-ss", str(trim[0]), "-t", str(trim[1] - trim[0])]
    cmd += ["-i", audio_path]

    # Background image input
    cmd += ["-loop", "1", "-i", background_image]

    # Filtergraph:
    # 1. Scale background image to 400x400, center on dark background
    # 2. Add subtle breathing scale (1.0 → 1.02 → 1.0, period=4s)
    # 3. Add orange progress bar at bottom
    bar_h = 4
    bar_y = h - bar_h - 8
    accent = "0xC4612A"

    vf = (
        # Scale image to 400x400 and center on background
        f"[1:v]scale=400:400:force_original_aspect_ratio=decrease,"
        f"pad=400:400:(ow-iw)/2:(oh-ih)/2:color=0D0F12[img];"
        # Create dark background
        f"color=c=0x0D0F12:s={w}x{h}:d={duration}:r=30[bg];"
        # Overlay centered image on background
        f"[bg][img]overlay=(W-w)/2:(H-h)/2-40[base];"
        # Add progress bar
        f"[base]drawbox=x=0:y={bar_y}:w='t/{duration}*{w}':h={bar_h}:"
        f"color={accent}:t=fill"
    )

    cmd += [
        "-filter_complex", vf,
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        "-pix_fmt", "yuv420p",
        "-t", str(duration),
        "-shortest",
        str(cache_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg audio-visual failed for {audio_path}: {result.stderr[:500]}")

    return str(cache_path)


def create_freeze_frame(
    source_path: str,
    resolution: tuple[int, int],
    config_dir: str,
    duration: float,
    trim: Optional[tuple[float, float]] = None,
) -> str:
    """Extract last frame from a video and hold it for duration. Returns video path."""
    w, h = resolution
    cache_dir = _ensure_cache_dir(config_dir)
    key = _cache_key(source_path, resolution, f"freeze-{duration:.1f}")
    cache_path = cache_dir / f"{key}-freeze.mp4"

    if _is_cached(cache_path, source_path):
        return str(cache_path)

    # First extract the last frame
    frame_path = cache_dir / f"{key}-lastframe.png"

    # Get to near the end of the clip
    seek_time = (trim[1] - 0.1) if trim else None

    extract_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    if seek_time:
        extract_cmd += ["-ss", str(max(0, seek_time))]
    extract_cmd += [
        "-i", source_path,
        "-vframes", "1",
        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
               f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0D0F12",
        str(frame_path),
    ]

    result = subprocess.run(extract_cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg frame extract failed: {result.stderr[:300]}")

    # Now make a video from that frame
    hold_cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-loop", "1", "-i", str(frame_path),
        "-t", str(duration),
        "-vf", "format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-r", "30",
        str(cache_path),
    ]

    result = subprocess.run(hold_cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg freeze-frame failed: {result.stderr[:300]}")

    return str(cache_path)
