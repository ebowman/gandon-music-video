# SPARC Plan — Video Assembly Pipeline
## S — Specification and P — Pseudocode

---

# S — Specification

## 1. Problem Statement

A student composer needs to submit a single, 15-minute MP4 video file to the IB DP Music "Contemporary Music Maker" internal assessment. The video must present process evidence (Section 1, ~8 min) and curated EP music excerpts (Section 2, ≤7 min), continuously narrated, with professional visual presentation. Currently, this is assembled by hand in Final Cut Pro — a process that is slow, error-prone, and must be fully repeated whenever any asset changes (narration re-recordings are frequent). The pipeline replaces that manual workflow with a config-driven Python CLI that validates all IB constraints before rendering, uses the narration audio file as the authoritative source of section duration, and produces a deterministic, re-renderable MP4 from a YAML config file and a folder of raw assets.

---

## 2. Success Criteria

All criteria are mechanically verifiable.

| ID | Criterion | How Verified |
|----|-----------|-------------|
| SC-1 | Output file duration is 14:55–15:05 | `ffprobe -show_entries format=duration` on output MP4 |
| SC-2 | Output codec is H.264 video + AAC audio in MP4 container | `ffprobe -show_streams` reports `codec_name=h264` and `codec_name=aac` |
| SC-3 | Output plays without error in QuickTime Player and VLC | Manual playback smoke test; no `moov atom not found` errors |
| SC-4 | Section 2 begins at 7:57–8:03 (accounting for title card) | `ffprobe` chapter timestamps or render manifest |
| SC-5 | Section 2 total duration ≤ 420 s | Validated by `ib-video validate` before render; confirmed in manifest |
| SC-6 | No silence gap > 90 s in Section 1 narration track | `ffmpeg silencedetect` post-render check on narration stem |
| SC-7 | All video frames are exactly 1280×720 (full render) or 854×480 (draft) | `ffprobe -show_streams -select_streams v:0` on output |
| SC-8 | `ib-video validate` exits 0 on a valid config and non-zero on any violation | Automated unit test with fixture configs |
| SC-9 | `ib-video timing` completes in < 5 s on a 4-section config (ffprobe only, no render) | Wall-clock timing in CI |
| SC-10 | Replacing any single asset file and re-running `ib-video build` produces a new output without config edits | Integration test: swap asset, re-run, verify output checksum differs but is valid |
| SC-11 | `ib-video build --section <id>` renders only that section and exits 0 | Output file contains only that section's content; no other sections present |
| SC-12 | Portrait video (aspect ratio < 1.0) receives blur-mirror-panel treatment; no black bars in output | Frame sample at t=mid-clip: left/right panels present (non-black pixels outside center 540 px) |
| SC-13 | Audio-only `audio_visual` clips display album art image with progress bar, not a blank frame | Frame sample: image present, progress bar pixel row detectable |
| SC-14 | Narration audio is audible above background music in Section 1 (narration RMS ≥ 6 dB above mixed music) | `ffmpeg ebur128` filter on output audio stem |
| SC-15 | `ib-video validate` exits with code 1 when a referenced asset file does not exist | Unit test with missing asset fixture |

---

## 3. User Stories

### P0 — Submission Blockers

**P0-US-1: Narration-Driven Section Duration**
> As the student, when I re-record a narration file for a section, I want the pipeline to automatically use the new file's actual duration as the section length, so I do not have to update the YAML config on every take.

Acceptance criteria:
- Pipeline calls `ffprobe` on every narration file at the start of each run.
- The narration file's measured duration (not the `duration:` YAML field) is used as the section's render length.
- If `|ffprobe_duration - config_duration| > 5 s`, the CLI prints a warning showing the delta in `mm:ss` format; build does not halt.
- If the config has no `duration:` field, no warning is emitted.
- The render manifest records both `config_duration` and `actual_narration_duration` for each section.

**P0-US-2: Pre-Render Constraint Validation**
> As the student, I want the pipeline to catch all IB rule violations before it spends time rendering, so I get fast feedback without wasting 10–20 minutes.

