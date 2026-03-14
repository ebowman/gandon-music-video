# SPARC Plan: Refinement and Completion
## IB Music CMM — Video Assembly Pipeline

---

## R — Refinement

### 1. Edge Cases

#### Narration file is shorter than total clip duration in a section

Section 1 behavior: the narration file duration is authoritative. The pipeline lays out clips sequentially. If the sum of clip durations exceeds the narration duration, the last clip is trimmed at the narration endpoint. A WARNING is emitted:

```
WARNING [introduction]: Clip sequence (2:15) exceeds narration duration (1:47).
  Last clip trimmed by 28s. Check clips list in config.
```

The rendered section will be exactly the narration length. No IB compliance risk, but the student may have intended more visual variety — hence warning, not error.

For Section 2 narration segments, the same rule applies: narration duration wins, last clip trims.

#### Narration file is much longer than expected (e.g., 5:00 for a section targeting 1:45)

A WARNING is emitted showing the delta. The narration file duration is still used as-is. However, if this causes the total video to exceed 900s+5s, a second validation step will raise an ERROR before render. The `timing` command will surface this immediately:

```
WARNING [development]: Narration (5:00) exceeds config target (3:00) by +2:00.
  This will affect total duration. Run `ib-video timing` for impact.
ERROR: Total duration 17:02 exceeds 15:05 maximum.
  Section 1 overruns: development (+2:00). Shorten narration or config targets.
```

The error blocks render. The student must re-record the narration or shorten clip configuration.

#### A clip's trim range exceeds the source file duration

This is an ERROR that blocks render, caught at asset validation time (before any FFmpeg work):

```
ERROR [development / session-hd-03.mov]: Trim end (120s) exceeds source duration (87.4s).
  Reduce trim end to ≤87s.
```

The pipeline must not silently produce a shorter clip than requested, as that would corrupt section timing in ways that are hard to diagnose downstream.

#### An image is very small (e.g., 200x200) or very large (e.g., 6000x6000)

- **Very small (< 640px on either axis):** WARNING at asset probe time. The image will be upscaled to fit 1280x720. Upscaling a 200x200 image to fill a 720p frame will look pixelated; the student is warned but the pipeline proceeds. If the image is used in a title card or album art context, the layout engine centers it with padding rather than stretching.
- **Very large (> 4000px on either axis):** INFO. FFmpeg scales it down during normalization. No quality loss; no action required.
- **Extreme aspect ratio (e.g., 6000x200):** WARNING. The image will be letterboxed/pillarboxed to fit 1280x720; large black bars may result. The student should crop the source.

Resolution thresholds are configurable via `style.min_image_px` (default: 640) and `style.warn_image_px` (default: 4000).

#### The total of all sections exceeds 15:00 by more than ±5s

ERROR that blocks render, reported at validate time:

```
ERROR: Total duration 15:38 exceeds maximum 15:05 by 33s.
  Section breakdown:
    introduction:   1:52  (narration: 1:52, target: 1:45, delta: +7s)
    project_plan:   1:05  (narration: 1:05, target: 1:00, delta: +5s)
    development:    3:12  (narration: 3:12, target: 3:00, delta: +12s)
    evaluation:     2:29  (narration: 2:29, target: 2:15, delta: +14s)
    final_product:  7:00  ✓
  Action: Shorten narration recordings for development and evaluation.
```

If the total is under 900s-5s (i.e., < 14:55), the closing title card's hold duration is extended to reach 14:55. If that hold would need to be more than 30s, a WARNING is emitted:

```
WARNING: Total is 14:10, 50s short. Closing card extended to 30s max; 20s gap remains.
  Consider lengthening narration recordings.
```

The 30s cap on closing card hold is configurable via `style.max_closing_card_hold` (default: 30).

#### Section 2 segments sum to more than 420s

ERROR that blocks render:

```
ERROR [final_product]: Segment total (7:42) exceeds IB maximum of 7:00 (420s) by 42s.
  Segment breakdown:
    final-ep-intro (narration):   0:28
    track1-music (music):         2:00
    final-bridge-1-2 (narration): 0:22
    track2-music (music):         2:30
    final-bridge-2-3 (narration): 0:18
    track3-music (music):         2:04   <-- trim this
  Action: Shorten music segment trim ranges.
```

This is an IB compliance rule (P0-4). It must block render.

#### A narration file is missing for a Section 1 section

ERROR that blocks render:

```
ERROR [project_plan]: Narration file not found: assets/narration/plan.wav
  This file is required; Section 1 duration cannot be determined without it.
```

There is no fallback or default for missing narration in Section 1. Narration is the source of truth; without it the section has no defined length.

For Section 2 narration segments, same behavior: the segment's narration file is required.

#### Audio sample rates differ across files

