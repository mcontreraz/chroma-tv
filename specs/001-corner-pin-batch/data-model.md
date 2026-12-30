# Data Model

## CalibrationProfile

- `id`: stable UUID string.
- `name`: non-empty string, unique case-insensitively.
- `background_name`: informational file name.
- `background_size`: `[width, height]`, positive integers.
- `vertices`: between 1 and 12 polygons; each has four finite `[x, y]` pairs.

States: created → modified (dirty) → saved; it can be deleted except during a
render that uses its snapshot.

## MasterEditSettings

- `mode`: `sequential`, `custom` or `random`.
- `interval_seconds`: finite number greater than zero.
- `custom_sequence`: non-empty list of integers 1–4.
- `seed`: integer.
- `transition`: `cut`, `crossfade`, `fade_black`, `wipe`, `slide`, `zoom_cross`
  or `blur_cross`.
- `transition_seconds`: non-negative number smaller than the shot.
- `zoom_enabled`: boolean.
- `zoom_percent`: number between 0 and 50.
- `video_behind_screen`: preserves non-green details above the video when the
  polygon contains sufficient chroma.
- `framing_padding_percent`: expansion of the framing around the polygon between
  0 and 200 before imposing the output aspect ratio.
- `output_size`: `[width, height]` even integers, minimum 2×2; defines the fixed
  resolution of the output video independently of the background.
- `ken_burns_enabled`, `ken_burns_zoom_start`, `ken_burns_zoom_end`, `ken_burns_seed`:
  enable and configure a Ken Burns effect (subtle zoom+pan) on the master,
  reproducible in preview and render.
- `fast_render_enabled`: requests H.264 encoding via VideoToolbox with automatic
  fallback to the software-compatible pipeline.
- `crt_scanlines_enabled`, `crt_scanlines_intensity`, `crt_glow_enabled`,
  `crt_glow_intensity`, `crt_curvature_enabled`, `crt_curvature_amount`:
  enable CRT effects on the source video before compositing it onto the screens,
  without affecting the background photo.

## RenderRequest

- background, source and output directory paths;
- immutable snapshot of `vertices`;
- `MasterEditSettings`; every request produces only `<video-name>.mp4`;
- replacement policy already resolved by the UI.

## RenderEvent

- `kind`: `status`, `progress`, `completed`, `failed` or `cancelled`;
- `progress`: 0–100 when applicable;
- `message` and optional list of outputs.

## BatchItem

- source path and destination subfolder;
- state: pending → processing → completed/failed/skipped/cancelled;
- progress, message and estimated frame count.

## Persisted Stores

`config_vertices.json` contains `version`, `active_profile` and `profiles`.
`app_settings.json` contains `version` and the master preferences. No store
contains input video paths or the batch queue.
