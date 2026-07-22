<!--
Sync Impact Report
- Version change: template -> 1.0.0
- Added principles: Layered Desktop Architecture; Deterministic Geometry;
  Responsive and Safe UI; Transactional Media Outputs; Tests as Release Gates
- Added sections: Technical Constraints; Development Workflow
- Templates reviewed: plan-template.md ✅; spec-template.md ✅; tasks-template.md ✅
- Follow-up TODOs: none
-->
# ChromaTV Constitution

## Core Principles

### I. Layered Desktop Architecture
The application MUST keep Tkinter widgets and event-loop concerns separate from
geometry, persistence, and video rendering. Worker threads MUST communicate
through immutable requests and queued events; they MUST NOT access Tk widgets.
This separation keeps the renderer independently testable and prevents UI races.

### II. Deterministic Geometry
Calibration coordinates MUST use source-image pixels in TL, TR, BR, BL order.
Every accepted quadrilateral MUST be finite, in bounds, convex,
non-self-intersecting, and above the documented minimum area. Preview and final
render MUST use the same transformation rules so saved profiles are repeatable.

### III. Responsive and Safe UI
Long-running video and audio work MUST run outside the GUI thread. The interface
MUST report item and global progress, expose safe cancellation, prevent
conflicting actions while rendering, and surface actionable errors in Spanish.
Cancellation MUST release resources and restore the application to an operable
state.

### IV. Transactional Media Outputs
Rendered media MUST be written to temporary paths and published only after all
required processing for that output succeeds. Existing outputs MUST remain
untouched on failure or cancellation. Video timing and source audio MUST remain
synchronized, and batch failures MUST be isolated to the affected item.

### V. Tests as Release Gates
Geometry, persistence, sequencing, rendering, audio multiplexing, cleanup, and
batch behavior MUST have automated tests. A change is complete only when the
full test suite passes and at least one end-to-end sample render has been
inspected with media metadata tooling.

## Technical Constraints

- Python 3.8+ compatibility MUST be preserved.
- Tkinter/ttk is the GUI toolkit; OpenCV and NumPy provide image/video work.
- JSON files provide local persistence and MUST be written atomically.
- FFmpeg is the external dependency for retaining source audio.
- The application MUST remain usable offline and MUST NOT upload user media.
- New third-party runtime dependencies require an explicit plan justification.

## Development Workflow

Features MUST progress through specification, design, task breakdown,
implementation, and verification. Requirements and decisions MUST remain
traceable through Spec Kit artifacts. Tests SHOULD be written before the code
they validate where practical. Generated outputs, local settings, virtual
environments, and user media MUST be excluded from version control.

## Governance

This constitution supersedes informal project practices. Amendments require an
updated Sync Impact Report, a semantic-version change, and propagation to
affected Spec Kit templates or feature artifacts. Every implementation review
MUST verify the five principles; exceptions require written justification in the
feature plan's Complexity Tracking section.

**Version**: 1.0.0 | **Ratified**: 2026-07-21 | **Last Amended**: 2026-07-21