The pipeline normalizes all audio to 48kHz/stereo as the first step of audio processing, before any mixing. Differing sample rates are handled silently at normalization time (INFO level). No action required from the student. The normalization step uses `ffmpeg -ar 48000 -ac 2`.

This is surfaced only if FFmpeg reports an error during normalization (which would be an ERROR):

```
INFO [asset_registry]: Resampling assets/narration/intro.wav from 44100Hz → 48000Hz
```

#### The student provides a .mp3 narration instead of .wav

A WARNING is emitted at asset probe time. The pipeline accepts .mp3 and resamples it during normalization. There is no hard block on format:

```
WARNING [introduction]: Narration file is .mp3 (lossy). Re-encoding to PCM for mixing.
  Recommend .wav or .aiff source for best quality. Proceeding.
```

The warning exists because MP3-to-PCM round-trips introduce minor generation loss. Since narration intelligibility is the primary IB criterion, the student should be nudged toward lossless sources, but this should not block their workflow. Accepted narration formats: .wav, .aif, .aiff, .mp3, .m4a, .flac.

---

### 2. Error Handling Strategy

#### Category: Config Errors (YAML parsing and schema validation)

| Condition | Level | Behavior |
|-----------|-------|----------|
| YAML syntax error | ERROR | Exit code 3. Print line number and offending token. No further validation. |
| Unknown top-level key | WARNING | Proceeds. Likely a typo; name the unexpected key. |
| Required field missing (e.g., no `id` on a section) | ERROR | Exit code 1. List all missing required fields before stopping. |
| `ib_section` value not 1 or 2 | ERROR | Exit code 1. |
| `trim` not a two-element list | ERROR | Exit code 1. |
| `trim[0] >= trim[1]` | ERROR | Exit code 1. |
| `ken_burns.end_scale > 1.12` | WARNING | Clamp to 1.12, proceed. Note: clamped per design spec. |
| `fps` not 24, 25, or 30 | WARNING | Proceeds; unusual frame rates may cause issues with some players. |
| Duplicate section `id` | ERROR | Exit code 1. IDs must be unique for `--section` flag to work. |

#### Category: Asset Errors (file existence, duration, format)

| Condition | Level | Behavior |
|-----------|-------|----------|
| Asset file not found | ERROR | Block render. List all missing files together before stopping. |
| Asset file exists but is zero bytes | ERROR | Block render. |
| Asset unreadable by FFmpeg (corrupt file) | ERROR | Block render. Show FFmpeg error output. |
| Narration file is .mp3 | WARNING | Proceed with resampling. |
| Image below minimum resolution | WARNING | Proceed; note expected pixelation. |
| Video clip has no audio stream | INFO | Proceeed; clip will have silence in its audio track during mixing. |
| Video clip has no video stream (audio-only file declared as `type: video`) | ERROR | Block render. Suggest `type: audio_visual` instead. |
| Font file not found | ERROR | Block render. Typography is required; no system font fallback. |
| Subtitle .srt file not found (optional field) | WARNING | Proceed without subtitles for that section. |

#### Category: Timing Errors (duration, IB compliance)

| Condition | Level | Behavior |
|-----------|-------|----------|
| Section 1 narration delta > ±5s from config `duration` | WARNING | Proceed. Show delta in timing report. |
| Section 1 narration delta > ±30s from config `duration` | WARNING (elevated) | Proceed but flag prominently. Student may have used the wrong file. |
| Section 2 total > 420s | ERROR | Block render. |
| Total video > 905s | ERROR | Block render. |
| Total video < 895s and closing card hold would exceed 30s | WARNING | Extend closing card to max, report remaining gap. |
| Clip trim end exceeds source duration | ERROR | Block render. |
| Section 1 clips total >> narration duration (last clip would be cut significantly) | WARNING | Show how much of last clip will be trimmed. |
| Section 2 music segment trim range produces 0s duration | ERROR | Block render. |

#### Category: Render Errors (FFmpeg failures)

| Condition | Level | Behavior |
|-----------|-------|----------|
| FFmpeg subprocess exits non-zero | ERROR | Exit code 2. Capture and display FFmpeg stderr. Save full log to `output/render.log`. |
| Output file not created after render | ERROR | Exit code 2. |
| Output file duration deviates > 5s from expected after render | WARNING | Render completed but post-render check failed. Note timecode in warning. |
| Cache directory not writable | WARNING | Disable caching, proceed without cache. Render will be slower. |
| VideoToolbox unavailable | INFO | Fall back to libx264 software encode. Note expected slower render time. |

All errors across all categories are collected before the pipeline stops, so the student sees the complete list of problems in a single run rather than fixing one error at a time (fail-all-before-stop pattern for validation; fail-fast only for genuine parse/IO errors).

---

### 3. Configuration Edge Cases

