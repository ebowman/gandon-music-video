# PRD: IB Music Contemporary Music Maker — Video Assembly Pipeline

## Overview

A Python CLI tool that takes raw media assets (video clips, audio recordings, images, narration audio) and a YAML configuration file, and assembles a compliant 15-minute multimedia presentation for the IB DP Music "Contemporary Music Maker" internal assessment (HL, 30% weighting, 32 marks).

The tool replaces manual video editing in Final Cut Pro with a repeatable, config-driven pipeline that can be re-run as new assets arrive (e.g., updated album covers).

## Context

- **Student role:** Composer, performer, and organizer
- **Project:** Coming-of-age themed EP, rooted in AOI 3 (Music for listening)
- **Assessment criteria:** A (Selection of evidence, 8 marks), B (Discussion of process, 12 marks), C (Technical/musical proficiency, 8 marks), D (Organization/presentation, 4 marks)
- **Total marks:** 32

## Users

| User | Job-to-be-done |
|------|----------------|
| Student (primary) | Produce a compliant, polished 15-min video without learning video editing software. Re-render when assets change. |
| Supervising teacher | Verify submission meets IB criteria; give feedback on iterations |
| IB Examiner (indirect) | Assess the work — needs clear section boundaries, audible narration, consistent presentation |

---

## IB Compliance Requirements (Non-negotiable)

These are derived from the IB assessment guide and examiner expectations:

| Requirement | Source |
|-------------|--------|
| Single video file, plays start to end without pausing | IB Guide p.66 |
| Maximum 15 minutes total | IB Guide p.66 |
| Continuously narrated (voice-over) throughout | IB Guide p.66 |
| Section 1: Process evidence (project plan, development, evaluation) | IB Guide p.67 |
| Section 2: Final product (curated EP extracts, max 7 of 15 min) | IB Guide p.67 |
| Narration gaps max ~90 seconds in Section 1 | Examiner practice |
| Section 2 excerpts must be bracketed by narration (intro + reflection) | Examiner practice |
| Subtitles recommended to supplement narration | Domain expert recommendation |

---

## Timing Model

**Narration is the source of truth for section duration.**

This is the single most important architectural decision. The previous draft left ambiguity about whether declared `duration` or narration file length was authoritative. This section resolves it:

### Section 1 (Process Evidence): Narration-driven timing

For `ib_section: 1` sections, the narration audio file defines the section's duration. The `duration` field in the config becomes a **validation target**, not a hard constraint:

1. Pipeline `ffprobe`s each narration file to get its actual duration
2. If the narration duration differs from the declared `duration` by more than ±5s, the pipeline emits a **warning** (not an error) showing the delta
3. The narration duration is used as the actual section length
4. Clips within the section are laid out sequentially; if total clip duration < narration duration, the last clip's final frame is held (freeze-frame) to fill. If total clip duration > narration duration, the last clip is trimmed with a warning.

**Rationale:** The student will re-record narration many times. Forcing them to update both the narration file and the YAML duration on every take creates friction and drift. The narration file is the artifact that matters; the config `duration` is a planning aid.

### Section 2 (Final Product): Segment-driven timing

Section 2 has a fundamentally different structure: multiple EP tracks interleaved with narration introductions and reflections. The config models this as an ordered list of **segments** within the section:

```yaml
segments:
  - type: narration          # narrated intro to Track 1
    narration: assets/narration/final-intro-track1.wav
    clips: [...]
  - type: music              # the EP track plays at full volume
    file: assets/audio/track1.wav
    background_image: assets/images/album-cover-v2.jpeg
    trim: [0, 120]
  - type: narration          # reflection on Track 1 + intro to Track 2
    narration: assets/narration/final-bridge-1-2.wav
    clips: [...]
  - type: music
    file: assets/audio/track2.wav
    background_image: assets/images/album-cover-v2.jpeg
    trim: [30, 180]
```

