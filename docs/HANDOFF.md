# ChromaTV Project Handoff

**Last updated**: 2026-07-24 America/Santiago  
**Branch**: `main`
**Implementation version**: `3.5.0`

## Current outcome

The original chroma-only script has been replaced by a Tkinter application that:

- edits 1–12 corner-pinned screens;
- optionally detects green chroma screens and updates their count;
- saves reusable named profiles independently of the video;
- previews the directed master without blocking Tkinter;
- generates exactly one directed MP4 named from the source video, individually
  or once per batch input;
- centers each master view around the active screen;
- exposes an **editable** cyan framing rectangle per screen: drag its corners
  (output aspect locked) or its body (clamped within the photo) to choose the
  exact photograph region that becomes that screen's master shot;
- persists per-screen framing rectangles on the profile, so manual framing
  survives video changes and no longer drifts when the projection polygon moves;
- restores each profile's saved background path and its text/subscription, logo
  and freely resizable marquee overlays without storing video or output paths;
- restricts marquee media to transparent PNGs and composites it after camera
  zoom and Ken Burns so its placement remains fixed on the final frame;
- supports progressive zoom and seven transition styles;
- preserves non-green CRT reflections above video on chroma surfaces;
- retains source audio through FFmpeg AAC multiplexing and optionally encodes
  H.264 directly with macOS VideoToolbox (quality priority `-prio_speed 0`,
  software fallback `-allow_sw 1`, ~12 Mbps at 1080p30);
- erodes projection masks by 1 px to prevent green edge ghosting at chroma
  boundaries, and applies morphological open to compositor chroma masks for
  consistency with detection;
- resets Ken Burns zoom+pan on every camera cut, and applies it per-view before
  transition blending so cuts are smooth instead of abrupt;
- upscales camera views and Ken Burns frames with `INTER_LANCZOS4` /
  `INTER_CUBIC` for visibly sharper output;
- lets the operator cycle through screens with **Tab** / **Shift+Tab** in any
  edit mode;
- in batch mode, can optionally assign a random saved profile to each video
  (loading its background, vertices, and framing rects), and accepts pasted
  file paths via a text area;
- cancels safely and publishes output transactionally.

## Run and verify

```bash
cd /Users/marcoscontreras/Documents/projects/chroma-tv
.venv/bin/python chroma_tv.py
.venv/bin/python -m unittest discover -s tests -v
```

Latest verification before this handoff:

- 85 automated tests passed, including profile schema migration, transparent-PNG
  validation, free marquee stretching, Ken Burns crop safety, fixed-overlay and
  prepared-compositor cache coverage.
- Python compilation and `git diff --check` passed.
- Chroma detection found four screens in `assets/background.png` and two in a
  synthetic fixture.
- A two-screen real render produced one 1920×1080 MP4 with MPEG-4 video and AAC
  audio.
- The real four-CRT photograph was rendered with a 35% framing margin and the
  resulting shot contained one complete CRT rather than two.
- A timed Tk heartbeat remained responsive during master preview.

## Important behavior

- `Detect chroma screens on load` is
  enabled by default. Detection results
  replace the manual count and remain editable.
- With detection disabled or unsuccessful, the selected screen count creates a
  fallback grid.
- The custom sequence may reference only existing screen numbers.
- Random sequences use one seed and never repeat a camera consecutively when
  more than one screen exists.
- The right editor column scrolls; preview/render buttons may be below the fold.
- `Video behind glass/reflections` only
  restores foreground details when at least 15% of a polygon is detected as green.
- Preview and render prepare geometry, chroma masks and resized overlay assets
  once per worker, and resize only camera views needed by the current edit.
- `Fast render (VideoToolbox)` affects only
  final generation. It is enabled by default, checks hardware availability
  before starting and rerenders through the compatible software path if the
  hardware encoder fails.
- `Default margin %` controls the contextual space used to *generate or
  reset* framing rectangles from the screen polygons; it no longer drives the
  cyan rectangle live. The cyan rectangle is the exact source crop used by
  preview and render and is edited directly by dragging its corners/body.
- Projection handles and cyan camera framing are intentionally separate: moving
  a projection corner changes video placement; moving a framing rectangle's
  corner or body changes only the shot, and both are persisted independently on
  the profile.
- *Reset active framing* regenerates the active
  screen's rectangle from its polygon using the default margin.
- Existing framing rectangles created with the background aspect ratio are automatically
  fitted to the configured output aspect ratio without discarding their center.
- Profile files use schema version 3. Versions 1 and 2 migrate automatically;
  version 1 lacked background/overlay data and version 2 lacked the marquee.
  Missing fields remain empty until the profile is saved again.

## Workspace state and cautions

- All implementation and documentation changes are committed on `main`.
- `gui.py` has been refactored from a 2,376-line monolith into 8 modules
  (core `gui.py` at 749 lines + 7 mixins: `gui_batch`, `gui_canvas`,
  `gui_constants`, `gui_master`, `gui_overlays`, `gui_profiles`,
  `gui_widgets`).
- The working tree contains user media under `video/`. Do not delete, move or
  commit user media without explicit authorization.
- `config_vertices.json`, `app_settings.json`, generated MP4s and `.venv/` are
  intentionally ignored.

## Known limitations

- No generic screen detection for photos without green chroma.
- Preview has no audio and does not currently expose pause or seeking.
- Output size comes from `MasterEditSettings.output_size` (default 1920×1080,
  editable as even width×height in the GUI) and is independent of the
  background resolution.
- Video fitting currently fills the destination quadrilateral; aspect-preserving
  contain/cover modes are not yet implemented.
- Ken Burns uses linear easing; ease-in/out curves would make motion more natural.
- There is no packaged application bundle or installer.
- Batch profile iteration assigns one random profile per video; a manual
  per-video profile selector is not yet implemented.

## Recommended next steps

1. Run a user acceptance pass with the new Ken Burns per-shot behaviour and the
   chroma edge quality fix.
2. Test the batch profile random-assignment checkbox with multiple videos and
   profiles; verify each output uses the correct background and geometry.
3. Decide whether contain/cover fitting modes need UI controls.
4. If generic detection is required, create a new ADR before adding a model or
   heuristic that changes calibration semantics.
