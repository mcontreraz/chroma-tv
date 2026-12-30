# Feature Specification: Multicam CRT Editor and Batch

**Feature Branch**: `001-corner-pin-batch`

**Created**: 2026-07-21

**Status**: Approved

**Input**: Desktop application to calibrate between one and twelve CRT surfaces,
reuse settings with other videos, preview and generate a multicamera master, and
process batches of videos with a saved configuration.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Visually calibrate four CRTs (Priority: P1)

As an audiovisual creator, I want to choose between 1 and 12 screens, load a
background and a video, see the projected content and adjust each screen to
obtain a precise composition without depending on green screens.

**Why this priority**: Every output depends on correct, visible geometry.

**Independent Test**: Load the sample background and a video, move and transform
the four quadrilaterals and check that the preview matches the points.

**Acceptance Scenarios**:

1. **Given** a valid background and video, **When** the user selects and moves
   vertices, **Then** the projection updates without blocking the interface.
2. **Given** an invalid transformation, **When** the user tries to apply it,
   **Then** the last valid quadrilateral is kept and the problem is explained.
3. **Given** an active render session, **When** the user observes the controls,
   **Then** actions that would create conflicts are disabled.
4. **Given** a photo with green surfaces and chroma detection enabled, **When**
   the background is loaded, **Then** its polygons are created and ordered
   automatically and the selector reflects the number found.

---

### User Story 2 - Save and reuse profiles (Priority: P1)

As an audiovisual creator, I want to save named calibrations to apply the same
settings to other videos without repositioning the screens.

**Why this priority**: Reuse is the main saving of work.

**Independent Test**: Save a profile, change the video, restart the application
and load the profile checking for identical coordinates.

**Acceptance Scenarios**:

1. **Given** valid settings, **When** they are saved under a unique name,
   **Then** they remain available in the next session and do not include the
   source video.
2. **Given** a loaded profile, **When** only the video is changed, **Then** the
   points do not change and the preview uses the new content.
3. **Given** unsaved changes, **When** the background, profile is changed or the
   app is closed, **Then** the user can save, discard or cancel the action.

---

### User Story 3 - Preview and generate the master (Priority: P2)

As an editor, I want to play the edit inside the application and generate a
single master with camera changes, zoom and transitions.

**Why this priority**: It turns a calibration into deliverable audiovisual media.

**Independent Test**: Preview and render a short video with a known sequence,
checking that both show the same cuts and effects.

**Acceptance Scenarios**:

1. **Given** valid inputs, **When** the preview is played, **Then** the canvas
   shows the master, the active camera and the time without creating files.
2. **Given** sequential, custom or random mode, **When** the configured interval
   elapses, **Then** the master switches to the expected quadrant.
3. **Given** existing outputs, **When** the job starts, **Then** confirmation is
   requested and previous versions survive failures or cancellations.
4. **Given** a configured zoom or transition, **When** it is previewed and
   rendered, **Then** both apply the same effect and timing.

---

### User Story 4 - Process a batch of videos (Priority: P2)

As a creator with multiple pieces, I want to load N videos and generate N
masters with the same profile and cut pattern to avoid repetitive work.

**Why this priority**: It scales the approved flow to content collections.

**Independent Test**: Process three videos, including an invalid one, and verify
two correct masters, an isolated error and a complete summary.

**Acceptance Scenarios**:

1. **Given** N videos and a profile, **When** the batch starts, **Then** one
   master is created per video inside its own subfolder.
2. **Given** random mode and a seed, **When** several videos are processed,
   **Then** they share the same camera pattern without consecutive repetitions.
3. **Given** a failed item, **When** its partial work is cleaned up, **Then** the
   batch continues and the failure appears in the summary.
4. **Given** an active item, **When** the item or the whole batch is cancelled,
   **Then** the requested scope stops without damaging previous results.

### Edge Cases

- Background with odd dimensions, alpha channel or corrupt file.
- Video without audio, FPS reported as zero, unknown frame count or inability to
  open the output writer.
- Old profile, corrupt JSON, non-finite coordinates, out-of-bounds coordinates or
  coordinates associated with different dimensions.
- Empty custom sequence, values outside 1–4, non-positive interval or non-integer
  seed.
- Videos with the same base name, pre-existing conflicts and names invalid for
  the file system.
- Cancellation during composition or audio multiplexing.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST allow selecting background, video and destination.
- **FR-002**: The system MUST show a preview of the first frame projected onto
  four editable quadrilaterals.
- **FR-003**: The user MUST be able to drag vertices or polygons and apply
  translation, uniform scale, rotation, exact coordinates and restoration.
- **FR-004**: The system MUST accept only convex, finite, non-self-intersecting
  quadrilaterals that are large enough and contained in the background.
- **FR-005**: The system MUST offer named profiles that can be created, saved,
  duplicated, loaded and deleted.
- **FR-006**: Profiles MUST store the background path and dimensions, between 1
  and 12 TL, TR, BR, BL sets, the framings and only the text/subscription, logo
  and marquee overlays, without storing the source video or the destination.
