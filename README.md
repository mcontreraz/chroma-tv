# ChromaTV

Desktop application for **projecting a video onto the screens in a
photograph** (e.g. a wall of CRT televisions) and exporting a single edited
MP4 as if it were a real multicamera recording.

Use it to produce that effect without filming the screens: you calibrate where
each screen is in the photo, the app warps the video onto each surface with
perspective (*corner pinning*), and then automatically cuts from one screen to
another as a multicamera edit would — with zoom, transitions, CRT effects and
overlays — generating a final master with the original video's audio.

> It does not replace the video by chroma key: each screen is defined by four
> vertices and the video is projected onto that quadrilateral. Detecting green
> surfaces is only an optional aid for locating those vertices.

## What it is for

- **Simulating a CRT installation**: making a video look like it is playing on
  old televisions in a photo, glass highlights included.
- **Automatic multicamera editing**: a single pass generates an edited video
  that jumps between screens with a pattern, transitions and effects.
- **Reusing calibrations**: calibrate a photo once (a *profile*) and apply the
  same edit to dozens of videos, in batch, without recalibrating.

## How it works

There are two **separate** geometry concepts (the central idea of the design,
see [`docs/ADR-0001-architecture.md`](docs/ADR-0001-architecture.md)):

1. **Projection** — the 4-vertex quadrilateral of each screen. It defines
   where the video appears *inside* the photo. It is edited by dragging corners
   or with exact X/Y values (translation, scale, rotation).
2. **Shot framing** — a rectangle per screen (the cyan rectangle in the editor)
   that defines which portion of the photo becomes that camera's shot in the
   master. It is draggable, always preserves the output resolution's aspect
   ratio and is saved in the profile, independently of the projection.

The render processes each frame as follows: project the video onto all the
screens → crop the active camera's view according to its framing →
`MasterDirector` applies cut/transition, progressive zoom and Ken Burns →
CRT effects → fixed overlays → H.264/AAC encoding. The preview uses **exactly
the same director and the same effects** as the final render, so what you see
is what you export.

## Main features

- **1 to 12 screens** calibrated with corner pinning; optional automatic
  detection of green chroma surfaces when the photo is loaded (updates the
  screen count automatically).
- **Reusable named profiles**: store the background photo, calibration,
  framings and overlays. Changing the video keeps the calibration.
- **Multicamera master**: sequential, custom (`1,3,2,4,1`) and reproducible
  seeded-random patterns (no consecutively repeated cameras); interval and
  transition in seconds; 7 transitions (cut, crossfade, fade to black, wipe,
  slide, zoom cross and blur cross, also randomly selectable).
- **Movement per shot**: progressive zoom and Ken Burns effect (zoom + pan with
  its own seed, reset on every cut).
- **Optional CRT effects**: scanlines, phosphor glow and screen curvature,
  each with adjustable intensity.
- **Video behind glass/reflections**: the video replaces the green, but
  non-green CRT reflections and highlights stay on top (only when the surface
  has enough chroma to separate both layers).
- **Overlays** on the final image (after camera and zoom, so they stay fixed):
  text/subscription with a time window, logo with alpha and a freely resizable
  transparent PNG marquee (key `M` on the canvas).
- **Preserved audio**: the source video's audio is copied as AAC into the
  final MP4.
- **Batch**: a queue of videos generates `<name>/<name>.mp4` per video with the
  current profile and pattern — or with a randomly chosen saved profile per
  video if you enable that option —; accepts paths pasted as text and a
  failure does not stop the rest.
- **Fast render (VideoToolbox)** on macOS: H.264 at ~12 Mbps by hardware, with
  automatic software retry if the encoder is unavailable.
- **Failure-safe**: publication is transactional (the previous MP4 survives if
  the render is cancelled or fails) and the UI never blocks while processing.

It generates **exactly one MP4 per job**, named from the source video
(`<video-name>.mp4`).

## Requirements

- Python 3.8 or higher with Tkinter
- OpenCV and NumPy: `pip install -r requirements.txt`
- `ffmpeg` and `ffprobe` available in `PATH`

## Usage

```bash
python chroma_tv.py
```

1. Choose between 1 and 12 screens and load a background image and a video.
2. If `Detect chroma screens on load`
   is enabled, green surfaces are detected and the selector updates
   automatically; otherwise, fit the initial zones by hand.
3. Select a screen (or cycle with `Tab` / `Shift+Tab`) and drag its corners or
   the whole polygon; use the X/Y fields and the translation, scale and
   rotation controls for exact adjustments.
4. Adjust each screen's cyan framing rectangle: it is exactly what will enter
   its shot (`Default margin %` and
   `Reset active framing` regenerate it from
   the polygon).
5. Save the calibration with a name. Changing the video keeps its points.
6. Configure pattern, zoom, transition, CRT effects and overlays; use
   `Preview master` (silent) to review the edit.
7. Generate the master with `Render master`, a single
   MP4 named after the source video.

The right panel scrolls vertically. If the window or screen does not show all
the controls, use the sidebar or the scroll wheel/trackpad.

## Profiles and local data

Profiles are saved in `config_vertices.json` (versioned, with automatic
migration from older versions). Each profile keeps the background's full path,
the calibration, the per-screen framings and its overlays
(text/subscription, logo and marquee); it does **not** store the video or the
destination. When a profile is loaded, the background and overlays are restored
automatically. The latest master options are stored separately in
`app_settings.json`. Both files are local data ignored by Git and written
atomically.

The marquee accepts only PNG files with an alpha channel. From the `Overlays`
tab it can be positioned by percentages or edited directly on the canvas with
the `M` key: drag its body to move it and any of its four corners to freely
change width and height.

## Known limitations

- Automatic detection only works with green chroma surfaces; in photos without
  chroma, calibration is manual.
- The preview has no audio and no pause/seeking; audio goes only into the
  rendered MP4.
- The video always **fills** the destination quadrilateral: there are not yet
  contain/cover modes that preserve the source video's aspect ratio.
- The output resolution is configurable (`output_size`, 1920×1080 by default)
  and independent of the background resolution; small crops are scaled with
  Lanczos/Cubic.
- Ken Burns uses linear easing; there are no acceleration curves.
- No installer: it runs from the source code.

## Architecture

Tkinter only on the main thread; all video composition happens outside the UI
(2-frame queue, stale frames are dropped). Preview and render share
`MasterDirector` and the same effects chain.

| Module | Responsibility |
|---|---|
| `chromatv/gui.py` + `gui_*` mixins | App shell and panels (canvas, profiles, master, batch, overlays) |
| `chromatv/geometry.py` | Validation, chroma detection, perspective projection and camera views |
| `chromatv/renderer.py` | Sequencing, transitions, writing, FFmpeg audio, transactional publication |
| `chromatv/crt_effects.py` / `ken_burns.py` / `overlays.py` | Post effects and overlay composition |
| `chromatv/persistence.py` | Versioned, atomic JSON stores |
| `chromatv/models.py` | Immutable contracts for settings, profiles and requests |

The decision and its consequences are in
[`docs/ADR-0001-architecture.md`](docs/ADR-0001-architecture.md); the current
project status is in [`docs/HANDOFF.md`](docs/HANDOFF.md).

## Tests

The tests run headless from the CLI (they do not open windows):

```bash
python -m unittest discover -s tests -v
```

The specification and design are in
[`specs/001-corner-pin-batch`](specs/001-corner-pin-batch/).

## License

Released under the MIT License — see [`LICENSE`](LICENSE).
