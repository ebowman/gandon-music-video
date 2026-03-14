# Architecture: IB Music CMM Video Assembly Pipeline

## A — Architecture

---

### 1. System Design: Data Flow

The pipeline is a linear transformation with a single fan-out (one config → many intermediate clips → one composed timeline → one output file). There are no cycles. The only external side effects are filesystem reads (assets) and writes (cache, output).

```
  ┌─────────────────────────────────────────────────────────────────────┐
  │                          video.yaml                                 │
  │                      (YAML config file)                             │
  └───────────────────────────┬─────────────────────────────────────────┘
                              │ parse + schema validate
                              ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │                      config_loader                                  │
  │   ProjectConfig  ·  StyleConfig  ·  AudioConfig  ·  SectionConfig  │
  └────────┬──────────────────┬────────────────────────────────────────┘
           │                  │ asset paths
           │ ProjectConfig    ▼
           │         ┌────────────────────┐
           │         │   asset_registry   │  ffprobe all assets → AssetMetadata
           │         │   (ffprobe pass)   │  classify: video/image/audio_visual/
           │         └────────┬───────────┘  narration/music/font
           │                  │ AssetMetadata[]
           │ ProjectConfig    │
           └──────────┬───────┘
                      │ ProjectConfig + AssetMetadata[]
                      ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │                     timeline_builder                                │
  │                                                                     │
  │  1. Resolve section durations (narration file → ResolvedSection)   │
  │  2. Resolve Section 2 segments (ResolvedSegment[])                 │
  │  3. Assign absolute timecodes                                       │
  │  4. Validate: total ≤900s, Section 2 ≤420s, gaps ≤90s            │
  │  5. Emit TimelinePlan                                               │
  └────────┬────────────────────────────────────────────────────────────┘
           │ TimelinePlan
           │
           ├──────────────────────────────────────────────────────────┐
           │ per clip/segment                                          │
           ▼                                                           │
  ┌──────────────────────┐     ┌──────────────────────┐              │
  │    clip_factory       │     │   text_renderer       │              │
  │                       │     │                       │              │
  │  FFmpeg subprocess:   │     │  PIL/Pillow:          │              │
  │  · pre-trim           │     │  · title cards        │              │
  │  · normalize 1280x720 │     │  · lower thirds       │              │
  │  · portrait treatment │     │  · subtitle frames    │              │
  │  · Ken Burns filter   │     │  · audio-vis display  │              │
  │  · audio-vis render   │     │                       │              │
  │  · cache to cache/    │     │  → PNG frames         │              │
  └──────────┬───────────┘     └──────────┬────────────┘              │
             │ normalized clips            │ rendered image clips       │
             │ (MoviePy VideoClip objects) │ (MoviePy ImageClip)        │
             └──────────────┬─────────────┘                            │
                            │                           TimelinePlan   │
                            ▼                                          │
  ┌─────────────────────────────────────────────────────────────────────┘
  │                   timeline_builder (compose pass)
  │
  │  MoviePy:
  │  · concatenate normalized clips per section
  │  · insert title cards at section boundaries
  │  · apply cross-dissolve transitions within sections
  │  · apply fade-to-black transitions between sections
  │  → composite_video (no audio yet)
  └────────────────────────┬────────────────────────────────────────────
                           │ composite VideoClip (muted)
                           ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │                       audio_mixer                                   │
  │                                                                     │
  │  FFmpeg filter graph (ffmpeg-python):                               │
  │  · load narration tracks (one per section / per segment)           │
  │  · load clip audio tracks (from normalized clips)                  │
  │  · load music tracks (Section 2 music segments)                    │
  │  · duck clip audio at music_under_narration_db during narration    │
  │  · ramp music to music_solo_db during music segments               │
  │  · 1.5s linear ramp at all state transitions                       │
  │  · normalize all audio to 48kHz before mixing                      │
  │  → mixed_audio.aac (temp file)                                     │
  └────────────────────────┬────────────────────────────────────────────
                           │ mixed_audio.aac + composite_video
                           ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │                         encoder                                     │
  │                                                                     │
  │  FFmpeg subprocess (final encode pass):                             │
  │  · mux video + mixed audio                                         │
  │  · H.264 via VideoToolbox (macOS HW accel) or libx264 fallback     │
  │  · AAC audio, 48kHz, 192kbps                                       │
  │  · write render manifest (asset checksums, timecodes)              │
  │  → output/submission.mp4                                           │
  └─────────────────────────────────────────────────────────────────────┘
```