For `narration` segments, the narration file duration defines length (same as Section 1). For `music` segments, the `trim` range defines length explicitly. The sum of all segment durations must be ≤420s (7 min). The pipeline validates this before rendering.

### Total duration enforcement

The pipeline sums all section durations (narration-derived for Section 1, segment-sum for Section 2) and validates that the total is 900s ±5s. If under, it can pad the closing card hold. If over, it emits an error identifying which sections are longest.

### The `timing` command

A dedicated CLI command for the fastest possible feedback loop:

```bash
ib-video timing
```

```
TIMING REPORT

  Section 1: Process Evidence
    introduction      narration: 1:47  config: 1:45  delta: +2s  ✓
    project_plan      narration: 0:58  config: 1:00  delta: -2s  ✓
    development       narration: 3:05  config: 3:00  delta: +5s  ⚠ at threshold
    evaluation        narration: 2:12  config: 2:15  delta: -3s  ✓
    Section 1 total:  8:02

  Section 2: Final Product
    intro-track1      narration: 0:22
    track1-music      trim: 2:00
    bridge-1-2        narration: 0:18
    track2-music      trim: 2:30
    bridge-2-3        narration: 0:15
    track3-music      trim: 1:35
    Section 2 total:  7:00  (max 7:00) ✓

  TOTAL: 15:02  (target: 15:00 ±5s) ✓
  Closing card hold can absorb: -2s
```

This command only runs `ffprobe` on narration files — no rendering, instant feedback.

---

## Audio Mixing Model

Three distinct audio states, with explicit transitions:

| State | Narration | Music Level | When |
|-------|-----------|-------------|------|
| **narrating** | Present | `music_under_narration_db` (default: -18dB) | Section 1 throughout; Section 2 narration segments |
| **music_full** | Absent | `music_solo_db` (default: -6dB) | Section 2 music segments only |
| **transition** | Fading in/out | Ramping between states | 1.5s ramp at segment boundaries |

**Ducking is keyed off segment type, not voice activity detection.** VAD is fragile and unpredictable. The config explicitly marks which segments are `narration` vs `music`, so the pipeline knows exactly when to duck and when to open up. The 1.5s ramp duration is configurable via `audio.duck_ramp_duration`.

For Section 1, the entire section is in `narrating` state — clip audio (from video files) is mixed at `music_under_narration_db` beneath the narration track. For Section 2, the state alternates between `narrating` and `music_full` based on segment type.

---

## Requirements

### P0 — Submission Blockers

| ID | Requirement | Acceptance Criteria |
|----|-------------|---------------------|
| P0-1 | Output duration exactly 15:00 (±5s) | `ffprobe` duration check |
| P0-2 | Continuous narration audio present throughout Section 1 | No silence gaps >90s in Section 1 |
| P0-3 | Section 1 (process evidence) spans 0:00–~8:00 | Sum of narration-derived durations |
| P0-4 | Section 2 (final product) ≤7:00 | Sum of segment durations validated |
| P0-5 | Single MP4 output, H.264/AAC, playable in QuickTime/VLC | Codec verification |
| P0-6 | Re-renderable: same config + updated assets = new output | Deterministic build from config |
| P0-7 | Pre-render validation catches all constraint violations | Validate command exits with errors before any render work |
| P0-8 | All referenced assets must exist | Fail-fast asset validation |
| P0-9 | Narration file duration defines section length (Section 1) | Clips pad/trim to match narration |
| P0-10 | Section 2 supports interleaved narration + music segments | Multiple tracks with bracketing narration |

### P1 — Quality Gate (Marks at Risk)

