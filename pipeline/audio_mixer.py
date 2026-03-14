"""Mix narration + music audio tracks with ducking."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

from pipeline.config_loader import ProjectConfig
from pipeline.asset_registry import AssetRegistry
from pipeline.timeline_builder import Timeline, ResolvedSection, ResolvedSegment


def mix_audio(
    project: ProjectConfig,
    registry: AssetRegistry,
    timeline: Timeline,
) -> str:
    """
    Build the final mixed audio track.

    Audio states:
    - narrating: narration at 0dB, music at music_under_narration_db (-18dB default)
    - music_full: music at music_solo_db (-6dB default), no narration
    - transition: linear ramp over duck_ramp_duration (1.5s default)

    Returns path to the mixed audio WAV file.
    """
    cache_dir = Path(project.config_dir) / "cache" / "audio"
    cache_dir.mkdir(parents=True, exist_ok=True)
    output_path = cache_dir / "mixed_audio.wav"

    # Collect all narration files in timeline order with their absolute start times
    narration_segments = _collect_narration_segments(timeline)
    music_segments = _collect_music_segments(timeline)

    if not narration_segments and not music_segments:
        # Generate silence for the full duration
        return _generate_silence(output_path, timeline.total_duration)

    # Strategy: build narration track and music track separately, then mix
    narration_track = _build_narration_track(
        narration_segments, timeline.total_duration, cache_dir
    )

    if music_segments:
        music_track = _build_music_track(
            music_segments, timeline.total_duration,
            project.audio, cache_dir
        )
        # Mix narration + music with ducking
        return _mix_tracks(
            narration_track, music_track,
            narration_segments, project.audio,
            timeline.total_duration, output_path
        )
    else:
        return narration_track


def _collect_narration_segments(timeline: Timeline) -> list[dict]:
    """Collect narration audio files with their absolute start times."""
    segments = []

    for section in timeline.sections:
        if section.ib_section == 1 and section.narration_path:
            segments.append({
                "path": section.narration_path,
                "abs_start": section.abs_start,
                "duration": section.actual_duration,
                "type": "narration",
            })

    # Section 2 narration segments
    for seg in timeline.section2_segments:
        if seg.segment_type == "narration" and seg.narration_path:
            abs_start = timeline.section2_start + seg.abs_start
            segments.append({
                "path": seg.narration_path,
                "abs_start": abs_start,
                "duration": seg.actual_duration,
                "type": "narration",
            })

    return segments


def _collect_music_segments(timeline: Timeline) -> list[dict]:
    """Collect music audio files with their absolute start times."""
    segments = []

    for seg in timeline.section2_segments:
        if seg.segment_type == "music" and seg.music_path:
            abs_start = timeline.section2_start + seg.abs_start
            segments.append({
                "path": seg.music_path,
                "abs_start": abs_start,
                "duration": seg.actual_duration,
                "type": "music",
            })

    return segments


def _generate_silence(output_path: Path, duration: float) -> str:
    """Generate a silent audio file."""
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo",
        "-t", str(duration),
        "-c:a", "pcm_s16le",
        str(output_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"Failed to generate silence: {result.stderr[:300]}")
    return str(output_path)


def _build_narration_track(
    segments: list[dict],
    total_duration: float,
    cache_dir: Path,
) -> str:
    """Build a single narration track with all narrations placed at their absolute times."""
    output = cache_dir / "narration_track.wav"

    if not segments:
        return _generate_silence(output, total_duration)

    # Use FFmpeg amix with adelay to place each narration at its correct time
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]

    # Add silence base
    cmd += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo"]

    # Add each narration file
    for seg in segments:
        cmd += ["-i", seg["path"]]

    # Build filter complex
    n = len(segments)
    filters = []

    for i, seg in enumerate(segments):
        delay_ms = int(seg["abs_start"] * 1000)
        input_idx = i + 1  # 0 is the silence base
        filters.append(
            f"[{input_idx}:a]aresample=48000,adelay={delay_ms}|{delay_ms}[n{i}]"
        )

    # Mix all together
    mix_inputs = "[0:a]" + "".join(f"[n{i}]" for i in range(n))
    filters.append(f"{mix_inputs}amix=inputs={n + 1}:duration=first:dropout_transition=0[out]")

    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", "[out]",
        "-t", str(total_duration),
        "-c:a", "pcm_s16le",
        str(output),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"Failed to build narration track: {result.stderr[:500]}")

    return str(output)


def _build_music_track(
    segments: list[dict],
    total_duration: float,
    audio_config,
    cache_dir: Path,
) -> str:
    """Build a single music track with all music placed at their absolute times."""
    output = cache_dir / "music_track.wav"

    if not segments:
        return _generate_silence(output, total_duration)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]

    # Silence base
    cmd += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo"]

    # Add each music file
    for seg in segments:
        cmd += ["-i", seg["path"]]

    n = len(segments)
    filters = []

    for i, seg in enumerate(segments):
        delay_ms = int(seg["abs_start"] * 1000)
        input_idx = i + 1
        # Music at solo level by default (ducking applied during final mix)
        solo_db = audio_config.music_solo_db
        filters.append(
            f"[{input_idx}:a]aresample=48000,"
            f"volume={solo_db}dB,"
            f"adelay={delay_ms}|{delay_ms}[m{i}]"
        )

    mix_inputs = "[0:a]" + "".join(f"[m{i}]" for i in range(n))
    filters.append(f"{mix_inputs}amix=inputs={n + 1}:duration=first:dropout_transition=0[out]")

    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", "[out]",
        "-t", str(total_duration),
        "-c:a", "pcm_s16le",
        str(output),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"Failed to build music track: {result.stderr[:500]}")

    return str(output)


def _mix_tracks(
    narration_path: str,
    music_path: str,
    narration_segments: list[dict],
    audio_config,
    total_duration: float,
    output_path: Path,
) -> str:
    """Mix narration + music with ducking during narration sections."""
    # Build volume expression for music ducking
    # During narration: duck to music_under_narration_db
    # Otherwise: keep at current level (already at music_solo_db)
    # Ramp: duck_ramp_duration seconds linear transition

    duck_db = audio_config.music_under_narration_db - audio_config.music_solo_db  # relative duck
    ramp = audio_config.duck_ramp_duration

    # Build enable expression for volume filter
    # We need to duck the music whenever narration is active
    volume_expr = _build_duck_expression(narration_segments, duck_db, ramp, total_duration)

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-i", narration_path,
        "-i", music_path,
        "-filter_complex",
        f"[1:a]{volume_expr}[ducked];"
        f"[0:a][ducked]amix=inputs=2:duration=first:dropout_transition=0[out]",
        "-map", "[out]",
        "-t", str(total_duration),
        "-c:a", "pcm_s16le",
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"Failed to mix audio: {result.stderr[:500]}")

    return str(output_path)


def _build_duck_expression(
    narration_segments: list[dict],
    duck_db: float,
    ramp: float,
    total_duration: float,
) -> str:
    """Build an FFmpeg volume filter expression for music ducking.

    During narration: apply duck_db attenuation.
    At transitions: linear ramp over `ramp` seconds.
    """
    if not narration_segments:
        return "anull"

    # For simplicity, use multiple volume filters with enable expressions
    # Each narration segment ducks the music by duck_db
    filters = []
    for seg in narration_segments:
        start = seg["abs_start"]
        end = start + seg["duration"]
        ramp_in_start = max(0, start - ramp)
        ramp_out_end = min(total_duration, end + ramp)

        # Use volume filter with enable for this segment
        # The expression ramps down over `ramp` seconds before narration starts
        # and ramps back up over `ramp` seconds after narration ends
        filters.append(
            f"volume=enable='between(t,{ramp_in_start},{ramp_out_end})':"
            f"volume='{_ramp_expr(start, end, ramp, duck_db)}':eval=frame"
        )

    return ",".join(filters) if filters else "anull"


def _ramp_expr(start: float, end: float, ramp: float, duck_db: float) -> str:
    """Build a volume expression that ramps down before `start` and up after `end`.

    Returns a dB-based expression. FFmpeg volume filter interprets this as a multiplier
    when using dB suffix, so we compute in linear domain.
    """
    # Convert duck_db to linear multiplier
    import math
    duck_linear = math.pow(10, duck_db / 20)

    ramp_in_start = max(0, start - ramp)
    ramp_out_end = end + ramp

    # Piecewise:
    # [ramp_in_start, start): ramp from 1.0 to duck_linear
    # [start, end): hold at duck_linear
    # [end, ramp_out_end): ramp from duck_linear to 1.0
    return (
        f"if(lt(t,{start}),"
        f"1.0-(1.0-{duck_linear:.6f})*(t-{ramp_in_start:.3f})/{ramp:.3f},"
        f"if(lt(t,{end}),"
        f"{duck_linear:.6f},"
        f"{duck_linear:.6f}+(1.0-{duck_linear:.6f})*(t-{end:.3f})/{ramp:.3f}))"
    )