**CLI commands that short-circuit the pipeline:**

```
ib-video timing      → config_loader + asset_registry (narration only) → report
ib-video validate    → config_loader + asset_registry + timeline_builder → report
ib-video plan        → config_loader + timeline_builder (no ffprobe) → text table
ib-video list-assets → config_loader + asset_registry → report
ib-video build       → full pipeline
```

---

### 2. File/Module Layout

```
gandon-music-video/
│
├── video.yaml                        # master config (paths relative to here)
├── requirements.txt
├── setup.py                          # or pyproject.toml
├── .gitignore
│
├── assets/                           # source media — already exists
│   ├── audio/                        # recording-01.mov, recording-02-long.mov, etc.
│   │   ├── recording-01.mov
│   │   ├── recording-02-long.mov
│   │   ├── recording-03.mov
│   │   ├── track1.wav                # EP masters (to be added)
│   │   ├── track2.wav
│   │   └── track3.wav
│   ├── images/                       # album-cover-v1.jpeg, sketch-*.jpeg, etc.
│   │   ├── album-cover-v1.jpeg
│   │   ├── album-cover-v2.jpeg
│   │   ├── album-art-wip-procreate.jpeg
│   │   ├── sketch-figure.jpeg
│   │   └── sketch-snake.jpeg
│   ├── video/                        # session-hd-*.mov, phone-footage-portrait.mov
│   │   ├── session-hd-01.mov
│   │   ├── session-hd-02.mov
│   │   ├── session-hd-03.mov
│   │   ├── session-hd-04.mov
│   │   └── phone-footage-portrait.mov
│   ├── narration/                    # student-recorded narration WAVs (to be added)
│   │   ├── intro.wav
│   │   ├── plan.wav
│   │   ├── development.wav
│   │   ├── evaluation.wav
│   │   ├── final-ep-intro.wav
│   │   ├── final-bridge-1-2.wav
│   │   ├── final-bridge-2-3.wav
│   │   └── ...
│   ├── subtitles/                    # optional .srt files (to be added)
│   │   ├── intro.srt
│   │   └── ...
│   └── fonts/                        # bundled OTF fonts (to be added)
│       ├── CormorantGaramond-Light.otf
│       ├── CormorantGaramond-Regular.otf
│       ├── Inter-Light.otf
│       └── Inter-Regular.otf
│
├── pipeline/                         # installable Python package
│   ├── __init__.py
│   ├── cli.py                        # click entry point; routes subcommands
│   ├── config_loader.py              # YAML parse → ProjectConfig dataclasses
│   ├── asset_registry.py             # ffprobe all assets → AssetMetadata; classify
│   ├── clip_factory.py               # any input → normalized 1280x720 MoviePy clip
│   ├── text_renderer.py              # PIL: title cards, lower thirds, subtitles
│   ├── timeline_builder.py           # ResolvedSection/Segment → TimelinePlan → compose
│   ├── audio_mixer.py                # ffmpeg-python filter graph; ducking, ramping
│   ├── transition_engine.py          # crossfade, fade-to-black helpers (MoviePy)
│   └── encoder.py                    # final FFmpeg mux + encode pass
│
├── cache/                            # intermediate renders (gitignored)
│   ├── clips/                        # normalized clip files, keyed by hash
│   │   ├── <sha256>.mp4              # e.g. session-hd-01_trim-0-90_720p.mp4
│   │   └── ...
│   ├── frames/                       # PIL-rendered PNG frames for title cards, etc.
│   │   ├── title_introduction.png
│   │   ├── title_final_product.png
│   │   └── ...
│   └── audio/                        # intermediate mixed audio
│       └── mixed_audio.aac
│
├── output/                           # final renders (gitignored)
│   ├── submission.mp4
│   └── render_manifest.json          # asset checksums, timecodes, build timestamp
│
├── tests/
│   ├── __init__.py
│   ├── conftest.py                   # shared fixtures: minimal config, stub assets
│   ├── unit/
│   │   ├── test_config_loader.py     # parse valid/invalid YAML; dataclass field types
│   │   ├── test_asset_registry.py    # ffprobe mock; classify by extension+streams
│   │   ├── test_clip_factory.py      # portrait treatment logic; freeze-frame logic
│   │   ├── test_text_renderer.py     # PIL output dimensions; font loading
│   │   ├── test_timeline_builder.py  # duration resolution; timecode assignment;
│   │   │                             #   validation rules (900s±5s, ≤420s, gaps)
│   │   ├── test_audio_mixer.py       # filter graph structure; duck levels
│   │   ├── test_transition_engine.py # crossfade/fade output clip duration
│   │   └── test_encoder.py           # FFmpeg command construction; codec flags
│   └── integration/
│       ├── test_timing_command.py    # timing report with stub narration files
│       ├── test_validate_command.py  # validate catches all P0 violations
│       └── test_build_draft.py       # end-to-end draft render with minimal assets
│
└── docs/
    ├── prd/
    │   └── video-assembly-pipeline.md
    ├── architecture.md               # this file
    ├── breakdown.md
    └── assessment-guide.pdf
```

