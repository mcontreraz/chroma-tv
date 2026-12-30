# UI and Renderer Contract

## GUI → Renderer

The GUI delivers a fully validated `RenderRequest` and a `threading.Event`.
After starting the worker it does not modify the request. It can only request
cancellation by setting the event.

## Renderer → GUI

The renderer invokes a callback with a `RenderEvent`; the callback only places
the event on a queue. The GUI consumes that queue on the main thread.

Render progress: composition occupies 0–90 and multiplexing 90–100. The batch
computes global progress weighted by known frames; if they are missing, it uses
completed items.

## Output Contract

- Individual: `<input-stem>.mp4`.
- Batch: `<input-stem>/<input-stem>.mp4`.
- A published output is a reproducible MP4 with the fixed resolution defined by
  `MasterEditSettings.output_size` (1920×1080 by default), the source FPS (or 30
  if missing) and AAC audio when the source contains audio.
- No `.part` files, temporaries or work directories remain when finished.
- Preview and renderer consume the same `MasterDirector` for camera, zoom and
  transition on every frame.
- Camera views derive from 1–12 polygons via crops centered on each centroid and
  scaled to the output resolution; they do not depend on a fixed grid.

## Failure Contract

Errors become a `failed` event with a message for the user. A batch failure does
not modify other items' state. Cancellation produces `cancelled`, never `failed`.
