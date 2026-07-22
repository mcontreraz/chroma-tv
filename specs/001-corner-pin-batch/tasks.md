# Tasks: Editor CRT Multicámara y Batch

**Input**: Design documents from `specs/001-corner-pin-batch/`

## Phase 1: Setup

- [ ] T001 Create Python package and test directories in `chromatv/` and `tests/`
- [ ] T002 Configure dependencies and repository ignores in `requirements.txt` and `.gitignore`

## Phase 2: Foundational

- [ ] T003 [P] Define application entities and events in `chromatv/models.py`
- [ ] T004 [P] Implement geometry validation and transformations in `chromatv/geometry.py`
- [ ] T005 [P] Implement atomic profile/settings stores in `chromatv/persistence.py`
- [ ] T006 Implement perspective composition and camera sequencing in `chromatv/renderer.py`

## Phase 3: User Story 1 - Visual CRT Calibration (P1)

**Independent Test**: Load sample media and manipulate every screen while preview follows.

- [ ] T007 [P] [US1] Add geometry unit tests in `tests/test_geometry.py`
- [ ] T008 [US1] Build responsive canvas and screen interactions in `chromatv/gui.py`
- [ ] T009 [US1] Add numeric transform controls and validation feedback in `chromatv/gui.py`

## Phase 4: User Story 2 - Reusable Profiles (P1)

**Independent Test**: Save, reload, migrate and reuse vertices after changing video.

- [ ] T010 [P] [US2] Add persistence unit tests in `tests/test_persistence.py`
- [ ] T011 [US2] Integrate profile CRUD and dirty-state prompts in `chromatv/gui.py`
- [ ] T012 [US2] Integrate persistent master preferences in `chromatv/gui.py`

## Phase 5: User Story 3 - Individual Multicam Render (P2)

**Independent Test**: Produce four cameras and a deterministic optional master with audio.

- [ ] T013 [P] [US3] Add sequencing tests in `tests/test_sequencing.py`
- [ ] T014 [P] [US3] Add renderer integration tests in `tests/test_renderer.py`
- [ ] T015 [US3] Implement transactional camera/master writing in `chromatv/renderer.py`
- [ ] T016 [US3] Implement FFmpeg audio mux and cancellation in `chromatv/renderer.py`
- [ ] T017 [US3] Integrate individual render controls and progress in `chromatv/gui.py`

## Phase 6: User Story 4 - Batch Processing (P2)

**Independent Test**: Continue a multi-video queue after a failure and publish one master per valid input.

- [ ] T018 [P] [US4] Add batch naming and state tests in `tests/test_renderer.py`
- [ ] T019 [US4] Implement batch queue orchestration in `chromatv/gui.py`
- [ ] T020 [US4] Add per-item/global progress and cancellation controls in `chromatv/gui.py`
- [ ] T021 [US4] Add collision policy and final summary in `chromatv/gui.py`

## Phase 7: Polish

- [ ] T022 Replace legacy entrypoint with package launcher in `chroma_tv.py`
- [ ] T023 Add operator documentation in `README.md`
- [ ] T024 Run automated suite and real media acceptance scenario from `specs/001-corner-pin-batch/quickstart.md`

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
