"""Tkinter interface for calibration, individual rendering and batch work.

This module owns the ChromaTVApp class, which inherits behaviour from
focused mixins (canvas, profiles, master, batch, overlays) while keeping
file I/O, geometry controls, event dispatch and lifecycle in one place.
"""

import queue
import threading
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .geometry import (
    default_framing_rects,
    default_vertices,
    detect_chroma_screens,
    fit_rect_to_aspect,
    validate_framing_rects,
    validate_vertices,
)
from .gui_batch import BatchPanelMixin
from .gui_canvas import CanvasMixin
from .gui_constants import MODE_LABELS, MODE_NAMES, TRANSITION_LABELS, TRANSITION_NAMES
from .gui_master import MasterPanelMixin
from .gui_overlays import OverlayPanelMixin
from .gui_profiles import ProfilePanelMixin
from .gui_widgets import CollapsibleSection
from .models import (
    ALL_TRANSITIONS,
    BatchItem,
    BatchStatus,
    CalibrationProfile,
    FramingRect,
    MasterEditSettings,
    OverlaySettings,
    RANDOM_TRANSITION_POOL_DEFAULT,
    RenderEvent,
    TextOverlay,
    Vertices,
    freeze_vertices,
)
from .overlays import OverlayCompositor
from .persistence import CalibrationStore, SettingsStore
from .renderer import Renderer


