"""Profile management: CRUD, migration, and dirty-state handling for ChromaTV."""

import json
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .models import (
    CalibrationProfile,
    FramingRect,
    MasterEditSettings,
    freeze_vertices,
)
from .persistence import CalibrationStore, SettingsStore
from .geometry import fit_rect_to_aspect, validate_framing_rects, validate_vertices


class ProfilePanelMixin:
    """Mixin providing profile CRUD, migration, and dirty-state prompts.

    Expects the host class to own:
      - profiles: List[CalibrationProfile], active_profile_id: Optional[str]
      - profile_store: CalibrationStore
      - profile_var, screen_count_var: tk.StringVar
      - profile_combo: ttk.Combobox
      - dirty: bool
      - background, vertices, framing_rects, background_var
      - action_buttons: list
      - Overlay helpers: _apply_overlay_settings, _overlay_settings
      - Canvas/state helpers: _stop_master_preview, _refresh_preview,
        _sync_coordinate_fields, _init_framing_rects,
        _update_screen_controls, _normalize_framing_rects
      - Geometry helpers: _background_size, _output_size
    """

    # ------------------------------------------------------------------
    # Profile index
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # New / Load / Save / Delete
    # ------------------------------------------------------------------

    def _new_profile(self) -> None:
        from .geometry import default_vertices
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

    # ------------------------------------------------------------------
    # Dirty state
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Random transitions UI
    # ------------------------------------------------------------------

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