| ID | Requirement | Rationale |
|----|-------------|-----------|
| P1-1 | All inputs normalized to 1280x720 | Mixed resolutions look unprofessional (Criterion D) |
| P1-2 | Section title cards at each of 5 section transitions | Examiner orientation (Criterion D) |
| P1-3 | Narration mixed audibly above background music | Audio intelligibility is the #1 Criterion D differentiator |
| P1-4 | Portrait video (540x960) handled with blurred mirror panels | Black bars signal poor production value |
| P1-5 | Audio-only recordings displayed with album art + progress bar | Visual interest during music-only moments |
| P1-6 | Formal visual style: consistent typography, colors, spacing | Criterion D: "resourceful and imaginative" |
| P1-7 | Cross-fade transitions between content within sections | Smooth, professional flow |
| P1-8 | Fade-to-black transitions between sections | Clear section boundaries |
| P1-9 | Album art progression shown across Section 1 (not as standalone) | Domain expert: weave into process narrative |
| P1-10 | Subtitle track synchronized to narration | Accessibility + examiner comprehension |

### P2 — Polish

| ID | Requirement |
|----|-------------|
| P2-1 | `--draft` mode: 480p fast render for iteration |
| P2-2 | `--section <id>` mode: render single section only |
| P2-3 | `plan` command: text-based timeline preview (instant, no render) |
| P2-4 | `list-assets` command: show all assets with usage status |
| P2-5 | Render manifest with asset checksums |
| P2-6 | Ken Burns (slow pan/zoom) on still images, max 1.12x (per-clip overrides via config) |
| P2-7 | Lower-third labels for clips (track name, context) |
| P2-8 | Closing title card mirroring opening card |
| P2-9 | `validate --json` for structured output consumable by scripts |
| P2-10 | `timing` command: ffprobe narration files, report per-section deltas (instant, no render) |

---

## Visual Design Specification

### Color Palette

| Role | Hex | Usage |
|------|-----|-------|
| Background | `#0D0F12` | All full-frame backgrounds |
| Surface | `#161A1F` | Card/panel backgrounds |
| Border/Rule | `#2A2E35` | Dividers, image borders |
| Text Primary | `#F0EDE8` | Body text, subtitles |
| Text Secondary | `#8A9099` | Timestamps, captions |
| Accent Primary (Orange) | `#C4612A` | Section highlights, progress bars |
| Accent Secondary (Green) | `#3A7D58` | Complementary accents |
| Accent Tertiary (Gold) | `#B8923A` | Title cards only |

Palette derived from the album artwork's green/orange/dark tones, neutralized for academic formality.

### Typography

| Element | Font | Weight | Size (at 1280x720) |
|---------|------|--------|---------------------|
| Main Title | Cormorant Garamond | Light 300 | 72px |
| Section Header | Cormorant Garamond | Regular 400 | 52px |
| Section Number | Inter | Light 300 | 14px, uppercase, +0.25em tracking |
| Track Label | Inter | Regular 400 | 18px |
| Subtitle | Inter | Regular 400 | 22px |
| Caption | Inter | Light 300 | 13px |

Fonts bundled as OTF files in `assets/fonts/`. No system font dependencies.

### Transitions (Restricted Vocabulary)

Only 3 transition types permitted — consistency signals formality:

1. **Cross-dissolve** (0.8–1.2s): Between content within a section
2. **Fade to/from black** (0.5s out + 0.5s in): Between sections
3. **Ken Burns** (max 1.12x scale): Motion within still images only

No wipes, slides, spins, or decorative transitions.

### Asset Presentation Rules

| Asset Type | Treatment |
|------------|-----------|
| HD video (landscape) | Full frame, 1280x720 |
| Portrait video (540x960) | Blurred mirror panels (405px center, Gaussian blur 40px sides) |
| Audio-only recordings | Album art 400x400 centered on dark bg, subtle breathing scale anim, progress bar |
| Still images | Centered on `#0D0F12`, 1px `#2A2E35` border, optional Ken Burns |
| Title cards | Left-aligned section number + title, horizontal rule, dark background |

### Subtitle Styling

- Bottom of frame, gradient bar (transparent → `rgba(13,15,18,0.92)`)
- Inter 400, 22px, `#F0EDE8`
- Max 72 characters per line
- Fade in/out 0.2s
- No hard box backgrounds

---

## Video Structure (from breakdown.md)