Acceptance criteria:
- `ib-video validate` runs in < 10 s (no rendering, only ffprobe + math).
- Checks that all referenced files exist and are readable.
- Checks that Section 2 total ≤ 420 s (prints each segment's contribution).
- Checks that total duration 895–905 s; lists all sections with their durations if violated.
- Exits with code 0 if valid, code 1 if any violation, code 3 if YAML is malformed.
- `--json` flag outputs machine-readable result: `{"valid": bool, "errors": [...], "warnings": [...]}`.

**P0-US-3: Section 2 Interleaved Segment Assembly**
> As the student, I want to define an alternating sequence of narration introductions and music excerpts for the EP section, so each track is properly bracketed.

Acceptance criteria:
- Section 2 config accepts an ordered `segments:` list with types `narration` and `music`.
- `narration` segments use their narration file duration; `music` segments use `trim[1] - trim[0]`.
- The rendered Section 2 video plays each segment in config order with cross-dissolve transitions between them.
- The audio state is `narrating` during `narration` segments and `music_full` during `music` segments, with a 1.5 s ramp at each boundary.

**P0-US-4: Single Re-Renderable Output**
> As the student, I want to run `ib-video build` and always get a valid MP4 at the configured output path, regardless of how many times I run it or which assets have changed.

Acceptance criteria:
- Running `ib-video build` twice produces a valid output both times.
- If the output file exists, it is overwritten without prompting.
- Intermediate cache files in `cache/` are reused when the source asset's mtime is unchanged.
- If any intermediate cache file is stale (source mtime newer), it is regenerated automatically.

**P0-US-5: Fail-Fast Missing Asset Detection**
> As the student, I want the pipeline to immediately report every missing file before attempting any processing, so I can fix all problems in one pass.

Acceptance criteria:
- Asset validation runs before ffprobe, before any render work.
- All missing files are reported in a single error block (not one at a time).
- Exit code is 1; no partial output is written.

**P0-US-6: Clip Pad / Trim to Narration Length**
> As the student, when my clips are shorter than the narration, I want the video to hold the last frame rather than going black, and when clips are longer, I want the last clip silently trimmed.

Acceptance criteria:
- If total clip duration < narration duration: last clip's final frame is held (freeze-frame) until narration ends.
- If total clip duration > narration duration: last clip is trimmed at exactly `narration_duration - sum(other_clips)`; a warning is emitted showing how much was trimmed.
- Behavior is identical for Section 1 sections and Section 2 `narration` segments.

---

### P1 — Quality Gate (Marks at Risk)

**P1-US-1: Uniform Output Resolution**
> As the IB examiner, I want the video to play at consistent quality with no resolution jumps, so the presentation appears professional.

Acceptance criteria:
- Every clip fed into the timeline is 1280×720 (full) or 854×480 (draft).
- Pipeline normalizes all inputs in `clip_factory` before assembly; originals are not modified.
- Normalized clips cached in `cache/normalized/` with content hash in filename.

**P1-US-2: Section Title Cards**
> As the IB examiner, I want clear visual section labels, so I can orient myself within the 15-minute video.

Acceptance criteria:
- A title card is inserted before each top-level section (5 total: Introduction, Project Plan, Development, Evaluation of Process, The EP).
- Each card shows: section number (e.g., "01") in small uppercase Inter Light, section label in Cormorant Garamond Regular, and a horizontal rule.
- Card duration is configurable via `style.title_card_duration` (default: 4 s).
- Cards are rendered as PIL images and cached in `cache/title_cards/`.
- Section 1→2 transition card additionally shows the track listing from `final_product.track_listing`.

**P1-US-3: Portrait Video Treatment**
> As the student, I do not want black bars when portrait phone footage plays, as this looks unprofessional.

Acceptance criteria:
- Any clip with detected height > width (portrait) receives blur-mirror-panel treatment.
- The center 540 px wide strip shows the original portrait video, scaled to 720 px tall.
- Flanking panels (370 px each side) are the same frame, scaled to fill, with Gaussian blur radius 40 px.
- Treatment is applied in `clip_factory` via a single FFmpeg filtergraph.
- The `portrait_treatment: blur_zoom` config flag enables this; absence of the flag also triggers it automatically when the pipeline detects portrait orientation.

**P1-US-4: Audio-Only Clip Visual Treatment**
> As the IB examiner, I want visually interesting content during audio-only recording segments, not a blank or static screen.

Acceptance criteria:
- `type: audio_visual` clips display the specified `background_image` centered on `#0D0F12`.
- The image has a subtle breathing scale animation: scale oscillates between 1.0 and 1.02 over a 4 s period.
- An orange (`#C4612A`) progress bar at the bottom of the frame advances over the clip's duration.
- Image is rendered at 400×400 px, centered in the 1280×720 frame.

**P1-US-5: Narration Audible Above Music**
> As the IB examiner, I want to understand the narration clearly without straining, so I can assess Criterion B accurately.

Acceptance criteria:
- In `narrating` state: music stem is attenuated to `audio.music_under_narration_db` (default −18 dB).
- In `music_full` state: music plays at `audio.music_solo_db` (default −6 dB); no narration present.
- Ramp between states is linear over `audio.duck_ramp_duration` seconds (default 1.5 s).
- Ducking is implemented via FFmpeg `volume` filter with `enable` time expressions, not VAD.

**P1-US-6: Subtitle Track**
> As the IB examiner, I want subtitles so I can follow the narration even in a noisy review environment.

Acceptance criteria:
- If a `subtitle_file` path is present in the section config, subtitles are burned in.
- Subtitle style: Inter Regular 22 px, `#F0EDE8`, bottom-of-frame gradient bar (transparent → `rgba(13,15,18,0.92)`).
- Max 72 characters per subtitle line; longer lines wrapped.
- Subtitle fades in/out over 0.2 s at cue boundaries.
- If no `subtitle_file` is present, no subtitles are rendered for that section (no error).

**P1-US-7: Cross-Fade and Section Fade Transitions**
> As the IB examiner, I want smooth transitions between clips and clear boundaries between sections.

Acceptance criteria:
- Between consecutive clips within a section: cross-dissolve, duration from `style.crossfade_duration` (default 1.0 s).
- Between sections (including title card entry/exit): fade-to-black, duration from `style.section_fade_duration` (default 0.5 s) per direction.
- No other transition types are used.

---

### P2 — Polish

**P2-US-1: Draft Mode**
> As the student, I want a fast low-resolution render for iteration, so I can check timing and content without waiting 15 minutes.

Acceptance criteria:
- `ib-video build --draft` renders at 854×480, using FFmpeg `ultrafast` preset.
- Draft renders complete in < 120 s on M-series Mac (measured in CI).
- Draft output is written to `output/draft.mp4` unless `--output` is specified.

**P2-US-2: Single-Section Render**
> As the student, I want to render just one section at a time during iteration.

Acceptance criteria:
- `ib-video build --section <id>` renders only that section (including its title card).
- Output is a standalone MP4 starting at 0:00 for that section.
- Pipeline validates only the target section's assets; skips other sections.

**P2-US-3: Plan Command**
> As the student, I want a text-based timeline preview that requires no rendering, so I can review the structure instantly.

Acceptance criteria:
- `ib-video plan` prints a hierarchical text view of every section, segment, and clip with planned durations.
- Completes in < 2 s (no ffprobe, uses config `duration` fields only).
- Marks which durations are narration-derived (planned) vs. trim-derived (exact).

**P2-US-4: List-Assets Command**
> As the student, I want to see all assets and whether they are used in the config.

Acceptance criteria:
- `ib-video list-assets` scans the `assets/` directory and cross-references every file against the config.
- Output columns: path, type (video/audio/image), file size, used-in (section id or "unused").
- Unused files are highlighted for cleanup.

**P2-US-5: Ken Burns on Still Images**
> As the student, I want slow pan/zoom motion on still images to add visual interest.

Acceptance criteria:
- Still image clips with `ken_burns:` config receive a smooth zoom from `start_scale` to `end_scale` over the clip's duration.
- `end_scale` must not exceed 1.12 (pipeline emits error if exceeded).
- Implemented via FFmpeg `zoompan` filter.
- Default (no `ken_burns:` key): image is static.

**P2-US-6: Lower-Third Labels**
> As the IB examiner, I want contextual labels for clips so I understand what I am watching.

Acceptance criteria:
- `lower_thirds:` entries in a section config render as a translucent bar at the bottom-left.
- Each lower third has `text`, `at` (seconds from section start), and `duration` fields.
- Text is Inter Regular 18 px, `#F0EDE8` on `rgba(13,15,18,0.85)` background.
- Fade in/out: 0.3 s.

**P2-US-7: Render Manifest**
> As the student, I want a machine-readable record of every render so I can track which version was submitted.

Acceptance criteria:
- After successful `ib-video build`, a JSON manifest is written to `output/manifest.json`.
- Manifest includes: timestamp, git SHA if available, output file path, SHA-256 of output, per-section actual durations, per-asset SHA-256 and mtime.

---

# P — Pseudocode

## Core Data Structures

```python
# ── Shared types flowing between all modules ──────────────────────────────

@dataclass
class ProjectConfig:
    title: str
    subtitle: str
    student_name: str
    candidate_number: str

@dataclass
class OutputConfig:
    file: Path
    resolution: tuple[int, int]   # (width, height)
    fps: int

@dataclass
class StyleConfig:
    font_heading: Path
    font_body: Path
    background_color: str         # hex
    text_color: str
    accent_color: str
    title_card_duration: float    # seconds
    crossfade_duration: float
    section_fade_duration: float

@dataclass
class AudioConfig:
    narration_level_db: float
    music_under_narration_db: float
    music_solo_db: float
    duck_ramp_duration: float

@dataclass
class KenBurnsConfig:
    start_scale: float
    end_scale: float              # must be ≤ 1.12

@dataclass
class ClipSpec:
    type: Literal["video", "image", "audio_visual"]
    file: Path
    trim: tuple[float, float] | None        # (start_s, end_s) or None
    duration: float | None                  # for image/audio_visual clips
    portrait_treatment: str | None          # "blur_zoom" or None
    background_image: Path | None           # for audio_visual
    ken_burns: KenBurnsConfig | None

@dataclass
class LowerThirdSpec:
    text: str
    at: float                     # seconds from section start
    duration: float

@dataclass
class SegmentSpec:
    """Section 2 only: one narration or music unit within final_product."""
    type: Literal["narration", "music"]
    label: str | None
    narration: Path | None        # present for type=narration
    clips: list[ClipSpec]         # present for type=narration
    file: Path | None             # present for type=music (audio file)
    background_image: Path | None # present for type=music
    trim: tuple[float, float] | None  # present for type=music

@dataclass
class SectionSpec:
    id: str
    label: str
    section_number: str           # "01"–"05"
    ib_section: Literal[1, 2]
    duration: float | None        # planning target; narration is authoritative
    narration: Path | None        # Section 1 only
    subtitle_file: Path | None
    clips: list[ClipSpec]         # Section 1 only
    lower_thirds: list[LowerThirdSpec]
    segments: list[SegmentSpec]   # Section 2 only
    track_listing: list[str]      # Section 2 only

@dataclass
class PipelineConfig:
    project: ProjectConfig
    output: OutputConfig
    style: StyleConfig
    audio: AudioConfig
    sections: list[SectionSpec]

# ── Asset metadata from ffprobe ──────────────────────────────────────────

@dataclass
class AssetMeta:
    path: Path
    asset_type: Literal["video", "audio_only", "image"]
    duration: float | None        # None for images
    width: int | None
    height: int | None
    fps: float | None
    has_audio: bool
    is_portrait: bool             # height > width for video/image
    codec_video: str | None
    codec_audio: str | None
    mtime: float                  # os.stat mtime for cache invalidation

# ── Resolved timeline units ──────────────────────────────────────────────

@dataclass
class ResolvedClip:
    """A normalized, cache-ready clip with known final duration."""
    source: AssetMeta
    spec: ClipSpec
    cache_path: Path              # path to normalized intermediate file
    actual_duration: float        # final rendered duration after pad/trim
    audio_role: Literal["clip_audio", "none"]

@dataclass
class ResolvedSegment:
    """A fully resolved Section 2 segment."""
    spec: SegmentSpec
    audio_state: Literal["narrating", "music_full"]
    actual_duration: float
    clips: list[ResolvedClip]     # empty for music segments

@dataclass
class ResolvedSection:
    id: str
    spec: SectionSpec
    ib_section: Literal[1, 2]
    actual_duration: float        # narration-derived (sec 1) or segment-sum (sec 2)
    narration_duration: float | None
    config_duration: float | None
    duration_delta: float | None  # actual - config; None if no config duration
    clips: list[ResolvedClip]     # Section 1 only
    segments: list[ResolvedSegment]  # Section 2 only
    title_card_path: Path         # rendered PIL image path
```

---

## Module 1: `config_loader`

```python
# config_loader.py
# Responsibility: parse YAML, validate schema, resolve all paths,
# return a fully typed PipelineConfig.

REQUIRED_TOP_LEVEL = {"project", "output", "style", "audio", "sections"}
MAX_SECTION2_DURATION = 420.0   # seconds (7 min)
TARGET_TOTAL_DURATION = 900.0   # seconds (15 min)
TOTAL_TOLERANCE = 5.0
MAX_KEN_BURNS_SCALE = 1.12

def load_config(config_path: Path) -> PipelineConfig:
    raw = yaml.safe_load(config_path.read_text())

    validate_schema(raw)                          # raises ConfigError on schema violation
    config_dir = config_path.parent
    config = parse_config(raw, config_dir)        # resolve paths, build dataclasses
    validate_semantic_constraints(config)         # raises ConfigError on value violations
    return config


def validate_schema(raw: dict) -> None:
    # Check required top-level keys
    for key in REQUIRED_TOP_LEVEL:
        if key not in raw:
            raise ConfigError(f"Missing required top-level key: '{key}'")

    for i, sec in enumerate(raw.get("sections", [])):
        if "id" not in sec or "ib_section" not in sec:
            raise ConfigError(f"Section at index {i} missing required 'id' or 'ib_section'")
        if sec["ib_section"] == 2:
            if "segments" not in sec:
                raise ConfigError(f"Section '{sec['id']}' (ib_section: 2) requires 'segments'")
        else:
            if "narration" not in sec:
                raise ConfigError(f"Section '{sec['id']}' (ib_section: 1) requires 'narration'")

    # Validate ken_burns scales
    for clip_spec in all_clip_specs(raw):
        kb = clip_spec.get("ken_burns")
        if kb and kb.get("end_scale", 0) > MAX_KEN_BURNS_SCALE:
            raise ConfigError(
                f"Clip '{clip_spec['file']}' ken_burns.end_scale {kb['end_scale']} "
                f"exceeds maximum {MAX_KEN_BURNS_SCALE}"
            )


def parse_config(raw: dict, config_dir: Path) -> PipelineConfig:
    # Recursively resolve all Path values relative to config_dir
    # Parse each section into the appropriate dataclass tree
    # For ib_section=1: parse clips + narration
    # For ib_section=2: parse segments (each segment has its own clips or audio file)
    ...
    return PipelineConfig(...)


def validate_semantic_constraints(config: PipelineConfig) -> None:
    # Validate output resolution is supported
    w, h = config.output.resolution
    if w not in {1280, 854} or h not in {720, 480}:
        raise ConfigError(f"Unsupported resolution {w}x{h}. Use 1280x720 or 854x480.")

    # Validate exactly one ib_section=2
    sec2_sections = [s for s in config.sections if s.ib_section == 2]
    if len(sec2_sections) != 1:
        raise ConfigError(f"Expected exactly one ib_section: 2, found {len(sec2_sections)}")

    # Section 2 segment-type alternation is not enforced here (allowed: any order)
    # but a warning is emitted if two consecutive music segments exist (no bracketing narration)
    sec2 = sec2_sections[0]
    for i in range(len(sec2.segments) - 1):
        if sec2.segments[i].type == "music" and sec2.segments[i+1].type == "music":
            warn(f"Section 2: consecutive music segments at positions {i},{i+1} — "
                 f"IB requires narration bracketing")
```

---

## Module 2: `asset_registry`

```python
# asset_registry.py
# Responsibility: ffprobe every referenced asset, classify it,
# cache results, return AssetMeta indexed by Path.

CACHE_DB = Path("cache/asset_meta.json")   # lightweight JSON cache
FFPROBE_FIELDS = ["duration", "width", "height", "r_frame_rate",
                  "codec_name", "codec_type", "nb_streams"]

class AssetRegistry:
    def __init__(self, config: PipelineConfig):
        self._cache: dict[Path, AssetMeta] = {}
        self._config = config
        self._load_cache()

    def probe_all(self) -> dict[Path, AssetMeta]:
        """
        Collect all asset paths from config.
        For each path:
            1. Check existence (accumulate all missing, then raise)
            2. Check cache entry: if mtime matches, use cached meta
            3. Otherwise, run ffprobe and parse
        Return complete dict; raise AssetError listing all missing files.
        """
        all_paths = collect_all_asset_paths(self._config)
        missing = [p for p in all_paths if not p.exists()]
        if missing:
            raise AssetError("Missing assets:\n" + "\n".join(f"  {p}" for p in missing))

        for path in all_paths:
            mtime = path.stat().st_mtime
            if path in self._cache and self._cache[path].mtime == mtime:
                continue                          # cache hit
            self._cache[path] = self._probe(path, mtime)

        self._save_cache()
        return dict(self._cache)

    def _probe(self, path: Path, mtime: float) -> AssetMeta:
        """
        Run: ffprobe -v quiet -print_format json -show_streams -show_format <path>
        Parse JSON output into AssetMeta.
        """
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_streams", "-show_format", str(path)],
            capture_output=True, text=True, check=True
        )
        data = json.loads(result.stdout)

        video_stream = first(s for s in data["streams"] if s["codec_type"] == "video")
        audio_stream = first(s for s in data["streams"] if s["codec_type"] == "audio")

        # Asset type classification
        suffix = path.suffix.lower()
        if suffix in {".jpg", ".jpeg", ".png", ".gif", ".tiff", ".webp"}:
            asset_type = "image"
            width = height = fps = duration = codec_video = None
            # For images, PIL gives dimensions; ffprobe may also work
        elif video_stream is None:
            asset_type = "audio_only"
            width = height = fps = codec_video = None
            duration = float(data["format"]["duration"])
        else:
            asset_type = "video"
            width = int(video_stream["width"])
            height = int(video_stream["height"])
            fps = eval(video_stream["r_frame_rate"])   # "30000/1001" → float
            duration = float(data["format"]["duration"])
            codec_video = video_stream["codec_name"]

        is_portrait = (width is not None and height is not None and height > width)

        return AssetMeta(
            path=path,
            asset_type=asset_type,
            duration=duration,
            width=width, height=height, fps=fps,
            has_audio=(audio_stream is not None),
            is_portrait=is_portrait,
            codec_video=codec_video,
            codec_audio=audio_stream["codec_name"] if audio_stream else None,
            mtime=mtime,
        )

    def get_narration_duration(self, narration_path: Path) -> float:
        """
        Fast path: ffprobe only format duration. Used by `timing` command.
        Does not classify — returns raw float seconds.
        """
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_entries", "format=duration", str(narration_path)],
            capture_output=True, text=True, check=True
        )
        return float(json.loads(result.stdout)["format"]["duration"])

    def _load_cache(self) -> None:
        if CACHE_DB.exists():
            self._cache = deserialize_meta_cache(CACHE_DB.read_text())

    def _save_cache(self) -> None:
        CACHE_DB.parent.mkdir(parents=True, exist_ok=True)
        CACHE_DB.write_text(serialize_meta_cache(self._cache))
```

---

## Module 3: `clip_factory`

```python
# clip_factory.py
# Responsibility: take a ClipSpec + AssetMeta, produce a normalized
# 1280x720 (or 854x480 draft) intermediate MP4 in cache/.
# All normalization is done via FFmpeg subprocess (not MoviePy).

CACHE_DIR = Path("cache/normalized")

class ClipFactory:
    def __init__(self, config: PipelineConfig, registry: dict[Path, AssetMeta],
                 draft: bool = False):
        self._config = config
        self._registry = registry
        self._draft = draft
        self._out_w, self._out_h = (854, 480) if draft else config.output.resolution

    def build_clip(self, spec: ClipSpec) -> ResolvedClip:
        """
        Main dispatch: route to the appropriate normalizer based on
        the asset type and clip type spec.
        Returns ResolvedClip pointing to cached intermediate file.
        """
        meta = self._registry[spec.file]
        cache_key = compute_cache_key(spec, meta, self._draft)
        cache_path = CACHE_DIR / f"{cache_key}.mp4"

        if cache_path.exists() and not is_stale(cache_path, meta):
            actual_dur = get_cached_duration(cache_path)
            return ResolvedClip(source=meta, spec=spec,
                                cache_path=cache_path,
                                actual_duration=actual_dur,
                                audio_role="clip_audio" if meta.has_audio else "none")

        CACHE_DIR.mkdir(parents=True, exist_ok=True)

        if meta.asset_type == "image":
            self._normalize_image(spec, meta, cache_path)
        elif meta.asset_type == "audio_only" or spec.type == "audio_visual":
            self._normalize_audio_visual(spec, meta, cache_path)
        elif meta.is_portrait or spec.portrait_treatment == "blur_zoom":
            self._normalize_portrait_video(spec, meta, cache_path)
        else:
            self._normalize_landscape_video(spec, meta, cache_path)

        actual_dur = ffprobe_duration(cache_path)
        return ResolvedClip(source=meta, spec=spec, cache_path=cache_path,
                            actual_duration=actual_dur,
                            audio_role="clip_audio" if meta.has_audio else "none")

    def _normalize_landscape_video(self, spec: ClipSpec, meta: AssetMeta,
                                   out: Path) -> None:
        """
        Standard HD landscape video normalization.
        1. Trim to spec.trim range (if present).
        2. Scale to out_w x out_h with pad to preserve AR (pillarbox/letterbox).
        3. Force fps to config.output.fps.
        4. Output as H.264 / AAC at 48kHz.

        FFmpeg filtergraph:
            [0:v] trim=start={t0}:end={t1},
                  setpts=PTS-STARTPTS,
                  scale={W}:{H}:force_original_aspect_ratio=decrease,
                  pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=#0D0F12,
                  fps={fps} [v];
            [0:a] atrim=start={t0}:end={t1},
                  asetpts=PTS-STARTPTS,
                  aresample=48000 [a]
        """
        t0, t1 = spec.trim or (0, meta.duration)
        build_ffmpeg_command(
            input=spec.file, output=out,
            vfilter=landscape_vfilter(t0, t1, self._out_w, self._out_h,
                                       self._config.output.fps),
            afilter=atrim_filter(t0, t1),
        ).run()

    def _normalize_portrait_video(self, spec: ClipSpec, meta: AssetMeta,
                                  out: Path) -> None:
        """
        Portrait (height > width) video: blur-mirror-panel treatment.
        Produces 1280x720 output with:
          - Background: source scaled to 1280x720, Gaussian blur radius 40px
          - Foreground: source scaled to fit within center 540px wide strip, 720px tall
          - Overlay centered at x=370 (= (1280-540)/2)

        FFmpeg filtergraph (two-stream approach):
            [0:v] trim=..., setpts=...,
                  scale=1280:720:force_original_aspect_ratio=increase,
                  crop=1280:720,
                  gblur=sigma=40 [bg];

            [0:v] trim=..., setpts=...,
                  scale=540:720:force_original_aspect_ratio=decrease,
                  pad=540:720:(ow-iw)/2:(oh-ih)/2:color=#0D0F12 [fg];

            [bg][fg] overlay=370:0 [v]
        """
        t0, t1 = spec.trim or (0, meta.duration)
        build_ffmpeg_command(
            input=spec.file, output=out,
            vfilter=portrait_blur_zoom_filter(t0, t1, self._out_w, self._out_h),
            afilter=atrim_filter(t0, t1),
        ).run()

    def _normalize_audio_visual(self, spec: ClipSpec, meta: AssetMeta,
                                 out: Path) -> None:
        """
        Audio-only source displayed with album art + progress bar animation.

        1. Load background_image (required for audio_visual).
        2. Scale image to 400x400, center on out_w x out_h dark background.
        3. Apply breathing scale: scale oscillates 1.0→1.02→1.0 over 4s period.
           Implemented via FFmpeg zoompan:
             zoompan=z='1+0.02*sin(2*PI*on/(4*{fps}))':d=1:s={W}x{H}
        4. Overlay orange progress bar:
             drawbox=x=0:y={H-8}:w='iw*t/{duration}':h=8:color=#C4612A:t=fill
        5. Audio: the source audio file (may be .mov with only audio stream), or spec.file
           trimmed and resampled.
        """
        duration = spec.duration or meta.duration
        bg_image = spec.background_image
        if bg_image is None:
            raise ClipError(f"audio_visual clip '{spec.file}' requires background_image")

        build_ffmpeg_command(
            image_input=bg_image,
            audio_input=spec.file,
            output=out,
            vfilter=audio_visual_vfilter(duration, self._out_w, self._out_h,
                                          self._config.output.fps),
            afilter=f"aresample=48000,atrim=end={duration},asetpts=PTS-STARTPTS",
            duration=duration,
        ).run()

    def _normalize_image(self, spec: ClipSpec, meta: AssetMeta, out: Path) -> None:
        """
        Still image → video clip.
        duration: spec.duration (required for image clips).
        Ken Burns: if spec.ken_burns, apply zoompan filter.
        No Ken Burns: simple loop (ffmpeg -loop 1).

        FFmpeg filtergraph (with Ken Burns):
            [0:v] scale=..., zoompan=
                z='zoom+({dz}/{total_frames})':
                x='iw/2-(iw/zoom/2)':
                y='ih/2-(ih/zoom/2)':
                d={total_frames}:s={W}x{H} [v]

        where dz = (end_scale - start_scale) * initial_scale_factor,
              total_frames = duration * fps
        """
        duration = spec.duration
        if duration is None:
            raise ClipError(f"Image clip '{spec.file}' requires 'duration'")

        kb = spec.ken_burns
        if kb:
            vfilter = ken_burns_filter(kb, duration, self._out_w, self._out_h,
                                       self._config.output.fps)
        else:
            vfilter = static_image_filter(self._out_w, self._out_h)

        build_ffmpeg_command(
            image_input=spec.file, loop=True,
            output=out, duration=duration,
            vfilter=vfilter,
            afilter=f"aevalsrc=0:c=stereo:r=48000:d={duration}",  # silent audio track
        ).run()
```

---

## Module 4: `text_renderer`

```python
# text_renderer.py
# Responsibility: PIL-based rendering of title cards, subtitle overlays,
# and lower-third labels. All output as PNG image sequences or video clips.

FONT_CACHE: dict[tuple[Path, int], ImageFont] = {}

class TextRenderer:
    def __init__(self, config: PipelineConfig):
        self._style = config.style
        self._output_res = config.output.resolution
        self._fps = config.output.fps

    def render_title_card(self, section: SectionSpec,
                          include_track_listing: bool = False) -> Path:
        """
        Render a single title card PNG for the given section.
        Layout (left-aligned, 10% left margin):
          - y=260: section number in Inter Light 14px uppercase, letter-spacing +0.25em
                   color: #8A9099
          - y=300: horizontal rule, 1px, color #2A2E35, width=80% of frame
          - y=320: section label in Cormorant Garamond Regular 52px
                   color: #F0EDE8
          - if include_track_listing:
              y=400+: each track in Inter Light 13px, color #8A9099, line-height 20px
        Background: #0D0F12 full-frame.
        Output: cache/title_cards/{section.id}.png

        Algorithm:
            img = Image.new("RGB", output_res, color=parse_hex(BG_COLOR))
            draw = ImageDraw.Draw(img)

            margin_x = output_res[0] * 0.10
            draw.text((margin_x, 260), section.section_number.upper(),
                      font=load_font(font_body, 14), fill=TEXT_SECONDARY,
                      stroke_width=0)

            draw.line([(margin_x, 305), (output_res[0]*0.90, 305)],
                      fill=BORDER_COLOR, width=1)

            draw.text((margin_x, 320), section.label,
                      font=load_font(font_heading, 52), fill=TEXT_PRIMARY)

            if include_track_listing:
                for i, track in enumerate(section.track_listing):
                    draw.text((margin_x, 400 + i*24), track,
                               font=load_font(font_body, 13), fill=TEXT_SECONDARY)

            out_path = CACHE_DIR / f"title_{section.id}.png"
            img.save(out_path, "PNG")
            return out_path
        """
        ...

    def render_opening_card(self) -> Path:
        """
        Main title card for the very first frame.
        Layout:
          - Centered vertically and horizontally
          - Main title: Cormorant Garamond Light 72px, #F0EDE8
          - Subtitle: Inter Light 300 14px uppercase, #8A9099, below with 16px gap
          - Student name + candidate number: Inter Light 13px, #8A9099, below
        """
        ...

    def render_lower_third(self, text: str, out_w: int, out_h: int) -> Path:
        """
        Render a single lower-third PNG (transparent background) for the given text.
        Layout:
          - Bar height: 42px
          - Bar y position: out_h - 42 - 20 (20px from bottom)
          - Bar color: rgba(13,15,18,0.85)
          - Text: Inter Regular 18px, #F0EDE8, left-aligned with 16px left padding
          - Vertical center within bar
        Output: cache/lower_thirds/{hash(text)}.png

        Implementation note: PIL does not support true RGBA compositing on MP4 frames.
        The lower-third PNG is later composited via FFmpeg overlay filter in timeline_builder.
        """
        ...

    def render_subtitle_frame(self, text: str, out_w: int, out_h: int) -> Path:
        """
        Render a single subtitle frame PNG with gradient bar.
        - Gradient bar: transparent top → rgba(13,15,18,0.92) bottom, height 80px
        - Text: Inter Regular 22px, #F0EDE8
        - Max 72 chars/line; auto-wrap
        - Centered horizontally, bottom of bar with 12px padding
        Output: cache/subtitles/{hash(text)}.png
        """
        ...

    def title_card_to_video(self, png_path: Path, duration: float,
                            fade_duration: float) -> Path:
        """
        Convert a title card PNG to a short video clip with fade-in and fade-out.
        FFmpeg command:
            ffmpeg -loop 1 -i {png_path} -t {duration}
                   -vf "fade=t=in:st=0:d={fade},fade=t=out:st={duration-fade}:d={fade}"
                   -c:v libx264 -pix_fmt yuv420p
                   -an {out_path}
        """
        ...
```

---

## Module 5: `timeline_builder`

```python
# timeline_builder.py
# Responsibility: resolve all section durations using narration-as-truth,
# apply pad/trim logic, build the ordered list of ResolvedSection objects
# that will be concatenated by the encoder.

NARRATION_DELTA_WARNING_THRESHOLD = 5.0  # seconds

class TimelineBuilder:
    def __init__(self, config: PipelineConfig, registry: dict[Path, AssetMeta],
                 clip_factory: ClipFactory, text_renderer: TextRenderer):
        self._config = config
        self._registry = registry
        self._clip_factory = clip_factory
        self._text_renderer = text_renderer

    def build(self) -> list[ResolvedSection]:
        """
        Main entry point. Returns ordered list of ResolvedSection.
        Each ResolvedSection is ready for audio_mixer and encoder.
        """
        resolved = []
        for spec in self._config.sections:
            if spec.ib_section == 1:
                resolved.append(self._resolve_section1(spec))
            else:
                resolved.append(self._resolve_section2(spec))
        self._validate_total_duration(resolved)
        return resolved

    def _resolve_section1(self, spec: SectionSpec) -> ResolvedSection:
        """
        Narration-driven timing for Section 1.

        Algorithm:
            1. narration_dur = registry[spec.narration].duration
               (ffprobe was run in asset_registry.probe_all())

            2. if spec.duration is not None:
                   delta = narration_dur - spec.duration
                   if abs(delta) > NARRATION_DELTA_WARNING_THRESHOLD:
                       warn(f"Section '{spec.id}': narration {fmt(narration_dur)}, "
                            f"config {fmt(spec.duration)}, delta {delta:+.1f}s")

            3. Resolve each clip spec → ResolvedClip via clip_factory.build_clip()

            4. total_clip_dur = sum(clip.actual_duration for clip in clips)

            5. if total_clip_dur < narration_dur:
                   # Hold last frame: extend last clip's duration
                   deficit = narration_dur - total_clip_dur
                   clips[-1] = extend_clip_with_freeze(clips[-1], deficit)

               elif total_clip_dur > narration_dur:
                   # Trim last clip
                   excess = total_clip_dur - narration_dur
                   warn(f"Section '{spec.id}': clips exceed narration by {excess:.1f}s; "
                        f"trimming last clip")
                   clips[-1] = trim_clip_end(clips[-1], excess)

            6. title_card = text_renderer.render_title_card(spec)
               title_card_clip = text_renderer.title_card_to_video(
                   title_card, config.style.title_card_duration,
                   config.style.section_fade_duration)

            7. return ResolvedSection(
                   id=spec.id, spec=spec, ib_section=1,
                   actual_duration=narration_dur,
                   narration_duration=narration_dur,
                   config_duration=spec.duration,
                   duration_delta=narration_dur - spec.duration if spec.duration else None,
                   clips=clips, segments=[],
                   title_card_path=title_card_clip,
               )
        """
        ...

    def _resolve_section2(self, spec: SectionSpec) -> ResolvedSection:
        """
        Segment-driven timing for Section 2.

        Algorithm:
            resolved_segments = []
            total_duration = 0.0

            for seg_spec in spec.segments:
                if seg_spec.type == "narration":
                    seg_dur = registry[seg_spec.narration].duration
                    # Same pad/trim logic as Section 1, applied to seg_spec.clips
                    clips = [clip_factory.build_clip(c) for c in seg_spec.clips]
                    clips = apply_pad_trim(clips, seg_dur)
                    resolved_segments.append(ResolvedSegment(
                        spec=seg_spec, audio_state="narrating",
                        actual_duration=seg_dur, clips=clips))

                elif seg_spec.type == "music":
                    t0, t1 = seg_spec.trim
                    seg_dur = t1 - t0
                    # Build a single audio_visual clip for the music segment
                    clip_spec = ClipSpec(
                        type="audio_visual",
                        file=seg_spec.file,
                        trim=(t0, t1),
                        duration=seg_dur,
                        background_image=seg_spec.background_image,
                        ken_burns=None,
                        portrait_treatment=None,
                    )
                    clip = clip_factory.build_clip(clip_spec)
                    resolved_segments.append(ResolvedSegment(
                        spec=seg_spec, audio_state="music_full",
                        actual_duration=seg_dur, clips=[clip]))

                total_duration += resolved_segments[-1].actual_duration

            if total_duration > MAX_SECTION2_DURATION:
                raise ValidationError(
                    f"Section 2 total {total_duration:.1f}s exceeds "
                    f"maximum {MAX_SECTION2_DURATION}s")

            # Section 2 title card includes track listing
            title_card = text_renderer.render_title_card(spec, include_track_listing=True)
            title_card_clip = text_renderer.title_card_to_video(...)

            return ResolvedSection(
                id=spec.id, spec=spec, ib_section=2,
                actual_duration=total_duration,
                narration_duration=None, config_duration=None, duration_delta=None,
                clips=[], segments=resolved_segments,
                title_card_path=title_card_clip,
            )
        """
        ...

    def _validate_total_duration(self, sections: list[ResolvedSection]) -> None:
        """
        Sum actual_duration for all sections (plus title card durations).
        If |total - 900| > 5: raise ValidationError listing each section.
        If total < 900 and gap ≤ closing_card_hold_max:
            note how much the closing card hold should be extended.
        """
        title_card_total = sum(
            self._config.style.title_card_duration for _ in sections
        )
        content_total = sum(s.actual_duration for s in sections)
        total = content_total + title_card_total

        delta = total - TARGET_TOTAL_DURATION
        if abs(delta) > TOTAL_TOLERANCE:
            breakdown = "\n".join(
                f"  {s.id}: {fmt_duration(s.actual_duration)}" for s in sections
            )
            raise ValidationError(
                f"Total duration {fmt_duration(total)} "
                f"(target {fmt_duration(TARGET_TOTAL_DURATION)} ±{TOTAL_TOLERANCE}s)\n"
                f"Section breakdown:\n{breakdown}"
            )

    # ── Pad / Trim helpers ────────────────────────────────────────────────

    def apply_pad_trim(self, clips: list[ResolvedClip],
                       target_duration: float) -> list[ResolvedClip]:
        """
        Adjusts the last clip so that total duration == target_duration.
        Pad (freeze-frame): runs FFmpeg tpad filter on the last clip's cache file,
            writes a new cached file with extended duration.
        Trim: runs FFmpeg atrim+trim on the last clip, writes new cached file.
        """
        total = sum(c.actual_duration for c in clips)
        if abs(total - target_duration) < 0.05:
            return clips                           # within 50ms: no adjustment needed

        last = clips[-1]
        adjustment = target_duration - total       # positive = pad, negative = trim

        if adjustment > 0:
            new_clip = self._freeze_extend(last, last.actual_duration + adjustment)
        else:
            new_clip = self._trim_clip(last, last.actual_duration + adjustment)

        return clips[:-1] + [new_clip]

    def _freeze_extend(self, clip: ResolvedClip, new_duration: float) -> ResolvedClip:
        """
        FFmpeg tpad filter to hold last frame:
            ffmpeg -i {clip.cache_path}
                   -vf "tpad=stop_mode=clone:stop_duration={pad_seconds}"
                   -af "apad=pad_dur={pad_seconds}"
                   {new_cache_path}
        """
        ...

    def _trim_clip(self, clip: ResolvedClip, new_duration: float) -> ResolvedClip:
        """
        FFmpeg trim to shorten last clip:
            ffmpeg -i {clip.cache_path}
                   -vf "trim=end={new_duration},setpts=PTS-STARTPTS"
                   -af "atrim=end={new_duration},asetpts=PTS-STARTPTS"
                   {new_cache_path}
        """
        ...
```

---

## Module 6: `audio_mixer`

```python
# audio_mixer.py
# Responsibility: build the complete audio mix for a ResolvedSection or
# for the full timeline. Uses FFmpeg filter_complex; does NOT use MoviePy audio.

# Three audio states and their transitions:
#   narrating:   narration track present; music at music_under_narration_db
#   music_full:  no narration; music at music_solo_db
#   transition:  1.5s linear ramp between the above two states

class AudioMixer:
    def __init__(self, config: PipelineConfig):
        self._audio_cfg = config.audio
        self._fps = config.output.fps

    def mix_section1(self, section: ResolvedSection,
                     narration_path: Path) -> Path:
        """
        Section 1 is entirely in 'narrating' state.
        Inputs:
            - narration_path: the section's narration WAV file
            - section.clips: each may have clip audio (from video files)

        Algorithm:
            1. Concatenate all clip audio streams in order (amix or concat filter).
               Attenuate combined clip audio by music_under_narration_db.
            2. Mix attenuated clip audio with narration at narration_level_db.
            3. Output: mixed audio WAV at 48kHz stereo.

        FFmpeg filter_complex sketch:
            # Inputs: [0] = narration, [1..N] = clip audio files (pre-extracted)
            [1:a][2:a]...[N:a] concat=n={N}:v=0:a=1 [clip_mix];
            [clip_mix] volume={music_under_db}dB [clip_duck];
            [0:a] volume={narration_db}dB [narr];
            [narr][clip_duck] amix=inputs=2:duration=first [out]

        Output: cache/audio/section_{section.id}_mix.wav
        """
        ...

    def mix_section2(self, section: ResolvedSection) -> Path:
        """
        Section 2: alternating narrating / music_full states.
        Each segment boundary triggers a duck ramp.

        Algorithm:
            segment_timeline = build_segment_timeline(section.segments)
            # segment_timeline = list of (start_t, end_t, audio_state, audio_source)

            For each music segment:
                Extract audio from segment's music file, trim to segment range.
                Attenuate: if narrating → music_under_narration_db
                           if music_full → music_solo_db

            For each narration segment:
                Use segment's narration WAV directly at narration_level_db.
                Extract and duck any clip audio at music_under_narration_db.

            Build FFmpeg filter_complex with volume ramps at each state transition:
                # Ramp from music_under_db to music_solo_db over duck_ramp_duration:
                volume=enable='between(t,{ramp_start},{ramp_end})':
                       volume='{start_vol}+({end_vol}-{start_vol})*
                               (t-{ramp_start})/{ramp_duration}'

            Concatenate all per-segment audio in timeline order.
            amix narration stream (where present) with music stream.

        Output: cache/audio/section2_mix.wav
        """
        ...

    def build_segment_timeline(self,
                                segments: list[ResolvedSegment]
                                ) -> list[SegmentAudioSpec]:
        """
        Walk segments in order, accumulating wall-clock start times.
        Return list of SegmentAudioSpec with:
            start_t, end_t, audio_state, narration_path|None, music_path|None,
            music_trim|None, ramp_in_state, ramp_out_state
        """
        t = 0.0
        result = []
        for i, seg in enumerate(segments):
            dur = seg.actual_duration
            prev_state = segments[i-1].audio_state if i > 0 else "narrating"
            next_state = segments[i+1].audio_state if i < len(segments)-1 else seg.audio_state

            result.append(SegmentAudioSpec(
                start_t=t, end_t=t+dur,
                audio_state=seg.audio_state,
                ramp_in=(prev_state != seg.audio_state),
                ramp_out=(next_state != seg.audio_state),
                narration_path=seg.spec.narration if seg.audio_state == "narrating" else None,
                music_path=seg.spec.file if seg.audio_state == "music_full" else None,
                music_trim=seg.spec.trim,
            ))
            t += dur
        return result
```

---

## Module 7: `encoder`

```python
# encoder.py
# Responsibility: concatenate all ResolvedSection video and mixed audio
# into the final MP4 using FFmpeg with VideoToolbox hardware encoding.

class Encoder:
    def __init__(self, config: PipelineConfig, draft: bool = False):
        self._config = config
        self._draft = draft

    def encode(self, sections: list[ResolvedSection],
               section_audio_paths: dict[str, Path],
               output_path: Path) -> None:
        """
        Algorithm:
            1. Build section video sequences:
               For each section:
                   a. Title card video clip (with fade-in / fade-out)
                   b. For Section 1: clips with cross-dissolve transitions
                   c. For Section 2: segments with cross-dissolve transitions
                      (segment boundaries within section use cross-dissolve)
                   d. Between sections: fade-to-black (applied at start of title card)

            2. Write an FFmpeg concat file listing all intermediate clip paths
               in order, with crossfade filter_complex entries.

            3. Apply subtitle overlays (if subtitle_file present):
               Burned-in using FFmpeg subtitles filter with custom font/color ASS override.

            4. Apply lower-third overlays using overlay filter at specified timestamps.

            5. Final encode command:
               ffmpeg -f concat -safe 0 -i concat_list.txt
                      -i {full_mix_audio.wav}
                      -filter_complex "{subtitle_filters}{lower_third_filters}"
                      -c:v h264_videotoolbox    # VideoToolbox on macOS
                      -b:v {bitrate}            # 8000k full / 3000k draft
                      -c:a aac -b:a 192k -ar 48000
                      -movflags +faststart
                      -y {output_path}

               Fallback if VideoToolbox unavailable:
                      -c:v libx264 -preset {fast|slow} -crf {20|23}
        """
        ...

    def _build_concat_list(self, sections: list[ResolvedSection]) -> Path:
        """
        Write an FFmpeg concat demuxer file:
            file 'cache/title_cards/section_introduction.mp4'
            file 'cache/normalized/<hash1>.mp4'
            file 'cache/normalized/<hash2>.mp4'
            ...

        Cross-dissolves between consecutive clips within a section are handled
        by the filter_complex in the main encode command (not the concat demuxer).

        For section-to-section transitions (fade-to-black):
            The tail of each section's last clip fades to black (0.5s).
            The head of each title card fades up from black (0.5s).
            Both fades pre-baked in text_renderer.title_card_to_video().
        """
        ...

    def _build_crossfade_filter(self, clip_paths: list[Path],
                                 crossfade_duration: float) -> str:
        """
        Generate FFmpeg xfade filter chain for N clips:
            [0:v][1:v] xfade=transition=fade:duration={d}:offset={t0} [x1];
            [x1][2:v]  xfade=transition=fade:duration={d}:offset={t1} [x2];
            ...
        where offset_i = sum of first i clip durations minus i * crossfade_duration
        (xfade offset is the start time of the crossfade in the output timeline).
        """
        ...

    def write_manifest(self, sections: list[ResolvedSection],
                       output_path: Path, registry: dict[Path, AssetMeta]) -> None:
        """
        Write output/manifest.json:
        {
          "timestamp": "ISO-8601",
          "git_sha": "abc123" or null,
          "output_file": "output/submission.mp4",
          "output_sha256": "...",
          "total_duration_s": 900.2,
          "sections": [
            {
              "id": "introduction",
              "config_duration_s": 105,
              "actual_duration_s": 107.3,
              "delta_s": 2.3
            }, ...
          ],
          "assets": [
            {
              "path": "assets/narration/intro.wav",
              "sha256": "...",
              "mtime": 1710000000.0
            }, ...
          ]
        }
        """
        ...
```

---

## Module 8: `cli`

```python
# cli.py
# Responsibility: click-based entry point dispatching to pipeline modules.
# Entry point registered in pyproject.toml as 'ib-video'.

import click

@click.group()
@click.option("--config", "-c", default="video.yaml",
              type=click.Path(exists=True, path_type=Path),
              help="Path to the YAML configuration file.")
@click.pass_context
def cli(ctx: click.Context, config: Path) -> None:
    ctx.ensure_object(dict)
    try:
        ctx.obj["config"] = load_config(config)
    except ConfigError as e:
        click.echo(f"ERROR: {e}", err=True)
        raise SystemExit(3)


@cli.command()
@click.option("--json", "as_json", is_flag=True, help="Output structured JSON.")
@click.pass_context
def validate(ctx: click.Context, as_json: bool) -> None:
    """
    Validate config + assets without rendering.

    Algorithm:
        1. config already loaded (ctx.obj["config"])
        2. registry = AssetRegistry(config).probe_all()
           Catches: missing files → AssetError → exit 1
        3. Run all semantic validations:
           - Section 2 total ≤ 420s (using ffprobe durations from registry)
           - Total duration 895–905s (using narration-derived durations)
           - All narration files exist and are audio
        4. Collect errors and warnings into lists
        5. if as_json: print JSON {"valid": bool, "errors": [...], "warnings": [...]}
           else: print human-readable report
        6. sys.exit(0) if no errors; sys.exit(1) if any errors
    """
    ...


@cli.command()
@click.pass_context
def timing(ctx: click.Context) -> None:
    """
    Fast timing report: ffprobe narration files only. No rendering.

    Algorithm:
        config = ctx.obj["config"]
        registry = AssetRegistry(config)

        For each section:
            if ib_section == 1:
                narr_dur = registry.get_narration_duration(section.narration)
                delta = narr_dur - section.duration if section.duration else None
                flag = "✓" if delta is None or abs(delta) <= 5 else "⚠"
                print(f"  {section.id:<20} narration: {fmt(narr_dur)}  "
                      f"config: {fmt(section.duration)}  delta: {delta:+.0f}s  {flag}")

            elif ib_section == 2:
                for segment in section.segments:
                    if segment.type == "narration":
                        dur = registry.get_narration_duration(segment.narration)
                        print(f"  {segment label:<20} narration: {fmt(dur)}")
                    elif segment.type == "music":
                        t0, t1 = segment.trim
                        dur = t1 - t0
                        print(f"  {segment label:<20} trim: {fmt(dur)}")

        Print section totals, Section 2 compliance (≤7:00), grand total vs 15:00.
    """
    ...


@cli.command()
@click.pass_context
def plan(ctx: click.Context) -> None:
    """
    Text-based timeline preview. Uses config duration fields only (no ffprobe).

    Output format:
        TIMELINE PLAN (config durations — narration files not probed)

        [00:00]  Title Card — Introduction (4s)
        [00:04]  Section 01 — Introduction  (config: 1:45)
                   clip: session-hd-01.mov [0–90s]
                   clip: album-cover-v1.jpeg [15s]
        [01:49]  Title Card — Project Plan (4s)
        ...
    """
    ...


@cli.command(name="list-assets")
@click.pass_context
def list_assets(ctx: click.Context) -> None:
    """
    List all assets in assets/ with usage status.

    Algorithm:
        1. used_paths = collect_all_asset_paths(config)  → set of Path
        2. all_files = glob "assets/**/*" (files only)
        3. For each file: check if in used_paths; ffprobe type/duration if not image
        4. Print table: path | type | size | used_in (section.id or "UNUSED")
        5. Print summary: N used, M unused
    """
    ...


@cli.command()
@click.option("--section", "-s", default=None,
              help="Render only the named section (by id).")
@click.option("--draft", is_flag=True,
              help="Fast 480p render with ultrafast preset.")
@click.option("--output", "-o", default=None, type=click.Path(path_type=Path),
              help="Override output file path.")
@click.option("--open", "auto_open", is_flag=True,
              help="Open output in default viewer after render.")
@click.pass_context
def build(ctx: click.Context, section: str | None, draft: bool,
          output: Path | None, auto_open: bool) -> None:
    """
    Full pipeline: validate → probe → normalize → assemble → encode.

    Algorithm:
        config = ctx.obj["config"]
        if output: config.output.file = output

        # 1. Validate first (same as validate command)
        run_validation(config)                     # exit 1 on violation

        # 2. Probe all assets
        registry = AssetRegistry(config).probe_all()

        # 3. Filter to target section if --section
        sections_to_render = config.sections
        if section:
            sections_to_render = [s for s in config.sections if s.id == section]
            if not sections_to_render:
                error(f"No section with id '{section}'"); exit(1)

        # 4. Build clips (normalization + caching)
        factory = ClipFactory(config, registry, draft=draft)
        renderer = TextRenderer(config)

        # 5. Resolve timeline
        builder = TimelineBuilder(config, registry, factory, renderer)
        resolved = builder.build_sections(sections_to_render)

        # 6. Mix audio per section
        mixer = AudioMixer(config)
        audio_paths = {}
        for rs in resolved:
            if rs.ib_section == 1:
                audio_paths[rs.id] = mixer.mix_section1(rs, rs.spec.narration)
            else:
                audio_paths[rs.id] = mixer.mix_section2(rs)

        # 7. Encode
        enc = Encoder(config, draft=draft)
        out_path = config.output.file
        enc.encode(resolved, audio_paths, out_path)
        enc.write_manifest(resolved, out_path, registry)

        click.echo(f"Output: {out_path}")
        click.echo(f"Duration: {fmt_duration(ffprobe_duration(out_path))}")

        if auto_open:
            subprocess.run(["open", str(out_path)])

    Exit codes: 0 success, 1 validation error, 2 render error, 3 config parse error.
    """
    ...
```

---

## Key Narration-Driven Timing Flow (Summary)

```
config_loader:  SectionSpec.duration = 105 (planning target, may be None)
                SectionSpec.narration = Path("assets/narration/intro.wav")

asset_registry: AssetMeta.duration = 107.3  (ffprobe actual)

timeline_builder._resolve_section1():
    narration_dur = 107.3
    config_dur    = 105
    delta         = +2.3s  → warn (< 5s threshold → just info)
    actual_dur    = 107.3  (narration wins)

    total_clips   = 90 + 15 = 105s
    deficit       = 107.3 - 105 = 2.3s
    → freeze-extend last clip by 2.3s

    ResolvedSection.actual_duration = 107.3

encoder:
    section video length = 107.3s
    narration audio      = 107.3s
    → perfectly synchronized
```

## Key Section 2 Interleaving Flow (Summary)

```
config:  segments = [narration(22s), music(120s), narration(18s),
                     music(150s), narration(15s), music(95s)]

timeline_builder._resolve_section2():
    seg[0]: type=narration, dur=22s,  audio_state=narrating
    seg[1]: type=music,     dur=120s, audio_state=music_full
    seg[2]: type=narration, dur=18s,  audio_state=narrating
    seg[3]: type=music,     dur=150s, audio_state=music_full
    seg[4]: type=narration, dur=15s,  audio_state=narrating
    seg[5]: type=music,     dur=95s,  audio_state=music_full
    total = 420s  (exactly at 7:00 limit → ✓)

audio_mixer.build_segment_timeline():
    t=0:    state=narrating  (ramp_in=False, ramp_out=True at t=22)
    t=22:   state=music_full (ramp_in=True, ramp_out=True at t=142)
    t=142:  state=narrating  (ramp_in=True, ramp_out=True at t=160)
    ...

    At each state boundary: 1.5s linear volume ramp
    music_full→narrating: music −6dB → −18dB over [t_boundary, t_boundary+1.5]
    narrating→music_full: music −18dB → −6dB over [t_boundary, t_boundary+1.5]
    Narration stream: present only during narrating segments
```
