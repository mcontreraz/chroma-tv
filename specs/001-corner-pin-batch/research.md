# Research: Multicam CRT Editor and Batch

## Preview without Pillow

**Decision**: convert BGR frames to RGB, resize them with OpenCV and deliver
in-memory PPM to `tkinter.PhotoImage`.

**Rationale**: keeps the SDD dependencies and works from Python 3.8.

**Alternatives considered**: Pillow makes conversion easier, but adds a
dependency that is not necessary.

## Audio

**Decision**: OpenCV writes temporary video and FFmpeg copies that stream while
encoding the original audio track to AAC with optional mapping.

**Rationale**: OpenCV does not preserve audio; optional mapping also supports
silent sources.

**Alternatives considered**: PyAV adds complexity; omitting audio contradicts the
requirement.

## Master

**Decision**: select the quadrant during the same composition pass and write
only the chosen frame when the output is master-only.

**Rationale**: avoids creating and re-reading 4×N cameras in batch.

**Alternatives considered**: concatenating cameras at the end multiplies I/O and
space.

## Preview and effects

**Decision**: use a single `MasterDirector` to select the camera, apply
progressive central zoom and composite cut, crossfade or fade to black in both
preview and render.

**Rationale**: avoids divergences between visual approval and the final file.

**Alternatives considered**: later FFmpeg filters do not simply allow reusing
the same visual representation on the canvas.

## Variable count and detection

**Decision**: support 1–12 polygons. When the user enables chroma, segment green
in HSV, clean the mask, obtain large contours, approximate four corners and sort
them by rows. Without chroma, an editable grid is used.

**Rationale**: color segmentation is deterministic for the project's images;
generic “screen” detection would confuse other rectangles.

**Alternatives considered**: universal edge detection does not offer enough
confidence without a specialized model.

## Automatic framing

**Decision**: compute a rectangle fitted to the polygon's bounding box, expand
it with a configurable margin, impose the output aspect ratio and scale the crop
to the fixed resolution configured in `output_size`. Show the rectangle in cyan
in the editor.

**Rationale**: preserves the previous resolution, eliminates dependence on the
2×2 grid and avoids including neighboring CRTs in the same shot.

## Non-blocking preview

**Decision**: capture, composite and direct frames in a daemon worker; deliver
to Tkinter through a two-size queue that drops late frames.

**Rationale**: the canvas stays interactive even if composition is slower than
the source FPS and memory stays bounded.

## Video behind the CRT

**Decision**: inside each polygon with sufficient chroma coverage, replace green
with the projected frame and restore the original non-green pixels on top.

**Rationale**: preserves glass reflections and marks without letting a
non-chroma screen completely cover the video.

## Persistence

**Decision**: versioned JSON written to a temporary sibling file followed by
atomic replacement.

**Rationale**: an interruption cannot truncate valid profiles.

**Alternatives considered**: one file per profile complicates selection and
migration.

## Concurrency

**Decision**: one `threading.Thread` worker, cancellation events and an event
queue polled via `root.after`.

**Rationale**: Tkinter requires widget access from the main thread.

**Alternatives considered**: multiprocessing adds frame serialization and is not
necessary for a single active job.