```
Section 1: Process Evidence (0:00–8:00)
├── 0:00–1:45  Introduction / Project overview
├── 1:45–2:45  Project plan
├── 2:45–5:45  Development of the project
└── 5:45–8:00  Evaluation of process

Section 2: Final Product (8:00–15:00)
└── 8:00–15:00  Curated EP extracts
```

The transition between Section 1 and Section 2 gets a dedicated title card: "The EP — [Title]" with track listing visible. This is the most important structural moment per domain expert guidance.

---

## YAML Configuration Design

```yaml
# video.yaml — IB Music CMM Video Assembly Config
# All paths relative to this file's directory

project:
  title: "Coming of Age"
  subtitle: "A Musical Journey"
  student_name: "Gandon"
  candidate_number: "000000"

output:
  file: output/submission.mp4
  resolution: [1280, 720]
  fps: 30

style:
  font_heading: assets/fonts/CormorantGaramond-Regular.otf
  font_body: assets/fonts/Inter-Regular.otf
  background_color: "#0D0F12"
  text_color: "#F0EDE8"
  accent_color: "#C4612A"
  title_card_duration: 4
  crossfade_duration: 1.0
  section_fade_duration: 0.5

audio:
  narration_level_db: 0
  music_under_narration_db: -18
  music_solo_db: -6
  duck_ramp_duration: 1.5    # seconds to ramp between narrating/music_full states

# ──────────────────────────────────────────────────
# Section 1: Process Evidence
# Narration file duration is the source of truth for section length.
# The `duration` field is a planning target for validation warnings only.
# ──────────────────────────────────────────────────

sections:
  - id: introduction
    label: "Introduction"
    section_number: "01"
    ib_section: 1
    duration: 105          # planning target (1:45); narration file is authoritative
    narration: assets/narration/intro.wav
    subtitle_file: assets/subtitles/intro.srt  # optional .srt file
    clips:
      - type: video
        file: assets/video/session-hd-01.mov
        trim: [0, 90]
      - type: image
        file: assets/images/album-cover-v1.jpeg
        duration: 15
        ken_burns: { start_scale: 1.0, end_scale: 1.06 }
    lower_thirds:
      - text: "Composer, Performer & Organizer"
        at: 5
        duration: 8

  - id: project_plan
    label: "Project Plan"
    section_number: "02"
    ib_section: 1
    duration: 60
    narration: assets/narration/plan.wav
    clips:
      - type: image
        file: assets/images/sketch-figure.jpeg
        duration: 20
      - type: image
        file: assets/images/sketch-snake.jpeg
        duration: 20
      - type: image
        file: assets/images/album-art-wip-procreate.jpeg
        duration: 20

  - id: development
    label: "Development of the Project"
    section_number: "03"
    ib_section: 1
    duration: 180
    narration: assets/narration/development.wav
    clips:
      - type: video
        file: assets/video/phone-footage-portrait.mov
        trim: [0, 60]
        portrait_treatment: blur_zoom
      - type: audio_visual
        file: assets/audio/recording-01.mov
        background_image: assets/images/album-cover-v1.jpeg
        duration: 60
      - type: video
        file: assets/video/session-hd-03.mov
        trim: [0, 60]

  - id: evaluation
    label: "Evaluation of Process"
    section_number: "04"
    ib_section: 1
    duration: 135
    narration: assets/narration/evaluation.wav
    clips:
      - type: video
        file: assets/video/session-hd-04.mov
        trim: [0, 90]
      - type: image
        file: assets/images/album-cover-v2.jpeg
        duration: 45
        ken_burns: { start_scale: 1.0, end_scale: 1.08 }

  # ──────────────────────────────────────────────────
  # Section 2: Final Product
  # Modeled as interleaved narration + music segments.
  # Narration segments: narration file defines duration.
  # Music segments: trim range defines duration.
  # Total must be ≤420s (7 min).
  # ──────────────────────────────────────────────────

  - id: final_product
    label: "The EP"
    section_number: "05"
    ib_section: 2
    track_listing:
      - "Track 1 — Title"
      - "Track 2 — Title"
      - "Track 3 — Title"
    segments:
      # Narrated intro to the EP as a whole
      - type: narration
        narration: assets/narration/final-ep-intro.wav
        clips:
          - type: image
            file: assets/images/album-cover-v2.jpeg
            ken_burns: { start_scale: 1.0, end_scale: 1.04 }

      # Track 1 — music at full volume
      - type: music
        label: "Track 1 — Title"
        file: assets/audio/track1.wav
        background_image: assets/images/album-cover-v2.jpeg
        trim: [0, 120]

      # Narrated reflection on Track 1, intro to Track 2
      - type: narration
        narration: assets/narration/final-bridge-1-2.wav
        clips:
          - type: video
            file: assets/video/session-hd-02.mov
            trim: [0, 30]

      # Track 2
      - type: music
        label: "Track 2 — Title"
        file: assets/audio/track2.wav
        background_image: assets/images/album-cover-v2.jpeg
        trim: [30, 180]

      # Narrated reflection on Track 2, intro to Track 3
      - type: narration
        narration: assets/narration/final-bridge-2-3.wav
        clips:
          - type: image
            file: assets/images/album-cover-v1.jpeg

      # Track 3
      - type: music
        label: "Track 3 — Title"
        file: assets/audio/track3.wav
        background_image: assets/images/album-cover-v2.jpeg
        trim: [0, 95]
```

