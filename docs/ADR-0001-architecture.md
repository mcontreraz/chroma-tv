# ADR-0001: Desktop corner-pinning and master-only rendering architecture

- **Status**: Accepted
- **Date**: 2026-07-21
- **Last amended**: 2026-12-30
- **Decision owners**: Project owner and Codex

## Context

The original project was a single OpenCV script that detected four green areas,
projected one video into them and wrote one full-background MP4. The product now
needs an interactive desktop editor, reusable calibrations, variable screen
counts, multicamera-style editing, batch work, preview, effects and source audio.

Tkinter must remain responsive while OpenCV processes large backgrounds. Preview
must match the final result, and failed/cancelled renders must not damage previous
outputs. Automatic detection is expected for chroma surfaces but cannot reliably
identify arbitrary monitors in an unconstrained photograph.

## Decision

### Application boundaries

- `chromatv/gui.py` owns the application shell (init, file browsing, framing
  helpers, event loop, lifecycle). UI behaviour is divided into focused mixins:
  `gui_canvas.py` (preview, drawing, drag, modes), `gui_profiles.py` (CRUD,
  migration, dirty state), `gui_master.py` (master settings, individual render),
  `gui_batch.py` (batch queue, profile assignment, text paste), and
  `gui_overlays.py` (text, logo, marquee). Shared constants and the
  `CollapsibleSection` widget live in `gui_constants.py` and `gui_widgets.py`.
- `chromatv/geometry.py` owns validation, chroma detection, perspective
  composition and screen-centered camera views. Projection masks are eroded by
  1 px to avoid green→non-green edge gradient artifacts.
- `chromatv/renderer.py` owns sequencing, effects, video writing, cancellation,
  FFmpeg audio multiplexing and transactional publication. Ken Burns is applied
  per-view inside `MasterDirector.render()` so transitions smoothly blend
  between the outgoing and incoming zoom levels.
- `chromatv/persistence.py` owns versioned atomic JSON stores.
- `chromatv/models.py` defines immutable requests, settings and profile contracts.

No worker may mutate a Tk widget. Preview decoding/composition uses a daemon
worker and a two-frame queue; stale frames are dropped instead of blocking the UI.

### Calibration and detection

- A profile contains 1–12 convex quadrilaterals in TL, TR, BR, BL order.
- Coordinates are source-background pixels and are validated before preview,
  save and render.
- Optional chroma detection thresholds green in HSV, cleans the mask, extracts
  large contours and orders them left-to-right by visual rows.
- When chroma is absent or disabled, the selected number of editable fallback
  regions is generated. Generic non-chroma monitor detection is intentionally not
  claimed as reliable.

### Master construction

- Every job publishes exactly one directed master named from the sanitized
  source-video stem (`<video-name>.mp4`).
- Projection and camera framing are separate concepts: the editable quadrilateral
  controls where video appears inside a screen, while the cyan rectangle controls
  what portion of the photograph becomes that screen's master shot.
- A screen is first filled by perspective projection. If the “video behind”
  option is enabled and enough chroma exists, non-green CRT details are restored
  above the projection to retain glass reflections and highlights.
- Each preview/render worker prepares fixed homographies, polygon/chroma masks
  and resized overlay assets once. Per-frame work reuses those caches and
  materializes only the camera views required by the active cut or transition.
- Each camera view derives from its editable framing rectangle. A configurable
  default margin controls surrounding context when rectangles are generated or
  reset; the crop is resized to the configured output resolution
  (`output_size`, default 1920×1080, independent of the background) and shown
  as a cyan guide in the editor.
- `MasterDirector` is shared by preview and render. It supports sequential,
  custom and deterministic random selection; progressive zoom; cut, crossfade,
  fade-to-black, wipe, slide, zoom-cross and blur-cross transitions.
- The freely positioned and stretched marquee accepts only alpha-channel PNGs.
  Its normalized rectangle is composited after `MasterDirector` and Ken Burns,
  so camera selection, transitions and master motion never transform it.
