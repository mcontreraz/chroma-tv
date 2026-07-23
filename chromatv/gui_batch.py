"""Batch processing panel: multi-video queue, progress, and cancellation for ChromaTV."""

import threading
from dataclasses import replace
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, filedialog, ttk

from .models import BatchItem, BatchStatus, RenderEvent, RenderRequest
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

        columns = ("file", "frames", "status", "progress", "message")
        self.batch_tree = ttk.Treeview(parent, columns=columns, show="headings", selectmode="extended")
        headings = {
            "file": "Video",
            "frames": "Frames",
            "status": "Estado",
            "progress": "Progreso",
            "message": "Detalle",
        }
        widths = {"file": 420, "frames": 90, "status": 110, "progress": 90, "message": 420}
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
        ttk.Label(
            controls,
            text="El lote usa el fondo, el perfil y las opciones de máster actuales.",
        ).pack(side="right")

    # ------------------------------------------------------------------
    # Queue management
    # ------------------------------------------------------------------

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
        if not self.batch_items:
            messagebox.showinfo("Lote", "Agrega al menos un video.")
            return
        try:
            self._stop_master_preview()
            settings = self._master_settings()
            first_request = self._validated_request(
                self.batch_items[0].source_path, self.output_var.get()
            )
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
            if (Path(item.output_dir) / output_filename(item.source_path)).exists()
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
        base_request = replace(first_request, master=settings)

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
                self._batch_emit_item(index, BatchStatus.PROCESSING, 0, "")
                request = replace(
                    base_request,
                    video_path=item.source_path,
                    output_dir=item.output_dir,
                )

                def emit(event, item_index=index, completed=finished_weight, weight=weights[index]):
                    if event.kind == "progress" and event.progress is not None:
                        global_value = (completed + weight * event.progress / 100.0) * 100.0 / total_weight
                        self.event_queue.put(
                            RenderEvent("batch_progress", global_value, data={"index": item_index, "item_progress": event.progress})
                        )
                    elif event.kind == "status":
                        self.event_queue.put(RenderEvent("status", message="%s: %s" % (Path(item.source_path).name, event.message)))

                try:
                    self.renderer.run(request, current_cancel, emit)
                    self._batch_emit_item(
                        index,
                        BatchStatus.COMPLETED,
                        100,
                        "%s creado." % output_filename(item.source_path),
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