---

### 3. Dependency Graph Between Modules

```
                    ┌─────────────────┐
                    │   cli.py        │  entry point; depends on all
                    └────────┬────────┘
                             │ imports
          ┌──────────────────┼───────────────────────────┐
          │                  │                           │
          ▼                  ▼                           ▼
  ┌──────────────┐  ┌──────────────────┐      ┌─────────────────┐
  │config_loader │  │ asset_registry   │      │   encoder       │
  │              │  │                  │      │                 │
  │ (no pipeline │  │ depends on:      │      │ depends on:     │
  │  deps)       │  │  config_loader   │      │  config_loader  │
  └──────┬───────┘  └────────┬─────────┘      └────────┬────────┘
         │                   │                          │
         │     ┌─────────────┘                          │
         │     │                                        │
         ▼     ▼                                        │
  ┌─────────────────────┐   ┌──────────────────┐        │
  │  timeline_builder   │   │  clip_factory    │        │
  │                     │   │                  │        │
  │  depends on:        │   │  depends on:     │        │
  │   config_loader     │   │   config_loader  │        │
  │   asset_registry    │   │   asset_registry │        │
  └──────────┬──────────┘   └────────┬─────────┘        │
             │                       │                  │
             │     ┌─────────────────┘                  │
             │     │                                    │
             ▼     ▼                                    │
  ┌─────────────────────┐   ┌──────────────────┐        │
  │  transition_engine  │   │  text_renderer   │        │
  │                     │   │                  │        │
  │  depends on:        │   │  depends on:     │        │
  │   (MoviePy only,    │   │   config_loader  │        │
  │    no pipeline      │   │   (PIL only,     │        │
  │    deps)            │   │    no pipeline   │        │
  └──────────┬──────────┘   │    deps)         │        │
             │              └────────┬─────────┘        │
             │                       │                  │
             └───────────┬───────────┘                  │
                         │                              │
                         ▼                              │
              ┌──────────────────┐                      │
              │   audio_mixer    │                      │
              │                  │                      │
              │  depends on:     │                      │
              │   config_loader  │                      │
              │   timeline_builder◄──────────────────── │
              └──────────┬───────┘                      │
                         │                              │
                         └──────────────────────────────┘
                                    feeds encoder
```

**Import order (no circular deps):**
1. `config_loader` — pure Python + PyYAML, no pipeline imports
2. `asset_registry` — imports `config_loader`
3. `transition_engine` — imports MoviePy only, no pipeline imports
4. `text_renderer` — imports `config_loader`, PIL only
5. `clip_factory` — imports `config_loader`, `asset_registry`
6. `timeline_builder` — imports `config_loader`, `asset_registry`
7. `audio_mixer` — imports `config_loader`, `timeline_builder`
8. `encoder` — imports `config_loader`
9. `cli` — imports all of the above

**Isolation for testing:**

| Module | Testable in isolation? | Mock surface |
|---|---|---|
| `config_loader` | Yes — no deps | None needed |
| `asset_registry` | Yes | Mock `subprocess.run` (ffprobe) |
| `text_renderer` | Yes | Mock config; assert PIL Image dimensions |
| `transition_engine` | Yes | Pass synthetic MoviePy clips |
| `clip_factory` | Yes | Mock `asset_registry`; stub FFmpeg subprocess |
| `timeline_builder` | Yes | Mock `asset_registry`; no render calls |
| `audio_mixer` | Yes | Mock `timeline_builder` output; check filter graph structure |
| `encoder` | Yes | Check FFmpeg command args; no actual encode needed |

