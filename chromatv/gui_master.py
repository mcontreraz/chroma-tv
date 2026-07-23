"""Master settings panel and individual render controls for ChromaTV."""

import threading
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk

from .gui_widgets import CollapsibleSection
from .models import MasterEditSettings, RenderEvent, RenderRequest, freeze_vertices
from .persistence import SettingsStore
from .renderer import RenderCancelled, Renderer, output_filename
from .geometry import validate_vertices

# Re-export for convenience (imported by gui.py)
__all__ = ["MasterPanelMixin"]


class MasterPanelMixin:
    """Mixin providing master-settings UI and individual render lifecycle.

    Expects the host class to own:
      - Master-editing Tk variables: mode_var, interval_var, sequence_var, seed_var,
        transition_var, transition_seconds_var, zoom_enabled_var, zoom_percent_var,
        video_behind_var, framing_padding_var, random_transitions_var,
        random_transition_pool_vars, transition_pool_widgets, transition_combo
      - ken_burns_enabled_var, ken_burns_zoom_start_var, ken_burns_zoom_end_var,
        ken_burns_seed_var
      - crt_scanlines_enabled_var, crt_scanlines_intensity_var, crt_glow_enabled_var,
        crt_glow_intensity_var, crt_curvature_enabled_var, crt_curvature_amount_var
      - fast_render_enabled_var
      - output_width_var, output_height_var
      - preview_master_button, stop_preview_button, individual_cancel
      - action_buttons: list
      - background, vertices, framing_rects, background_var, video_var, output_var
      - cancel_event: threading.Event
      - event_queue: queue.Queue
      - renderer: Renderer, settings_store: SettingsStore
      - Busy helpers: _set_busy, _stop_master_preview
      - Geometry helpers: _background_size, _output_size, _normalize_framing_rects
      - Overlay helpers: _overlay_settings
    """

    # ------------------------------------------------------------------
    # Panel construction
    # ------------------------------------------------------------------

    def _build_master_controls(self, parent) -> None:
        master = ttk.LabelFrame(parent, text="Opciones del máster", padding=8)
        master.pack(fill="x", pady=(0, 7))
        master.columnconfigure(1, weight=1)

        ttk.Label(master, text="Patrón:").grid(row=0, column=0, sticky="w", pady=2)
        self.mode_combo = ttk.Combobox(
            master, textvariable=self.mode_var,
            values=("Secuencial", "Personalizado", "Aleatorio"), state="readonly",
        )
        self.mode_combo.grid(row=0, column=1, sticky="ew", pady=2)
        self.mode_combo.bind("<<ComboboxSelected>>", lambda _event: self._master_effect_changed())

        ttk.Label(master, text="Secuencia:").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(master, textvariable=self.sequence_var).grid(row=1, column=1, sticky="ew", pady=2)
        ttk.Label(master, text="Semilla:").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Entry(master, textvariable=self.seed_var).grid(row=2, column=1, sticky="ew", pady=2)
        ttk.Label(master, text="Intervalo (s):").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Entry(master, textvariable=self.interval_var).grid(row=3, column=1, sticky="ew", pady=2)

        ttk.Label(master, text="Transición:").grid(row=4, column=0, sticky="w", pady=2)
        transition_frame = ttk.Frame(master)
        transition_frame.grid(row=4, column=1, sticky="ew", pady=2)
        self.transition_combo = ttk.Combobox(
            transition_frame,
            textvariable=self.transition_var,
            values=(
                "Corte directo", "Fundido cruzado", "Fundido a negro",
                "Barrido horizontal", "Deslizamiento", "Zoom cruzado", "Desenfoque cruzado",
            ),
            state="readonly",
        )
        self.transition_combo.pack(side="left", fill="x", expand=True)
        ttk.Label(transition_frame, text="Duración (s):").pack(side="left", padx=(8, 2))
        ttk.Entry(transition_frame, textvariable=self.transition_seconds_var, width=5).pack(side="left")
        random_frame = ttk.Frame(master)
        random_frame.grid(row=5, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Checkbutton(
            random_frame,
            text="Transiciones aleatorias",
            variable=self.random_transitions_var,
            command=self._toggle_random_transitions,
        ).pack(side="left")
        ttk.Label(random_frame, text="(selecciona pool abajo)").pack(side="left", padx=6)

        pool_frame = ttk.Frame(master)
        pool_frame.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self.transition_pool_widgets = {}
        for idx, (label, key) in enumerate(
            ("Fundido cruzado", "crossfade"), ("Fundido a negro", "fade_black"),
            ("Barrido horizontal", "wipe"), ("Deslizamiento", "slide"),
            ("Zoom cruzado", "zoom_cross"), ("Desenfoque cruzado", "blur_cross"),
        ):
            var = tk.BooleanVar(value=True)
            self.random_transition_pool_vars[key] = var
            cb = ttk.Checkbutton(pool_frame, text=label, variable=var)
            cb.grid(row=idx // 3, column=idx % 3, sticky="w", padx=2)
            self.transition_pool_widgets[key] = cb

        ttk.Label(master, text="Zoom (%):").grid(row=7, column=0, sticky="w", pady=2)
        zoom_frame = ttk.Frame(master)
        zoom_frame.grid(row=7, column=1, sticky="ew", pady=2)
        ttk.Checkbutton(
            zoom_frame, text="Zoom", variable=self.zoom_enabled_var, command=self._master_effect_changed,
        ).pack(side="left")
        ttk.Entry(zoom_frame, textvariable=self.zoom_percent_var, width=5).pack(side="left", padx=4)
        ttk.Checkbutton(
            master,
            text="Video detrás del vidrio/reflejos",
            variable=self.video_behind_var,
        ).grid(row=8, column=0, columnspan=2, sticky="w")

        ttk.Label(master, text="Margen por defecto %:").grid(row=9, column=0, sticky="w", pady=2)
        ttk.Entry(master, textvariable=self.framing_padding_var).grid(
            row=9, column=1, sticky="ew", pady=2
        )
        ttk.Button(
            master, text="Restablecer encuadre activo", command=self._reset_framing
        ).grid(row=10, column=0, columnspan=2, sticky="ew", pady=2)

        ttk.Label(master, text="Salida (ancho × alto):").grid(
            row=11, column=0, sticky="w", pady=(8, 2)
        )
        output_size_frame = ttk.Frame(master)
        output_size_frame.grid(row=11, column=1, sticky="ew", pady=(8, 2))
        output_width_entry = ttk.Entry(output_size_frame, textvariable=self.output_width_var, width=7)
        output_width_entry.pack(side="left", fill="x", expand=True)
        ttk.Label(output_size_frame, text="×").pack(side="left", padx=2)
        output_height_entry = ttk.Entry(output_size_frame, textvariable=self.output_height_var, width=7)
        output_height_entry.pack(side="left", fill="x", expand=True)
        output_width_entry.bind("<Return>", lambda _event: self._apply_output_size())
        output_width_entry.bind("<FocusOut>", lambda _event: self._apply_output_size())
        output_height_entry.bind("<Return>", lambda _event: self._apply_output_size())
        output_height_entry.bind("<FocusOut>", lambda _event: self._apply_output_size())
        ttk.Label(master, text="Ken Burns:").grid(
            row=12, column=0, sticky="w", pady=2
        )
        ken_burns_frame = ttk.Frame(master)
        ken_burns_frame.grid(row=12, column=1, sticky="ew", pady=2)
        ttk.Checkbutton(
            ken_burns_frame,
            text="Activar",
            variable=self.ken_burns_enabled_var,
            command=self._master_effect_changed,
        ).pack(side="left")
        ttk.Label(ken_burns_frame, text="Zoom:").pack(side="left", padx=(8, 2))
        ken_burns_start_entry = ttk.Entry(ken_burns_frame, textvariable=self.ken_burns_zoom_start_var, width=5)
        ken_burns_start_entry.pack(side="left")
        ttk.Label(ken_burns_frame, text="\u2192").pack(side="left", padx=2)
        ken_burns_end_entry = ttk.Entry(ken_burns_frame, textvariable=self.ken_burns_zoom_end_var, width=5)
        ken_burns_end_entry.pack(side="left")
        ttk.Label(ken_burns_frame, text="Semilla:").pack(side="left", padx=(8, 2))
        ken_burns_seed_entry = ttk.Entry(ken_burns_frame, textvariable=self.ken_burns_seed_var, width=6)
        ken_burns_seed_entry.pack(side="left")
        for entry in (ken_burns_start_entry, ken_burns_end_entry, ken_burns_seed_entry):
            entry.bind("<Return>", lambda _event: self._master_effect_changed())
            entry.bind("<FocusOut>", lambda _event: self._master_effect_changed())
        master.columnconfigure(1, weight=1)

        ttk.Checkbutton(
            master,
            text="Render rápido (VideoToolbox; fallback automático)",
            variable=self.fast_render_enabled_var,
        ).grid(row=13, column=0, columnspan=2, sticky="w", pady=(4, 0))

        preview_actions = ttk.Frame(master)
        preview_actions.grid(row=14, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.preview_master_button = ttk.Button(
            preview_actions, text="\u25b6 Previsualizar máster", command=self._start_master_preview
        )
        self.preview_master_button.pack(side="left", fill="x", expand=True)
        self.stop_preview_button = ttk.Button(
            preview_actions, text="\u25a0 Detener", command=self._stop_master_preview, state="disabled"
        )
        self.stop_preview_button.pack(side="left", padx=(5, 0))
        self.action_buttons.append(self.preview_master_button)

        crt = CollapsibleSection(parent, "Efectos CRT (solo videos)", expanded=False)
        crt.pack(fill="x", pady=(0, 7))
        ttk.Checkbutton(
            crt.content,
            text="Scanlines",
            variable=self.crt_scanlines_enabled_var,
            command=self._master_effect_changed,
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(crt.content, text="Intensidad:").grid(row=0, column=1, sticky="w", padx=(8, 2))
        crt_scanlines_entry = ttk.Entry(crt.content, textvariable=self.crt_scanlines_intensity_var, width=5)
        crt_scanlines_entry.grid(row=0, column=2, sticky="w")
        ttk.Checkbutton(
            crt.content,
            text="Brillo de fósforo",
            variable=self.crt_glow_enabled_var,
            command=self._master_effect_changed,
        ).grid(row=1, column=0, sticky="w")
        ttk.Label(crt.content, text="Intensidad:").grid(row=1, column=1, sticky="w", padx=(8, 2))
        crt_glow_entry = ttk.Entry(crt.content, textvariable=self.crt_glow_intensity_var, width=5)
        crt_glow_entry.grid(row=1, column=2, sticky="w")
        ttk.Checkbutton(
            crt.content,
            text="Curvatura CRT",
            variable=self.crt_curvature_enabled_var,
            command=self._master_effect_changed,
        ).grid(row=2, column=0, sticky="w")
        ttk.Label(crt.content, text="Cantidad:").grid(row=2, column=1, sticky="w", padx=(8, 2))
        crt_curvature_entry = ttk.Entry(crt.content, textvariable=self.crt_curvature_amount_var, width=5)
        crt_curvature_entry.grid(row=2, column=2, sticky="w")
        for entry in (crt_scanlines_entry, crt_glow_entry, crt_curvature_entry):
            entry.bind("<Return>", lambda _event: self._master_effect_changed())
            entry.bind("<FocusOut>", lambda _event: self._master_effect_changed())

        render_frame = ttk.Frame(parent)
        render_frame.pack(fill="x")
        self.individual_render_button = ttk.Button(
            render_frame, text="Renderizar máster", command=self._start_individual
        )
        self.individual_render_button.pack(side="left", fill="x", expand=True)
        self.action_buttons.append(self.individual_render_button)
        self.individual_cancel = ttk.Button(
            render_frame, text="Cancelar", command=self._cancel_individual, state="disabled"
        )
        self.individual_cancel.pack(side="left", padx=5)

    # ------------------------------------------------------------------
    # Settings assembly and validation
    # ------------------------------------------------------------------

    def _apply_output_size(self) -> None:
        """Normalize output size entries and recompute framing if aspect changes."""
        try:
            width = max(2, int(self.output_width_var.get()))
            height = max(2, int(self.output_height_var.get()))
        except (ValueError, tk.TclError):
            return
        width -= width % 2
        height -= height % 2
        self.output_width_var.set(str(width))
        self.output_height_var.set(str(height))
        if self.background is None or self.vertices is None:
            return
        if self.framing_rects is None:
            self._init_framing_rects()
            return
        try:
            self.framing_rects = self._normalize_framing_rects(self.framing_rects)
        except ValueError:
            self._init_framing_rects()
        self._refresh_preview()

    def _master_settings(self) -> MasterEditSettings:
        from .gui_constants import MODE_LABELS, TRANSITION_LABELS

        try:
            sequence = tuple(int(value.strip()) for value in self.sequence_var.get().split(",") if value.strip())
            settings = MasterEditSettings(
                mode=MODE_LABELS[self.mode_var.get()],
                interval_seconds=float(self.interval_var.get()),
                custom_sequence=sequence,
                seed=int(self.seed_var.get()),
                transition=TRANSITION_LABELS[self.transition_var.get()],
                transition_seconds=float(self.transition_seconds_var.get()),
                zoom_enabled=self.zoom_enabled_var.get(),
                zoom_percent=float(self.zoom_percent_var.get()),
                video_behind_screen=self.video_behind_var.get(),
                framing_padding_percent=float(self.framing_padding_var.get()),
                random_transitions=self.random_transitions_var.get(),
                random_transition_pool=self._random_transition_pool(),
                output_size=(
                    int(self.output_width_var.get()) - int(self.output_width_var.get()) % 2,
                    int(self.output_height_var.get()) - int(self.output_height_var.get()) % 2,
                ),
                ken_burns_enabled=self.ken_burns_enabled_var.get(),
                ken_burns_zoom_start=float(self.ken_burns_zoom_start_var.get()),
                ken_burns_zoom_end=float(self.ken_burns_zoom_end_var.get()),
                ken_burns_seed=int(self.ken_burns_seed_var.get()),
                crt_scanlines_enabled=self.crt_scanlines_enabled_var.get(),
                crt_scanlines_intensity=float(self.crt_scanlines_intensity_var.get()),
                crt_glow_enabled=self.crt_glow_enabled_var.get(),
                crt_glow_intensity=float(self.crt_glow_intensity_var.get()),
                crt_curvature_enabled=self.crt_curvature_enabled_var.get(),
                crt_curvature_amount=float(self.crt_curvature_amount_var.get()),
                fast_render_enabled=self.fast_render_enabled_var.get(),
                overlays=self._overlay_settings(),
            )
            settings.validate()
            if self.vertices is not None and settings.mode == "custom" and any(
                camera > len(self.vertices) for camera in settings.custom_sequence
            ):
                raise ValueError("La secuencia referencia una pantalla inexistente.")
            return settings
        except (ValueError, KeyError) as exc:
            raise ValueError("Revisa las opciones del máster: %s" % exc)

    def _validated_request(self, video_path: str, output_dir: str) -> RenderRequest:
        if self.background is None or self.vertices is None or not self.background_var.get():
            raise ValueError("Carga un fondo y una calibración válida.")
        if not video_path:
            raise ValueError("Selecciona un video.")
        if not output_dir:
            raise ValueError("Selecciona una carpeta de salida.")
        validate_vertices(self.vertices, self._background_size())
        rects = self._normalize_framing_rects(self.framing_rects or ())
        self.framing_rects = rects
        return RenderRequest(
            background_path=self.background_var.get(),
            video_path=video_path,
            output_dir=output_dir,
            vertices=freeze_vertices(self.vertices),
            master=self._master_settings(),
            framing_rects=rects,
        )

    # ------------------------------------------------------------------
    # Individual render lifecycle
    # ------------------------------------------------------------------

    def _start_individual(self) -> None:
        try:
            self._stop_master_preview()
            request = self._validated_request(self.video_var.get(), self.output_var.get())
            filename = output_filename(request.video_path)
            conflicts = [filename] if (Path(request.output_dir) / filename).exists() else []
            if conflicts and not messagebox.askyesno(
                "Reemplazar salidas",
                "Ya existen %s. ¿Reemplazarlas al completar el render?" % ", ".join(conflicts),
            ):
                return
            self.settings_store.save(request.master)
        except Exception as exc:
            messagebox.showerror("No se puede iniciar", str(exc))
            return
        self.cancel_event = threading.Event()
        self._set_busy("individual")

        def worker():
            try:
                self.renderer.run(request, self.cancel_event, self.event_queue.put)
            except RenderCancelled as exc:
                self.event_queue.put(RenderEvent("cancelled", message=str(exc)))
            except Exception as exc:
                self.event_queue.put(RenderEvent("failed", message=str(exc)))

        threading.Thread(target=worker, daemon=True, name="chromatv-render").start()

    def _cancel_individual(self) -> None:
        if self.cancel_event:
            self.cancel_event.set()
            self.status_var.set("Cancelando render…")