#### Default values for all optional fields

| Field | Default | Notes |
|-------|---------|-------|
| `output.resolution` | `[1280, 720]` | |
| `output.fps` | `30` | |
| `output.file` | `output/submission.mp4` | Created relative to config file location |
| `style.background_color` | `#0D0F12` | |
| `style.text_color` | `#F0EDE8` | |
| `style.accent_color` | `#C4612A` | |
| `style.title_card_duration` | `4` | seconds |
| `style.crossfade_duration` | `1.0` | seconds |
| `style.section_fade_duration` | `0.5` | seconds |
| `style.max_closing_card_hold` | `30` | seconds |
| `style.min_image_px` | `640` | WARNING threshold |
| `style.warn_image_px` | `4000` | INFO threshold |
| `audio.narration_level_db` | `0` | dB; narration passed through at unity |
| `audio.music_under_narration_db` | `-18` | |
| `audio.music_solo_db` | `-6` | |
| `audio.duck_ramp_duration` | `1.5` | seconds |
| `section.duration` | None | Required for validation warnings; if absent, timing delta is not reported |
| `section.subtitle_file` | None | Optional; subtitles omitted if absent |
| `section.lower_thirds` | `[]` | Empty list; no lower thirds rendered |
| `clip.ken_burns` | None | No Ken Burns if absent |
| `clip.portrait_treatment` | `blur_zoom` | Applied automatically to portrait clips; override with `none` to disable |
| `segment.label` | Empty string | Music segment label in lower third; omitted if blank |
| `project.subtitle` | Empty string | Omitted from title card if blank |
| `project.candidate_number` | Empty string | Omitted from title card if blank |

#### What happens with an empty clips list

A section with `clips: []` (or `clips` absent) in Section 1: the pipeline renders a black frame for the full narration duration. A WARNING is emitted:

```
WARNING [project_plan]: No clips defined. Section will render as black frame for 1:05.
  Consider adding images or video clips for visual interest.
```

A Section 2 narration segment with no clips: same behavior — black frame for the narration duration. WARNING emitted.

This is not an ERROR because a black-frame placeholder is a valid intermediate state during production. The student may be building out the config incrementally.

An empty clips list with no narration file (Section 1): ERROR — no duration can be determined.

---

### 4. Testing Strategy

#### Unit Tests per Module

**`config_loader.py`**
- Test: valid YAML parses to expected dataclass structure
- Test: each required field missing raises ConfigError with correct field name
- Test: all optional fields absent produces defaults
- Test: `trim[0] >= trim[1]` raises ConfigError
- Test: `ken_burns.end_scale > 1.12` produces warning and clamps
- Test: duplicate section IDs raise ConfigError
- Test: paths in config are resolved relative to config file location, not cwd
- Mock: filesystem (use tmp_path fixture, no real file I/O)

**`asset_registry.py`**
- Test: missing file raises AssetError listing the path
- Test: ffprobe output parsed correctly for video, audio, and image assets
- Test: portrait video (height > width) classified as portrait
- Test: audio-only file (no video stream) classified correctly
- Test: sample rate and channel count extracted from audio files
- Test: cache hit returns cached metadata without re-probing
- Test: mtime change invalidates cache
- Mock: `subprocess.run` (ffprobe calls) with fixture JSON responses; filesystem for cache reads/writes

**`clip_factory.py`**
- Test: landscape HD video passes through without upscale warning
- Test: portrait video triggers blur_zoom filter construction
- Test: image below min_image_px triggers warning
- Test: trim range validated against source duration before FFmpeg call
- Test: `type: audio_visual` produces a clip with the background image displayed
- Test: Ken Burns scale clamped to 1.12
- Mock: `subprocess.run` (FFmpeg calls); PIL image creation

**`text_renderer.py`**
- Test: title card renders to correct resolution (1280x720)
- Test: missing font file raises ConfigError (not FileNotFoundError)
- Test: lower-third rendered at correct timecode offset
- Test: subtitle line truncated at 72 characters
- Test: section number formatted with leading zero (e.g., "01")
- Mock: PIL Image and Draw (verify draw calls, not pixel output)

**`timeline_builder.py`**
- Test: Section 1 clips shorter than narration → last clip held (freeze-frame)
- Test: Section 1 clips longer than narration → last clip trimmed, warning emitted
- Test: Section 2 narration segment duration = narration file length
- Test: Section 2 music segment duration = trim[1] - trim[0]
- Test: Section 2 total > 420s raises TimingError
- Test: total duration > 905s raises TimingError
- Test: total duration < 895s → closing card extended, warning if gap > 30s
- Test: empty clips list produces black frame clip
- Mock: `asset_registry` (inject fixture metadata); `clip_factory` (return mock clips)