- Each screen has an independent, **editable** framing rectangle (the cyan
  guide). The editor exposes drag handles on the corners and body of the active
  screen's rectangle; corner dragging resizes while locking the output aspect
  ratio and body dragging translates it, both clamped to the photograph. The
  `Margen por defecto %` setting and the *Restablecer encuadre activo* button
  derive or reset framing rectangles from the screen polygons; once edited,
  framing rectangles are stored per profile and travel with calibration so the
  chosen master shot no longer drifts with polygon edits.

### Desktop interaction

- The editor's right column is vertically scrollable so file, geometry, effects,
  preview and render actions remain reachable at every supported window height.
- Starting or stopping master preview must never wait for OpenCV composition to
  finish. Stop signals invalidate the preview generation and late frames are
  ignored.
- The cyan guide is saved as editable per-screen coordinates on the profile
  (defaulting to the centered, margin-derived rectangle when first generated or
  reset). This lets the operator choose the exact photograph region that becomes
  each master shot, while the locked output aspect ratio prevents distortion
  between calibration and rendering.
- Framing edits use the configured output aspect ratio, not the background
  aspect. Older mismatched rectangles are fitted around their existing center
  and clamped to the photograph when loaded, saved or rendered.

### Media and persistence

- Final render prefers a direct raw-frame pipe to FFmpeg's
  `h264_videotoolbox` (quality priority `-prio_speed 0`, software fallback
  `-allow_sw 1`, fixed bitrate ~12 Mbps at 1080p30), integrating optional
  AAC audio in the same process.
- VideoToolbox is preflighted before each renderer session. If unavailable or
  interrupted, the job restarts through the compatible OpenCV MPEG-4 stream and
  FFmpeg audio-mux path.
- Upscaling paths (`camera_views`, `centered_screen_views`, Ken Burns) use
  `INTER_LANCZOS4` or `INTER_CUBIC` instead of `INTER_LINEAR` for better
  sharpness without significant speed loss.
- Temporary outputs are moved into place only after success; previous outputs are
  backed up and restored if publication fails.
- `config_vertices.json` stores profiles (absolute background path, vertices,
  per-screen framing rectangles, and text/subscription, logo and marquee overlays).
  Source-video and output paths remain outside profiles. `app_settings.json`
  stores the latest master preferences. Both are local, versioned and atomically
  replaced.

## Consequences

### Positive

- UI responsiveness is independent of frame processing speed.
- Preview and final video use one effects implementation.
- Screen count and photo layout are no longer tied to a 2×2 grid.
- Tight, visible camera guides prevent adjacent CRTs from leaking into a shot
  without duplicating another set of manually maintained points.
- Batch failures are isolated, audio is retained and old outputs survive errors.
- Batch can optionally assign a random profile to each video via a checkbox,
  loading each profile's background, vertices and framing rects independently.
- Keyboard shortcuts: **Tab** / **Shift+Tab** cycle through screens in all edit
  modes.

### Trade-offs and limitations

- Preview is silent; audio is attached only to the rendered MP4.
- Chroma detection is green-specific. Arbitrary photographs require manual
  calibration or a future trained segmentation model.
- Output resolution is fixed per job by `output_size` (default 1920×1080,
  independent of background dimensions); tight source crops are upscaled to it.
  Resolution presets/aspect choices beyond explicit even width×height remain
  out of scope.
- Near image boundaries, an encuadre is shifted to remain within the photo, so
  its screen cannot always occupy the mathematically exact frame center. Editing
  also clamps and may shrink the rectangle to keep the output aspect ratio.
- Frame composition remains CPU-bound and jobs are processed sequentially;
  supported macOS systems offload final H.264 encoding to VideoToolbox.

## Revisit when

- Non-chroma automatic detection becomes a committed requirement.
- Preview audio, GPU rendering or parallel batch execution is required.