---

### 4. Key Interfaces (Python Dataclasses)

All dataclasses are defined in `pipeline/config_loader.py` (parsed from config) and `pipeline/timeline_builder.py` (resolved/derived). They are the contracts between modules.

```python
# pipeline/config_loader.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal, Optional


@dataclass(frozen=True)
class StyleConfig:
    font_heading: str               # path to OTF file
    font_body: str                  # path to OTF file
    background_color: str           # hex string e.g. "#0D0F12"
    text_color: str
    accent_color: str
    title_card_duration: float      # seconds
    crossfade_duration: float       # seconds (0.8–1.2)
    section_fade_duration: float    # seconds (0.5)


@dataclass(frozen=True)
class AudioConfig:
    narration_level_db: float       # 0.0 (pass-through)
    music_under_narration_db: float # -18.0
    music_solo_db: float            # -6.0
    duck_ramp_duration: float       # 1.5 seconds


@dataclass(frozen=True)
class ClipConfig:
    type: Literal["video", "image", "audio_visual"]
    file: str                       # path relative to config
    trim: Optional[tuple[float, float]] = None   # [start, end] seconds
    duration: Optional[float] = None             # for image/audio_visual
    ken_burns: Optional[dict] = None             # {start_scale, end_scale}
    portrait_treatment: Optional[Literal["blur_zoom"]] = None
    background_image: Optional[str] = None       # for audio_visual


@dataclass(frozen=True)
class LowerThirdConfig:
    text: str
    at: float       # seconds from section start
    duration: float # seconds to display


@dataclass(frozen=True)
class SegmentConfig:
    """One item in Section 2's interleaved sequence."""
    type: Literal["narration", "music"]
    # narration segments
    narration: Optional[str] = None             # path to WAV
    clips: Optional[list[ClipConfig]] = None
    # music segments
    label: Optional[str] = None
    file: Optional[str] = None                  # path to WAV/audio
    background_image: Optional[str] = None
    trim: Optional[tuple[float, float]] = None  # [start, end] seconds


@dataclass(frozen=True)
class SectionConfig:
    id: str
    label: str
    section_number: str                          # "01" through "05"
    ib_section: Literal[1, 2]
    duration: Optional[float] = None            # planning target; not authoritative
    narration: Optional[str] = None             # Section 1: path to WAV
    subtitle_file: Optional[str] = None
    clips: Optional[list[ClipConfig]] = None    # Section 1
    lower_thirds: Optional[list[LowerThirdConfig]] = None
    segments: Optional[list[SegmentConfig]] = None  # Section 2 only
    track_listing: Optional[list[str]] = None   # Section 2 only


@dataclass(frozen=True)
class ProjectConfig:
    title: str
    subtitle: str
    student_name: str
    candidate_number: str
    output_file: str
    resolution: tuple[int, int]     # (1280, 720)
    fps: int                        # 30
    style: StyleConfig
    audio: AudioConfig
    sections: list[SectionConfig]
    config_dir: str                 # absolute path to directory containing video.yaml
```

```python
# pipeline/asset_registry.py

@dataclass(frozen=True)
class AssetMetadata:
    path: str                       # absolute path
    asset_type: Literal[
        "video",
        "image",
        "audio_visual",  # audio file + still bg (recording-*.mov with no HD video)
        "narration",     # WAV for narration
        "music",         # WAV/audio for EP tracks
        "font",          # OTF font file
    ]
    duration: Optional[float]       # seconds; None for fonts/images
    width: Optional[int]
    height: Optional[int]
    fps: Optional[float]
    has_video_stream: bool
    has_audio_stream: bool
    sample_rate: Optional[int]      # Hz; for audio assets
    mtime: float                    # file modification time; used for cache invalidation
    file_size: int                  # bytes
```

