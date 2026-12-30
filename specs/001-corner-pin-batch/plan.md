# Implementation Plan: Multicam CRT Editor and Batch

**Branch**: `001-corner-pin-batch` | **Date**: 2026-07-21 | **Spec**: [spec.md](spec.md)

## Summary

Transform the linear prototype into a layered desktop application. A Tkinter
canvas presents calibration and master playback, pure modules validate geometry
and effects, and an OpenCV worker generates only the master. FFmpeg encodes
directly with VideoToolbox and integrates audio when available, with fallback to
the OpenCV writer and subsequent multiplexing. Profiles are saved as atomic JSON;
the batch reuses exactly the same request for each source.

## Technical Context

**Language/Version**: Python 3.8+

**Primary Dependencies**: tkinter/ttk, OpenCV 4.8+, NumPy 1.24+, FFmpeg/ffprobe,
optional VideoToolbox on macOS

**Storage**: `config_vertices.json` for background path, geometry and profile
overlays; `app_settings.json` for the latest master preferences

**Testing**: `unittest`, synthetic videos/images, `ffprobe`

**Target Platform**: Current macOS; code compatible with Windows and Linux

**Project Type**: local desktop application

**Performance Goals**: interactive preview in under 150 ms for the sample
background; memory bounded to one composited frame and its four quadrants

**Constraints**: UI never blocked by render, one worker at a time, offline
processing, Python 3.8 compatibility, transactional output; marquee limited to
alpha PNG and composited in normalized coordinates after the zoom

**Scale/Scope**: 1–12 surfaces, up to 20 videos per verified batch

## Constitution Check

- Layered Desktop Architecture: PASS; GUI, geometry, persistence and render are
  separate modules with requests/events.
- Deterministic Geometry: PASS; one shared validation governs preview, profiles
  and render.
- Responsive and Safe UI: PASS; worker, queue and cancellation events.
- Transactional Media Outputs: PASS; per-job temporaries and final publication.
- Tests as Release Gates: PASS; unit, integration and real render included.

Post-design check: PASS. No constitutional exceptions are required.

## Project Structure

```text
chroma_tv.py
chromatv/
├── __init__.py
├── models.py
├── geometry.py
├── persistence.py
├── renderer.py
└── gui.py
tests/
├── test_geometry.py
├── test_persistence.py
├── test_sequencing.py
└── test_renderer.py
```

**Structure Decision**: single application package. `chroma_tv.py` remains as a
compatible entrypoint; all testable logic lives outside Tkinter.

## Complexity Tracking

No violations. The separation into five modules responds directly to the
boundaries between UI, data, geometry and media work.
