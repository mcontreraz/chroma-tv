# ChromaTV Project Handoff

**Last updated**: 2026-07-22 America/Santiago  
**Branch**: `main`
**Implementation version**: `3.4.0`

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
  H.264 directly with macOS VideoToolbox;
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

- `Detectar pantallas chroma al cargar` is enabled by default. Detection results
  replace the manual count and remain editable.
- With detection disabled or unsuccessful, the selected screen count creates a
  fallback grid.
- The custom sequence may reference only existing screen numbers.
- Random sequences use one seed and never repeat a camera consecutively when
  more than one screen exists.
- The right editor column scrolls; preview/render buttons may be below the fold.
- `Video detrás del vidrio/reflejos` only restores foreground details when at
  least 15% of a polygon is detected as green.
- Preview and render prepare geometry, chroma masks and resized overlay assets
  once per worker, and resize only camera views needed by the current edit.
- `Render rápido (VideoToolbox)` affects only final generation. It is enabled by
  default, checks hardware availability before starting and rerenders through
  the compatible software path if the hardware encoder fails.
- `Margen por defecto %` controls the contextual space used to *generate or
  reset* framing rectangles from the screen polygons; it no longer drives the
  cyan rectangle live. The cyan rectangle is the exact source crop used by
  preview and render and is edited directly by dragging its corners/body.
- Projection handles and cyan camera framing are intentionally separate: moving
  a projection corner changes video placement; moving an encuadre corner or body
  changes only the shot, and both are persisted independently on the profile.
- *Restablecer encuadre activo* regenerates the active screen's rectangle from
  its polygon using the default margin.
- Existing encuadres created with the background aspect ratio are automatically
  fitted to the configured output aspect ratio without discarding their center.
- Profile files use schema version 3. Versions 1 and 2 migrate automatically;
  version 1 lacked background/overlay data and version 2 lacked the marquee.
  Missing fields remain empty until the profile is saved again.

## Workspace state and cautions

- The Spec Kit baseline is committed, but the application implementation and
  documentation are currently uncommitted.
- The working tree contains user media under `video/`, including
  `video/background.png_2K_202607212253.jpeg`. Do not delete, move or commit user
  media without explicit authorization.
- `assets/Gemini_Generated_Image_fqs46kfqs46kfqs4.png` is also untracked user
  media and must be preserved unless the owner explicitly classifies it.
- `config_vertices.json`, `app_settings.json`, generated MP4s and `.venv/` are
  intentionally ignored.
- At this handoff the corrected GUI was launched at 23:24 local time and is
  expected to still be open. Do not start a second instance unless the first has
  been closed or terminated.

## Known limitations

- No generic screen detection for photos without green chroma.
- Preview has no audio and does not currently expose pause or seeking.
- Output size is fixed by `MasterEditSettings.output_size` (default 1920×1080)
  and is independent of the background resolution.
- Framing rectangles use the output aspect ratio so the rendered master is not
  distorted.
- Ken Burns effect can be enabled on the master output: slow zoom and pan driven
  by a seed, with the same behavior in preview and final render.
- CRT-style effects (scanlines, phosphor glow, curvature) can be applied to the
  source video frames before compositing, so the background photo remains clean.
- Video fitting currently fills the destination quadrilateral; aspect-preserving
  contain/cover modes are not yet implemented.
- There is no packaged application bundle or installer.

## Recommended next steps

1. Run a user acceptance pass with a two-screen real photo and several source
   videos; drag each cyan encuadre to taste and verify the preview and final
   source-named MP4 match the selected crops.
2. Confirm the video-behind-glass appearance and adjust HSV/coverage thresholds
   only with representative assets.
3. Decide whether contain/cover fitting modes need UI controls.
4. Commit the implementation after acceptance; do not include user media.
5. If generic detection is required, create a new ADR before adding a model or
   heuristic that changes calibration semantics.