```python
# pipeline/timeline_builder.py

@dataclass(frozen=True)
class ResolvedSection:
    """Section 1: duration resolved from narration file."""
    section_config: SectionConfig
    narration_duration: float       # actual seconds from ffprobe
    declared_duration: float        # from config (planning target)
    duration_delta: float           # narration_duration - declared_duration
    actual_duration: float          # = narration_duration (authoritative)
    clip_total_duration: float      # sum of clip durations as-configured
    needs_freeze_frame: bool        # clip_total < actual_duration → hold last frame
    trim_warning: bool              # clip_total > actual_duration → last clip trimmed


@dataclass(frozen=True)
class ResolvedSegment:
    """One segment within Section 2."""
    segment_config: SegmentConfig
    segment_type: Literal["narration", "music"]
    actual_duration: float          # narration→ffprobe; music→trim[1]-trim[0]
    abs_start: float                # absolute timecode from video start
    abs_end: float                  # abs_start + actual_duration


@dataclass(frozen=True)
class TimelineEntry:
    """One atomic unit in the flat timeline (clip, title card, or transition placeholder)."""
    entry_type: Literal[
        "title_card",
        "clip",
        "freeze_frame",
        "audio_visual",
        "music_segment",  # Section 2 music: audio + still image
    ]
    abs_start: float                # seconds from video start
    abs_end: float
    source_path: Optional[str]      # resolved absolute path to source file
    clip_trim: Optional[tuple[float, float]]  # trim within source file
    background_image: Optional[str]
    ken_burns: Optional[dict]
    portrait_treatment: Optional[str]
    lower_thirds: list[dict]        # [{text, at_abs, duration}]  at_abs is absolute
    narration_path: Optional[str]   # which narration file covers this entry
    audio_state: Literal["narrating", "music_full"]
    section_id: str
    label: Optional[str]


@dataclass(frozen=True)
class TimelinePlan:
    """The fully resolved, validated sequence of clips with absolute timecodes."""
    entries: list[TimelineEntry]
    resolved_sections: list[ResolvedSection]    # Section 1 sections
    resolved_segments: list[ResolvedSegment]    # Section 2 segments
    total_duration: float                       # seconds
    section1_duration: float
    section2_duration: float
    section2_start: float
    is_valid: bool
    validation_errors: list[str]
    validation_warnings: list[str]
```

---

### 5. FFmpeg Strategy: Boundary Between Tools

The boundary is drawn to play to each tool's strengths and avoid known failure modes.

| Operation | Tool | Rationale |
|---|---|---|
| Asset probing (duration, resolution, streams) | `ffprobe` via `subprocess.run` | Single source of truth for all media metadata |
| Pre-trim clips before MoviePy loads them | `ffmpeg` subprocess | Prevents MoviePy memory explosion on long source files |
| Portrait video treatment (blur-zoom panels) | `ffmpeg` subprocess filter chain | `scale`, `crop`, `boxblur`, `overlay` in a single pass; MoviePy has no equivalent |
| Ken Burns (slow pan/zoom on images) | `ffmpeg` subprocess with `zoompan` filter | Frame-accurate; MoviePy's resize per-frame is slow and produces artifacts |
| Audio normalization to 48kHz | `ffmpeg` subprocess | All assets normalized before any mixing; ensures deterministic sample alignment |
| Narration ducking / audio mixing | `ffmpeg-python` filter graph | `[narr][clip_audio]amix`, `volume` with `enable='between(t,...)'` expressions; native and accurate. MoviePy float32 round-trip introduces artifacts |
| Audio state ramp (1.5s duck/unduck) | `ffmpeg-python` `volume` filter with `eval=frame` | Linear ramp via volume expression: `min(1, t/1.5)` |
| Title card image generation | `PIL/Pillow` | Reliable OTF font rendering without ImageMagick; outputs PNG → MoviePy `ImageClip` |
| Lower-third overlay generation | `PIL/Pillow` | Same: consistent typography without system font dependency |
| Subtitle frame generation | `PIL/Pillow` | Soft gradient bar + Inter text; baked into video as burned subtitles |
| Clip sequence assembly (concatenation, title cards) | `MoviePy 1.0.3` | Handles the timeline graph of `VideoFileClip` + `ImageClip` concatenation cleanly |
| Cross-dissolve transitions between clips | `MoviePy` `CompositeVideoClip` + `CrossFadeIn` | MoviePy's transition primitives are adequate for simple dissolves |
| Fade-to-black between sections | `MoviePy` `fadeout`/`fadein` | Simple; no precision required |
| Final H.264 encode + AAC mux | `ffmpeg` subprocess | `VideoToolbox` HW accel (`-vcodec h264_videotoolbox`); MoviePy's `write_videofile` doesn't expose VideoToolbox |
| Draft mode (480p fast render) | `ffmpeg` subprocess with `-vf scale=854:480 -preset ultrafast` | Full control over encode params |

