"""Normalize clips to target resolution via FFmpeg subprocess."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Optional

from pipeline.asset_registry import AssetMetadata


CACHE_DIR = "cache/normalized"


def _ease_expr(easing: str, duration: float) -> str:
    """Return an FFmpeg expression for progress [0..1] with easing applied.

    t is FFmpeg's built-in time-in-seconds variable.
    """
    p = f"(t/{duration})"  # linear progress 0→1
    if easing == "linear":
        return p
    elif easing == "ease_in":
        return f"({p}*{p})"
    elif easing == "ease_out":
        return f"(1-(1-{p})*(1-{p}))"
    else:  # ease_in_out (smoothstep)
        return f"({p}*{p}*(3-2*{p}))"


def _ken_burns_vf(
    w: int, h: int,
    kb: dict,
    duration: float,
) -> str:
    """Build a smooth Ken Burns filter with zoom, pan, and easing.

    Parameters in kb dict:
      start_scale, end_scale   — zoom level (1.0 = full image visible)
      start_anchor, end_anchor — focal point as (x, y) in [0..1]
      easing                   — linear, ease_in, ease_out, ease_in_out

    At scale=1.0 the full image is visible (fit + letterbox/pillarbox).
    Works in 4× output resolution so integer pixel steps are invisible.

    Requires the input to be a looped image stream (-loop 1 -t duration).
    """
    start_z = kb.get("start_scale", 1.0)
    end_z = kb.get("end_scale", 1.06)
    start_ax, start_ay = kb.get("start_anchor", (0.5, 0.5))
    end_ax, end_ay = kb.get("end_anchor", (0.5, 0.5))
    easing = kb.get("easing", "ease_in_out")

    # Work at 4× output resolution for sub-pixel smoothness
    m = 4
    mw = w * m
    mh = h * m

    # Normalize so min zoom = 1.0 (full image visible at lowest zoom)
    min_z = min(start_z, end_z)
    ns = start_z / min_z  # normalized start
    ne = end_z / min_z    # normalized end

    # Eased progress expression (0→1 over duration)
    p = _ease_expr(easing, duration)

    # Animated scale width: mw * lerp(ns, ne, eased_progress)
    scale_w = f"trunc(({mw}*({ns}+({ne}-{ns})*{p}))/2)*2"

    # Animated crop position: anchor interpolation
    # At anchor (ax, ay), the crop x = ax * (iw - mw), y = ay * (ih - mh)
    # We clamp to 0 to avoid negative offsets.
    ax_expr = f"({start_ax}+({end_ax}-{start_ax})*{p})"
    ay_expr = f"({start_ay}+({end_ay}-{start_ay})*{p})"
    crop_x = f"max(0,{ax_expr}*(iw-{mw}))"
    crop_y = f"max(0,{ay_expr}*(ih-{mh}))"

    return (
        # Fit image into 4× frame with dark padding (full image visible)
        f"scale={mw}:{mh}:force_original_aspect_ratio=decrease,"
        f"pad={mw}:{mh}:(ow-iw)/2:(oh-ih)/2:color=0D0F12,"
        # Animate scale
        f"scale=w='{scale_w}':h='-2':eval=frame,"
        # Crop with animated position for pan
        f"crop={mw}:{mh}:'{crop_x}':'{crop_y}',"
        # Downscale to output
        f"scale={w}:{h},"
        f"format=yuv420p"
    )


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
        "-r", "30",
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
    if ken_burns:
        kb_tag = (f"kb{ken_burns['start_scale']}-{ken_burns['end_scale']}"
                  f"-{ken_burns.get('start_anchor', (0.5, 0.5))}"
                  f"-{ken_burns.get('end_anchor', (0.5, 0.5))}"
                  f"-{ken_burns.get('easing', 'ease_in_out')}")
    else:
        kb_tag = "static"
    key = _cache_key(source_path, resolution, kb_tag)
    cache_path = cache_dir / f"{key}-{duration:.1f}s.mp4"

    if _is_cached(cache_path, source_path):
        return str(cache_path)

    fps = 30
    total_frames = int(duration * fps)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    cmd += ["-loop", "1", "-i", source_path, "-t", str(duration)]

    if ken_burns:
        vf = _ken_burns_vf(w, h, ken_burns, duration)
    else:
        # Static image → video: fit within frame, pillarbox/letterbox with dark bg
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
    ken_burns: Optional[dict] = None,
) -> str:
    """Create a video from audio + background image with progress bar. Returns video path."""
    w, h = resolution
    cache_dir = _ensure_cache_dir(config_dir)
    kb_tag = str(ken_burns) if ken_burns else "default"
    key = _cache_key(audio_path, resolution, f"av-{background_image}-{kb_tag}")
    cache_path = cache_dir / f"{key}-av.mp4"

    if _is_cached(cache_path, audio_path):
        return str(cache_path)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]

    # Audio input with optional trim
    if trim:
        cmd += ["-ss", str(trim[0]), "-t", str(trim[1] - trim[0])]
    cmd += ["-i", audio_path]

    # Background image input — looped for continuous stream
    cmd += ["-loop", "1", "-i", background_image]

    bar_h = 4
    bar_y = h - bar_h - 8
    accent = "0xC4612A"

    # Use provided ken_burns config, or default slow zoom
    kb = ken_burns or {"start_scale": 1.0, "end_scale": 1.06, "easing": "ease_in_out"}

    # Build Ken Burns filter for the image input [1:v]
    kb_vf = _ken_burns_vf(w, h, kb, duration)
    # Prefix with [1:v] input label, append progress bar and output label
    vf = (
        f"[1:v]{kb_vf},"
        f"drawbox=x=0:y={bar_y}:w='t/{duration}*{w}':h={bar_h}:"
        f"color={accent}:t=fill[base]"
    )

    cmd += [
        "-filter_complex", vf,
        "-map", "[base]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-r", "30",
        "-an",
        "-t", str(duration),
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
