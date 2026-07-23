"""Tkinter interface for calibration, individual rendering and batch work."""

import json
import queue
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .geometry import (
    FrameCompositor,
    camera_views,
    compose_frame,
    default_framing_rects,
    default_vertices,
    detect_chroma_screens,
    fit_rect_to_aspect,
    normalize_rect,
    point_in_polygon,
    replace_point,
    resize_rect_by_bottom_edge,
    resize_rect_keep_aspect,
    rotate_polygon,
    scale_polygon,
    translate_polygon,
    translate_rect,
    validate_framing_rects,
    validate_vertices,
)
from .crt_effects import apply_crt_effects
from .models import (
    ALL_TRANSITIONS,
    BatchItem,
    BatchStatus,
    CalibrationProfile,
    FramingRect,
    LogoOverlay,
    MarqueeOverlay,
    MasterEditSettings,
    OverlaySettings,
    OVERLAY_ANCHORS,
    RenderEvent,
    RenderRequest,
    TextOverlay,
    Vertices,
    freeze_vertices,
)
from .persistence import CalibrationStore, SettingsStore
from .overlays import OverlayCompositor, compose_marquee
from .renderer import (
    MasterDirector,
    RenderCancelled,
    Renderer,
    allocate_batch_destinations,
    compose_master_output,
    output_filename,
    video_frame_count,
)


MODE_LABELS = {
    "Secuencial": "sequential",
    "Personalizado": "custom",
    "Aleatorio": "random",
}
MODE_NAMES = {value: key for key, value in MODE_LABELS.items()}
TRANSITION_LABELS = {
    "Corte directo": "cut",
    "Fundido cruzado": "crossfade",
    "Fundido a negro": "fade_black",
    "Barrido horizontal": "wipe",
    "Deslizamiento": "slide",
    "Zoom cruzado": "zoom_cross",
    "Desenfoque cruzado": "blur_cross",
}
TRANSITION_NAMES = {value: key for key, value in TRANSITION_LABELS.items()}
POINT_NAMES = ("TL", "TR", "BR", "BL")


class CollapsibleSection(ttk.Frame):
    """A dropdown/accordion section: a header button toggles a content frame.

    The content frame is created lazily and packed/unpacked on toggle.
    Use ``section.content`` as the parent for your widgets.
    """

    def __init__(self, parent, title: str, expanded: bool = True, **kwargs):
        super().__init__(parent, **kwargs)
        self._expanded = expanded
        self.header = ttk.Button(
            self, text=("%s  %s" % ("\u25BE" if expanded else "\u25B8", title)),
            command=self.toggle,
            style="Collapsible.TButton",
        )
        self.header.pack(fill="x")
        self.content = ttk.Frame(self, padding=8)
        if expanded:
            self.content.pack(fill="x")

    def toggle(self) -> None:
        self._expanded = not self._expanded
        arrow = "\u25BE" if self._expanded else "\u25B8"
        title = self.header.cget("text").split("  ", 1)[-1]
        self.header.configure(text="%s  %s" % (arrow, title))
        if self._expanded:
            self.content.pack(fill="x")
        else:
            self.content.pack_forget()


class ChromaTVApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("ChromaTV — Editor Multicámara CRT")
        self.root.geometry("1440x900")
        self.root.minsize(1080, 700)

        base = Path.cwd()
        self.profile_store = CalibrationStore(base / "config_vertices.json")
        self.settings_store = SettingsStore(base / "app_settings.json")
        self.renderer = Renderer()
        self.event_queue = queue.Queue()  # type: queue.Queue[RenderEvent]

        self.profiles: List[CalibrationProfile] = []
        self.active_profile_id: Optional[str] = None
        self.vertices: Optional[Vertices] = None
        self.framing_rects: Optional[Tuple[FramingRect, ...]] = None
        self.background: Optional[np.ndarray] = None
        self.preview_frame: Optional[np.ndarray] = None
        self.preview_photo = None
        self.master_preview_image: Optional[np.ndarray] = None
        self.master_preview_job = None
        self.master_preview_stop_event: Optional[threading.Event] = None
        self.master_preview_thread = None
        self.master_preview_generation = 0
        self.preview_frame_queue = queue.Queue(maxsize=2)
        self.master_preview_running = False
        self.master_preview_index = 0
        self.master_preview_fps = 30.0
        self.canvas_transform = (1.0, 0.0, 0.0)
        self.dirty = False
        self.busy_mode: Optional[str] = None
        self.cancel_event: Optional[threading.Event] = None
        self.cancel_batch_event: Optional[threading.Event] = None
        self.current_cancel_event: Optional[threading.Event] = None
        self.drag_mode: Optional[str] = None
        self.drag_point = -1
        self.drag_start = (0.0, 0.0)
        self.drag_vertices: Optional[Vertices] = None
        self.drag_rect_corner = -1
        self.drag_rect_start: Optional[FramingRect] = None
        self.drag_marquee_start: Optional[MarqueeOverlay] = None
        self.framing_rect_hit = 10
        self.edit_mode = "vertices"
        self.batch_items: List[BatchItem] = []
        self.action_buttons: List[ttk.Button] = []
        self.locked_widget_states = {}
        self.legacy_profiles_pending = False

        self.background_var = tk.StringVar()
        self.video_var = tk.StringVar()
        self.output_var = tk.StringVar(value=str(base / "renders"))
        self.profile_var = tk.StringVar()
        self.screen_count_var = tk.IntVar(value=4)
        self.detect_chroma_var = tk.BooleanVar(value=True)
        self.screen_var = tk.IntVar(value=1)
        self.status_var = tk.StringVar(value="Listo. Carga un fondo y un video.")
        self.global_progress = tk.DoubleVar(value=0)

        try:
            settings = self.settings_store.load()
        except Exception:
            settings = MasterEditSettings()
        self.mode_var = tk.StringVar(value=MODE_NAMES.get(settings.mode, "Secuencial"))
        self.interval_var = tk.StringVar(value=str(settings.interval_seconds))
        self.sequence_var = tk.StringVar(value=",".join(str(v) for v in settings.custom_sequence))
        self.seed_var = tk.StringVar(value=str(settings.seed))
        self.transition_var = tk.StringVar(
            value=TRANSITION_NAMES.get(settings.transition, "Corte directo")
        )
        self.random_transitions_var = tk.BooleanVar(value=settings.random_transitions)
        self.random_transition_pool_vars: Dict[str, tk.BooleanVar] = {}
        for name in ALL_TRANSITIONS:
            self.random_transition_pool_vars[name] = tk.BooleanVar(
                value=name in settings.random_transition_pool
            )
        self.transition_seconds_var = tk.StringVar(value=str(settings.transition_seconds))
        self.zoom_enabled_var = tk.BooleanVar(value=settings.zoom_enabled)
        self.zoom_percent_var = tk.StringVar(value=str(settings.zoom_percent))
        self.video_behind_var = tk.BooleanVar(value=settings.video_behind_screen)
        self.framing_padding_var = tk.StringVar(
            value=str(settings.framing_padding_percent)
        )
        self.output_width_var = tk.StringVar(value=str(settings.output_size[0]))
        self.output_height_var = tk.StringVar(value=str(settings.output_size[1]))
        self.ken_burns_enabled_var = tk.BooleanVar(value=settings.ken_burns_enabled)
        self.ken_burns_zoom_start_var = tk.StringVar(value=str(settings.ken_burns_zoom_start))
        self.ken_burns_zoom_end_var = tk.StringVar(value=str(settings.ken_burns_zoom_end))
        self.ken_burns_seed_var = tk.StringVar(value=str(settings.ken_burns_seed))
        self.crt_scanlines_enabled_var = tk.BooleanVar(value=settings.crt_scanlines_enabled)
        self.crt_scanlines_intensity_var = tk.StringVar(value=str(settings.crt_scanlines_intensity))
        self.crt_glow_enabled_var = tk.BooleanVar(value=settings.crt_glow_enabled)
        self.crt_glow_intensity_var = tk.StringVar(value=str(settings.crt_glow_intensity))
        self.crt_curvature_enabled_var = tk.BooleanVar(value=settings.crt_curvature_enabled)
        self.crt_curvature_amount_var = tk.StringVar(value=str(settings.crt_curvature_amount))
        self.fast_render_enabled_var = tk.BooleanVar(value=settings.fast_render_enabled)
        self.overlay_text_items: List[TextOverlay] = list(settings.overlays.text_items)
        self.overlay_logo_var = tk.StringVar(value=settings.overlays.logo.path if settings.overlays.logo else "")
        self.overlay_logo_anchor_var = tk.StringVar(
            value=settings.overlays.logo.anchor if settings.overlays.logo else "BR"
        )
        self.overlay_logo_scale_var = tk.StringVar(
            value=str(settings.overlays.logo.scale_percent if settings.overlays.logo else 100)
        )
        self.overlay_logo_opacity_var = tk.StringVar(
            value=str(int((settings.overlays.logo.opacity if settings.overlays.logo else 1.0) * 100))
        )
        self.overlay_logo_padding_var = tk.StringVar(
            value=str(settings.overlays.logo.padding if settings.overlays.logo else 10)
        )
        marquee = settings.overlays.marquee
        self.overlay_marquee_var = tk.StringVar(value=marquee.path if marquee else "")
        self.overlay_marquee_x_var = tk.StringVar(value=str((marquee.x if marquee else 0.05) * 100))
        self.overlay_marquee_y_var = tk.StringVar(value=str((marquee.y if marquee else 0.05) * 100))
        self.overlay_marquee_w_var = tk.StringVar(value=str((marquee.width if marquee else 0.9) * 100))
        self.overlay_marquee_h_var = tk.StringVar(value=str((marquee.height if marquee else 0.9) * 100))

        self.vertex_vars = [
            (tk.StringVar(value="0"), tk.StringVar(value="0")) for _ in range(4)
        ]
        self.dx_var = tk.StringVar(value="0")
        self.dy_var = tk.StringVar(value="0")
        self.scale_var = tk.StringVar(value="100")
        self.angle_var = tk.StringVar(value="0")

        self._build_ui()
        self._load_profile_index()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(80, self._poll_events)

    # ---------- construction ----------

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)

        files = ttk.LabelFrame(outer, text="Archivos", padding=8)
        files.pack(fill="x")
        files.columnconfigure(1, weight=1)
        self._file_row(files, 0, "Fondo", self.background_var, self._browse_background)
        self._file_row(files, 1, "Video", self.video_var, self._browse_video)
        self._file_row(files, 2, "Salida", self.output_var, self._browse_output, directory=True)
        detection = ttk.Frame(files)
        detection.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(5, 0))
        ttk.Checkbutton(
            detection,
            text="Detectar pantallas chroma al cargar",
            variable=self.detect_chroma_var,
        ).pack(side="left")
        ttk.Label(detection, text="Nº pantallas:").pack(side="left", padx=(18, 5))
        self.screen_count_combo = ttk.Combobox(
            detection,
            textvariable=self.screen_count_var,
            values=tuple(range(1, 13)),
            state="readonly",
            width=4,
        )
        self.screen_count_combo.pack(side="left")
        self.screen_count_combo.bind(
            "<<ComboboxSelected>>", lambda _event: self._screen_count_changed()
        )
        detect_button = ttk.Button(
            detection, text="Detectar ahora", command=self._detect_chroma_now
        )
        detect_button.pack(side="left", padx=8)
        self.action_buttons.append(detect_button)

        notebook = ttk.Notebook(outer)
        notebook.pack(fill="both", expand=True, pady=(10, 8))
        self.notebook = notebook
        editor_tab = ttk.Frame(notebook, padding=6)
        self.editor_tab = editor_tab
        batch_tab = ttk.Frame(notebook, padding=6)
        overlays_tab = ttk.Frame(notebook, padding=6)
        notebook.add(editor_tab, text="Editor y render individual")
        notebook.add(batch_tab, text="Procesamiento por lote")
        notebook.add(overlays_tab, text="Overlays")
        self._build_editor(editor_tab)
        self._build_batch(batch_tab)
        self._build_overlays(overlays_tab)

        footer = ttk.Frame(outer)
        footer.pack(fill="x")
        ttk.Label(footer, textvariable=self.status_var).pack(side="left", fill="x", expand=True)
        ttk.Progressbar(
            footer, maximum=100, variable=self.global_progress, length=320
        ).pack(side="right")

    def _file_row(self, parent, row, label, variable, command, directory=False):
        ttk.Label(parent, text=label + ":", width=9).grid(row=row, column=0, sticky="w", pady=2)
        ttk.Entry(parent, textvariable=variable, state="readonly").grid(
            row=row, column=1, sticky="ew", padx=5, pady=2
        )
        button = ttk.Button(parent, text="Elegir carpeta" if directory else "Examinar", command=command)
        button.grid(row=row, column=2, pady=2)
        self.action_buttons.append(button)

    def _build_editor(self, parent) -> None:
        pane = ttk.Panedwindow(parent, orient="horizontal")
        pane.pack(fill="both", expand=True)
        canvas_frame = ttk.LabelFrame(pane, text="Vista previa", padding=4)
        control_host = ttk.Frame(pane, width=400)
        pane.add(canvas_frame, weight=4)
        pane.add(control_host, weight=1)

        control_canvas = tk.Canvas(control_host, highlightthickness=0, width=380)
        control_scrollbar = ttk.Scrollbar(
            control_host, orient="vertical", command=control_canvas.yview
        )
        control_canvas.configure(yscrollcommand=control_scrollbar.set)
        control_canvas.pack(side="left", fill="both", expand=True)
        control_scrollbar.pack(side="right", fill="y")
        control_frame = ttk.Frame(control_canvas)
        control_window = control_canvas.create_window(
            (0, 0), window=control_frame, anchor="nw"
        )
        control_frame.bind(
            "<Configure>",
            lambda _event: control_canvas.configure(scrollregion=control_canvas.bbox("all")),
        )
        control_canvas.bind(
            "<Configure>",
            lambda event: control_canvas.itemconfigure(control_window, width=event.width),
        )
        def scroll_controls(event):
            direction = -1 if event.delta > 0 else 1
            control_canvas.yview_scroll(direction * 3, "units")

        control_host.bind(
            "<Enter>", lambda _event: self.root.bind_all("<MouseWheel>", scroll_controls)
        )
        control_host.bind(
            "<Leave>", lambda _event: self.root.unbind_all("<MouseWheel>")
        )

        self.canvas = tk.Canvas(canvas_frame, background="#151515", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self._refresh_preview())
        self.canvas.bind("<ButtonPress-1>", self._canvas_press)
        self.canvas.bind("<B1-Motion>", self._canvas_motion)
        self.canvas.bind("<ButtonRelease-1>", self._canvas_release)
        self.canvas.bind("<Key-v>", lambda _event: self._set_edit_mode("vertices"))
        self.canvas.bind("<Key-V>", lambda _event: self._set_edit_mode("vertices"))
        self.canvas.bind("<Key-f>", lambda _event: self._set_edit_mode("framing"))
        self.canvas.bind("<Key-F>", lambda _event: self._set_edit_mode("framing"))
        self.canvas.bind("<Key-m>", lambda _event: self._set_edit_mode("marquee"))
        self.canvas.bind("<Key-M>", lambda _event: self._set_edit_mode("marquee"))
        self.canvas.bind("<FocusIn>", lambda _event: self._refresh_preview())
        self.canvas.bind("<ButtonPress-1>", self._canvas_focus, add="+")

        profiles = CollapsibleSection(control_frame, "Perfiles", expanded=True)
        profiles.pack(fill="x", pady=(0, 7))
        self.profile_combo = ttk.Combobox(profiles.content, textvariable=self.profile_var, state="readonly")
        self.profile_combo.pack(fill="x", pady=(0, 5))
        profile_buttons = ttk.Frame(profiles.content)
        profile_buttons.pack(fill="x")
        for text, command in (
            ("Nuevo", self._new_profile),
            ("Cargar", self._load_selected_profile),
            ("Guardar", self._save_profile),
            ("Guardar como", self._save_profile_as),
            ("Eliminar", self._delete_profile),
        ):
            button = ttk.Button(profile_buttons, text=text, command=command)
            button.pack(side="left", padx=2, pady=2)
            self.action_buttons.append(button)

        geometry = CollapsibleSection(control_frame, "Geometría", expanded=True)
        geometry.pack(fill="x", pady=(0, 7))
        screen_row = ttk.Frame(geometry.content)
        screen_row.pack(fill="x", pady=(0, 5))
        ttk.Label(screen_row, text="Pantalla activa:").pack(side="left")
        self.screen_combo = ttk.Combobox(
            screen_row, textvariable=self.screen_var, values=(1, 2, 3, 4), state="readonly", width=5
        )
        self.screen_combo.pack(side="left", padx=6)
        self.screen_combo.bind("<<ComboboxSelected>>", lambda _event: self._screen_changed())

        coords = ttk.Frame(geometry.content)
        coords.pack(fill="x")
        ttk.Label(coords, text="Punto").grid(row=0, column=0)
        ttk.Label(coords, text="X").grid(row=0, column=1)
        ttk.Label(coords, text="Y").grid(row=0, column=2)
        for index, (x_var, y_var) in enumerate(self.vertex_vars, 1):
            ttk.Label(coords, text=POINT_NAMES[index - 1]).grid(row=index, column=0, sticky="w")
            ttk.Entry(coords, textvariable=x_var, width=10).grid(row=index, column=1, padx=2, pady=1)
            ttk.Entry(coords, textvariable=y_var, width=10).grid(row=index, column=2, padx=2, pady=1)
        apply_coords = ttk.Button(coords, text="Aplicar coordenadas", command=self._apply_coordinates)
        apply_coords.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(5, 2))
        self.action_buttons.append(apply_coords)

        transforms = ttk.Frame(geometry.content)
        transforms.pack(fill="x", pady=(7, 0))
        self._transform_row(transforms, 0, "Mover X/Y", self.dx_var, self.dy_var, self._apply_move)
        self._single_transform_row(transforms, 1, "Escala %", self.scale_var, self._apply_scale)
        self._single_transform_row(transforms, 2, "Rotación °", self.angle_var, self._apply_rotation)
        reset = ttk.Button(transforms, text="Restaurar pantalla", command=self._reset_screen)
        reset.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(5, 0))
        self.action_buttons.append(reset)
        framing_reset = ttk.Button(
            geometry.content, text="Restablecer encuadre activo", command=self._reset_framing
        )
        framing_reset.pack(fill="x", pady=(5, 0))
        self.action_buttons.append(framing_reset)

        master = ttk.LabelFrame(control_frame, text="Máster multicámara", padding=8)
        master.pack(fill="x", pady=(0, 7))
        ttk.Label(master, text="Modo:").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(
            master,
            textvariable=self.mode_var,
            values=tuple(MODE_LABELS),
            state="readonly",
            width=17,
        ).grid(row=0, column=1, sticky="ew", pady=2)
        ttk.Label(master, text="Intervalo (s):").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(master, textvariable=self.interval_var).grid(row=1, column=1, sticky="ew", pady=2)
        ttk.Label(master, text="Secuencia:").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Entry(master, textvariable=self.sequence_var).grid(row=2, column=1, sticky="ew", pady=2)
        ttk.Label(master, text="Semilla:").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Entry(master, textvariable=self.seed_var).grid(row=3, column=1, sticky="ew", pady=2)
        ttk.Label(master, text="Transición:").grid(row=4, column=0, sticky="w", pady=2)
        self.transition_combo = ttk.Combobox(
            master,
            textvariable=self.transition_var,
            values=tuple(TRANSITION_LABELS),
            state="readonly",
            width=17,
        )
        self.transition_combo.grid(row=4, column=1, sticky="ew", pady=2)
        ttk.Label(master, text="Duración (s):").grid(row=5, column=0, sticky="w", pady=2)
        ttk.Entry(master, textvariable=self.transition_seconds_var).grid(
            row=5, column=1, sticky="ew", pady=2
        )
        random_check = ttk.Checkbutton(
            master,
            text="Transiciones aleatorias",
            variable=self.random_transitions_var,
            command=self._toggle_random_transitions,
        )
        random_check.grid(row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))
        pool_frame = ttk.Frame(master)
        pool_frame.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(2, 4))
        ttk.Label(pool_frame, text="Sortear:").pack(side="left")
        self.transition_pool_widgets: Dict[str, ttk.Widget] = {}
        for name in ALL_TRANSITIONS:
            check = ttk.Checkbutton(
                pool_frame,
                text=TRANSITION_NAMES.get(name, name),
                variable=self.random_transition_pool_vars[name],
            )
            check.pack(side="left", padx=(4, 0), fill="x")
            self.transition_pool_widgets[name] = check
        self._toggle_random_transitions()
        ttk.Checkbutton(master, text="Zoom progresivo", variable=self.zoom_enabled_var).grid(
            row=8, column=0, sticky="w", pady=2
        )
        ttk.Entry(master, textvariable=self.zoom_percent_var, width=8).grid(
            row=8, column=1, sticky="ew", pady=2
        )
        ttk.Checkbutton(
            master,
            text="Video detrás del vidrio/reflejos",
            variable=self.video_behind_var,
        ).grid(row=9, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Label(master, text="Margen por defecto %:").grid(
            row=10, column=0, sticky="w", pady=2
        )
        framing_entry = ttk.Entry(master, textvariable=self.framing_padding_var)
        framing_entry.grid(row=10, column=1, sticky="ew", pady=2)
        framing_entry.bind("<Return>", lambda _event: self._refresh_preview())
        framing_entry.bind("<FocusOut>", lambda _event: self._refresh_preview())
        ttk.Label(master, text="Resolución salida:").grid(
            row=11, column=0, sticky="w", pady=2
        )
        output_size_frame = ttk.Frame(master)
        output_size_frame.grid(row=11, column=1, sticky="ew", pady=2)
        output_width_entry = ttk.Entry(output_size_frame, textvariable=self.output_width_var, width=7)
        output_width_entry.pack(side="left", fill="x", expand=True)
        ttk.Label(output_size_frame, text="x").pack(side="left", padx=(4, 4))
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
        ttk.Label(ken_burns_frame, text="→").pack(side="left", padx=2)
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
            preview_actions, text="▶ Previsualizar máster", command=self._start_master_preview
        )
        self.preview_master_button.pack(side="left", fill="x", expand=True)
        self.stop_preview_button = ttk.Button(
            preview_actions, text="■ Detener", command=self._stop_master_preview, state="disabled"
        )
        self.stop_preview_button.pack(side="left", padx=(5, 0))
        self.action_buttons.append(self.preview_master_button)

        crt = CollapsibleSection(control_frame, "Efectos CRT (solo videos)", expanded=False)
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
            text="Glow / phosphor",
            variable=self.crt_glow_enabled_var,
            command=self._master_effect_changed,
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(crt.content, text="Intensidad:").grid(row=1, column=1, sticky="w", padx=(8, 2), pady=(4, 0))
        crt_glow_entry = ttk.Entry(crt.content, textvariable=self.crt_glow_intensity_var, width=5)
        crt_glow_entry.grid(row=1, column=2, sticky="w", pady=(4, 0))
        ttk.Checkbutton(
            crt.content,
            text="Curvatura",
            variable=self.crt_curvature_enabled_var,
            command=self._master_effect_changed,
        ).grid(row=2, column=0, sticky="w", pady=(4, 0))
        ttk.Label(crt.content, text="Cantidad:").grid(row=2, column=1, sticky="w", padx=(8, 2), pady=(4, 0))
        crt_curvature_entry = ttk.Entry(crt.content, textvariable=self.crt_curvature_amount_var, width=5)
        crt_curvature_entry.grid(row=2, column=2, sticky="w", pady=(4, 0))
        for entry in (crt_scanlines_entry, crt_glow_entry, crt_curvature_entry):
            entry.bind("<Return>", lambda _event: self._master_effect_changed())
            entry.bind("<FocusOut>", lambda _event: self._master_effect_changed())

        actions = ttk.Frame(control_frame)
        actions.pack(fill="x")
        render = ttk.Button(
            actions, text="Generar con nombre del video", command=self._start_individual
        )
        render.pack(side="left", fill="x", expand=True)
        self.individual_cancel = ttk.Button(
            actions, text="Cancelar", command=self._cancel_individual, state="disabled"
        )
        self.individual_cancel.pack(side="left", padx=(5, 0))
        self.action_buttons.append(render)

    def _transform_row(self, parent, row, label, first, second, command):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w")
        ttk.Entry(parent, textvariable=first, width=7).grid(row=row, column=1, padx=2)
        ttk.Entry(parent, textvariable=second, width=7).grid(row=row, column=2, padx=2)
        button = ttk.Button(parent, text="Aplicar", command=command)
        button.grid(row=row, column=3, padx=(3, 0), pady=2)
        self.action_buttons.append(button)

    def _single_transform_row(self, parent, row, label, variable, command):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w")
        ttk.Entry(parent, textvariable=variable, width=7).grid(row=row, column=1, padx=2)
        button = ttk.Button(parent, text="Aplicar", command=command)
        button.grid(row=row, column=2, columnspan=2, sticky="ew", padx=(3, 0), pady=2)
        self.action_buttons.append(button)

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

    def _build_overlays(self, parent) -> None:
        text_frame = ttk.LabelFrame(parent, text="Textos (comentarios / títulos)", padding=8)
        text_frame.pack(fill="both", expand=True, pady=(0, 6))
        toolbar = ttk.Frame(text_frame)
        toolbar.pack(fill="x", pady=(0, 4))
        ttk.Button(toolbar, text="Agregar texto", command=self._overlay_add_text).pack(side="left")
        ttk.Button(toolbar, text="Quitar seleccionado", command=self._overlay_remove_text).pack(side="left", padx=5)
        cols = ("text", "anchor", "font", "start", "end")
        self.overlay_tree = ttk.Treeview(text_frame, columns=cols, show="headings", height=6)
        for name, label, width in (
            ("text", "Texto", 300), ("anchor", "Anclaje", 70),
            ("font", "Tamaño", 60), ("start", "Inicio (s)", 70), ("end", "Fin (s)", 70),
        ):
            self.overlay_tree.heading(name, text=label)
            self.overlay_tree.column(name, width=width, anchor="w")
        self.overlay_tree.pack(fill="both", expand=True)
        self.overlay_tree.bind("<<TreeviewSelect>>", lambda _e: self._overlay_load_text_fields())

        editor = ttk.Frame(text_frame)
        editor.pack(fill="x", pady=(6, 0))
        self.overlay_text_var = tk.StringVar()
        self.overlay_anchor_var = tk.StringVar(value="BL")
        self.overlay_font_var = tk.StringVar(value="1.0")
        self.overlay_start_var = tk.StringVar(value="0")
        self.overlay_end_var = tk.StringVar(value="0")
        ttk.Label(editor, text="Texto:").grid(row=0, column=0, sticky="w")
        ttk.Entry(editor, textvariable=self.overlay_text_var, width=40).grid(row=0, column=1, columnspan=4, sticky="ew", padx=2)
        ttk.Label(editor, text="Anclaje:").grid(row=1, column=0, sticky="w")
        ttk.Combobox(editor, textvariable=self.overlay_anchor_var, values=OVERLAY_ANCHORS, state="readonly", width=5).grid(row=1, column=1, padx=2)
        ttk.Label(editor, text="Tamaño:").grid(row=1, column=2, sticky="w")
        ttk.Entry(editor, textvariable=self.overlay_font_var, width=6).grid(row=1, column=3, padx=2)
        ttk.Label(editor, text="Inicio:").grid(row=2, column=0, sticky="w")
        ttk.Entry(editor, textvariable=self.overlay_start_var, width=6).grid(row=2, column=1, padx=2)
        ttk.Label(editor, text="Fin:").grid(row=2, column=2, sticky="w")
        ttk.Entry(editor, textvariable=self.overlay_end_var, width=6).grid(row=2, column=3, padx=2)
        ttk.Button(editor, text="Guardar ítem", command=self._overlay_save_text).grid(row=2, column=4, padx=5)
        editor.columnconfigure(1, weight=1)

        logo_frame = ttk.LabelFrame(parent, text="Logo / Suscripción", padding=8)
        logo_frame.pack(fill="x")
        ttk.Label(logo_frame, text="Archivo:").grid(row=0, column=0, sticky="w")
        ttk.Entry(logo_frame, textvariable=self.overlay_logo_var, state="readonly").grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(logo_frame, text="Examinar", command=self._overlay_browse_logo).grid(row=0, column=2)
        ttk.Button(logo_frame, text="Quitar", command=self._overlay_remove_logo).grid(row=0, column=3, padx=4)
        ttk.Label(logo_frame, text="Anclaje:").grid(row=1, column=0, sticky="w")
        ttk.Combobox(logo_frame, textvariable=self.overlay_logo_anchor_var, values=OVERLAY_ANCHORS, state="readonly", width=5).grid(row=1, column=1, sticky="w")
        ttk.Label(logo_frame, text="Escala %:").grid(row=1, column=2, sticky="w")
        ttk.Entry(logo_frame, textvariable=self.overlay_logo_scale_var, width=6).grid(row=1, column=3)
        ttk.Label(logo_frame, text="Opacidad %:").grid(row=2, column=0, sticky="w")
        ttk.Entry(logo_frame, textvariable=self.overlay_logo_opacity_var, width=6).grid(row=2, column=1, sticky="w")
        ttk.Label(logo_frame, text="Padding:").grid(row=2, column=2, sticky="w")
        ttk.Entry(logo_frame, textvariable=self.overlay_logo_padding_var, width=6).grid(row=2, column=3)
        logo_frame.columnconfigure(1, weight=1)

        marquee_frame = ttk.LabelFrame(parent, text="Marquee PNG transparente", padding=8)
        marquee_frame.pack(fill="x", pady=(6, 0))
        ttk.Label(marquee_frame, text="Archivo:").grid(row=0, column=0, sticky="w")
        ttk.Entry(
            marquee_frame, textvariable=self.overlay_marquee_var, state="readonly"
        ).grid(row=0, column=1, columnspan=3, sticky="ew", padx=4)
        ttk.Button(
            marquee_frame, text="Examinar PNG", command=self._overlay_browse_marquee
        ).grid(row=0, column=4)
        ttk.Button(
            marquee_frame, text="Quitar", command=self._overlay_remove_marquee
        ).grid(row=0, column=5, padx=(4, 0))
        for column, (label, variable) in enumerate((
            ("X %", self.overlay_marquee_x_var),
            ("Y %", self.overlay_marquee_y_var),
            ("Ancho %", self.overlay_marquee_w_var),
            ("Alto %", self.overlay_marquee_h_var),
        )):
            ttk.Label(marquee_frame, text=label + ":").grid(row=1, column=column, sticky="w")
            ttk.Entry(marquee_frame, textvariable=variable, width=8).grid(
                row=2, column=column, sticky="ew", padx=(0, 4)
            )
        ttk.Button(
            marquee_frame, text="Aplicar", command=self._overlay_apply_marquee
        ).grid(row=2, column=4, sticky="ew")
        ttk.Button(
            marquee_frame, text="Editar sobre imagen [M]", command=self._edit_marquee_on_canvas
        ).grid(row=2, column=5, sticky="ew", padx=(4, 0))
        marquee_frame.columnconfigure(1, weight=1)
        self._refresh_overlay_tree()

    # ---------- overlays ----------

    ANCHOR_LABELS = {
        "TL": "Arriba-izq", "TR": "Arriba-der", "BL": "Abajo-izq",
        "BR": "Abajo-der", "C": "Centro",
    }

    def _refresh_overlay_tree(self) -> None:
        self.overlay_tree.delete(*self.overlay_tree.get_children())
        for index, item in enumerate(self.overlay_text_items):
            self.overlay_tree.insert(
                "", "end", iid=str(index),
                values=(item.text[:60], item.anchor, item.font_scale, item.start_seconds, item.end_seconds),
            )

    def _overlay_add_text(self) -> None:
        self.overlay_text_items.append(TextOverlay(text="Nuevo texto"))
        self._refresh_overlay_tree()
        self.overlay_tree.selection_set(str(len(self.overlay_text_items) - 1))
        self._overlay_load_text_fields()

    def _overlay_remove_text(self) -> None:
        selection = self.overlay_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if 0 <= index < len(self.overlay_text_items):
            self.overlay_text_items.pop(index)
        self._refresh_overlay_tree()

    def _overlay_load_text_fields(self) -> None:
        selection = self.overlay_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if 0 <= index < len(self.overlay_text_items):
            item = self.overlay_text_items[index]
            self.overlay_text_var.set(item.text)
            self.overlay_anchor_var.set(item.anchor)
            self.overlay_font_var.set(str(item.font_scale))
            self.overlay_start_var.set(str(item.start_seconds))
            self.overlay_end_var.set(str(item.end_seconds))

    def _overlay_save_text(self) -> None:
        selection = self.overlay_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if not (0 <= index < len(self.overlay_text_items)):
            return
        try:
            updated = TextOverlay(
                text=self.overlay_text_var.get(),
                anchor=self.overlay_anchor_var.get(),
                font_scale=float(self.overlay_font_var.get()),
                start_seconds=float(self.overlay_start_var.get()),
                end_seconds=float(self.overlay_end_var.get()),
            )
            updated.validate()
        except ValueError as exc:
            messagebox.showerror("Overlay", str(exc))
            return
        self.overlay_text_items[index] = updated
        self._refresh_overlay_tree()

    def _overlay_browse_logo(self) -> None:
        path = filedialog.askopenfilename(
            title="Seleccionar logo",
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp"), ("Todos", "*.*")],
        )
        if path:
            self.overlay_logo_var.set(path)

    def _overlay_remove_logo(self) -> None:
        self.overlay_logo_var.set("")

    def _marquee_from_fields(self) -> Optional[MarqueeOverlay]:
        path = self.overlay_marquee_var.get().strip()
        if not path:
            return None
        marquee = MarqueeOverlay(
            path=path,
            x=float(self.overlay_marquee_x_var.get()) / 100.0,
            y=float(self.overlay_marquee_y_var.get()) / 100.0,
            width=float(self.overlay_marquee_w_var.get()) / 100.0,
            height=float(self.overlay_marquee_h_var.get()) / 100.0,
        )
        marquee.validate()
        return marquee

    def _set_marquee_fields(self, marquee: Optional[MarqueeOverlay]) -> None:
        self.overlay_marquee_var.set(marquee.path if marquee else "")
        self.overlay_marquee_x_var.set("%.2f" % ((marquee.x if marquee else 0.05) * 100))
        self.overlay_marquee_y_var.set("%.2f" % ((marquee.y if marquee else 0.05) * 100))
        self.overlay_marquee_w_var.set("%.2f" % ((marquee.width if marquee else 0.9) * 100))
        self.overlay_marquee_h_var.set("%.2f" % ((marquee.height if marquee else 0.9) * 100))

    def _overlay_browse_marquee(self) -> None:
        path = filedialog.askopenfilename(
            title="Seleccionar marquee PNG transparente",
            filetypes=[("PNG transparente", "*.png")],
        )
        if not path:
            return
        image = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if image is None or image.ndim != 3 or image.shape[2] != 4:
            messagebox.showerror(
                "Marquee inválido", "Solo se acepta un PNG con canal alfa/transparencia."
            )
            return
        self.overlay_marquee_var.set(path)
        self._overlay_apply_marquee()

    def _overlay_apply_marquee(self) -> None:
        try:
            marquee = self._marquee_from_fields()
            if marquee is None:
                raise ValueError("Selecciona un PNG transparente para el marquee.")
            image = cv2.imread(marquee.path, cv2.IMREAD_UNCHANGED)
            if image is None or image.ndim != 3 or image.shape[2] != 4:
                raise ValueError("Solo se acepta un PNG con canal alfa/transparencia.")
        except ValueError as exc:
            messagebox.showerror("Marquee inválido", str(exc))
            return
        self._set_marquee_fields(marquee)
        self._mark_dirty()
        self._refresh_preview()

    def _overlay_remove_marquee(self) -> None:
        self._set_marquee_fields(None)
        self._mark_dirty()
        self._refresh_preview()

    def _edit_marquee_on_canvas(self) -> None:
        try:
            if self._marquee_from_fields() is None:
                raise ValueError("Selecciona primero un PNG transparente.")
        except ValueError as exc:
            messagebox.showerror("Marquee", str(exc))
            return
        self.notebook.select(self.editor_tab)
        self._set_edit_mode("marquee")
        self.canvas.focus_set()

    def _overlay_settings(self) -> OverlaySettings:
        logo = None
        if self.overlay_logo_var.get().strip():
            try:
                opacity = float(self.overlay_logo_opacity_var.get()) / 100.0
                logo = LogoOverlay(
                    path=self.overlay_logo_var.get(),
                    anchor=self.overlay_logo_anchor_var.get(),
                    scale_percent=float(self.overlay_logo_scale_var.get()),
                    opacity=opacity,
                    padding=int(self.overlay_logo_padding_var.get()),
                )
                logo.validate()
            except ValueError:
                logo = None
        return OverlaySettings(
            text_items=tuple(self.overlay_text_items),
            logo=logo,
            marquee=self._marquee_from_fields(),
        )

    def _apply_overlay_settings(self, overlays: OverlaySettings) -> None:
        self.overlay_text_items = list(overlays.text_items)
        logo = overlays.logo
        self.overlay_logo_var.set(logo.path if logo else "")
        self.overlay_logo_anchor_var.set(logo.anchor if logo else "BR")
        self.overlay_logo_scale_var.set(str(logo.scale_percent if logo else 100))
        self.overlay_logo_opacity_var.set(str(int((logo.opacity if logo else 1.0) * 100)))
        self.overlay_logo_padding_var.set(str(logo.padding if logo else 10))
        self._set_marquee_fields(overlays.marquee)
        self._refresh_overlay_tree()

    # ---------- files and preview ----------

    def _browse_background(self) -> None:
        self._stop_master_preview()
        if not self._confirm_dirty():
            return
        path = filedialog.askopenfilename(
            title="Seleccionar imagen de fondo",
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff"), ("Todos", "*.*")],
        )
        if not path:
            return
        background = cv2.imread(path, cv2.IMREAD_COLOR)
        if background is None:
            messagebox.showerror("Fondo inválido", "No se pudo leer la imagen seleccionada.")
            return
        height = background.shape[0] - background.shape[0] % 2
        width = background.shape[1] - background.shape[1] % 2
        if width < 4 or height < 4:
            messagebox.showerror("Fondo inválido", "La imagen es demasiado pequeña.")
            return
        self.background = background[:height, :width]
        self.background_var.set(path)
        self._migrate_legacy_profiles_if_needed()
        detected = False
        if self.detect_chroma_var.get():
            try:
                self.vertices = detect_chroma_screens(self.background)
                self.screen_count_var.set(len(self.vertices))
                detected = True
            except ValueError as exc:
                messagebox.showwarning(
                    "Detección chroma",
                    "%s\n\nSe crearán %d zonas manuales."
                    % (exc, self.screen_count_var.get()),
                )
        if not detected:
            self.vertices = default_vertices((width, height), self.screen_count_var.get())
        self._init_framing_rects()
        self._update_screen_controls(reset_sequence=True)
        self.active_profile_id = None
        self.profile_var.set("")
        self.dirty = True
        self._load_first_frame(self.video_var.get(), quiet=True)
        self._sync_coordinate_fields()
        self._refresh_preview()
        if detected:
            self.status_var.set(
                "Se detectaron %d pantallas chroma. Revisa los vértices antes de renderizar."
                % len(self.vertices)
            )
        else:
            self.status_var.set("Fondo cargado. Ajusta o carga un perfil compatible.")

    def _detect_chroma_now(self) -> None:
        self._stop_master_preview()
        if self.background is None:
            messagebox.showinfo("Detección chroma", "Carga primero una imagen de fondo.")
            return
        if not self._confirm_dirty():
            return
        try:
            self.vertices = detect_chroma_screens(self.background)
        except ValueError as exc:
            messagebox.showerror("Detección chroma", str(exc))
            return
        self.screen_count_var.set(len(self.vertices))
        self._init_framing_rects()
        self._update_screen_controls(reset_sequence=True)
        self.active_profile_id = None
        self.profile_var.set("")
        self.dirty = True
        self._sync_coordinate_fields()
        self._refresh_preview()
        self.status_var.set(
            "Se detectaron %d pantallas. Puedes corregir sus esquinas manualmente."
            % len(self.vertices)
        )

    def _screen_count_changed(self) -> None:
        self._stop_master_preview()
        count = int(self.screen_count_var.get())
        self._update_screen_controls(reset_sequence=True)
        if self.background is None:
            return
        defaults = default_vertices(self._background_size(), count)
        current = list(self.vertices or ())[:count]
        while len(current) < count:
            current.append(defaults[len(current)])
        self.vertices = freeze_vertices(current)
        self.active_profile_id = None
        self.profile_var.set("")
        self.dirty = True
        self._extend_framing_rects(count)
        self._sync_coordinate_fields()
        self._refresh_preview()
        self.status_var.set("Número de pantallas cambiado a %d; revisa la calibración." % count)

    def _update_screen_controls(self, reset_sequence: bool = False) -> None:
        count = int(self.screen_count_var.get())
        self.screen_combo["values"] = tuple(range(1, count + 1))
        if self.screen_var.get() > count:
            self.screen_var.set(1)
        if reset_sequence:
            self.sequence_var.set(",".join(str(index) for index in range(1, count + 1)))

    def _browse_video(self) -> None:
        self._stop_master_preview()
        path = filedialog.askopenfilename(
            title="Seleccionar video",
            filetypes=[("Videos", "*.mp4 *.mov *.mkv *.avi *.m4v *.webm"), ("Todos", "*.*")],
        )
        if path and self._load_first_frame(path):
            self.video_var.set(path)
            self._refresh_preview()
            self.status_var.set("Video cambiado; la calibración se conservó.")

    def _browse_output(self) -> None:
        path = filedialog.askdirectory(title="Seleccionar carpeta de salida")
        if path:
            self.output_var.set(path)

    def _load_first_frame(self, path: str, quiet: bool = False) -> bool:
        if not path:
            self.preview_frame = None
            return False
        capture = cv2.VideoCapture(path)
        ok, frame = capture.read()
        capture.release()
        if not ok:
            if not quiet:
                messagebox.showerror("Video inválido", "No se pudo leer el primer frame del video.")
            return False
        self.preview_frame = frame
        return True

    def _start_master_preview(self) -> None:
        self._stop_master_preview()
        try:
            if self.background is None or self.vertices is None:
                raise ValueError("Carga un fondo y una calibración válida.")
            if not self.video_var.get():
                raise ValueError("Selecciona un video.")
            settings = self._master_settings()
            validate_vertices(self.vertices, self._background_size())
            self.master_preview_generation += 1
            generation = self.master_preview_generation
            stop_event = threading.Event()
            self.master_preview_stop_event = stop_event
            self.master_preview_index = 0
            self.master_preview_running = True
            self.preview_master_button.configure(state="disabled")
            self.stop_preview_button.configure(state="normal")
            background = self.background.copy()
            vertices = freeze_vertices(self.vertices)
            video_path = self.video_var.get()
            framing_rects = tuple(self.framing_rects or ())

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
                    while not stop_event.is_set():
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
                        image = compose_master_output(
                            director.render(views, frame_index),
                            settings,
                            frame_index,
                            total_frames,
                            fps,
                            overlay_compositor,
                        )
                        camera = director.camera_for_frame(frame_index) + 1
                        self._queue_preview_item(
                            (generation, "frame", image, frame_index, fps, camera)
                        )
                        frame_index += 1
                        next_frame_at += 1.0 / fps
                        stop_event.wait(max(0.0, next_frame_at - time.monotonic()))
                except Exception as exc:
                    self._queue_preview_item((generation, "error", str(exc)))
                finally:
                    capture.release()

            self.master_preview_thread = threading.Thread(
                target=worker, daemon=True, name="chromatv-preview"
            )
            self.master_preview_thread.start()
            self.master_preview_job = self.root.after(30, self._poll_preview_frames)
        except Exception as exc:
            self._stop_master_preview()
            messagebox.showerror("Previsualización", str(exc))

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
            x0, y0, x1, y1 = normalize_rect(rect)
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
            elif _point_in_rect(image_point, rect):
                self.drag_mode = "marquee_body"
            else:
                return
            self.drag_marquee_start = marquee
            self.drag_start = image_point
            return
        if self.edit_mode == "framing" and self.framing_rects and active < len(self.framing_rects):
            rect = normalize_rect(self.framing_rects[active])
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
            if _point_in_rect(image_point, rect):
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
                updated = replace(marquee, x=x, y=y)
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
                updated = replace(marquee, x=x0, y=y0, width=x1 - x0, height=y1 - y0)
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

    # ---------- geometry controls ----------

    def _screen_changed(self) -> None:
        if self.vertices is not None and self.screen_var.get() > len(self.vertices):
            self.screen_var.set(1)
        self._sync_coordinate_fields()
        self._refresh_preview()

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
            self.vertices = freeze_vertices(validate_vertices(array, self._background_size()))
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
        if self.vertices is None or self.background is None:
            return
        defaults = default_vertices(self._background_size(), len(self.vertices))
        array = list(self.vertices)
        array[self.screen_var.get() - 1] = defaults[self.screen_var.get() - 1]
        self.vertices = freeze_vertices(array)
        self._after_geometry_change()

    def _after_geometry_change(self) -> None:
        self._mark_dirty()
        self._sync_coordinate_fields()
        self._refresh_preview()

    @staticmethod
    def _geometry_error(exc: Exception) -> None:
        messagebox.showerror("Geometría inválida", str(exc))

    def _background_size(self) -> Tuple[int, int]:
        if self.background is None:
            raise ValueError("Primero carga un fondo.")
        return self.background.shape[1], self.background.shape[0]

    def _output_size(self) -> Tuple[int, int]:
        try:
            width = max(2, int(self.output_width_var.get()))
            height = max(2, int(self.output_height_var.get()))
        except (ValueError, tk.TclError):
            width, height = MasterEditSettings().output_size
        return width - width % 2, height - height % 2

    def _derive_default_rects(self) -> Tuple[FramingRect, ...]:
        width, height = self._background_size()
        out_w, out_h = self._output_size()
        aspect = out_w / float(out_h)
        try:
            padding = float(self.framing_padding_var.get())
        except (tk.TclError, ValueError):
            padding = MasterEditSettings().framing_padding_percent
        return default_framing_rects((width, height), self.vertices, aspect, padding)

    def _normalize_framing_rects(self, rects: Sequence[Sequence[float]]) -> Tuple[FramingRect, ...]:
        width, height = self._background_size()
        out_w, out_h = self._output_size()
        aspect = out_w / float(out_h)
        if len(rects) != len(self.vertices):
            raise ValueError("Debe existir un encuadre por cada pantalla.")
        fitted = tuple(
            fit_rect_to_aspect(rect, (width, height), aspect) for rect in rects
        )
        return validate_framing_rects(
            fitted, (width, height), aspect, len(self.vertices)
        )

    def _init_framing_rects(self) -> None:
        self.framing_rects = self._derive_default_rects()

    def _extend_framing_rects(self, count: int) -> None:
        """Grow or shrink the framing rects list to match the screen count."""
        defaults = self._derive_default_rects()
        current = list(self.framing_rects or ())
        current = current[:count]
        while len(current) < count:
            current.append(defaults[len(current)])
        self.framing_rects = self._normalize_framing_rects(current)

    def _reset_framing(self) -> None:
        if self.framing_rects is None or self.background is None or self.vertices is None:
            return
        active = self.screen_var.get() - 1
        defaults = self._derive_default_rects()
        current = list(self.framing_rects)
        current[active] = defaults[active]
        try:
            self.framing_rects = self._normalize_framing_rects(current)
        except ValueError as exc:
            self._geometry_error(exc)
            return
        self._mark_dirty()
        self._refresh_preview()

    # ---------- profiles ----------

    def _load_profile_index(self) -> None:
        try:
            if self.profile_store.file.path.exists():
                with self.profile_store.file.path.open("r", encoding="utf-8") as handle:
                    self.legacy_profiles_pending = isinstance(json.load(handle), list)
            if self.legacy_profiles_pending:
                self.profiles, self.active_profile_id = [], None
                self._refresh_profile_combo()
                return
        except Exception:
            pass
        try:
            self.profiles, self.active_profile_id, _migrated = self.profile_store.load()
        except Exception as exc:
            self.profiles, self.active_profile_id = [], None
            messagebox.showwarning("Perfiles", "No se pudieron cargar los perfiles: %s" % exc)
        self._refresh_profile_combo()

    def _migrate_legacy_profiles_if_needed(self) -> None:
        if not self.legacy_profiles_pending:
            return
        try:
            self.profiles, self.active_profile_id, _migrated = self.profile_store.load(
                self._background_size()
            )
            self.legacy_profiles_pending = False
            self._refresh_profile_combo()
            messagebox.showinfo(
                "Perfiles", "La calibración anterior se migró al perfil 'Predeterminada'."
            )
        except Exception as exc:
            messagebox.showwarning("Perfiles", "No se pudo migrar la calibración anterior: %s" % exc)

    def _refresh_profile_combo(self) -> None:
        self.profile_combo["values"] = [profile.name for profile in self.profiles]
        active = self._active_profile()
        self.profile_var.set(active.name if active else "")

    def _active_profile(self) -> Optional[CalibrationProfile]:
        return next((profile for profile in self.profiles if profile.id == self.active_profile_id), None)

    def _selected_profile(self) -> Optional[CalibrationProfile]:
        name = self.profile_var.get()
        return next((profile for profile in self.profiles if profile.name == name), None)

    def _new_profile(self) -> None:
        self._stop_master_preview()
        if not self._confirm_dirty() or self.background is None:
            if self.background is None:
                messagebox.showinfo("Perfil", "Carga un fondo antes de crear un perfil.")
            return
        self.active_profile_id = None
        self.profile_var.set("")
        self.vertices = default_vertices(self._background_size(), self.screen_count_var.get())
        self._init_framing_rects()
        self.dirty = True
        self._sync_coordinate_fields()
        self._refresh_preview()

    def _load_selected_profile(self) -> None:
        self._stop_master_preview()
        selected_name = self.profile_var.get()
        if not self._confirm_dirty():
            return
        profile = next((item for item in self.profiles if item.name == selected_name), None)
        if profile is None:
            messagebox.showinfo("Perfil", "Selecciona un perfil guardado.")
            return
        if profile.background_path:
            background = cv2.imread(profile.background_path, cv2.IMREAD_COLOR)
            if background is None:
                messagebox.showerror(
                    "Fondo no disponible",
                    "No se pudo cargar el fondo guardado en el perfil:\n%s"
                    % profile.background_path,
                )
                return
            height = background.shape[0] - background.shape[0] % 2
            width = background.shape[1] - background.shape[1] % 2
            loaded_background = background[:height, :width]
        elif self.background is None:
            messagebox.showinfo(
                "Perfil antiguo", "Este perfil no tiene una ruta de fondo. Carga el fondo asociado."
            )
            return
        else:
            loaded_background = self.background
        loaded_size = (loaded_background.shape[1], loaded_background.shape[0])
        if profile.background_size != loaded_size:
            messagebox.showerror(
                "Perfil incompatible",
                "El perfil usa un fondo de %dx%d y el fondo actual es %dx%d."
                % (profile.background_size + loaded_size),
            )
            return
        if profile.background_path:
            self.background = loaded_background
            self.background_var.set(profile.background_path)
        self.active_profile_id = profile.id
        self.vertices = profile.vertices
        try:
            self.framing_rects = self._normalize_framing_rects(profile.framing_rects)
        except ValueError:
            self._init_framing_rects()
        self._apply_overlay_settings(profile.overlays)
        self.screen_count_var.set(len(profile.vertices))
        self._update_screen_controls(reset_sequence=True)
        self.dirty = False
        self._sync_coordinate_fields()
        self._refresh_preview()
        self.status_var.set("Perfil '%s' cargado." % profile.name)

    def _save_profile(self) -> bool:
        if self.vertices is None or self.background is None:
            messagebox.showinfo("Perfil", "Carga un fondo y ajusta las pantallas.")
            return False
        active = self._active_profile()
        if active is None:
            return self._save_profile_as()
        try:
            normalized_rects = self._normalize_framing_rects(self.framing_rects or ())
            self.framing_rects = normalized_rects
            updated = CalibrationProfile(
                id=active.id,
                name=active.name,
                background_name=Path(self.background_var.get()).name,
                background_size=self._background_size(),
                vertices=freeze_vertices(validate_vertices(self.vertices, self._background_size())),
                framing_rects=normalized_rects,
                background_path=str(Path(self.background_var.get()).expanduser().resolve()),
                overlays=self._overlay_settings(),
            )
            self.profiles = [
                updated if profile.id == active.id else profile for profile in self.profiles
            ]
            self.profile_store.save(self.profiles, updated.id)
        except Exception as exc:
            messagebox.showerror("Perfil", "No se pudo guardar: %s" % exc)
            return False
        self.dirty = False
        self._refresh_profile_combo()
        self.status_var.set("Perfil '%s' guardado." % updated.name)
        return True

    def _save_profile_as(self) -> bool:
        if self.vertices is None or self.background is None:
            messagebox.showinfo("Perfil", "Carga un fondo y ajusta las pantallas.")
            return False
        name = simpledialog.askstring("Guardar perfil", "Nombre del perfil:", parent=self.root)
        if name is None:
            return False
        if any(profile.name.casefold() == name.strip().casefold() for profile in self.profiles):
            messagebox.showerror("Perfil", "Ya existe un perfil con ese nombre.")
            return False
        try:
            out_w, out_h = self._output_size()
            normalized_rects = self._normalize_framing_rects(self.framing_rects or ())
            self.framing_rects = normalized_rects
            profile = self.profile_store.new_profile(
                name,
                Path(self.background_var.get()).name,
                self._background_size(),
                self.vertices,
                normalized_rects,
                background_path=str(Path(self.background_var.get()).expanduser().resolve()),
                overlays=self._overlay_settings(),
                aspect_ratio=out_w / float(out_h),
            )
            self.profiles.append(profile)
            self.active_profile_id = profile.id
            self.profile_store.save(self.profiles, profile.id)
        except Exception as exc:
            messagebox.showerror("Perfil", "No se pudo guardar: %s" % exc)
            return False
        self.dirty = False
        self._refresh_profile_combo()
        self.status_var.set("Perfil '%s' creado." % profile.name)
        return True

    def _delete_profile(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return
        if not messagebox.askyesno("Eliminar perfil", "¿Eliminar '%s'?" % profile.name):
            return
        self.profiles = [item for item in self.profiles if item.id != profile.id]
        if self.active_profile_id == profile.id:
            self.active_profile_id = None
            self.dirty = True
        self.profile_store.save(self.profiles, self.active_profile_id)
        self._refresh_profile_combo()

    def _confirm_dirty(self) -> bool:
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel(
            "Cambios sin guardar", "Hay ajustes sin guardar. ¿Quieres guardarlos?"
        )
        if answer is None:
            return False
        if answer:
            return self._save_profile()
        self.dirty = False
        return True

    def _mark_dirty(self) -> None:
        self.dirty = True
        active = self._active_profile()
        if active:
            self.profile_var.set(active.name)
        self.status_var.set("Cambios de calibración sin guardar.")

    def _toggle_random_transitions(self) -> None:
        enabled = self.random_transitions_var.get()
        try:
            self.transition_combo.configure(state="disabled" if enabled else "readonly")
        except tk.TclError:
            pass
        for widget in self.transition_pool_widgets.values():
            try:
                widget.configure(state="normal" if enabled else "disabled")
            except tk.TclError:
                pass

    def _random_transition_pool(self) -> Tuple[str, ...]:
        return tuple(
            name
            for name, var in self.random_transition_pool_vars.items()
            if var.get()
        )

    # ---------- master settings and individual render ----------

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

    # ---------- batch ----------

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
                    item.frame_count or "—",
                    item.status.value,
                    "%.1f%%" % item.progress,
                    item.message,
                ),
            )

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

    # ---------- events and lifecycle ----------

    def _set_busy(self, mode: Optional[str]) -> None:
        if mode:
            self._stop_master_preview()
        self.busy_mode = mode
        state = "disabled" if mode else "normal"
        for button in self.action_buttons:
            button.configure(state=state)
        if mode:
            self.locked_widget_states = {}
            for widget in self._descendants(self.root):
                if isinstance(widget, (ttk.Entry, ttk.Combobox, ttk.Checkbutton)):
                    try:
                        self.locked_widget_states[widget] = str(widget.cget("state"))
                        widget.configure(state="disabled")
                    except tk.TclError:
                        pass
        else:
            for widget, original_state in self.locked_widget_states.items():
                try:
                    widget.configure(state=original_state or "normal")
                except tk.TclError:
                    pass
            self.locked_widget_states = {}
        self.individual_cancel.configure(state="normal" if mode == "individual" else "disabled")
        self.cancel_current_button.configure(state="normal" if mode == "batch" else "disabled")
        self.cancel_batch_button.configure(state="normal" if mode == "batch" else "disabled")
        self.preview_master_button.configure(state="disabled" if mode else "normal")
        self.stop_preview_button.configure(state="disabled")
        if mode:
            self.global_progress.set(0)

    @staticmethod
    def _descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from ChromaTVApp._descendants(child)

    def _poll_events(self) -> None:
        try:
            while True:
                event = self.event_queue.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def _handle_event(self, event: RenderEvent) -> None:
        if event.kind == "status":
            self.status_var.set(event.message)
        elif event.kind == "progress":
            if event.progress is not None:
                self.global_progress.set(event.progress)
        elif event.kind == "completed":
            self.global_progress.set(100)
            self.status_var.set("Render completado: %s" % ", ".join(event.outputs))
            self._set_busy(None)
            messagebox.showinfo("Render completado", "Se generaron:\n" + "\n".join(event.outputs))
        elif event.kind in ("failed", "cancelled"):
            self.status_var.set(event.message)
            self._set_busy(None)
            if event.kind == "failed":
                messagebox.showerror("Error de render", event.message)
        elif event.kind == "batch_progress":
            index = int(event.data["index"])
            if 0 <= index < len(self.batch_items):
                self.batch_items[index].progress = float(event.data["item_progress"])
            if event.progress is not None:
                self.global_progress.set(event.progress)
            self._refresh_batch_tree()
        elif event.kind == "batch_item":
            index = int(event.data["index"])
            if 0 <= index < len(self.batch_items):
                self.batch_items[index].status = BatchStatus(event.data["status"])
                self.batch_items[index].progress = float(event.progress or 0)
                self.batch_items[index].message = event.message
            self._refresh_batch_tree()
        elif event.kind == "batch_done":
            self.global_progress.set(100)
            self.status_var.set("Lote terminado. " + event.message)
            self._set_busy(None)
            messagebox.showinfo("Resumen del lote", event.message)

    def _on_close(self) -> None:
        self._stop_master_preview()
        if self.busy_mode:
            if not messagebox.askyesno("Salir", "Hay un proceso activo. ¿Cancelarlo y salir?"):
                return
            if self.cancel_event:
                self.cancel_event.set()
            if self.cancel_batch_event:
                self.cancel_batch_event.set()
            if self.current_cancel_event:
                self.current_cancel_event.set()
        elif not self._confirm_dirty():
            return
        try:
            self.settings_store.save(self._master_settings())
        except Exception:
            pass
        self.root.destroy()


def _point_in_rect(point: Tuple[float, float], rect: Tuple[float, float, float, float]) -> bool:
    x0, y0, x1, y1 = normalize_rect(rect)
    return x0 <= point[0] <= x1 and y0 <= point[1] <= y1


def main() -> None:
    root = tk.Tk()
    try:
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Collapsible.TButton", font=("TkDefaultFont", 10, "bold"), padding=6)
    except tk.TclError:
        pass
    ChromaTVApp(root)
    root.mainloop()