**The invariant**: MoviePy never touches audio mixing or final encoding. It is used exclusively for the video timeline assembly step. All audio work happens in FFmpeg filter graphs. All pixel-level text/graphics work happens in PIL.

---

### 6. Caching Strategy

#### What Gets Cached

| Cache Target | Cache Location | Cache Key | Invalidation Trigger |
|---|---|---|---|
| Normalized video clip (trimmed, 1280x720, portrait-treated) | `cache/clips/<key>.mp4` | SHA-256 of: source path + trim params + resolution + portrait_treatment flag | Source file `mtime` changes, or any of the key params change |
| Ken Burns rendered clip (image → animated MP4) | `cache/clips/<key>.mp4` | SHA-256 of: source path + duration + ken_burns params + resolution | Source file `mtime` changes |
| Audio-visual rendered clip (audio + still → MP4) | `cache/clips/<key>.mp4` | SHA-256 of: audio path + image path + duration | Either source file `mtime` changes |
| Title card PNG | `cache/frames/title_<section_id>.png` | SHA-256 of: section label + section number + style params (colors, fonts, font sizes) | Style config changes or section label changes |
| Lower-third PNG | `cache/frames/lower_<hash>.png` | SHA-256 of: text + style params | Style or text changes |
| Asset metadata (ffprobe output) | `cache/metadata.json` | Path + mtime | File `mtime` changes (re-probe only changed files) |

#### Cache Key Construction

```python
# Example: normalized clip key
import hashlib, json

def clip_cache_key(source_path: str, mtime: float, trim: tuple, resolution: tuple,
                   portrait_treatment: Optional[str]) -> str:
    payload = json.dumps({
        "path": source_path,
        "mtime": mtime,
        "trim": trim,
        "resolution": resolution,
        "portrait": portrait_treatment,
    }, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]
```

Short (16-char) prefix of SHA-256 is sufficient given the small asset count; full hash stored in `cache/metadata.json` for verification.

#### Cache Invalidation Flow

At pipeline startup, `asset_registry` reads `cache/metadata.json` (if it exists). For each asset, it compares stored `mtime` and `file_size` against the filesystem. Any mismatch marks that asset dirty and all derived cache entries for that asset are invalidated (deleted). This is checked before any render work begins.

The `--draft` flag writes to a separate namespace: `cache/clips/draft_<key>.mp4`, so draft and production caches never collide.

#### Cache for `timing` and `validate` Commands

The `timing` command only needs narration file durations. These are read from `cache/metadata.json` if the narration file `mtime` matches; otherwise ffprobe is re-run for only the changed narration files. Total runtime for a warm `timing` run: under 1 second.

#### Cache Manifest

After a successful full build, `output/render_manifest.json` records:
- Build timestamp
- Git commit hash (if available)
- For every source asset: absolute path, mtime, file size, SHA-256 checksum
- For every cache entry: key, source asset, render params
- Final output: duration (ffprobe verified), timecodes for each section boundary

This manifest allows `--section` partial re-renders to detect which cached clips are stale and which are still valid.

---

### Appendix: Module Responsibility Summary

| Module | Single responsibility |
|---|---|
| `config_loader` | Parse and validate `video.yaml` → typed dataclasses. Raise `ConfigError` on schema violations. |
| `asset_registry` | `ffprobe` all referenced assets → `AssetMetadata[]`. Classify each asset. Cache metadata. |
| `clip_factory` | Accept any `ClipConfig` + `AssetMetadata` → normalized `cache/clips/<key>.mp4`. FFmpeg subprocess only. |
| `text_renderer` | Render title cards, lower thirds, subtitle frames as PIL `Image` → PNG files in `cache/frames/`. |
| `timeline_builder` | Resolve durations → build `TimelinePlan`. Validate IB constraints. Assemble MoviePy composite. |
| `audio_mixer` | Build ffmpeg-python filter graph for full-pipeline audio: narration + clip audio + music, with ducking. |
| `transition_engine` | Provide `crossfade(a, b, duration)` and `section_fade(clip, duration)` MoviePy helper functions. |
| `encoder` | Accept composite video + mixed audio → final `output/submission.mp4` via FFmpeg. Write manifest. |
| `cli` | Click command group. Route `build`, `validate`, `timing`, `plan`, `list-assets` to pipeline stages. |
