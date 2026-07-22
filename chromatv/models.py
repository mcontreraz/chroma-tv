"""Shared immutable data contracts for ChromaTV."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple


Point = Tuple[float, float]
Polygon = Tuple[Point, Point, Point, Point]
Vertices = Tuple[Polygon, ...]
FramingRect = Tuple[float, float, float, float]

ALL_TRANSITIONS = (
    "cut", "crossfade", "fade_black", "wipe", "slide", "zoom_cross", "blur_cross"
)
RANDOM_TRANSITION_POOL_DEFAULT = (
    "crossfade", "fade_black", "wipe", "slide", "zoom_cross", "blur_cross"
)


class BatchStatus(str, Enum):
    PENDING = "Pendiente"
    PROCESSING = "Procesando"
    COMPLETED = "Completado"
    FAILED = "Fallido"
    SKIPPED = "Omitido"
    CANCELLED = "Cancelado"


@dataclass(frozen=True)
class CalibrationProfile:
    id: str
    name: str
    background_name: str
    background_size: Tuple[int, int]
    vertices: Vertices
    framing_rects: Tuple[FramingRect, ...] = ()


@dataclass(frozen=True)
class MasterEditSettings:
    mode: str = "sequential"
    interval_seconds: float = 5.0
    custom_sequence: Tuple[int, ...] = (1, 2, 3, 4)
    seed: int = 42
    transition: str = "cut"
    transition_seconds: float = 0.5
    zoom_enabled: bool = False
    zoom_percent: float = 8.0
    video_behind_screen: bool = True
    framing_padding_percent: float = 35.0
    random_transitions: bool = False
    random_transition_pool: Tuple[str, ...] = RANDOM_TRANSITION_POOL_DEFAULT

    def validate(self) -> None:
        if self.mode not in ("sequential", "custom", "random"):
            raise ValueError("Modo de máster no válido.")
        if self.interval_seconds <= 0:
            raise ValueError("El intervalo debe ser mayor que cero.")
        if self.mode == "custom" and (
            not self.custom_sequence or any(c < 1 for c in self.custom_sequence)
        ):
            raise ValueError("La secuencia debe contener números de pantalla positivos.")
        if self.transition not in ALL_TRANSITIONS:
            raise ValueError("La transición seleccionada no es válida.")
        if self.transition_seconds < 0:
            raise ValueError("La transición no puede tener duración negativa.")
        if self.transition != "cut" and self.transition_seconds >= self.interval_seconds:
            raise ValueError("La transición debe durar menos que cada toma.")
        if not 0 <= self.zoom_percent <= 50:
            raise ValueError("El zoom debe estar entre 0% y 50%.")
        if not 0 <= self.framing_padding_percent <= 200:
            raise ValueError("El margen de encuadre debe estar entre 0% y 200%.")
        if self.random_transitions:
            if not 1 <= len(self.random_transition_pool) <= len(ALL_TRANSITIONS):
                raise ValueError(
                    "Selecciona al menos una transición para el sorteo aleatorio."
                )
            invalid = [
                name
                for name in self.random_transition_pool
                if name not in ALL_TRANSITIONS
            ]
            if invalid:
                raise ValueError(
                    "Transiciones de sorteo no válidas: %s" % ", ".join(sorted(invalid))
                )
            has_blend = any(
                name != "cut" for name in self.random_transition_pool
            )
            if has_blend and self.transition_seconds >= self.interval_seconds:
                raise ValueError(
                    "La duración de transición debe ser menor que cada toma."
                )


@dataclass(frozen=True)
class RenderRequest:
    background_path: str
    video_path: str
    output_dir: str
    vertices: Vertices
    master: MasterEditSettings = field(default_factory=MasterEditSettings)
    framing_rects: Tuple[FramingRect, ...] = ()


@dataclass(frozen=True)
class RenderEvent:
    kind: str
    progress: Optional[float] = None
    message: str = ""
    outputs: Tuple[str, ...] = ()
    data: Dict[str, Any] = field(default_factory=dict)


@dataclass
class BatchItem:
    source_path: str
    output_dir: str = ""
    status: BatchStatus = BatchStatus.PENDING
    progress: float = 0.0
    message: str = ""
    frame_count: int = 0


def freeze_vertices(vertices: Sequence[Sequence[Sequence[float]]]) -> Vertices:
    """Convert a 1–12 screen sequence into the immutable public shape."""
    polygons: List[Polygon] = []
    if not 1 <= len(vertices) <= 12:
        raise ValueError("Se requieren entre 1 y 12 pantallas.")
    for polygon in vertices:
        if len(polygon) != 4:
            raise ValueError("Cada pantalla requiere cuatro vértices.")
        points = tuple((float(p[0]), float(p[1])) for p in polygon)
        polygons.append(points)  # type: ignore[arg-type]
    return tuple(polygons)  # type: ignore[return-value]