**`audio_mixer.py`**
- Test: Section 1 produces narrating state throughout (music ducked at -18dB)
- Test: Section 2 alternates narrating/music_full states by segment type
- Test: duck ramp at segment boundaries is `duck_ramp_duration` seconds
- Test: all audio normalized to 48kHz before mixing
- Test: MP3 narration triggers warning and proceeds
- Mock: `subprocess.run` (FFmpeg filter graph calls); `asset_registry` for sample rate data

**`encoder.py`**
- Test: output file path created relative to config directory
- Test: VideoToolbox used on macOS when available
- Test: fallback to libx264 when VideoToolbox unavailable (mock hw_accel check)
- Test: post-render duration check within ±5s of expected
- Test: render log written to `output/render.log`
- Mock: `subprocess.run`; os.path.exists for output file verification

**`cli.py`**
- Test: `validate` exits 0 on valid config
- Test: `validate` exits 1 on asset error, printing all errors
- Test: `validate` exits 3 on YAML parse error
- Test: `timing` runs ffprobe only, no render calls
- Test: `timing` output shows per-section deltas in correct format
- Test: `build --section development` calls timeline_builder for that section only
- Test: `build --draft` passes 480p and ultrafast preset to encoder
- Test: `--output` override passes path to encoder
- Mock: all pipeline modules (test CLI wiring, not pipeline logic)

#### Integration Tests (Smoke Tests with Fixture Assets)

A `tests/fixtures/` directory contains:
- 3 short video clips (5s each, landscape, 1280x720, H.264)
- 1 short portrait video (5s, 540x960)
- 3 still images (one 1280x720, one 200x200, one 4000x3000)
- 4 narration audio files (5–15s each, WAV 44100Hz stereo)
- 2 music audio files (10s each, WAV 48000Hz stereo)
- Font files (bundled OTF)
- A minimal `video.yaml` referencing all of the above

Smoke test suite:
1. `ib-video validate` on the fixture config exits 0
2. `ib-video timing` on the fixture config exits 0 and prints expected section names
3. `ib-video build --draft` on the fixture config exits 0 and produces an MP4 file
4. Post-render: `ffprobe` the output MP4 and assert:
   - Container is MP4
   - Video codec is H.264
   - Audio codec is AAC
   - Duration matches expected fixture total ±2s
   - Resolution is 854x480 (draft mode)
5. Section-only render: `ib-video build --section introduction` exits 0 and produces an MP4

Fixture assets are kept small (low-res, short duration) so the full integration suite runs in under 60s.

#### Visual Regression (Contact Sheet Approach)

For each known-stable render (title card, portrait treatment, audio_visual display, Ken Burns still), extract representative frames using FFmpeg:

```bash
ffmpeg -i output/submission.mp4 -vf "select='eq(n\,0)+eq(n\,30)+eq(n\,90)'" -vsync 0 tests/snapshots/frame_%04d.png
```

Store a set of reference PNG frames in `tests/snapshots/reference/`. On each CI run, diff the new frames against reference using pixel-level comparison (Pillow `ImageChops.difference`). Fail if mean pixel error exceeds threshold (default: 5.0 on a 0–255 scale).

Frames to snapshot:
- Frame 0: Opening title card
- Frame at section 2 start: "The EP" title card
- Frame at first portrait clip midpoint: blur-zoom treatment
- Frame at first audio_visual clip: album art + progress bar
- Frame at first Ken Burns still: confirm scale is < 1.12
- Final frame: closing title card

Visual regression tests are in a separate test suite (`tests/test_visual.py`) that requires a reference render to have been committed. They are run manually before release, not on every commit.

#### Audio Level Verification

After a full render, run a verification script (`tools/verify_audio.py`) that:
1. Extracts the audio track of the output MP4 to a temporary WAV
2. Segments the WAV at known section boundaries (derived from the timing report)
3. For each Section 1 segment: measure RMS level of the narration channel and assert it is above -20dBFS
4. For each Section 2 music segment: measure RMS level and assert it is above -12dBFS (music_solo state)
5. For each Section 2 narration segment: measure RMS of the full mix and assert narration is at least 6dB above background music (approximate, via envelope comparison)

This is a post-render check, not a pre-render validation. Failures emit warnings, not errors (the video is already built). Used for QA before submission.

#### Timing Verification

A `tools/verify_timing.py` script runs `ffprobe` on the output MP4 and:
1. Asserts total duration is 895s–905s
2. Parses chapter markers (if written to the output) and verifies section boundaries match expected timecodes ±2s
3. Prints a pass/fail table

Chapter markers are written to the MP4 during encoding using FFmpeg metadata. This also makes the output navigable in QuickTime Player.

---

## C — Completion

### 1. Definition of Done

The project is shippable when all of the following are true:

1. `ib-video validate` passes on the production `video.yaml` with zero errors and zero warnings about missing required fields.
2. `ib-video build` completes without error and produces `output/submission.mp4`.
3. `ffprobe output/submission.mp4` reports duration in 14:55–15:05.
4. Section 2 starts within ±3s of 8:00 (verified by chapter markers).
5. The output plays start-to-finish in QuickTime Player and VLC without buffering pauses.
6. No resolution transitions are visible at clip or section boundaries (all content normalized to 1280x720).
7. Narration is audible and clearly intelligible above background music in Section 1.
8. Section 2 narration segments have audible narration; music segments have music at full level.
9. Title cards appear at each of the 5 section transitions.
10. Portrait video clips display with blur-zoom treatment (no black bars).
11. Audio-only clips display the album art with progress bar.
12. `ib-video build --draft` completes in under 3 minutes on M-series Mac.
13. `ib-video timing` runs in under 20 seconds (ffprobe only, no render).
14. All unit tests pass (`pytest tests/unit/`).
15. All integration smoke tests pass (`pytest tests/integration/`).
16. Re-rendering after replacing an asset file (e.g., swapping album cover) produces a new output with no config changes required.

---

### 2. Task Breakdown

---

#### Phase 1: Core Pipeline (config → validate → basic video)

---

**Task 1.1: Project scaffold and dependency setup**
- Dependencies: None
- Complexity: S
- Acceptance criteria:
  - `pyproject.toml` defines `ib-video` as the entry point
  - `pip install -e .` succeeds in a fresh Python 3.11 venv
  - `ib-video --help` prints top-level usage
  - `requirements.txt` pins MoviePy==1.0.3, ffmpeg-python==0.2.0, Pillow>=10.0, PyYAML, click
  - `Makefile` has `make test`, `make lint`, `make build` targets

---

**Task 1.2: Config loader with full schema validation**
- Dependencies: 1.1
- Complexity: M
- Acceptance criteria:
  - Parses the example `video.yaml` from the PRD into typed Python dataclasses (not raw dicts)
  - All optional fields have defaults applied at parse time
  - All required fields absent raise `ConfigError` with field name and path (e.g., `sections[0].id`)
  - `trim[0] >= trim[1]` raises `ConfigError`
  - Duplicate section IDs raise `ConfigError`
  - Paths resolved relative to config file location
  - Unit tests: 100% of branches in config_loader.py covered

---

**Task 1.3: Asset registry with ffprobe integration**
- Dependencies: 1.2
- Complexity: M
- Acceptance criteria:
  - `ffprobe` called for every asset referenced in config
  - Returns: duration, width, height, video codec, audio codec, sample rate, channels, is_portrait
  - Missing files raise `AssetError` listing all missing files (not just the first)
  - Results cached in `cache/asset_metadata.json` with mtime-based invalidation
  - Unit tests: ffprobe subprocess mocked, all asset type classifications tested

---

**Task 1.4: Validate command (pre-render)**
- Dependencies: 1.2, 1.3
- Complexity: M
- Acceptance criteria:
  - `ib-video validate` runs config load + asset registry + all timing checks
  - All errors printed before exit (fail-all-before-stop)
  - Exits 0 on success, 1 on validation error, 3 on YAML parse error
  - `ib-video validate --json` outputs structured JSON: `{"errors": [...], "warnings": [...], "info": [...]}`
  - Timing checks validated: Section 2 ≤ 420s, total ≤ 905s
  - Integration test: validate against fixture config exits 0

---

**Task 1.5: Timing command**
- Dependencies: 1.2, 1.3
- Complexity: S
- Acceptance criteria:
  - `ib-video timing` runs ffprobe on narration files only (no clip probing, no render)
  - Prints per-section table matching the format in the PRD
  - Delta shown as +Ns or -Ns with checkmark (≤5s) or warning symbol (>5s)
  - Section 2 total shown with "max 7:00" and compliance indicator
  - Grand total shown with ±5s target
  - Runs in < 20s on production asset set
  - Unit tests: output format verified against expected strings

---

