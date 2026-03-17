# ib-video — IB Music Video Assembly Pipeline

A Python CLI that assembles the IB Music Contemporary Music Maker submission video from narration audio, studio footage, still images, and music tracks — driven entirely by a single YAML config file.

## Requirements

- Python 3.11 – 3.12
- [FFmpeg](https://ffmpeg.org/download.html) installed and on your `PATH`

## Installation

```bash
pip install -e .
```

This installs the `ib-video` command globally.

## Project layout

```
video.yaml          # Master config — all sections, clips, timing, and style
assets/
  images/           # Still photos and artwork (JPG/JPEG/PNG)
  video/            # Studio footage (MOV/MP4)
  audio/            # Music recordings and narration (MOV/WAV/MP3)
  fonts/            # Cormorant Garamond (headings) and Inter (body)
output/             # Rendered videos land here
pipeline/           # Python source — loader, builder, mixer, encoder, CLI
docs/               # IB assessment guide, section breakdown, PRD
```

## Usage

All commands accept `--config <path>` to point at an alternative YAML file (default: `video.yaml`).

### Check assets and timing without rendering

```bash
ib-video validate           # Full asset + timing check
ib-video validate --json    # Same, machine-readable JSON output
```

Exit code `0` = all clear, `1` = errors found, `3` = config parse failure.

### Preview the timeline (no render)

```bash
ib-video plan               # Text-based clip-by-clip timeline
ib-video timing             # Narration-driven timing report
ib-video list-assets        # All referenced assets with usage status
```

### Build the video

```bash
# Full 1280×720 render
ib-video build

# Fast 854×480 draft (filename gets a -draft suffix automatically)
ib-video build --draft

# Render a single section only (use the section id from video.yaml)
ib-video build --section development

# Override the output path
ib-video build --output output/review-cut.mp4

# Open the file in QuickTime when done
ib-video build --open
```

Flags can be combined, e.g. `ib-video build --draft --section introduction --open`.

## Configuring `video.yaml`

The config controls every aspect of the video. The top-level keys are:

| Key | Purpose |
|-----|---------|
| `project` | Title, subtitle, student name, candidate number |
| `output` | Output file path, resolution (`[w, h]`), and frame rate |
| `style` | Font paths, colours, title-card duration, crossfade durations |
| `audio` | Level settings (dB) for narration, music-under-narration, and solo music |
| `sections` | Ordered list of sections — see below |

### Sections

Each entry in `sections` has:

- `id` — machine identifier used with `--section`
- `label` — human-readable name shown in title cards
- `section_number` — two-digit string used in the title card ("01", "02" …)
- `ib_section` — `1` (process evidence) or `2` (final product)
- `duration` — target length in seconds
- `narration` *(optional)* — path to the narration WAV/MOV; drives timing when present
- `clips` — list of `image` or `video` clip objects

**Image clip with Ken Burns:**

```yaml
- type: image
  file: assets/images/example.jpg
  duration: 20
  ken_burns:
    start_scale: 1.0
    end_scale: 1.20
    start_anchor: [0.5, 0.5]   # [x, y] as fractions of image size
    end_anchor: [0.6, 0.65]
    easing: ease_in_out         # ease_in | ease_out | ease_in_out | linear
```

**Video clip:**

```yaml
- type: video
  file: assets/video/session.mov
  trim: [0, 60]                 # [start, end] in seconds
  portrait_treatment: blur_zoom # optional; pads portrait footage to 16:9
```

### Final product section (`ib_section: 2`)

Instead of `clips`, this section uses `segments`, which alternate `narration` intros and `music` blocks, each with their own background image and Ken Burns settings.

## IB submission structure

| Time | Section |
|------|---------|
| 0:00 – 1:45 | Introduction & project overview |
| 1:45 – 2:45 | Project plan |
| 2:45 – 5:45 | Development of the project |
| 5:45 – 8:00 | Evaluation of process |
| 8:00 – 15:00 | Final product — curated EP extracts |

See `docs/breakdown.md` for the full IB narration guide and `docs/assessment-guide.pdf` for the official rubric.

## Development

```bash
# Run the test suite
pytest

# Validate config quickly during editing
ib-video validate
```

Issue tracking uses **bd (beads)**. Run `bd ready` to see available work. See `AGENTS.md` for the full agent workflow.
