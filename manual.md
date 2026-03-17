IB Music Video Pipeline — User Manual

What It Does

Assembles a 15-minute IB Music HL submission video from your raw assets (narration recordings, session footage, album art, EP tracks) using a config
file to control layout, timing, and mixing. Re-run any time assets change — no video editor needed.

---
Setup

> pip install -e .

Requires Python 3.11 (not 3.12+) and FFmpeg 6.x via Homebrew.

---

The Config File: video.yaml

Everything is driven by video.yaml. Edit this file to:
- Point to asset files (narration WAVs, video clips, images, tracks)
- Set section order and trim ranges
- Adjust audio levels, transition style, fonts, colors

Narration files are the timing authority for Section 1. The pipeline measures their actual duration via ffprobe — your config's duration field is
just a planning target.

For Section 2, trim: [start, end] in the YAML controls segment length exactly.

---
Commands

Check your work (instant, no render)

ib-video validate          # Verify config + assets; check IB timing constraints
ib-video timing            # Show per-section timing vs. targets (uses ffprobe)
ib-video plan              # Preview the full timeline as text
ib-video list-assets       # See all assets and whether they're used

Run these constantly during editing. They're fast.

Render

ib-video build --draft              # 480p draft, ~60–90s — for quick review
ib-video build --section <id>       # Render one section only, ~2–3 min
ib-video build                      # Full render, ~5–8 min with warm cache
ib-video build --open               # Full render, then open the file
ib-video build --output ~/path.mp4  # Override output location

Output goes to output/submission.mp4 by default.

---
Typical Workflow

1. Record a narration section as a WAV
2. Add it to video.yaml with the correct asset path
3. ib-video timing — see if total is near 15:00
4. ib-video build --section <id> — preview just that section
5. Adjust and repeat until satisfied
6. ib-video build — full final render

---
How Timing Works

`┌─────────────────┬─────────────────────────────────────────────────────┬────────────────────────────┐`
`│                 │                Section 1 (0:00–8:00)                │   Section 2 (8:00–15:00)   │`
`├─────────────────┼─────────────────────────────────────────────────────┼────────────────────────────┤`
`│ Duration source │ Narration WAV file length                           │ trim: [start, end] in YAML │`
`├─────────────────┼─────────────────────────────────────────────────────┼────────────────────────────┤`
`│ Clip behavior   │ Clips pad (freeze-frame) or trim to match narration │ Explicit trim ranges       │`
`├─────────────────┼─────────────────────────────────────────────────────┼────────────────────────────┤`
`│ Target          │ ≤8:00 total                                         │ ≤7:00 total                │`
`└─────────────────┴─────────────────────────────────────────────────────┴────────────────────────────┘`

Total must be 15:00 ±5s or the build will fail validation.

---
Audio Mixing

Three states, automatically applied:

- Narrating: narration at 0 dB, background audio ducked to −18 dB
- Music full: music at −6 dB, no narration
- Transition: 1.5s linear ramp between states

---
Caching

Normalized clips and title cards are cached in cache/. Re-runs reuse cached files — only changed assets are reprocessed. Delete cache/ to force a
clean rebuild.

---
Exit Codes

`┌──────┬──────────────────────────────────────────┐`
`│ Code │                 Meaning                  │`
`├──────┼──────────────────────────────────────────┤`
`│ 0    │ Success                                  │`
`├──────┼──────────────────────────────────────────┤`
`│ 1    │ Validation error (timing, missing asset) │`
`├──────┼──────────────────────────────────────────┤`
`│ 2    │ Render error (FFmpeg failure)            │`
`├──────┼──────────────────────────────────────────┤`
`│ 3    │ Config parse error (bad YAML)            │`
`└──────┴──────────────────────────────────────────┘`

---
Visual Style (configured in video.yaml)

- Resolution: 1280×720
- Colors: Dark theme — #0D0F12 bg, #F0EDE8 text, #C4612A orange accent
- Fonts: Cormorant Garamond (headings), Inter (body) — bundled in assets/fonts/
- Transitions: Cross-dissolve within sections, fade-to-black between sections
- Portrait video: Blurred mirror-panel treatment automatically applied
- Still images: Ken Burns zoom/pan (up to 1.12×); override per-clip in YAML

---
Asset Directory Layout

assets/
audio/       # EP tracks, session recordings (.mov)
images/      # Album covers, sketches, photos
video/       # Session footage
narration/   # Student-recorded narration WAVs
fonts/       # Bundled OTF/TTF files
output/        # Final submission.mp4 lives here
cache/         # Auto-managed; safe to delete
