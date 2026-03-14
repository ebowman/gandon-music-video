# SPARC Implementation Plan — IB Music Video Assembly Pipeline

## Documents

| Section | File | Summary |
|---------|------|---------|
| **S** — Specification | [spec-and-pseudocode.md](spec-and-pseudocode.md) | Problem statement, 15 success criteria (all mechanically verifiable), 13 user stories (P0/P1/P2) |
| **P** — Pseudocode | [spec-and-pseudocode.md](spec-and-pseudocode.md) | Key algorithms and data structures for all 9 modules, narration-driven timing model, Section 2 interleaving |
| **A** — Architecture | [architecture.md](architecture.md) | System data flow diagram, module layout, dependency graph, Python dataclass interfaces, FFmpeg/MoviePy/PIL boundary, caching strategy |
| **R** — Refinement | [sparc-refinement-completion.md](sparc-refinement-completion.md) | 9 edge cases with defined outcomes, error handling matrix (4 categories), config defaults, full testing strategy |
| **C** — Completion | [sparc-refinement-completion.md](sparc-refinement-completion.md) | 16-point definition of done, 30 tasks across 5 phases, 7-step acceptance walkthrough |

## Implementation Phases

### Phase 1: Core Pipeline (9 tasks)
Scaffold → config loader → asset registry → validate command → timing command → clip factory → timeline builder (Section 1) → basic audio mixer → encoder. **End state:** `ib-video build` produces a basic but compliant MP4 from Section 1 content.

### Phase 2: Visual Polish (7 tasks)
Title cards → portrait blur-zoom → audio-visual clips (album art + progress bar) → Ken Burns → transitions → lower thirds → closing card. **End state:** The video looks professional and formal.

### Phase 3: Audio Mixing (3 tasks)
Section 2 audio state machine (narrating ↔ music_full with ramps) → Section 1 clip audio ducking → audio normalization. **End state:** Full audio mixing with correct ducking and level management.

### Phase 4: CLI and Iteration Tools (5 tasks)
`--section` render → `--draft` mode → `plan` command → `list-assets` command → render manifest. **End state:** Fast iteration workflow for the student.

### Phase 5: Testing and Hardening (6 tasks)
Unit test suite → integration tests with fixtures → error message quality pass → audio verification tool → timing verification + chapter markers → performance profiling. **End state:** Reliable, well-tested pipeline ready for IB submission.

## Key Architectural Decisions

1. **Narration is the source of truth** for Section 1 timing. Config `duration` is advisory.
2. **Section 2 uses interleaved segments** (narration + music), not a single blob.
3. **Audio state is keyed off segment type**, not voice activity detection.
4. **PIL for text, MoviePy for timeline, FFmpeg for everything else.** Clear boundaries.
5. **Fail-all-before-stop** for validation. Student sees every error in one run.
6. **Intermediate caching** with mtime invalidation. Warm rebuilds in ~5 min.

## Evaluation Dimensions

| Dimension | Assessment |
|-----------|-----------|
| **Usability** | YAML config is human-readable; CLI provides instant feedback via `timing` and `plan`; `--section` and `--draft` enable fast iteration |
| **Value** | Solves the exact problem: repeatable, IB-compliant video from raw assets. Eliminates Final Cut Pro dependency. |
| **Feasibility** | Python 3.11 + MoviePy 1.0.3 + FFmpeg 6.x — all mature, tested tools. No novel technology. Estimated 10-20 min cold render. |
| **Viability** | Single-user tool with no external dependencies beyond FFmpeg. No maintenance burden beyond the student's use. |