class ChromaTVApp(
    CanvasMixin,
    ProfilePanelMixin,
    MasterPanelMixin,
    BatchPanelMixin,
    OverlayPanelMixin,
):
    """Main desktop application shell.

    Construction, file browsing, geometry-control building, framing helpers,
    event-loop polling, busy-state management and the close guard live here.
    Everything else is supplied by the mixin classes listed above.
    """

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("ChromaTV")
        root.geometry("1280x860")

        # --- core services ---
        base = Path(__file__).parent.parent
        self.profile_store = CalibrationStore(base / "config_vertices.json")
        self.settings_store = SettingsStore(base / "app_settings.json")
        self.renderer = Renderer()

        # --- mutable state ---
        self.background: Optional[np.ndarray] = None
        self.preview_frame: Optional[np.ndarray] = None
        self.video_fps: float = 30.0
        self.video_frame_count: int = 0
        self.vertices: Optional[Vertices] = None
        self.framing_rects: Optional[Tuple[FramingRect, ...]] = None
        self.framing_rect_hit: int = 14
        self.dirty: bool = False
        self.busy_mode: Optional[str] = None
        self.locked_widget_states: Dict = {}
        self.action_buttons: List = []

        # --- batch state ---
        self.batch_items: List[BatchItem] = []
        self.cancel_event: Optional[threading.Event] = None
        self.cancel_batch_event: Optional[threading.Event] = None
        self.current_cancel_event: Optional[threading.Event] = None

        # --- profile state ---
        self.profiles: List[CalibrationProfile] = []
        self.active_profile_id: Optional[str] = None
        self.legacy_profiles_pending: bool = False

        # --- event queue ---
        self.event_queue = queue.Queue()

        # --- canvas / preview state ---
        self.canvas_transform = (1.0, 0.0, 0.0)
        self.preview_photo: Optional[tk.PhotoImage] = None
        self.edit_mode: str = "vertices"
        self.drag_mode: Optional[str] = None
        self.drag_start: Optional[Tuple[float, float]] = None
        self.drag_vertices: Optional[Vertices] = None
        self.drag_point: int = 0
        self.drag_rect_start: Optional[FramingRect] = None
        self.drag_rect_corner: int = -1
        self.drag_marquee_start: Optional = None

        # --- master preview state ---
        self.master_preview_running: bool = False
        self.master_preview_generation: int = 0
        self.master_preview_stop_event: Optional[threading.Event] = None
        self.master_preview_thread: Optional[threading.Thread] = None
        self.master_preview_job: Optional[str] = None
        self.master_preview_image: Optional[np.ndarray] = None
        self.master_preview_index: int = 0
        self.master_preview_fps: float = 30.0
        self.preview_frame_queue = queue.Queue(maxsize=2)

        # --- load persisted settings ---
        settings = self.settings_store.load()

        # --- Tk variables: files ---
        self.background_var = tk.StringVar()
        self.video_var = tk.StringVar()
        self.output_var = tk.StringVar(value=str(Path.cwd() / "renders"))
        self.status_var = tk.StringVar(value="Carga un fondo y un video para comenzar.")
        self.global_progress = tk.DoubleVar()
        self.detect_chroma_var = tk.BooleanVar(value=True)
        self.screen_count_var = tk.IntVar(value=4)

        # --- Tk variables: master edit ---
        self.mode_var = tk.StringVar(value=MODE_NAMES.get(settings.mode, "Secuencial"))
        self.sequence_var = tk.StringVar(
            value=",".join(str(c) for c in settings.custom_sequence) if settings.custom_sequence else ""
        )
        self.seed_var = tk.StringVar(value=str(settings.seed))
        self.interval_var = tk.StringVar(value=str(settings.interval_seconds))
        self.transition_var = tk.StringVar(
            value=TRANSITION_NAMES.get(settings.transition, "Corte directo")
        )
        self.transition_seconds_var = tk.StringVar(value=str(settings.transition_seconds))
        self.zoom_enabled_var = tk.BooleanVar(value=settings.zoom_enabled)
        self.zoom_percent_var = tk.StringVar(value=str(settings.zoom_percent))
        self.video_behind_var = tk.BooleanVar(value=settings.video_behind_screen)
        self.framing_padding_var = tk.StringVar(value=str(settings.framing_padding_percent))
        self.random_transitions_var = tk.BooleanVar(value=settings.random_transitions)
        self.random_transition_pool_vars: Dict[str, tk.BooleanVar] = {}
        self.transition_pool_widgets: Dict = {}
        for name in ALL_TRANSITIONS:
            if name != "cut":
                self.random_transition_pool_vars[name] = tk.BooleanVar(
                    value=name in (settings.random_transition_pool or RANDOM_TRANSITION_POOL_DEFAULT)
                )

        # --- Tk variables: output & effects ---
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

        # --- Tk variables: overlays ---
        self.overlay_text_items: List[TextOverlay] = list(settings.overlays.text_items)
        self.overlay_logo_var = tk.StringVar(
            value=settings.overlays.logo.path if settings.overlays.logo else ""
        )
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
        self.overlay_marquee_x_var = tk.StringVar(
            value=str((marquee.x if marquee else 0.05) * 100)
        )
        self.overlay_marquee_y_var = tk.StringVar(
            value=str((marquee.y if marquee else 0.05) * 100)
        )
        self.overlay_marquee_w_var = tk.StringVar(
            value=str((marquee.width if marquee else 0.9) * 100)
        )
        self.overlay_marquee_h_var = tk.StringVar(
            value=str((marquee.height if marquee else 0.9) * 100)
        )

        # --- Tk variables: geometry ---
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

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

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
        ttk.Label(parent, text=label + ":", width=9).grid(
            row=row, column=0, sticky="w", pady=2
        )
        ttk.Entry(parent, textvariable=variable, state="readonly").grid(
            row=row, column=1, sticky="ew", padx=5, pady=2
        )
        button = ttk.Button(
            parent,
            text="Elegir carpeta" if directory else "Examinar",
            command=command,
        )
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
            lambda _event: control_canvas.configure(
                scrollregion=control_canvas.bbox("all")
            ),
        )
        control_canvas.bind(
            "<Configure>",
            lambda event: control_canvas.itemconfigure(
                control_window, width=event.width
            ),
        )

        def scroll_controls(event):
            direction = -1 if event.delta > 0 else 1
            control_canvas.yview_scroll(direction * 3, "units")

        control_host.bind(
            "<Enter>",
            lambda _event: self.root.bind_all("<MouseWheel>", scroll_controls),
        )
        control_host.bind(
            "<Leave>", lambda _event: self.root.unbind_all("<MouseWheel>")
        )

        self.canvas = tk.Canvas(
            canvas_frame, background="#151515", highlightthickness=0
        )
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

        # --- profiles (accordion) ---
        profiles = CollapsibleSection(control_frame, "Perfiles", expanded=True)
        profiles.pack(fill="x", pady=(0, 7))
        profile_row = ttk.Frame(profiles.content)
        profile_row.pack(fill="x")
        self.profile_combo = ttk.Combobox(
            profile_row,
            textvariable=self.profile_var if hasattr(self, "profile_var") else None,
            state="readonly",
        )
        if not hasattr(self, "profile_var"):
            self.profile_var = tk.StringVar()
            self.profile_combo.configure(textvariable=self.profile_var)
        self.profile_combo.pack(side="left", fill="x", expand=True, padx=(1, 4))
        for text, command in (
            ("Nuevo", self._new_profile),
            ("Cargar", self._load_selected_profile),
            ("Guardar", self._save_profile),
            ("Eliminar", self._delete_profile),
        ):
            button = ttk.Button(profile_row, text=text, command=command)
            button.pack(side="left", padx=(0, 3))
            self.action_buttons.append(button)

        # --- geometry controls ---
        geometry = CollapsibleSection(control_frame, "Geometría / transformaciones", expanded=True)
        geometry.pack(fill="x", pady=(0, 7))
        self._build_geometry_controls(geometry.content)

        # --- master controls (mixin) ---
        self._build_master_controls(control_frame)

    # ------------------------------------------------------------------
    # Geometry controls panel
    # ------------------------------------------------------------------

    def _build_geometry_controls(self, parent) -> None:
        ttk.Label(parent, text="Pantalla activa:").grid(row=0, column=0, sticky="w", pady=2)
        self.screen_combo = ttk.Combobox(
            parent, textvariable=self.screen_var if hasattr(self, "screen_var") else tk.StringVar(value="1"),
            values=tuple(range(1, 13)), state="readonly", width=4,
        )
        if not hasattr(self, "screen_var"):
            self.screen_var = tk.StringVar(value="1")
            self.screen_combo.configure(textvariable=self.screen_var)
        self.screen_combo.grid(row=0, column=1, sticky="w", pady=2)
        self.screen_combo.bind("<<ComboboxSelected>>", lambda _event: self._screen_changed())

        coord_header = ttk.Label(parent, text="Coordenadas de esquina (x, y):", font=("TkDefaultFont", 9, "bold"))
        coord_header.grid(row=1, column=0, columnspan=4, sticky="w", pady=(8, 2))
        for idx, name in enumerate(("TL", "TR", "BR", "BL")):
            ttk.Label(parent, text=name + ":").grid(row=2 + idx, column=0, sticky="w", padx=4, pady=1)
            x_var, y_var = self.vertex_vars[idx]
            ttk.Entry(parent, textvariable=x_var, width=7).grid(row=2 + idx, column=1, padx=2)
            ttk.Entry(parent, textvariable=y_var, width=7).grid(row=2 + idx, column=2, padx=2)

        def make_transform_row(row, label, var, command):
            ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Entry(parent, textvariable=var, width=7).grid(row=row, column=1, padx=2)
            button = ttk.Button(parent, text="Aplicar", command=command)
            button.grid(row=row, column=2, columnspan=2, sticky="ew", padx=(3, 0), pady=2)
            self.action_buttons.append(button)

        make_transform_row(6, "Traslación X/Y:", self.dx_var, self._apply_move)
        make_transform_row(7, "Escala %:", self.scale_var, self._apply_scale)
        make_transform_row(8, "Rotación °:", self.angle_var, self._apply_rotation)
        ttk.Entry(parent, textvariable=self.dy_var, width=7).grid(row=6, column=2, padx=2)

        ttk.Button(
            parent, text="Aplicar coordenadas",
            command=self._apply_coordinates,
        ).grid(row=9, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        ttk.Button(
            parent, text="Restablecer pantalla activa",
            command=self._reset_screen,
        ).grid(row=10, column=0, columnspan=4, sticky="ew", pady=(2, 0))

    # ------------------------------------------------------------------
    # Screen-count management
    # ------------------------------------------------------------------

    def _screen_count_changed(self) -> None:
        count = self.screen_count_var.get()
        if self.background is None:
            return
        size = (self.background.shape[1], self.background.shape[0])
        if self.vertices is None or len(self.vertices) != count:
            self.vertices = default_vertices(size, count)
        if self.framing_rects is None or len(self.framing_rects) != count:
            self._extend_framing_rects(count)
        self._update_screen_controls(reset_sequence=True)
        self._mark_dirty()
        self._sync_coordinate_fields()
        self._refresh_preview()

    def _update_screen_controls(self, *, reset_sequence: bool = False) -> None:
        if self.vertices is None:
            return
        count = len(self.vertices)
        if hasattr(self, "screen_combo"):
            self.screen_combo["values"] = tuple(range(1, count + 1))
        current = self.screen_var.get()
        if not str(current).isdigit() or int(current) > count:
            self.screen_var.set(1)
        if reset_sequence and hasattr(self, "sequence_var"):
            self.sequence_var.set("")

    # ------------------------------------------------------------------
    # File browsing
    # ------------------------------------------------------------------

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
            self.vertices = default_vertices(
                (width, height), self.screen_count_var.get()
            )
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
            messagebox.showwarning("Detección chroma", str(exc))
            return
        self.screen_count_var.set(len(self.vertices))
        self._init_framing_rects()
        self._update_screen_controls(reset_sequence=True)
        self._mark_dirty()
        self._refresh_preview()
        self.status_var.set(
            "Se detectaron %d pantallas chroma. Revisa los vértices antes de renderizar."
            % len(self.vertices)
        )

    def _browse_video(self) -> None:
        self._stop_master_preview()
        path = filedialog.askopenfilename(
            title="Seleccionar video",
            filetypes=[("Videos", "*.mp4 *.mov *.mkv *.avi *.m4v *.webm"), ("Todos", "*.*")],
        )
        if not path:
            return
        self.video_var.set(path)
        self._load_first_frame(path)
        self._refresh_preview()

    def _browse_output(self) -> None:
        path = filedialog.askdirectory(title="Seleccionar carpeta de salida")
        if path:
            self.output_var.set(path)

    # ------------------------------------------------------------------
    # Framing rectangle helpers
    # ------------------------------------------------------------------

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

    def _normalize_framing_rects(
        self, rects: Sequence[Sequence[float]]
    ) -> Tuple[FramingRect, ...]:
        width, height = self._background_size()
        out_w, out_h = self._output_size()
        aspect = out_w / float(out_h)
        if len(rects) != len(self.vertices):
            raise ValueError("Debe existir un encuadre por cada pantalla.")
        fitted = tuple(
            fit_rect_to_aspect(rect, (width, height), aspect) for rect in rects
        )
        return validate_framing_rects(fitted, (width, height), aspect, len(self.vertices))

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

    # ------------------------------------------------------------------
    # Busy-state management, event polling, lifecycle
    # ------------------------------------------------------------------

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


def main() -> None:
    root = tk.Tk()
    try:
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(
            "Collapsible.TButton", font=("TkDefaultFont", 10, "bold"), padding=6
        )
    except tk.TclError:
        pass
    ChromaTVApp(root)
    root.mainloop()
