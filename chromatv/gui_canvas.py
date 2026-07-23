"""Canvas interaction, preview rendering, and edit-mode management for ChromaTV."""

import queue
import threading
import time
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np
import tkinter as tk
from tkinter import messagebox, ttk

from .crt_effects import apply_crt_effects
from .geometry import (
    FrameCompositor,
    camera_views,
    compose_frame,
    point_in_polygon,
    replace_point,
    resize_rect_by_bottom_edge,
    resize_rect_keep_aspect,
    rotate_polygon,
    scale_polygon,
    translate_polygon,
    translate_rect,
)
from .gui_constants import POINT_NAMES, point_in_rect
from .models import (
    FramingRect,
    MasterEditSettings,
    RenderRequest,
    freeze_vertices,
)
from .overlays import OverlayCompositor, compose_marquee
from .renderer import (
    MasterDirector,
    Renderer,
    compose_master_output,
)


class CanvasMixin:
    """Mixin providing canvas drawing, preview generation, drag interaction,
    edit-mode switching, and geometry coordinate sync.

    Expects the host class to own:
      - Tkinter: root, canvas, canvas_transform, preview_photo
      - State: background, preview_frame, vertices, framing_rects
      - Edit: edit_mode, drag_mode, drag_start, drag_vertices, drag_point,
        drag_rect_start, drag_rect_corner, drag_marquee_start,
        framing_rect_hit
      - Preview: master_preview_running, master_preview_generation,
        master_preview_stop_event, master_preview_thread,
        master_preview_job, master_preview_image, master_preview_index,
        master_preview_fps, preview_frame_queue
      - Tk vars: screen_var, video_behind_var, framing_padding_var,
        output_width_var, output_height_var, dx_var, dy_var,
        scale_var, angle_var
      - vertex_vars (list of (x_var, y_var))
      - busy_mode, action_buttons
      - status_var
      - Marquee helpers: _marquee_from_fields
      - State helpers: _mark_dirty, _background_size, _output_size,
        _derive_default_rects, _normalize_framing_rects,
        _init_framing_rects, _extend_framing_rects, _master_settings
    """

    # ------------------------------------------------------------------
    # Video loading and preview generation
    # ------------------------------------------------------------------

    def _load_first_frame(self, video_path: str, quiet: bool = False) -> None:
        if not video_path:
            return
        capture = None
        try:
            capture = cv2.VideoCapture(video_path)
            if not capture.isOpened():
                raise ValueError("No se pudo abrir el video.")
            ok, frame = capture.read()
            if not ok or frame is None:
                raise ValueError("El video no tiene frames legibles.")
            self.preview_frame = frame
            self.master_preview_image = None
            self.video_fps = max(1.0, capture.get(cv2.CAP_PROP_FPS))
            self.video_frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            if quiet:
                self._refresh_preview()
            else:
                self.status_var.set("Video cargado.")
        except Exception as exc:
            if not quiet:
                messagebox.showerror("Video", str(exc))
        finally:
            if capture is not None:
                capture.release()

    def _start_master_preview(self) -> None:
        if self.busy_mode:
            return
        self._stop_master_preview()
        try:
            video_path = self.video_var.get()
            if not video_path:
                raise ValueError("Selecciona un video.")
            settings = self._master_settings()
            background = self.background
            vertices = self.vertices
            rects = self._normalize_framing_rects(self.framing_rects or ())
            self.framing_rects = rects
            framing_rects = rects
            if background is None or vertices is None:
                raise ValueError("Carga un fondo y ajusta las pantallas.")
        except Exception as exc:
            messagebox.showerror("Previsualización", str(exc))
            return
        self.master_preview_running = True
        if hasattr(self, "preview_master_button"):
            self.preview_master_button.configure(state="disabled")
            self.stop_preview_button.configure(state="normal")
        self.master_preview_stop_event = threading.Event()
        self.master_preview_image = None
        self.master_preview_index = 0
        self.master_preview_fps = settings.interval_seconds
        while True:
            try:
                self.preview_frame_queue.get_nowait()
            except queue.Empty:
                break

        generation = self.master_preview_generation

        def worker():
            capture = cv2.VideoCapture(video_path)
            if not capture.isOpened():
                self._queue_preview_item((generation, "error", "No se pudo abrir el video."))
                return
            fps = float(capture.get(cv2.CAP_PROP_FPS)) or 30.0
            fps = fps if fps > 0 else 30.0
            director = MasterDirector(settings, fps, len(vertices))
            frame_compositor = FrameCompositor(
                background,
                vertices,
                preserve_screen_foreground=settings.video_behind_screen,
            )
            overlay_compositor = OverlayCompositor(settings.overlays)
            frame_index = 0
            total_frames = max(1, int(capture.get(cv2.CAP_PROP_FRAME_COUNT)))
            next_frame_at = time.monotonic()
            try:
                while not self.master_preview_stop_event.is_set():
                    ok, frame = capture.read()
                    if not ok:
                        self._queue_preview_item((generation, "done", ""))
                        break
                    frame = apply_crt_effects(
                        frame,
                        settings.crt_scanlines_enabled,
                        settings.crt_scanlines_intensity,
                        settings.crt_glow_enabled,
                        settings.crt_glow_intensity,
                        settings.crt_curvature_enabled,
                        settings.crt_curvature_amount,
                    )
                    composed = frame_compositor.compose(frame)
                    views = camera_views(
                        composed,
                        framing_rects,
                        settings.output_size,
                        director.cameras_for_frame(frame_index),
                    )
                    shot = frame_index // director.interval_frames
                    local_frame = frame_index % director.interval_frames
                    shot_progress = local_frame / max(1, director.interval_frames - 1)
                    image = compose_master_output(
                        director.render(views, frame_index),
                        settings,
                        shot_progress,
                        frame_index,
                        fps,
                        overlay_compositor,
                    )
                    camera = director.camera_for_frame(frame_index) + 1
                    self._queue_preview_item(
                        (generation, "frame", image, frame_index, fps, camera)
                    )
                    frame_index += 1
                    next_frame_at += 1.0 / fps
                    self.master_preview_stop_event.wait(
                        max(0.0, next_frame_at - time.monotonic())
                    )
            except Exception as exc:
                self._queue_preview_item((generation, "error", str(exc)))
            finally:
                capture.release()

        self.master_preview_thread = threading.Thread(
            target=worker, daemon=True, name="chromatv-preview"
        )
        self.master_preview_thread.start()
        self.master_preview_job = self.root.after(30, self._poll_preview_frames)

    def _queue_preview_item(self, item) -> None:
        try:
            self.preview_frame_queue.put_nowait(item)
        except queue.Full:
            try:
                self.preview_frame_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self.preview_frame_queue.put_nowait(item)
            except queue.Full:
                pass

    def _poll_preview_frames(self) -> None:
        self.master_preview_job = None
        latest = None
        try:
            while True:
                latest = self.preview_frame_queue.get_nowait()
        except queue.Empty:
            pass
        if latest is not None and latest[0] == self.master_preview_generation:
            kind = latest[1]
            if kind == "frame":
                _, _, image, frame_index, fps, camera = latest
                self.master_preview_image = image
                self.master_preview_index = frame_index
                self.master_preview_fps = fps
                self.status_var.set(
                    "Previsualizando máster — cámara %d — %.1f s (sin audio)"
                    % (camera, frame_index / fps)
                )
                self._refresh_preview()
            elif kind == "done":
                self._stop_master_preview()
                self.status_var.set("Previsualización finalizada.")
                return
            elif kind == "error":
                message = latest[2]
                self._stop_master_preview()
                messagebox.showerror("Previsualización", message)
                return
        if self.master_preview_running:
            self.master_preview_job = self.root.after(30, self._poll_preview_frames)

    def _stop_master_preview(self) -> None:
        self.master_preview_generation += 1
        if self.master_preview_stop_event is not None:
            self.master_preview_stop_event.set()
        self.master_preview_stop_event = None
        if self.master_preview_job is not None:
            try:
                self.root.after_cancel(self.master_preview_job)
            except tk.TclError:
                pass
        self.master_preview_job = None
        self.master_preview_thread = None
        try:
            while True:
                self.preview_frame_queue.get_nowait()
        except queue.Empty:
            pass
        was_running = self.master_preview_running
        self.master_preview_running = False
        self.master_preview_image = None
        if hasattr(self, "preview_master_button"):
            self.preview_master_button.configure(state="disabled" if self.busy_mode else "normal")
            self.stop_preview_button.configure(state="disabled")
        if was_running and hasattr(self, "canvas"):
            self._refresh_preview()

    # ------------------------------------------------------------------
    # Canvas rendering
    # ------------------------------------------------------------------

    def _refresh_preview(self) -> None:
        self.canvas.delete("all")
        if self.background is None:
            self.canvas.create_text(
                max(1, self.canvas.winfo_width()) / 2,
                max(1, self.canvas.winfo_height()) / 2,
                text="Carga una imagen de fondo para comenzar",
                fill="#cccccc",
                font=("TkDefaultFont", 16),
            )
            return
        master_mode = self.master_preview_image is not None
        image = self.master_preview_image if master_mode else self.background
        if not master_mode and self.preview_frame is not None and self.vertices is not None:
            try:
                image = compose_frame(
                    self.background,
                    self.preview_frame,
                    self.vertices,
                    preserve_screen_foreground=self.video_behind_var.get(),
                )
            except ValueError:
                image = self.background
        if not master_mode:
            try:
                marquee = self._marquee_from_fields()
                if marquee is not None:
                    image = compose_marquee(image.copy(), marquee)
            except ValueError:
                pass

        canvas_w = max(2, self.canvas.winfo_width())
        canvas_h = max(2, self.canvas.winfo_height())
        image_h, image_w = image.shape[:2]
        scale = min(canvas_w / image_w, canvas_h / image_h)
        shown_w = max(1, int(round(image_w * scale)))
        shown_h = max(1, int(round(image_h * scale)))
        shown = cv2.resize(image, (shown_w, shown_h), interpolation=cv2.INTER_AREA)
        shown = cv2.cvtColor(shown, cv2.COLOR_BGR2RGB)
        ppm = b"P6\n%d %d\n255\n" % (shown_w, shown_h) + shown.tobytes()
        self.preview_photo = tk.PhotoImage(data=ppm, format="PPM")
        offset_x = (canvas_w - shown_w) / 2
        offset_y = (canvas_h - shown_h) / 2
        self.canvas.create_image(offset_x, offset_y, image=self.preview_photo, anchor="nw")
        self.canvas_transform = (scale, offset_x, offset_y)
        if self.vertices is None or master_mode:
            return
        active = self.screen_var.get() - 1
        framing_rectangles = self.framing_rects or ()
        framing_active = self.edit_mode == "framing"
        vertices_active = self.edit_mode == "vertices"
        marquee_active = self.edit_mode == "marquee"
        if marquee_active:
            try:
                marquee = self._marquee_from_fields()
            except ValueError:
                marquee = None
            if marquee is not None:
                x0 = offset_x + marquee.x * image_w * scale
                y0 = offset_y + marquee.y * image_h * scale
                x1 = offset_x + (marquee.x + marquee.width) * image_w * scale
                y1 = offset_y + (marquee.y + marquee.height) * image_h * scale
                self.canvas.create_rectangle(
                    x0, y0, x1, y1, outline="#ffbf2f", width=3, dash=(8, 4)
                )
                for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                    self.canvas.create_rectangle(
                        cx - 7, cy - 7, cx + 7, cy + 7,
                        fill="#ffbf2f", outline="white", width=2,
                    )
        for index, rect in enumerate(framing_rectangles):
            x0, y0, x1, y1 = self._normalize_rect_tuple(rect)
            if framing_active and index == active:
                color = "#28d7ff"
                width = 3
            else:
                color = "#16849c"
                width = 1
            self.canvas.create_rectangle(
                offset_x + x0 * scale,
                offset_y + y0 * scale,
                offset_x + x1 * scale,
                offset_y + y1 * scale,
                outline=color,
                width=width,
                dash=(8, 4),
            )
            if index == active:
                self.canvas.create_text(
                    offset_x + x0 * scale + 8,
                    offset_y + y0 * scale + 8,
                    text="Encuadre %d" % (index + 1),
                    fill=color,
                    anchor="nw",
                    font=("TkDefaultFont", 11, "bold"),
                )
                if framing_active:
                    for corner in (x0, y0), (x1, y0), (x1, y1), (x0, y1):
                        cx, cy = offset_x + corner[0] * scale, offset_y + corner[1] * scale
                        self.canvas.create_oval(
                            cx - 7, cy - 7, cx + 7, cy + 7,
                            fill=color, outline="white", width=2,
                        )
                    bottom_cx = offset_x + ((x0 + x1) / 2.0) * scale
                    bottom_cy = offset_y + y1 * scale
                    self.canvas.create_rectangle(
                        bottom_cx - 10, bottom_cy - 4,
                        bottom_cx + 10, bottom_cy + 4,
                        fill=color, outline="white", width=2,
                    )
                    self.canvas.create_text(
                        bottom_cx + 14, bottom_cy,
                        text="arrastra para estirar",
                        fill=color,
                        anchor="w",
                        font=("TkDefaultFont", 9, "bold"),
                    )
        for index, polygon in enumerate(self.vertices):
            coords = []
            for x, y in polygon:
                coords.extend((offset_x + x * scale, offset_y + y * scale))
            if vertices_active and index == active:
                color = "#35e06f"
                width = 3
            elif index == active:
                color = "#35e06f"
                width = 2
            else:
                color = "#ff5a5a"
                width = 1
            self.canvas.create_polygon(*coords, outline=color, fill="", width=width)
            center = np.asarray(polygon).mean(axis=0)
            self.canvas.create_text(
                offset_x + center[0] * scale,
                offset_y + center[1] * scale,
                text=str(index + 1),
                fill="white",
                font=("TkDefaultFont", 14, "bold"),
            )
            for point_index, (x, y) in enumerate(polygon):
                cx, cy = offset_x + x * scale, offset_y + y * scale
                radius = 6 if (vertices_active and index == active) else 4
                self.canvas.create_oval(
                    cx - radius, cy - radius, cx + radius, cy + radius,
                    fill=color, outline="white" if (vertices_active and index == active) else color,
                )
                if vertices_active and index == active:
                    self.canvas.create_text(cx + 10, cy - 10, text=POINT_NAMES[point_index], fill="white")
        if vertices_active:
            mode_label, mode_color = "MODO: VÉRTICES [V]", "#35e06f"
        elif framing_active:
            mode_label, mode_color = "MODO: ENCUADRE [F]", "#28d7ff"
        else:
            mode_label, mode_color = "MODO: MARQUEE [M]", "#ffbf2f"
        self.canvas.create_text(
            offset_x + 10,
            offset_y + shown_h - 30,
            text=mode_label,
            fill=mode_color,
            anchor="sw",
            font=("TkDefaultFont", 13, "bold"),
        )
        hint = "[V] vértices   [F] encuadre   [M] marquee"
        self.canvas.create_text(
            offset_x + 12,
            offset_y + shown_h - 10,
            text=hint,
            fill="#cccccc",
            anchor="sw",
            font=("TkDefaultFont", 9),
        )

    def _master_effect_changed(self) -> None:
        """Restart an active preview so its immutable worker settings are refreshed."""
        if self.master_preview_running:
            self._start_master_preview()
        else:
            self._refresh_preview()

    # ------------------------------------------------------------------
    # Coordinate conversion and edit modes
    # ------------------------------------------------------------------

    def _canvas_to_image(self, x: float, y: float) -> Tuple[float, float]:
        scale, offset_x, offset_y = self.canvas_transform
        return (x - offset_x) / scale, (y - offset_y) / scale

    def _canvas_focus(self, _event) -> None:
        self.canvas.focus_set()

    def _set_edit_mode(self, mode: str) -> None:
        if self.busy_mode or self.master_preview_image is not None:
            return
        if mode not in ("vertices", "framing", "marquee"):
            return
        if self.edit_mode == mode:
            return
        self.edit_mode = mode
        self._refresh_preview()
        if mode == "framing":
            self.status_var.set("Modo encuadre (cyan). Presiona V para editar vértices verdes.")
        elif mode == "marquee":
            self.status_var.set(
                "Modo marquee (amarillo). Arrastra el cuerpo o cualquiera de sus esquinas."
            )
        else:
            self.status_var.set("Modo vértices (verde TL/TR/BR/BL). Presiona F para encuadrar.")

    # ------------------------------------------------------------------
    # Canvas interaction (press / motion / release)
    # ------------------------------------------------------------------

    def _canvas_press(self, event) -> None:
        if self.busy_mode or self.master_preview_image is not None or self.vertices is None:
            return
        image_point = self._canvas_to_image(event.x, event.y)
        active = self.screen_var.get() - 1
        scale = self.canvas_transform[0]
        size = (self.background.shape[1], self.background.shape[0]) if self.background is not None else (0, 0)
        if self.edit_mode == "marquee":
            try:
                marquee = self._marquee_from_fields()
            except ValueError:
                return
            if marquee is None:
                return
            rect = (
                marquee.x * size[0], marquee.y * size[1],
                (marquee.x + marquee.width) * size[0],
                (marquee.y + marquee.height) * size[1],
            )
            corners = ((rect[0], rect[1]), (rect[2], rect[1]), (rect[2], rect[3]), (rect[0], rect[3]))
            hits = [
                np.linalg.norm(np.asarray(corner) - np.asarray(image_point)) * scale
                for corner in corners
            ]
            nearest = int(np.argmin(hits))
            if hits[nearest] <= 14:
                self.drag_mode = "marquee_corner"
                self.drag_rect_corner = nearest
            elif point_in_rect(image_point, rect):
                self.drag_mode = "marquee_body"
            else:
                return
            self.drag_marquee_start = marquee
            self.drag_start = image_point
            return
        if self.edit_mode == "framing" and self.framing_rects and active < len(self.framing_rects):
            rect = self._normalize_rect_tuple(self.framing_rects[active])
            x0, y0, x1, y1 = rect
            bottom_mid = ((x0 + x1) / 2.0, y1)
            bottom_hit = (
                abs(image_point[0] - bottom_mid[0]) * scale <= self.framing_rect_hit + 6
                and abs(image_point[1] - bottom_mid[1]) * scale <= self.framing_rect_hit + 6
            )
            if bottom_hit:
                self.drag_mode = "framing_bottom"
                self.drag_rect_start = rect
                self.drag_start = image_point
                return
            corners = (
                (rect[0], rect[1]),
                (rect[2], rect[1]),
                (rect[2], rect[3]),
                (rect[0], rect[3]),
            )
            corner_hits = [
                np.linalg.norm(np.asarray(c) - np.asarray(image_point)) * scale
                for c in corners
            ]
            nearest_corner = int(np.argmin(corner_hits))
            if corner_hits[nearest_corner] <= self.framing_rect_hit:
                self.drag_mode = "framing_corner"
                self.drag_rect_corner = nearest_corner
                self.drag_rect_start = rect
                self.drag_start = image_point
                return
            if point_in_rect(image_point, rect):
                self.drag_mode = "framing_body"
                self.drag_rect_start = rect
                self.drag_start = image_point
                return
        if self.edit_mode == "vertices":
            distances = [
                np.linalg.norm(np.asarray(point) - np.asarray(image_point)) * scale
                for point in self.vertices[active]
            ]
            nearest = int(np.argmin(distances))
            if distances[nearest] <= 14:
                self.drag_mode = "point"
                self.drag_point = nearest
            else:
                selected = None
                for index, polygon in enumerate(self.vertices):
                    if point_in_polygon(image_point, polygon):
                        selected = index
                        break
                if selected is None:
                    return
                self.screen_var.set(selected + 1)
                self._screen_changed()
                self.drag_mode = "polygon"
            self.drag_start = image_point
            self.drag_vertices = self.vertices

    def _canvas_motion(self, event) -> None:
        if self.background is None:
            return
        point = self._canvas_to_image(event.x, event.y)
        size = (self.background.shape[1], self.background.shape[0])
        out_w, out_h = self._output_size()
        aspect = out_w / float(out_h)
        from dataclasses import replace as dc_replace

        if self.drag_mode in ("marquee_corner", "marquee_body"):
            marquee = self.drag_marquee_start
            if marquee is None:
                return
            min_size = 0.01
            if self.drag_mode == "marquee_body":
                dx = (point[0] - self.drag_start[0]) / size[0]
                dy = (point[1] - self.drag_start[1]) / size[1]
                x = min(max(0.0, marquee.x + dx), 1.0 - marquee.width)
                y = min(max(0.0, marquee.y + dy), 1.0 - marquee.height)
                updated = dc_replace(marquee, x=x, y=y)
            else:
                px = min(1.0, max(0.0, point[0] / size[0]))
                py = min(1.0, max(0.0, point[1] / size[1]))
                x0, y0 = marquee.x, marquee.y
                x1, y1 = marquee.x + marquee.width, marquee.y + marquee.height
                if self.drag_rect_corner == 0:
                    x0, y0 = min(px, x1 - min_size), min(py, y1 - min_size)
                elif self.drag_rect_corner == 1:
                    x1, y0 = max(px, x0 + min_size), min(py, y1 - min_size)
                elif self.drag_rect_corner == 2:
                    x1, y1 = max(px, x0 + min_size), max(py, y0 + min_size)
                else:
                    x0, y1 = min(px, x1 - min_size), max(py, y0 + min_size)
                updated = dc_replace(marquee, x=x0, y=y0, width=x1 - x0, height=y1 - y0)
            self._set_marquee_fields(updated)
            self._mark_dirty()
            self._refresh_preview()
            return
        if self.drag_mode in ("framing_corner", "framing_body", "framing_bottom"):
            if self.drag_rect_start is None or self.framing_rects is None:
                return
            active = self.screen_var.get() - 1
            try:
                if self.drag_mode == "framing_corner":
                    rect = resize_rect_keep_aspect(
                        self.drag_rect_start,
                        self.drag_rect_corner,
                        point,
                        size,
                        aspect,
                    )
                elif self.drag_mode == "framing_bottom":
                    rect = resize_rect_by_bottom_edge(
                        self.drag_rect_start,
                        point,
                        size,
                        aspect,
                    )
                else:
                    rect = translate_rect(
                        self.drag_rect_start,
                        point[0] - self.drag_start[0],
                        point[1] - self.drag_start[1],
                        size,
                    )
            except ValueError:
                return
            rects = list(self.framing_rects)
            rects[active] = rect
            self.framing_rects = tuple(rects)
            self._mark_dirty()
            self._refresh_preview()
            return
        if not self.drag_mode or self.drag_vertices is None:
            return
        screen = self.screen_var.get() - 1
        try:
            if self.drag_mode == "point":
                self.vertices = replace_point(self.drag_vertices, screen, self.drag_point, point, size)
            else:
                self.vertices = translate_polygon(
                    self.drag_vertices, screen, point[0] - self.drag_start[0], point[1] - self.drag_start[1], size
                )
        except ValueError:
            return
        self._mark_dirty()
        self._sync_coordinate_fields()
        self._refresh_preview()

    def _canvas_release(self, _event) -> None:
        self.drag_mode = None
        self.drag_vertices = None
        self.drag_rect_corner = -1
        self.drag_rect_start = None
        self.drag_marquee_start = None

    # ------------------------------------------------------------------
    # Geometry coordinate sync
    # ------------------------------------------------------------------

    def _screen_changed(self) -> None:
        if self.vertices is not None and self.screen_var.get() > len(self.vertices):
            self.screen_var.set(1)
        self._sync_coordinate_fields()
        self._refresh_preview()

    def _cycle_screen(self, direction: int) -> None:
        """Move to the next (+1) or previous (-1) screen, wrapping around."""
        if self.busy_mode or self.vertices is None:
            return
        count = len(self.vertices)
        if count <= 1:
            return
        current = self.screen_var.get()
        target = ((current - 1 + direction) % count) + 1
        self.screen_var.set(target)
        self._screen_changed()

    def _sync_coordinate_fields(self) -> None:
        if self.vertices is None:
            return
        polygon = self.vertices[self.screen_var.get() - 1]
        for (x_var, y_var), (x, y) in zip(self.vertex_vars, polygon):
            x_var.set("%.2f" % x)
            y_var.set("%.2f" % y)

    def _apply_coordinates(self) -> None:
        if self.vertices is None or self.background is None:
            return
        try:
            polygon = [(float(x.get()), float(y.get())) for x, y in self.vertex_vars]
            array = np.asarray(self.vertices, dtype=np.float32)
            array[self.screen_var.get() - 1] = polygon
            from .models import freeze_vertices as _freeze
            from .geometry import validate_vertices as _validate
            self.vertices = _freeze(_validate(array, self._background_size()))
            self._after_geometry_change()
        except ValueError as exc:
            self._geometry_error(exc)

    def _apply_move(self) -> None:
        self._apply_transform(lambda: translate_polygon(
            self.vertices, self.screen_var.get() - 1, float(self.dx_var.get()), float(self.dy_var.get()), self._background_size()
        ))

    def _apply_scale(self) -> None:
        self._apply_transform(lambda: scale_polygon(
            self.vertices, self.screen_var.get() - 1, float(self.scale_var.get()) / 100.0, self._background_size()
        ))

    def _apply_rotation(self) -> None:
        self._apply_transform(lambda: rotate_polygon(
            self.vertices, self.screen_var.get() - 1, float(self.angle_var.get()), self._background_size()
        ))

    def _apply_transform(self, operation) -> None:
        if self.vertices is None or self.background is None:
            return
        try:
            self.vertices = operation()
            self._after_geometry_change()
        except (ValueError, TypeError) as exc:
            self._geometry_error(exc)

    def _reset_screen(self) -> None:
        from .geometry import default_vertices
        if self.vertices is None or self.background is None:
            return
        defaults = default_vertices(self._background_size(), len(self.vertices))
        array = list(self.vertices)
        array[self.screen_var.get() - 1] = defaults[self.screen_var.get() - 1]
        from .models import freeze_vertices as _freeze
        self.vertices = _freeze(array)
        self._after_geometry_change()

    def _after_geometry_change(self) -> None:
        self._mark_dirty()
        self._sync_coordinate_fields()
        self._refresh_preview()

    @staticmethod
    def _geometry_error(exc: Exception) -> None:
        messagebox.showerror("Geometría inválida", str(exc))

    @staticmethod
    def _normalize_rect_tuple(rect):
        from .geometry import normalize_rect
        return normalize_rect(rect)
