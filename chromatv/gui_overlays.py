"""Overlay panel: text overlays, logo, and marquee management for ChromaTV."""

from typing import List, Optional

import cv2
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .models import LogoOverlay, MarqueeOverlay, OverlaySettings, TextOverlay

OVERLAY_ANCHOR_LABELS = {
    "TL": "Top left",
    "TR": "Top right",
    "BL": "Bottom left",
    "BR": "Bottom right",
    "C": "Center",
}
OVERLAY_ANCHOR_NAMES = {value: key for key, value in OVERLAY_ANCHOR_LABELS.items()}


class OverlayPanelMixin:
    """Mixin providing overlay-tab construction and all overlay event handlers.

    Expects the host class to own the following Tkinter variables and attributes:
      - overlay_text_items: List[TextOverlay]
      - overlay_logo_var, overlay_logo_anchor_var, overlay_logo_scale_var,
        overlay_logo_opacity_var, overlay_logo_padding_var
      - overlay_marquee_var, overlay_marquee_x_var, overlay_marquee_y_var,
        overlay_marquee_w_var, overlay_marquee_h_var
      - overlay_tree: ttk.Treeview
      - action_buttons: list
      - Canvas/refresh helpers: _mark_dirty, _refresh_preview
    """

    # ------------------------------------------------------------------
    # Panel construction
    # ------------------------------------------------------------------

    def _build_overlays(self, parent) -> None:
        text_frame = ttk.LabelFrame(parent, text="Text (comments / titles)", padding=8)
        text_frame.pack(fill="both", expand=True, pady=(0, 6))
        toolbar = ttk.Frame(text_frame)
        toolbar.pack(fill="x", pady=(0, 4))
        ttk.Button(toolbar, text="Add text", command=self._overlay_add_text).pack(side="left")
        ttk.Button(toolbar, text="Remove selected", command=self._overlay_remove_text).pack(side="left", padx=5)
        cols = ("text", "anchor", "font", "start", "end")
        self.overlay_tree = ttk.Treeview(text_frame, columns=cols, show="headings", height=6)
        for name, label, width in (
            ("text", "Text", 300), ("anchor", "Anchor", 70),
            ("font", "Size", 60), ("start", "Start (s)", 70), ("end", "End (s)", 70),
        ):
            self.overlay_tree.heading(name, text=label)
            self.overlay_tree.column(name, width=width, anchor="w")
        self.overlay_tree.pack(fill="both", expand=True)
        self.overlay_tree.bind("<Double-1>", lambda _event: self._overlay_edit_text())

        logo_frame = ttk.LabelFrame(parent, text="Logo / watermark", padding=8)
        logo_frame.pack(fill="x", pady=(0, 6))
        logo_file_row = ttk.Frame(logo_frame)
        logo_file_row.pack(fill="x")
        ttk.Label(logo_file_row, text="File:").pack(side="left")
        logo_entry = ttk.Entry(logo_file_row, textvariable=self.overlay_logo_var, state="readonly")
        logo_entry.pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(logo_file_row, text="Browse", command=self._overlay_browse_logo).pack(side="left")
        ttk.Button(logo_file_row, text="Remove", command=self._overlay_remove_logo).pack(side="left", padx=4)

        logo_opts = ttk.Frame(logo_frame)
        logo_opts.pack(fill="x", pady=(6, 0))
        ttk.Label(logo_opts, text="Anchor:").pack(side="left")
        logo_anchor_combo = ttk.Combobox(
            logo_opts, textvariable=self.overlay_logo_anchor_var,
            values=list(OVERLAY_ANCHOR_LABELS.keys()), state="readonly", width=8,
        )
        logo_anchor_combo.pack(side="left", padx=4)
        ttk.Label(logo_opts, text="Scale %:").pack(side="left", padx=(8, 2))
        ttk.Entry(logo_opts, textvariable=self.overlay_logo_scale_var, width=6).pack(side="left")
        ttk.Label(logo_opts, text="Opacity %:").pack(side="left", padx=(8, 2))
        ttk.Entry(logo_opts, textvariable=self.overlay_logo_opacity_var, width=6).pack(side="left")
        ttk.Label(logo_opts, text="Padding px:").pack(side="left", padx=(8, 2))
        ttk.Entry(logo_opts, textvariable=self.overlay_logo_padding_var, width=6).pack(side="left")

        marquee_frame = ttk.LabelFrame(parent, text="Marquee (transparent PNG)", padding=8)
        marquee_frame.pack(fill="x")
        marquee_row = ttk.Frame(marquee_frame)
        marquee_row.pack(fill="x")
        ttk.Label(marquee_row, text="File:").pack(side="left")
        marquee_entry = ttk.Entry(marquee_row, textvariable=self.overlay_marquee_var, state="readonly")
        marquee_entry.pack(side="left", fill="x", expand=True, padx=4)
        button = ttk.Button(marquee_row, text="Browse", command=self._overlay_browse_marquee)
        button.pack(side="left")
        self.action_buttons.append(button)
        button = ttk.Button(marquee_row, text="Remove", command=self._overlay_remove_marquee)
        button.pack(side="left", padx=4)
        self.action_buttons.append(button)
        marquee_pos = ttk.Frame(marquee_frame)
        marquee_pos.pack(fill="x", pady=(6, 0))
        for label, var in (
            ("X %", self.overlay_marquee_x_var),
            ("Y %", self.overlay_marquee_y_var),
            ("Width %", self.overlay_marquee_w_var),
            ("Height %", self.overlay_marquee_h_var),
        ):
            ttk.Label(marquee_pos, text=label).pack(side="left", padx=(8 if label != "X %" else 0, 2))
            entry = ttk.Entry(marquee_pos, textvariable=var, width=7)
            entry.pack(side="left")
            entry.bind("<Return>", lambda _event, _unused=None: self._overlay_apply_marquee())
            entry.bind("<FocusOut>", lambda _event, _unused=None: self._overlay_apply_marquee())
        ttk.Button(marquee_pos, text="Apply position", command=self._overlay_apply_marquee).pack(
            side="left", padx=(8, 4)
        )
        ttk.Label(
            marquee_pos,
            text="Press M on the canvas to edit visually",
            foreground="#888888",
        ).pack(side="left")

    # ------------------------------------------------------------------
    # Text overlays
    # ------------------------------------------------------------------

    def _overlay_add_text(self) -> None:
        dialog = tk.Toplevel()
        dialog.title("Add text")
        dialog.transient()
        dialog.grab_set()

        ttk.Label(dialog, text="Text:").grid(row=0, column=0, sticky="w", padx=6, pady=(6, 2))
        text_var = tk.StringVar()
        ttk.Entry(dialog, textvariable=text_var, width=50).grid(row=0, column=1, padx=6, pady=(6, 2))

        ttk.Label(dialog, text="Anchor:").grid(row=1, column=0, sticky="w", padx=6, pady=2)
        anchor_var = tk.StringVar(value="BL")
        anchor_combo = ttk.Combobox(
            dialog, textvariable=anchor_var,
            values=list(OVERLAY_ANCHOR_LABELS.keys()), state="readonly", width=8,
        )
        anchor_combo.grid(row=1, column=1, sticky="w", padx=6, pady=2)

        ttk.Label(dialog, text="Font size:").grid(row=2, column=0, sticky="w", padx=6, pady=2)
        font_var = tk.StringVar(value="1.0")
        ttk.Entry(dialog, textvariable=font_var, width=8).grid(row=2, column=1, sticky="w", padx=6, pady=2)

        ttk.Label(dialog, text="Start (s):").grid(row=3, column=0, sticky="w", padx=6, pady=2)
        start_var = tk.StringVar(value="0")
        ttk.Entry(dialog, textvariable=start_var, width=8).grid(row=3, column=1, sticky="w", padx=6, pady=2)

        ttk.Label(dialog, text="End (s, 0 = no end):").grid(row=4, column=0, sticky="w", padx=6, pady=2)
        end_var = tk.StringVar(value="0")
        ttk.Entry(dialog, textvariable=end_var, width=8).grid(row=4, column=1, sticky="w", padx=6, pady=2)

        def apply():
            try:
                overlay = TextOverlay(
                    text=text_var.get(),
                    anchor=anchor_var.get(),
                    font_scale=float(font_var.get()),
                    start_seconds=float(start_var.get()),
                    end_seconds=float(end_var.get()),
                )
                overlay.validate()
                if len(self.overlay_text_items) >= 20:
                    raise ValueError("Maximum 20 text overlays.")
            except ValueError as exc:
                messagebox.showerror("Invalid text", str(exc), parent=dialog)
                return
            self.overlay_text_items.append(overlay)
            self._refresh_overlay_tree()
            self._mark_dirty()
            dialog.destroy()

        ttk.Button(dialog, text="Add", command=apply).grid(
            row=5, column=0, columnspan=2, pady=(10, 6)
        )

    def _overlay_remove_text(self) -> None:
        selection = self.overlay_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if 0 <= index < len(self.overlay_text_items):
            self.overlay_text_items.pop(index)
            self._refresh_overlay_tree()
            self._mark_dirty()

    def _overlay_edit_text(self) -> None:
        selection = self.overlay_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if not (0 <= index < len(self.overlay_text_items)):
            return
        item = self.overlay_text_items[index]
        result = simpledialog.askstring(
            "Edit text", "Text:", initialvalue=item.text, parent=self.overlay_tree,
        )
        if result is not None:
            updated = TextOverlay(
                text=result,
                anchor=item.anchor,
                font_scale=item.font_scale,
                start_seconds=item.start_seconds,
                end_seconds=item.end_seconds,
            )
            try:
                updated.validate()
            except ValueError as exc:
                messagebox.showerror("Invalid text", str(exc))
                return
            self.overlay_text_items[index] = updated
            self._refresh_overlay_tree()
            self._mark_dirty()

    def _refresh_overlay_tree(self) -> None:
        self.overlay_tree.delete(*self.overlay_tree.get_children())
        for index, item in enumerate(self.overlay_text_items):
            self.overlay_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    item.text,
                    OVERLAY_ANCHOR_LABELS.get(item.anchor, item.anchor),
                    "%.1f" % item.font_scale,
                    "%.1f" % item.start_seconds,
                    "%.1f" % item.end_seconds if item.end_seconds else "—",
                ),
            )

    def _overlay_settings(self) -> OverlaySettings:
        logo_path = self.overlay_logo_var.get().strip()
        logo_anchor_raw = self.overlay_logo_anchor_var.get().strip()
        logo = None
        if logo_path:
            try:
                logo = LogoOverlay(
                    path=logo_path,
                    anchor=logo_anchor_raw if logo_anchor_raw in OVERLAY_ANCHOR_LABELS else "BR",
                    scale_percent=float(self.overlay_logo_scale_var.get()),
                    opacity=float(self.overlay_logo_opacity_var.get()) / 100.0,
                    padding=int(self.overlay_logo_padding_var.get()),
                )
                logo.validate()
            except ValueError:
                logo = None
        return OverlaySettings(
            text_items=list(self.overlay_text_items), logo=logo, marquee=self._marquee_from_fields(),
        )

    # ------------------------------------------------------------------
    # Logo
    # ------------------------------------------------------------------

    def _overlay_browse_logo(self) -> None:
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="Select logo",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp"), ("All files", "*.*")],
        )
        if path:
            self.overlay_logo_var.set(path)

    def _overlay_remove_logo(self) -> None:
        self.overlay_logo_var.set("")

    # ------------------------------------------------------------------
    # Marquee
    # ------------------------------------------------------------------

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
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="Select transparent marquee PNG",
            filetypes=[("Transparent PNG", "*.png")],
        )
        if not path:
            return
        image = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if image is None or image.ndim != 3 or image.shape[2] != 4:
            messagebox.showerror(
                "Invalid marquee", "Only a PNG with an alpha/transparency channel is accepted."
            )
            return
        self.overlay_marquee_var.set(path)
        self._overlay_apply_marquee()

    def _overlay_apply_marquee(self) -> None:
        try:
            marquee = self._marquee_from_fields()
            if marquee is None:
                raise ValueError("Select a transparent PNG for the marquee.")
            image = cv2.imread(marquee.path, cv2.IMREAD_UNCHANGED)
            if image is None or image.ndim != 3 or image.shape[2] != 4:
                raise ValueError("Only a PNG with an alpha/transparency channel is accepted.")
        except ValueError as exc:
            messagebox.showerror("Invalid marquee", str(exc))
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
                raise ValueError("Select a transparent PNG first.")
        except ValueError as exc:
            messagebox.showerror("Marquee", str(exc))
            return
        self._refresh_preview()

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
