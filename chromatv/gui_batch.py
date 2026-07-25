"""Batch processing panel: multi-video queue, progress, and cancellation for ChromaTV."""

import threading
from dataclasses import replace
from pathlib import Path

import cv2
import tkinter as tk
from tkinter import messagebox, filedialog, ttk

from .geometry import fit_rect_to_aspect, validate_framing_rects, validate_vertices
from .models import BatchItem, BatchStatus, RenderEvent, RenderRequest, freeze_vertices
from .renderer import RenderCancelled, allocate_batch_destinations, output_filename, video_frame_count


class BatchPanelMixin:
    """Mixin providing the batch tab and all batch-related event handlers.

    Expects the host class to own:
      - batch_items: List[BatchItem]
      - batch_tree: ttk.Treeview
      - action_buttons: list
      - output_var: tk.StringVar
      - cancel_batch_event, current_cancel_event: threading.Event
      - event_queue: queue.Queue
      - renderer: Renderer
      - profiles: List[CalibrationProfile]
      - profile_store: CalibrationStore
      - Busy helpers: _set_busy, _stop_master_preview
      - Settings helpers: _master_settings, _validated_request
      - settings_store: SettingsStore
    """

    # ------------------------------------------------------------------
    # Panel construction
    # ------------------------------------------------------------------

    def _build_batch(self, parent) -> None:
        toolbar = ttk.Frame(parent)
        toolbar.pack(fill="x", pady=(0, 6))
        for text, command in (
            ("Agregar videos", self._batch_add),
            ("Quitar", self._batch_remove),
            ("Subir", lambda: self._batch_move(-1)),
            ("Bajar", lambda: self._batch_move(1)),
        ):
            button = ttk.Button(toolbar, text=text, command=command)
            button.pack(side="left", padx=(0, 5))
            self.action_buttons.append(button)
        start = ttk.Button(toolbar, text="Iniciar lote", command=self._start_batch)
        start.pack(side="right")
        self.action_buttons.append(start)

        columns = ("file", "profile", "frames", "status", "progress", "message")
        self.batch_tree = ttk.Treeview(parent, columns=columns, show="headings", selectmode="extended")
        headings = {
            "file": "Video",
            "profile": "Perfil",
            "frames": "Frames",
            "status": "Estado",
            "progress": "Progreso",
            "message": "Detalle",
        }
        widths = {"file": 300, "profile": 120, "frames": 70, "status": 90, "progress": 70, "message": 340}
        for name in columns:
            self.batch_tree.heading(name, text=headings[name])
            self.batch_tree.column(name, width=widths[name], anchor="w")
        self.batch_tree.pack(fill="both", expand=True)

        controls = ttk.Frame(parent)
        controls.pack(fill="x", pady=(6, 0))
        self.cancel_current_button = ttk.Button(
            controls, text="Cancelar video actual", command=self._cancel_current_batch, state="disabled"
        )
        self.cancel_current_button.pack(side="left")
        self.cancel_batch_button = ttk.Button(
            controls, text="Cancelar lote", command=self._cancel_entire_batch, state="disabled"
        )
        self.cancel_batch_button.pack(side="left", padx=5)

        paste_frame = ttk.Frame(parent)
        paste_frame.pack(fill="x", pady=(6, 4))
        ttk.Label(paste_frame, text="Pegar paths (uno por línea):").pack(anchor="w")
        self.batch_paste_text = tk.Text(paste_frame, height=3, width=80)
        self.batch_paste_text.pack(fill="x", pady=(2, 4))
        ttk.Button(
            paste_frame, text="Agregar desde texto", command=self._batch_add_from_text
        ).pack(side="left")
        ttk.Button(
            paste_frame, text="Limpiar", command=lambda: self.batch_paste_text.delete("1.0", "end")
        ).pack(side="left", padx=4)

        self.batch_profile_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            controls,
            text="Iterar sobre todos los perfiles",
            variable=self.batch_profile_var,
        ).pack(side="left", padx=10)
        ttk.Label(
            controls,
            text="El lote usa el fondo, el perfil y las opciones de máster actuales.",
        ).pack(side="right")

    # ------------------------------------------------------------------
    # Queue management
    # ------------------------------------------------------------------

    def _batch_add_from_text(self) -> None:
        """Parse non-empty lines from the paste area and add them as batch items."""
        raw = self.batch_paste_text.get("1.0", "end").strip()
        if not raw:
            return
        existing = {item.source_path for item in self.batch_items}
        added = 0
        for line in raw.splitlines():
            path = line.strip()
            if not path or path in existing:
                continue
            if not Path(path).is_file():
                continue
            self.batch_items.append(BatchItem(path, frame_count=video_frame_count(path)))
            existing.add(path)
            added += 1
        if added:
            self._refresh_batch_tree()
            self.status_var.set("Se agregaron %d video(s) desde el texto." % added)

    def _batch_add(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Agregar videos al lote",
            filetypes=[("Videos", "*.mp4 *.mov *.mkv *.avi *.m4v *.webm"), ("Todos", "*.*")],
        )
        existing = {item.source_path for item in self.batch_items}
        for path in paths:
            if path not in existing:
                self.batch_items.append(BatchItem(path, frame_count=video_frame_count(path)))
                existing.add(path)
        self._refresh_batch_tree()

    def _batch_remove(self) -> None:
        indexes = sorted((int(item) for item in self.batch_tree.selection()), reverse=True)
        for index in indexes:
            if 0 <= index < len(self.batch_items):
                self.batch_items.pop(index)
        self._refresh_batch_tree()

    def _batch_move(self, direction: int) -> None:
        selection = self.batch_tree.selection()
        if len(selection) != 1:
            return
        index = int(selection[0])
        target = index + direction
        if 0 <= target < len(self.batch_items):
            self.batch_items[index], self.batch_items[target] = self.batch_items[target], self.batch_items[index]
            self._refresh_batch_tree()
            self.batch_tree.selection_set(str(target))

    def _refresh_batch_tree(self) -> None:
        self.batch_tree.delete(*self.batch_tree.get_children())
        for index, item in enumerate(self.batch_items):
            self.batch_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    item.source_path,
                    item.profile_name or "\u2014",
                    item.frame_count or "\u2014",
                    item.status.value,
                    "%.1f%%" % item.progress,
                    item.message,
                ),
            )

    # ------------------------------------------------------------------
    # Batch execution
    # ------------------------------------------------------------------

    def _start_batch(self) -> None:
        use_profiles = self.batch_profile_var.get()
        if use_profiles and len(self.profiles) < 2:
            messagebox.showinfo(
                "Lote", "Necesitas al menos dos perfiles para iterar sobre ellos."
            )
            return

        if use_profiles:
            expanded = []
            for item in self.batch_items:
                for profile in self.profiles:
                    expanded.append(BatchItem(
                        source_path=item.source_path,
                        frame_count=item.frame_count,
                        profile_name=profile.name,
                    ))
            self.batch_items = expanded
            self._refresh_batch_tree()

        if not self.batch_items:
            messagebox.showinfo("Lote", "Agrega al menos un video.")
            return
        try:
            self._stop_master_preview()
            settings = self._master_settings()
            first_item = self.batch_items[0]
            first_request = self._batch_request_for(first_item, settings)
            self.settings_store.save(settings)
        except Exception as exc:
            messagebox.showerror("No se puede iniciar", str(exc))
            return

        destinations = allocate_batch_destinations(
            [item.source_path for item in self.batch_items], self.output_var.get()
        )
        for item, destination in zip(self.batch_items, destinations):
            item.output_dir = destination
            item.status = BatchStatus.PENDING
            item.progress = 0
            item.message = ""
        conflicts = [
            index
            for index, item in enumerate(self.batch_items)
            if (Path(item.output_dir) / output_filename(item.source_path, item.profile_name)).exists()
        ]
        skip = set()
        if conflicts:
            answer = messagebox.askyesnocancel(
                "Conflictos del lote",
                "Hay %d máster(es) existentes.\n\nSí: reemplazar todos\nNo: omitir todos\nCancelar: no iniciar"
                % len(conflicts),
            )
            if answer is None:
                return
            if answer is False:
                skip = set(conflicts)

        self.cancel_batch_event = threading.Event()
        self._set_busy("batch")
        self._refresh_batch_tree()
        base_request = self._batch_request_for(self.batch_items[0], settings)

        def worker():
            counts = {status: 0 for status in BatchStatus}
            weights = [max(1, item.frame_count) for item in self.batch_items]
            total_weight = float(sum(weights))
            finished_weight = 0.0
            for index, item in enumerate(self.batch_items):
                if self.cancel_batch_event.is_set():
                    for remaining in range(index, len(self.batch_items)):
                        self._batch_emit_item(remaining, BatchStatus.CANCELLED, 0, "Lote cancelado.")
                        counts[BatchStatus.CANCELLED] += 1
                    break
                if index in skip:
                    self._batch_emit_item(index, BatchStatus.SKIPPED, 100, "Salida existente omitida.")
                    counts[BatchStatus.SKIPPED] += 1
                    finished_weight += weights[index]
                    continue
                current_cancel = threading.Event()
                self.current_cancel_event = current_cancel
                detail = "perfil '%s'" % item.profile_name if item.profile_name else ""
                self._batch_emit_item(index, BatchStatus.PROCESSING, 0, detail)
                try:
                    request = self._batch_request_for(item, settings)
                except Exception as exc:
                    self._batch_emit_item(index, BatchStatus.FAILED, 0, str(exc))
                    counts[BatchStatus.FAILED] += 1
                    finished_weight += weights[index]
                    self.event_queue.put(RenderEvent("progress", finished_weight * 100.0 / total_weight))
                    continue

                def emit(event, item_index=index, completed=finished_weight, weight=weights[index]):
                    if event.kind == "progress" and event.progress is not None:
                        global_value = (completed + weight * event.progress / 100.0) * 100.0 / total_weight
                        self.event_queue.put(
                            RenderEvent("batch_progress", global_value, data={"index": item_index, "item_progress": event.progress})
                        )
                    elif event.kind == "status":
                        label = Path(item.source_path).name
                        if item.profile_name:
                            label = "%s [%s]" % (label, item.profile_name)
                        self.event_queue.put(RenderEvent("status", message="%s: %s" % (label, event.message)))

                try:
                    self.renderer.run(request, current_cancel, emit)
                    self._batch_emit_item(
                        index,
                        BatchStatus.COMPLETED,
                        100,
                        "%s creado." % output_filename(item.source_path, item.profile_name),
                    )
                    counts[BatchStatus.COMPLETED] += 1
                except RenderCancelled:
                    self._batch_emit_item(index, BatchStatus.CANCELLED, item.progress, "Video cancelado.")
                    counts[BatchStatus.CANCELLED] += 1
                except Exception as exc:
                    self._batch_emit_item(index, BatchStatus.FAILED, item.progress, str(exc))
                    counts[BatchStatus.FAILED] += 1
                finished_weight += weights[index]
                self.event_queue.put(RenderEvent("progress", finished_weight * 100.0 / total_weight))
            self.current_cancel_event = None
            summary = ", ".join("%s: %d" % (status.value, count) for status, count in counts.items() if count)
            self.event_queue.put(RenderEvent("batch_done", 100.0, summary or "Lote finalizado."))

        threading.Thread(target=worker, daemon=True, name="chromatv-batch").start()

    def _batch_request_for(self, item: BatchItem, settings) -> RenderRequest:
        """Build a RenderRequest for an item, loading its profile if named."""
        if not item.profile_name:
            return self._validated_request(item.source_path, item.output_dir)

        profile = next(
            (p for p in self.profiles if p.name == item.profile_name), None
        )
        if profile is None:
            raise ValueError("Perfil no encontrado: %s" % item.profile_name)
        if not profile.background_path:
            raise ValueError(
                "El perfil '%s' no tiene fondo asociado." % item.profile_name
            )
        background = cv2.imread(profile.background_path, cv2.IMREAD_COLOR)
        if background is None:
            raise ValueError(
                "No se pudo cargar el fondo del perfil '%s': %s"
                % (item.profile_name, profile.background_path)
            )
        height = background.shape[0] - background.shape[0] % 2
        width = background.shape[1] - background.shape[1] % 2
        size = (width, height)
        vertices = freeze_vertices(profile.vertices)
        validate_vertices(vertices, size)
        out_w, out_h = settings.output_size
        aspect = out_w / float(out_h)
        rects = tuple(
            fit_rect_to_aspect(rect, size, aspect)
            for rect in profile.framing_rects
        )
        rects = validate_framing_rects(rects, size, aspect, len(vertices))
        return RenderRequest(
            background_path=profile.background_path,
            video_path=item.source_path,
            output_dir=item.output_dir,
            vertices=vertices,
            master=settings,
            framing_rects=rects,
        )

    def _batch_emit_item(self, index, status, progress, message):
        self.event_queue.put(
            RenderEvent(
                "batch_item",
                progress,
                message,
                data={"index": index, "status": status.value},
            )
        )

    def _cancel_current_batch(self) -> None:
        if self.current_cancel_event:
            self.current_cancel_event.set()
            self.status_var.set("Cancelando video actual; el lote continuará…")

    def _cancel_entire_batch(self) -> None:
        if self.cancel_batch_event:
            self.cancel_batch_event.set()
        if self.current_cancel_event:
            self.current_cancel_event.set()
        self.status_var.set("Cancelando lote…")