**Task 1.6: Clip factory — core normalization**
- Dependencies: 1.3
- Complexity: M
- Acceptance criteria:
  - Any landscape video clip trimmed via FFmpeg subprocess (before MoviePy load) and normalized to 1280x720
  - Any still image converted to 1280x720 clip (centered on #0D0F12 background, 1px border)
  - Trim range validated against source duration before FFmpeg call; error on out-of-range
  - Output clips cached in `cache/clips/` with input mtime invalidation
  - Unit tests: subprocess calls verified for trim, scale, and pad operations; cache logic tested

---

**Task 1.7: Basic timeline builder (Section 1 only)**
- Dependencies: 1.4, 1.6
- Complexity: M
- Acceptance criteria:
  - Section 1 clips laid out sequentially
  - If clips total < narration duration: last clip freeze-framed to fill
  - If clips total > narration duration: last clip trimmed with warning
  - Empty clips list produces black frame for narration duration with warning
  - Output is a MoviePy `CompositeVideoClip` or equivalent for each section
  - Unit tests: padding, trimming, and empty-clips cases all tested with mocked clips

---

**Task 1.8: Basic audio mixer (narration over clips)**
- Dependencies: 1.7
- Complexity: M
- Acceptance criteria:
  - Section 1 narration track at 0dB, clip audio ducked to -18dB
  - All audio normalized to 48kHz/stereo before mixing
  - FFmpeg filter graph used for mixing (not MoviePy audio pipeline)
  - MP3 narration accepted with warning and resampled
  - Unit tests: filter graph arguments verified for ducking levels; resampling triggered for non-WAV input

---

**Task 1.9: Encoder (basic H.264/AAC output)**
- Dependencies: 1.7, 1.8
- Complexity: S
- Acceptance criteria:
  - Produces MP4 with H.264 video and AAC audio
  - VideoToolbox used on macOS when available; fallback to libx264
  - Post-render duration check within ±5s of expected
  - Render log written to `output/render.log`
  - `ib-video build` command wires validate → build → encode
  - Integration test: fixture config produces a playable MP4

---

#### Phase 2: Visual Polish

---

**Task 2.1: Text renderer — title cards**
- Dependencies: 1.6
- Complexity: M
- Acceptance criteria:
  - Title card renders at 1280x720 with correct typography (Cormorant Garamond for heading, Inter for section number)
  - Section number (e.g., "01") in Inter Light 14px, uppercase, letter-spaced
  - Section title in Cormorant Garamond Regular 52px
  - Horizontal rule below section number in #2A2E35
  - Background #0D0F12, text #F0EDE8
  - Opening card includes project title (72px), student name, candidate number
  - "The EP" card (Section 2 opening) includes track listing
  - Missing font file raises ConfigError (not a Python FileNotFoundError)
  - Unit tests: correct PIL draw calls made for each card type; resolution verified

---

**Task 2.2: Portrait video treatment**
- Dependencies: 1.6
- Complexity: M
- Acceptance criteria:
  - Portrait video (height > width) detected automatically in asset registry
  - FFmpeg filter chain: background = blurred (Gaussian 40px) copy of clip scaled to 1280x720; foreground = clip scaled to fit within center 405px wide; overlaid centered
  - `portrait_treatment: none` in config disables treatment and letterboxes instead
  - Unit tests: FFmpeg filter arguments verified for blur and overlay operations; portrait detection tested

---

**Task 2.3: Audio-visual clip (album art + progress bar)**
- Dependencies: 1.6, 2.1
- Complexity: M
- Acceptance criteria:
  - `type: audio_visual` clip renders 400x400 album art centered on #0D0F12 at 1280x720
  - Subtle breathing scale animation (1.0x → 1.02x → 1.0x, looping) applied to album art
  - Progress bar at bottom of frame in accent color #C4612A, advancing linearly with audio duration
  - Progress bar thickness: 4px; width spans full frame
  - Unit tests: frame generation verified at t=0, t=duration/2, t=duration; progress bar position correct

---

**Task 2.4: Ken Burns on still images**
- Dependencies: 1.6
- Complexity: S
- Acceptance criteria:
  - `ken_burns` key in clip config triggers pan/zoom animation
  - `start_scale` and `end_scale` interpolated linearly over clip duration
  - `end_scale` clamped to 1.12 maximum with warning if exceeded
  - Animation implemented via FFmpeg `zoompan` filter (not frame-by-frame Python)
  - Default: no Ken Burns if key absent
  - Unit tests: FFmpeg zoompan arguments verified; clamping tested

---

**Task 2.5: Transitions**
- Dependencies: 1.7
- Complexity: M
- Acceptance criteria:
  - Cross-dissolve (0.8–1.2s, configurable via `style.crossfade_duration`) between clips within a section
  - Fade-to-black (0.5s each way, configurable via `style.section_fade_duration`) between sections
  - Transitions implemented via FFmpeg `xfade` filter where possible; MoviePy fallback for clip-level dissolves
  - No other transition types rendered regardless of any config input
  - Integration test: output video has no hard cuts at section boundaries (visual check via frame diff)

---

**Task 2.6: Lower thirds**
- Dependencies: 2.1
- Complexity: S
- Acceptance criteria:
  - `lower_thirds` list in section config renders text overlays at specified timecodes
  - Inter Regular 18px, #F0EDE8 text on semi-transparent #161A1F bar (80% opacity, full width, 48px height)
  - Text positioned 72px from bottom of frame, left-aligned with 24px margin
  - `at` field is seconds from section start; `duration` is display duration in seconds
  - Fade in/out 0.3s
  - Unit tests: draw calls verified; timecode offset applied correctly

---

**Task 2.7: Closing title card**
- Dependencies: 2.1
- Complexity: S
- Acceptance criteria:
  - Closing card mirrors opening card visual style
  - Shows project title, "Thank you" or equivalent sign-off line (configurable via `project.closing_text`)
  - Default closing text: empty (card shows title only)
  - Hold duration extended to absorb timing shortfall, up to `style.max_closing_card_hold` (default: 30s)
  - Unit tests: hold duration calculation tested for shortfall and no-shortfall cases

---

#### Phase 3: Audio Mixing

---

**Task 3.1: Section 2 audio state machine**
- Dependencies: 1.8
- Complexity: M
- Acceptance criteria:
  - Section 2 alternates between `narrating` and `music_full` states based on segment type
  - `narrating` state: narration at 0dB, music at -18dB
  - `music_full` state: narration absent, music at -6dB
  - 1.5s ramp (`duck_ramp_duration`) at each state transition implemented via FFmpeg `volume` filter with `enable` time expressions
  - Unit tests: ramp timing verified at first and last segment boundary; both state types tested

---

**Task 3.2: Section 1 clip audio mixing**
- Dependencies: 1.8
- Complexity: S
- Acceptance criteria:
  - Video clip audio in Section 1 ducked to `music_under_narration_db` (-18dB default) throughout
  - Clips with no audio stream treated as silent (no FFmpeg error)
  - Narration starts at section beginning, not offset
  - Unit tests: no-audio-stream case handled; ducking level applied at correct dB

---

**Task 3.3: Audio normalization and sample rate unification**
- Dependencies: 1.3
- Complexity: S
- Acceptance criteria:
  - All audio assets resampled to 48kHz/stereo as part of normalization pass
  - Normalization is idempotent: already-48kHz/stereo files pass through without re-encoding
  - Normalization output cached in `cache/audio/`
  - INFO log entry emitted for each file that required resampling
  - Unit tests: idempotent case tested; resampling triggered for 44100Hz mono input

---

#### Phase 4: CLI and Iteration Tools

---

**Task 4.1: Section-only render (`--section`)**
- Dependencies: 1.7, 1.8, 1.9
- Complexity: S
- Acceptance criteria:
  - `ib-video build --section <id>` renders only the named section
  - Output written to `output/<id>.mp4` (or `--output` override)
  - Invalid section ID exits 1 with "unknown section id" message listing valid IDs
  - Title card for that section is included at the start of the output
  - Integration test: `--section introduction` produces an MP4 with duration matching narration length ±2s

---

**Task 4.2: Draft mode (`--draft`)**
- Dependencies: 1.9
- Complexity: S
- Acceptance criteria:
  - `ib-video build --draft` renders at 854x480 (480p, 16:9)
  - FFmpeg preset set to `ultrafast`
  - VideoToolbox not used in draft mode (ultrafast is software-only)
  - Draft output filename has `-draft` suffix unless `--output` is specified
  - Renders in < 3 minutes on M-series Mac for the full 15-minute fixture
  - Integration test: draft output is valid MP4 at 854x480

---

**Task 4.3: Plan command (text timeline preview)**
- Dependencies: 1.2, 1.3
- Complexity: S
- Acceptance criteria:
  - `ib-video plan` prints a text-based timeline without any render or probe
  - Shows section IDs, labels, config-declared durations, and clip counts
  - Section 2 shows segment types and trim ranges
  - Instant (< 1s); reads only the config file
  - Output is human-readable, suitable for review with the supervising teacher
  - Unit tests: output format verified for both Section 1 and Section 2 config shapes

---

**Task 4.4: List-assets command**
- Dependencies: 1.3
- Complexity: S
- Acceptance criteria:
  - `ib-video list-assets` probes all assets and prints a table
  - Columns: path, type (video/audio/image/font), duration or dimensions, used-by (section IDs)
  - Assets referenced multiple times show all referencing sections
  - Assets not found shown with [MISSING] marker
  - Exits 0 even if some assets are missing (this is a reporting command, not a validation command)
  - Unit tests: deduplication of multi-referenced assets tested; missing file display tested

---

**Task 4.5: Render manifest**
- Dependencies: 1.9
- Complexity: S
- Acceptance criteria:
  - After `ib-video build`, writes `output/render-manifest.json` containing:
    - Render timestamp (ISO 8601)
    - Output file path and duration
    - SHA-256 checksum of each input asset
    - Config file path and checksum
    - Git commit hash if in a git repo (optional; skipped if not in a repo)
  - Manifest allows verifying that a given output corresponds to a specific set of inputs
  - Unit tests: manifest contents verified for expected keys; checksum computation tested

---

#### Phase 5: Testing and Hardening

---

**Task 5.1: Unit test suite completion**
- Dependencies: All Phase 1–4 tasks
- Complexity: M
- Acceptance criteria:
  - `pytest tests/unit/` passes with zero failures
  - Line coverage ≥ 85% across all pipeline modules (measured via `pytest-cov`)
  - Every error condition documented in Section R.2 above has a corresponding test
  - No test requires real FFmpeg, real font files, or real media assets (all mocked)

---

**Task 5.2: Integration test suite with fixture assets**
- Dependencies: 5.1
- Complexity: M
- Acceptance criteria:
  - Fixture assets created: 3 landscape video clips (5s each), 1 portrait video (5s), 3 images, 4 narration WAVs, 2 music WAVs, OTF fonts
  - Fixture `video.yaml` covers all clip types (video, image, audio_visual, portrait)
  - `pytest tests/integration/` passes with zero failures
  - Full integration suite completes in < 60 seconds
  - Tests assert: exit codes, output file existence, ffprobe-verified codec and duration

---

**Task 5.3: Error message quality pass**
- Dependencies: 5.2
- Complexity: S
- Acceptance criteria:
  - Every ERROR message includes: what went wrong, which config key or asset path, and what the student should do
  - No Python tracebacks exposed to the user under normal operation (tracebacks captured to `output/render.log`)
  - `--verbose` flag enables tracebacks in terminal
  - All error messages reviewed against the edge case list in Section R.1 and R.2
  - A human who has never seen the codebase can action any error message without reading source code

---

**Task 5.4: Audio level verification tool**
- Dependencies: 5.2
- Complexity: S
- Acceptance criteria:
  - `tools/verify_audio.py` extracts audio from output MP4 and measures RMS per segment
  - Asserts narration RMS > -20dBFS in Section 1
  - Asserts music RMS > -12dBFS in Section 2 music segments
  - Prints pass/fail table per segment
  - Runs in < 15 seconds on the 15-minute output file

---

**Task 5.5: Timing verification tool and chapter markers**
- Dependencies: 5.2
- Complexity: S
- Acceptance criteria:
  - FFmpeg metadata chapter markers written to output MP4 at each section boundary
  - Chapter names match section labels from config
  - `tools/verify_timing.py` reads chapters from output and asserts boundaries within ±2s of expected
  - Chapters visible as navigation points in QuickTime Player and VLC
  - Unit tests: chapter marker metadata format verified

---

**Task 5.6: Performance profiling and cache validation**
- Dependencies: 5.2
- Complexity: S
- Acceptance criteria:
  - `make profile` runs the integration fixture build twice; second run (warm cache) is ≥ 50% faster than first
  - Cache hit/miss counts logged to `output/render.log`
  - Cache invalidation tested: modifying an asset mtime triggers re-normalization of only that asset
  - Cold build time on M-series Mac documented in `README` with measured values

---

### 3. Acceptance Criteria for the Overall System

The system is complete and the student can verify it works by running the following sequence:

**Step 1: Validate**
```bash
ib-video validate
```
Expected output: `All checks passed. 0 errors, 0 warnings.` Exit code 0.

**Step 2: Check timing**
```bash
ib-video timing
```
Expected output: A per-section table showing narration durations, config targets, and deltas. Grand total in 14:55–15:05. All deltas within ±5s or marked with warning symbol. Section 2 total ≤ 7:00. Runs in < 20 seconds.

**Step 3: Preview a single section**
```bash
ib-video build --section introduction --draft
```
Expected output: `output/introduction-draft.mp4` created. Video plays in QuickTime: title card for "Introduction", then clips with narration audible over background, correct aspect ratio throughout.

**Step 4: Full draft render**
```bash
ib-video build --draft
```
Expected output: `output/submission-draft.mp4` created in under 3 minutes. Plays from start to finish. All 5 section title cards visible. No black bars on portrait clips. Album art with progress bar on audio-only clips.

**Step 5: Full final render**
```bash
ib-video build
```
Expected output: `output/submission.mp4` created. `ffprobe output/submission.mp4` reports:
- Duration: 14:55–15:05
- Video: H.264, 1280x720, 30fps
- Audio: AAC, 48kHz, stereo

**Step 6: Re-render after asset swap**

Replace `assets/images/album-cover-v2.jpeg` with a new version. Run `ib-video build` again without changing `video.yaml`. Expected output: new `submission.mp4` produced with the updated album art, same duration and structure.

**Step 7: Post-render verification**
```bash
python tools/verify_timing.py output/submission.mp4
python tools/verify_audio.py output/submission.mp4
```
Expected output: All timing checks PASS. All audio level checks PASS.

When all seven steps succeed, the pipeline is shippable and the student has a reproducible, IB-compliant 15-minute video ready for submission.
