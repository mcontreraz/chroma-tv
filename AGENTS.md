# ChromaTV Agent Guide

Start with the project documentation in [`/docs`](docs/README.md):

- [Architecture decision record](docs/ADR-0001-architecture.md)
- [Current handoff](docs/HANDOFF.md)
- [Spec Kit implementation plan](specs/001-corner-pin-batch/plan.md)

## Working rules

- Preserve user media and unrelated untracked files, especially everything under
  `video/`.
- Keep Tkinter access on the main thread. Video composition, preview decoding and
  FFmpeg work must remain outside it.
- Preview and final render must use the same `MasterDirector` and composition
  behavior.
- Publish exactly one media output named from the source-video stem
  (`<video-name>.mp4`); do not restore `cam1–camN` outputs unless the product
  specification changes.
- Geometry and profiles must continue supporting 1–12 screens.
- Write local JSON state atomically and publish videos transactionally.
- Update the Spec Kit artifacts and `/docs` when an architectural behavior
  changes.

## Validation

Run before handing off changes:

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q chromatv tests chroma_tv.py
git diff --check
```

For multimedia changes, also render a short source with audio and inspect it with
`ffprobe`. For UI changes, verify preview start/stop while a Tk heartbeat remains
responsive.

<!-- SPECKIT START -->
The active feature plan is `specs/001-corner-pin-batch/plan.md` and its executable
task list is `specs/001-corner-pin-batch/tasks.md`.
<!-- SPECKIT END -->