- **FR-007**: The system MUST warn about unsaved profile changes and safely
  recover from a missing or corrupt configuration.
- **FR-008**: Every render MUST create exclusively one MP4 whose name derives
  from the source video; the quadrants are internal and are not published
  separately.
- **FR-009**: The system MUST create the master by direct cuts in sequential,
  custom or reproducible random mode.
- **FR-010**: The cut interval MUST be configurable in seconds and the last
  segment MUST be limited to the remaining duration.
- **FR-011**: Outputs MUST preserve the source's duration, rate and audio when
  audio exists.
- **FR-012**: The batch MUST accept multiple videos, a profile and a location,
  and create exclusively one master per input.
- **FR-013**: The batch MUST process items sequentially, isolate failures and
  show individual progress, global progress and a final summary.
- **FR-014**: The user MUST be able to cancel only the current item or the whole
  batch.
- **FR-015**: Results MUST be published from temporaries only after successful
  completion, preserving previous files in case of failure.
- **FR-016**: The system MUST detect conflicts before the batch and allow
  replacing all, skipping all or cancelling.
- **FR-017**: The system MUST remember the latest master preferences without
  mixing them with geometry profiles.
- **FR-018**: Processing MUST keep the interface responsive and block
  incompatible actions while a job is active.
- **FR-019**: The user MUST be able to play and stop a preview of the master
  inside the canvas before rendering.
- **FR-020**: The system MUST offer direct cut, crossfade and fade to black with
  a configurable duration shorter than the shot.
- **FR-021**: The system MUST offer progressive central zoom per shot between 0%
  and 50%, using the same implementation for preview and output.
- **FR-022**: The user MUST be able to select between 1 and 12 screens; profiles,
  sequences and render MUST support that variable count.
- **FR-023**: A checkbox MUST enable chroma region detection when the background
  is loaded and a button MUST allow repeating it manually.
- **FR-024**: Detection MUST update the number found, order the screens spatially
  and keep later manual editing possible.
- **FR-025**: Each master shot MUST use a uniform-size view centered on the
  active screen's geometric center, regardless of its location in the photograph.
- **FR-026**: Transitions MUST also include horizontal wipe, slide, zoom cross and
  blur cross.
- **FR-027**: The preview MUST process video outside the interface thread, drop
  late frames and remain cancellable while playing.
- **FR-028**: The control panel MUST offer vertical scrolling so that preview,
  effects and render are accessible at any window height.
- **FR-029**: For surfaces with sufficient chroma, the user MUST be able to place
  the video behind the glass's non-green details, preserving the background's
  reflections and highlights.
- **FR-030**: Each screen MUST show in the editor a framing rectangle independent
  of the projection polygon.
- **FR-031**: The user MUST be able to adjust the framing margin globally between
  0% and 200%; preview and render MUST crop and scale that same rectangle.
- **FR-032**: The framing MUST preserve the output aspect ratio and be tight
  enough to exclude neighboring screens when the margin allows it.
- **FR-033**: The user MUST be able to add a marquee that accepts exclusively PNG
  with an alpha channel, move it and freely resize its width and height; preview
  and render MUST composite it after direction and zoom to keep it fixed.

### Key Entities

- **Calibration profile**: Identity, unique name, background dimensions and four
  ordered quadrilaterals.
- **Master configuration**: Enabled state, mode, interval, sequence and seed.
- **Render request**: Source, background, destination, geometry and required
  outputs.
- **Batch item**: Video, assigned folder, state, progress and message.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can load media, adjust a screen and save a profile in less
  than three minutes without leaving the main window.
- **SC-002**: A saved profile reproduces the same 32 numeric coordinates when
  loaded afterwards or when the video is changed.
- **SC-003**: All completed outputs differ from the source by less than one frame
  of duration and keep audio synchronized when the input has audio.
- **SC-004**: A batch of 20 videos can continue after individual errors and
  produces a summary with the status of all 20 items.
- **SC-005**: Cancelling a job leaves zero temporary files and does not modify
  previously published results.
- **SC-006**: 100% of seeded random sequences reproduce identically and never
  repeat a camera on consecutive cuts.
- **SC-007**: For the same configuration, preview and render select the same
  camera and the same effect state at every frame index.
- **SC-008**: A synthetic image with N large green regions produces N editable
  polygons and no additional camera output.
- **SC-009**: During 1 second of heavy preview, the event loop processes at least
  20 independent updates and Stop responds without waiting for the render.
- **SC-010**: For two separate screens, the default framing of one does not
  contain pixels belonging to the other.

## Assumptions

- One source is projected simultaneously onto the four CRTs.
- The master shows the complete quadrant, including CRT and surroundings.
- Every flow produces exclusively one master; no separate cameras are saved.
- The random pattern uses the same seed for all videos in the batch.
- Automatic detection is limited to green chroma; photos without chroma require
  manual adjustment from the N initial zones.
- Media remains local and the user has enough disk space.
- Fades, manual timeline, parallel render and installer are out of scope.
