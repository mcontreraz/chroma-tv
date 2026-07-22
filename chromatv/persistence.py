"""Atomic JSON persistence for profiles and application settings."""

import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .geometry import default_framing_rects, validate_framing_rects, validate_vertices
from .models import (
    CalibrationProfile,
    MasterEditSettings,
    FramingRect,
    LogoOverlay,
    OverlaySettings,
    TextOverlay,
    freeze_vertices,
)


class AtomicJsonFile:
    def __init__(self, path: Path):
        self.path = Path(path)

    def read(self) -> Any:
        with self.path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    def write(self, value: Any) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(
            prefix=self.path.name + ".", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except Exception:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            raise


class CalibrationStore:
    VERSION = 1

    def __init__(self, path: Path):
        self.file = AtomicJsonFile(path)

    def load(
        self, legacy_background_size: Optional[Tuple[int, int]] = None
    ) -> Tuple[List[CalibrationProfile], Optional[str], bool]:
        if not self.file.path.exists():
            return [], None, False
        raw = self.file.read()
        migrated = False
        if isinstance(raw, list):
            size = legacy_background_size or self._infer_legacy_size(raw)
            raw = {
                "version": self.VERSION,
                "active_profile": "legacy-default",
                "profiles": [
                    {
                        "id": "legacy-default",
                        "name": "Predeterminada",
                        "background_name": "",
                        "background_size": list(size),
                        "vertices": raw,
                    }
                ],
            }
            migrated = True
        if not isinstance(raw, dict) or raw.get("version") != self.VERSION:
            raise ValueError("Versión de perfiles no compatible.")
        profiles = [self._profile_from_dict(item) for item in raw.get("profiles", [])]
        self._validate_unique_names(profiles)
        active = raw.get("active_profile")
        if active is not None and active not in {profile.id for profile in profiles}:
            active = None
        if migrated:
            self.save(profiles, active)
        return profiles, active, migrated

    def save(self, profiles: Sequence[CalibrationProfile], active_id: Optional[str]) -> None:
        self._validate_unique_names(profiles)
        identifiers = {profile.id for profile in profiles}
        if active_id is not None and active_id not in identifiers:
            raise ValueError("El perfil activo no existe.")
        payload = {
            "version": self.VERSION,
            "active_profile": active_id,
            "profiles": [self._profile_to_dict(profile) for profile in profiles],
        }
        self.file.write(payload)

    @staticmethod
    def new_profile(
        name: str,
        background_name: str,
        background_size: Tuple[int, int],
        vertices,
        framing_rects: Optional[Sequence[Sequence[float]]] = None,
    ) -> CalibrationProfile:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("El perfil necesita un nombre.")
        validated = validate_vertices(vertices, background_size)
        rects = CalibrationStore._resolve_rects(framing_rects, validated, background_size)
        return CalibrationProfile(
            id=str(uuid.uuid4()),
            name=clean_name,
            background_name=background_name,
            background_size=background_size,
            vertices=freeze_vertices(validated),
            framing_rects=rects,
        )

    @staticmethod
    def _resolve_rects(
        framing_rects: Optional[Sequence[Sequence[float]]],
        vertices,
        background_size: Tuple[int, int],
    ) -> Tuple[FramingRect, ...]:
        width, height = background_size
        aspect = width / float(height)
        screen_count = len(vertices)
        if framing_rects is None or len(framing_rects) == 0:
            rects = default_framing_rects(
                background_size, vertices, aspect, MasterEditSettings().framing_padding_percent
            )
        else:
            rects = tuple(tuple(float(v) for v in rect) for rect in framing_rects)
        return validate_framing_rects(rects, background_size, aspect, screen_count)

    @staticmethod
    def _profile_from_dict(item: Dict[str, Any]) -> CalibrationProfile:
        try:
            size = (int(item["background_size"][0]), int(item["background_size"][1]))
            vertices = freeze_vertices(validate_vertices(item["vertices"], size))
            name = str(item["name"]).strip()
            identifier = str(item["id"])
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise ValueError("El archivo contiene un perfil inválido.") from exc
        if not name or not identifier:
            raise ValueError("El perfil necesita nombre e identificador.")
        raw_rects = item.get("framing_rects")
        rects = CalibrationStore._resolve_rects(raw_rects, vertices, size)
        return CalibrationProfile(
            id=identifier,
            name=name,
            background_name=str(item.get("background_name", "")),
            background_size=size,
            vertices=vertices,
            framing_rects=rects,
        )

    @staticmethod
    def _profile_to_dict(profile: CalibrationProfile) -> Dict[str, Any]:
        validate_vertices(profile.vertices, profile.background_size)
        return {
            "id": profile.id,
            "name": profile.name,
            "background_name": profile.background_name,
            "background_size": list(profile.background_size),
            "vertices": [[[x, y] for x, y in polygon] for polygon in profile.vertices],
            "framing_rects": [list(rect) for rect in profile.framing_rects],
        }

    @staticmethod
    def _validate_unique_names(profiles: Sequence[CalibrationProfile]) -> None:
        names = [profile.name.casefold() for profile in profiles]
        if len(names) != len(set(names)):
            raise ValueError("Los nombres de perfiles deben ser únicos.")

    @staticmethod
    def _infer_legacy_size(raw) -> Tuple[int, int]:
        vertices = freeze_vertices(raw)
        max_x = max(point[0] for polygon in vertices for point in polygon)
        max_y = max(point[1] for polygon in vertices for point in polygon)
        return max(2, int(max_x) + 1), max(2, int(max_y) + 1)


class SettingsStore:
    VERSION = 6

    def __init__(self, path: Path):
        self.file = AtomicJsonFile(path)

    @staticmethod
    def _text_overlay_from_dict(raw: Dict[str, Any]) -> TextOverlay:
        color_raw = raw.get("color", [255, 255, 255])
        color = tuple(int(c) for c in color_raw)
        return TextOverlay(
            text=str(raw.get("text", "")),
            anchor=str(raw.get("anchor", "BL")),
            font_scale=float(raw.get("font_scale", 1.0)),
            color=color,
            thickness=int(raw.get("thickness", 2)),
            start_seconds=float(raw.get("start_seconds", 0.0)),
            end_seconds=float(raw.get("end_seconds", 0.0)),
        )

    @staticmethod
    def _logo_overlay_from_dict(raw: Dict[str, Any]) -> LogoOverlay:
        return LogoOverlay(
            path=str(raw.get("path", "")),
            anchor=str(raw.get("anchor", "BR")),
            scale_percent=float(raw.get("scale_percent", 100.0)),
            opacity=float(raw.get("opacity", 1.0)),
            padding=int(raw.get("padding", 10)),
        )

    @staticmethod
    def _overlay_settings_from_dict(raw: Optional[Dict[str, Any]]) -> OverlaySettings:
        if not raw:
            return OverlaySettings()
        items_raw = raw.get("text_items", [])
        items = tuple(SettingsStore._text_overlay_from_dict(item) for item in items_raw)
        logo_raw = raw.get("logo")
        logo = SettingsStore._logo_overlay_from_dict(logo_raw) if logo_raw else None
        return OverlaySettings(text_items=items, logo=logo)

    @staticmethod
    def _overlay_settings_to_dict(overlays: OverlaySettings) -> Dict[str, Any]:
        return {
            "text_items": [
                {
                    "text": item.text,
                    "anchor": item.anchor,
                    "font_scale": item.font_scale,
                    "color": list(item.color),
                    "thickness": item.thickness,
                    "start_seconds": item.start_seconds,
                    "end_seconds": item.end_seconds,
                }
                for item in overlays.text_items
            ],
            "logo": (
                {
                    "path": overlays.logo.path,
                    "anchor": overlays.logo.anchor,
                    "scale_percent": overlays.logo.scale_percent,
                    "opacity": overlays.logo.opacity,
                    "padding": overlays.logo.padding,
                }
                if overlays.logo is not None
                else None
            ),
        }

    def load(self) -> MasterEditSettings:
        if not self.file.path.exists():
            return MasterEditSettings()
        raw = self.file.read()
        if not isinstance(raw, dict) or raw.get("version") not in (1, 2, 3, 4, 5, self.VERSION):
            raise ValueError("Versión de preferencias no compatible.")
        pool_raw = raw.get("random_transition_pool")
        pool = tuple(pool_raw) if isinstance(pool_raw, (list, tuple)) else ()
        if not pool:
            pool = MasterEditSettings().random_transition_pool
        overlays_raw = raw.get("overlays")
        overlays = self._overlay_settings_from_dict(overlays_raw) if overlays_raw else OverlaySettings()
        settings = MasterEditSettings(
            mode=str(raw.get("mode", "sequential")),
            interval_seconds=float(raw.get("interval_seconds", 5.0)),
            custom_sequence=tuple(int(value) for value in raw.get("custom_sequence", [1, 2, 3, 4])),
            seed=int(raw.get("seed", 42)),
            transition=str(raw.get("transition", "cut")),
            transition_seconds=float(raw.get("transition_seconds", 0.5)),
            zoom_enabled=bool(raw.get("zoom_enabled", False)),
            zoom_percent=float(raw.get("zoom_percent", 8.0)),
            video_behind_screen=bool(raw.get("video_behind_screen", True)),
            framing_padding_percent=float(raw.get("framing_padding_percent", 35.0)),
            random_transitions=bool(raw.get("random_transitions", False)),
            random_transition_pool=pool,
            overlays=overlays,
        )
        settings.validate()
        return settings

    def save(self, settings: MasterEditSettings) -> None:
        settings.validate()
        self.file.write(
            {
                "version": self.VERSION,
                "mode": settings.mode,
                "interval_seconds": settings.interval_seconds,
                "custom_sequence": list(settings.custom_sequence),
                "seed": settings.seed,
                "transition": settings.transition,
                "transition_seconds": settings.transition_seconds,
                "zoom_enabled": settings.zoom_enabled,
                "zoom_percent": settings.zoom_percent,
                "video_behind_screen": settings.video_behind_screen,
                "framing_padding_percent": settings.framing_padding_percent,
                "random_transitions": settings.random_transitions,
                "random_transition_pool": list(settings.random_transition_pool),
                "overlays": self._overlay_settings_to_dict(settings.overlays),
            }
        )
