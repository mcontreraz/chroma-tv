# Tasks: Editor CRT Multicámara y Batch

**Input**: Design documents from `specs/001-corner-pin-batch/`

## Phase 1: Setup

- [x] T001 Create Python package and test directories in `chromatv/` and `tests/`
- [x] T002 Configure dependencies and repository ignores in `requirements.txt` and `.gitignore`

## Phase 2: Foundational

- [x] T003 [P] Define application entities and events in `chromatv/models.py`
- [x] T004 [P] Implement geometry validation and transformations in `chromatv/geometry.py`
- [x] T005 [P] Implement atomic profile/settings stores in `chromatv/persistence.py`
- [x] T006 Implement perspective composition and camera sequencing in `chromatv/renderer.py`

## Phase 3: User Story 1 - Visual CRT Calibration (P1)

**Independent Test**: Load sample media and manipulate every screen while preview follows.

- [x] T007 [P] [US1] Add geometry unit tests in `tests/test_geometry.py`
- [x] T008 [US1] Build responsive canvas and screen interactions in `chromatv/gui.py`
- [x] T009 [US1] Add numeric transform controls and validation feedback in `chromatv/gui.py`

## Phase 4: User Story 2 - Reusable Profiles (P1)

**Independent Test**: Save, reload, migrate and reuse vertices after changing video.

- [x] T010 [P] [US2] Add persistence unit tests in `tests/test_persistence.py`
- [x] T011 [US2] Integrate profile CRUD and dirty-state prompts in `chromatv/gui.py`
- [x] T012 [US2] Integrate persistent master preferences in `chromatv/gui.py`

## Phase 5: User Story 3 - Individual Multicam Render (P2)

**Independent Test**: Preview and produce one deterministic master with effects and audio.

- [x] T013 [P] [US3] Add sequencing tests in `tests/test_sequencing.py`
- [x] T014 [P] [US3] Add renderer integration tests in `tests/test_renderer.py`
- [x] T015 [US3] Implement transactional camera/master writing in `chromatv/renderer.py`
- [x] T016 [US3] Implement FFmpeg audio mux and cancellation in `chromatv/renderer.py`
- [x] T017 [US3] Integrate individual render controls and progress in `chromatv/gui.py`

## Phase 6: User Story 4 - Batch Processing (P2)

**Independent Test**: Continue a multi-video queue after a failure and publish one master per valid input.

- [x] T018 [P] [US4] Add batch naming and state tests in `tests/test_renderer.py`
- [x] T019 [US4] Implement batch queue orchestration in `chromatv/gui.py`
- [x] T020 [US4] Add per-item/global progress and cancellation controls in `chromatv/gui.py`
- [x] T021 [US4] Add collision policy and final summary in `chromatv/gui.py`

## Phase 7: Polish

- [x] T022 Replace legacy entrypoint with package launcher in `chroma_tv.py`
- [x] T023 Add operator documentation in `README.md`
- [x] T024 Run automated suite and real media acceptance scenario from `specs/001-corner-pin-batch/quickstart.md`
- [x] T025 Remove camera-file outputs and keep one directed-master output in `chromatv/renderer.py`
- [x] T026 Implement shared zoom and transition direction in `chromatv/renderer.py`
- [x] T027 Add playable master preview controls to `chromatv/gui.py`
- [x] T028 Add effects and master-only regression tests in `tests/test_sequencing.py` and `tests/test_renderer.py`
- [x] T029 Generalize calibration and sequences to 1-12 screens in `chromatv/models.py` and `chromatv/geometry.py`
- [x] T030 Add optional chroma detection and screen-count controls in `chromatv/gui.py`
- [x] T031 Replace fixed quadrant framing with centered screen views in `chromatv/renderer.py`
- [x] T032 Add wipe, slide, zoom-cross and blur-cross transitions in `chromatv/renderer.py`
- [x] T033 Add variable-count, chroma, framing and transition tests in `tests/`
- [x] T034 Move master preview composition to a bounded worker queue in `chromatv/gui.py`
- [x] T035 Make the complete editor control column scrollable in `chromatv/gui.py`
- [x] T036 Preserve non-green CRT reflections above projected video in `chromatv/geometry.py`
- [x] T037 Add foreground layering and responsive preview verification in `tests/` and acceptance checks
- [x] T038 Compute aspect-correct per-screen camera rectangles in `chromatv/geometry.py`
- [x] T039 Draw cyan framing guides and expose framing margin in `chromatv/gui.py`
- [x] T040 Persist and share framing margin across preview and render in `chromatv/persistence.py`
- [x] T041 Verify neighboring screens are excluded in `tests/test_geometry.py`
- [x] T042 Persist and restore each profile's background path and its
  text/subscription and logo overlays in `chromatv/persistence.py` and `chromatv/gui.py`
- [x] T043 Add a transparent-PNG-only marquee with free canvas positioning and
  stretching, profile persistence and post-zoom composition
- [x] T044 Name the single published MP4 from the sanitized source-video stem
  in individual and batch renders
- [x] T045 Cache static geometry/chroma/overlay work per worker and resize only
  camera views required by the active cut or transition
- [x] T046 Use the output aspect ratio while editing framing rectangles and
  automatically repair older mismatched rectangles before save/render
- [x] T047 Add direct H.264 VideoToolbox encoding for final renders with audio,
  preflight detection and automatic software fallback

## Dependencies & Execution Order

Setup precedes Foundation. US1 and US2 depend on geometry and persistence. US3
depends on a valid calibration snapshot. US4 reuses US3's master-only renderer.
Polish follows all stories.

## Parallel Opportunities

T003–T005, story-specific test files, and documentation touch independent files.
Tasks sharing `gui.py` or `renderer.py` execute sequentially.

## Implementation Strategy

Complete the editor/profile MVP first, then individual outputs, then reuse the
same renderer for batch. Every story retains an independent acceptance test.