### Key Config Design Decisions

- **Narration file is the source of truth for duration** (Section 1): no more dual-source ambiguity. The `duration` field is a planning/validation aid only.
- **Section 2 uses explicit segments**: interleaved `narration` and `music` types model the IB requirement for bracketed EP extracts. Each track gets its own narrated intro/reflection.
- **Audio state is derived from segment type, not VAD**: `narration` segments duck music; `music` segments play at full volume. No voice activity detection needed.
- **One narration file per section (Section 1) or per segment (Section 2)**: re-record any piece without touching others.
- **`ib_section: 1` or `2`**: makes the process/product boundary machine-checkable.
- **`portrait_treatment: blur_zoom`**: explicit control over portrait video handling.
- **`type: audio_visual`**: first-class clip type for audio-only files with image backgrounds.
- **Ken Burns values are per-clip overrides**: the 1.12x max in the design spec is an upper bound; individual clips specify their own scale targets (e.g., 1.06, 1.08).
- **Paths relative to config file**: portable across machines.

---

## CLI Interface

```bash
# Validate config and assets (no render)
ib-video validate
ib-video validate --json          # structured output for scripts

# Timing report: ffprobe narration files, show per-section deltas (instant)
ib-video timing

# Show text timeline plan (instant)
ib-video plan

# List all assets with usage status
ib-video list-assets

# Full render
ib-video build

# Render single section for fast iteration
ib-video build --section development

# Fast draft render (480p, ultrafast preset)
ib-video build --draft

# Override output path
ib-video build --output ~/Desktop/v3.mp4

# Auto-open after render
ib-video build --open
```

### Iteration Workflow
```
1. Record/re-record narration for a section
2. ib-video timing          ← instant: see if total hits 15:00
3. ib-video build --section <id>  ← preview just that section
4. Repeat 1–3 until satisfied
5. ib-video build            ← full final render
```

### Exit Codes
- `0` — success
- `1` — validation error (timing, missing assets)
- `2` — render error (ffmpeg failure)
- `3` — config parse error (malformed YAML)

---

## Technical Architecture

### Stack
- **Python 3.11** (MoviePy 1.0.3 incompatible with 3.12 due to `audioop` removal)
- **MoviePy ==1.0.3** for timeline composition (NOT for text rendering or final encoding). Pinned exactly — v2.x broke the API.
- **Pillow >=10.0** for text/title card rendering via PIL
- **FFmpeg 6.x** (via Homebrew) for normalization, encoding, audio mixing
- **ffmpeg-python 0.2.0** for programmatic filter graph building
- **PyYAML** for config parsing
- **VideoToolbox** hardware acceleration for final encode on macOS

### Module Structure
```
pipeline/
├── __init__.py
├── config_loader.py        # YAML parsing + validation
├── asset_registry.py       # ffprobe all assets, classify, cache metadata
├── clip_factory.py         # normalize any input → 1280x720 clip
├── text_renderer.py        # PIL-based title cards, lower thirds, subtitles
├── timeline_builder.py     # assemble section sequence from config
├── audio_mixer.py          # narration + music mixing, ducking
├── transition_engine.py    # crossfades, fade-to-black
├── encoder.py              # final FFmpeg encode pass
└── cli.py                  # click-based CLI entry point
```

### Pipeline Flow
```
config_loader → asset_registry → clip_factory → timeline_builder
                                                      ↓
                                    text_renderer → compose frames
                                                      ↓
                                    audio_mixer → mix audio tracks
                                                      ↓
                                    encoder → final MP4 output
```

### Key Engineering Decisions

1. **PIL for text, not ImageMagick**: MoviePy's `TextClip` requires ImageMagick which breaks constantly on macOS. PIL/Pillow with bundled OTF fonts is reliable and produces high-quality antialiased text.

2. **Intermediate caching**: Normalized clips cached in `cache/` with mtime invalidation. Re-renders only reprocess changed assets.

3. **Pre-trim before MoviePy**: All clips trimmed via FFmpeg subprocess before loading into MoviePy to avoid memory explosion on long clips.

4. **Audio mixing in FFmpeg, not MoviePy**: FFmpeg's `sidechaincompress` filter handles narration ducking natively. MoviePy's audio pipeline introduces float32 round-trip artifacts.

5. **Blur-zoom default for portrait**: FFmpeg filter chain scales, crops, blurs the background and overlays the centered portrait clip in a single pass.

---

## Estimated Render Performance

| Stage | Time (M-series Mac) |
|-------|---------------------|
| Asset probing | 5–15s |
| Clip normalization (cached) | 0s (cache hit) / 3–8min (cold) |
| Title card rendering | 10–30s |
| Timeline assembly | 2–5min |
| Final H.264 encode (VideoToolbox) | 1–2min |
| **Total (warm cache)** | **~5–8min** |
| **Total (cold)** | **~10–20min** |
| **Draft mode (480p)** | **~60–90s** |

---

## Success Metrics

| Metric | Target |
|--------|--------|
| Output duration | 14:55–15:05 |
| Section 2 start timecode | 7:57–8:03 |
| Output plays in QuickTime + VLC | 100% |
| No resolution jumps at transitions | Zero |
| Time from "assets ready" to compliant output | <15 min (including render) |
| Re-render with swapped asset | Same time, no config changes needed |

---

## Risks

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| Clips don't sum to narration duration | High | High | Narration is source of truth; last clip auto-pads (freeze-frame) or trims with warning |
| Audio desync at joins | Medium | High | Normalize all audio to 48kHz before assembly |
| New asset breaks layout (different aspect ratio) | High | Medium | All images normalized at pipeline entry; aspect ratio warnings |
| MoviePy memory explosion on long clips | High | High | Pre-trim all clips via FFmpeg before MoviePy loads them |
| Narration re-recording invalidates subtitle timing | High | Medium | Accept plain text + narration audio; generate subtitle timing via forced alignment (P2). For P0/P1, require .srt files. |
| Student misconfigures timings | High | Medium | `timing` command gives instant feedback; `validate` catches all violations |
| Font rendering differs across machines | Low | Medium | Bundle OTF fonts; pin Pillow version |

---

## Out of Scope

- Narration recording (student provides audio files)
- Subtitle authoring for P0/P1 (student provides .srt files). Automated subtitle generation via forced alignment is a P2 stretch goal.
- Music production / mixing of the EP itself
- Score/sheet music generation
- Upload to IB submission system
