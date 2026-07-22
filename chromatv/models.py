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

OVERLAY_ANCHORS = ("TL", "TR", "BL", "BR", "C")


@dataclass(frozen=True)
class TextOverlay:
    text: str = ""
    anchor: str = "BL"
    font_scale: float = 1.0
    color: Tuple[int, int, int] = (255, 255, 255)
    thickness: int = 2
    start_seconds: float = 0.0
    end_seconds: float = 0.0

    def validate(self) -> None:
        if not self.text.strip():
            raise ValueError("El texto del overlay no puede estar vacío.")
        if self.anchor not in OVERLAY_ANCHORS:
            raise ValueError("Anclaje de texto no válido: %s" % self.anchor)
        if self.font_scale <= 0:
            raise ValueError("El tamaño de fuente debe ser positivo.")
        if self.thickness < 1:
            raise ValueError("El grosor debe ser al menos 1.")
        if self.start_seconds < 0 or self.end_seconds < 0:
            raise ValueError("Los tiempos no pueden ser negativos.")
        if self.end_seconds > 0 and self.end_seconds < self.start_seconds:
            raise ValueError("El fin del texto no puede ser anterior al inicio.")
        if len(self.color) != 3 or not all(0 <= c <= 255 for c in self.color):
            raise ValueError("El color debe ser (B, G, R) con valores 0-255.")


@dataclass(frozen=True)
class LogoOverlay:
    path: str = ""
    anchor: str = "BR"
    scale_percent: float = 100.0
    opacity: float = 1.0
    padding: int = 10

    def validate(self) -> None:
        if not self.path.strip():
            raise ValueError("La ruta del logo no puede estar vacía.")
        if self.anchor not in OVERLAY_ANCHORS:
            raise ValueError("Anclaje de logo no válido: %s" % self.anchor)
        if self.scale_percent <= 0:
            raise ValueError("La escala del logo debe ser positiva.")
        if not 0.0 < self.opacity <= 1.0:
            raise ValueError("La opacidad debe estar entre 0 y 1.")
        if self.padding < 0:
            raise ValueError("El padding no puede ser negativo.")


@dataclass(frozen=True)
class OverlaySettings:
    text_items: Tuple[TextOverlay, ...] = ()
    logo: Optional[LogoOverlay] = None

    def validate(self) -> None:
        for item in self.text_items:
            item.validate()
        if self.logo is not None:
            self.logo.validate()

    @property
    def is_empty(self) -> bool:
        return not self.text_items and self.logo is None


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
    overlays: OverlaySettings = field(default_factory=OverlaySettings)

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
        self.overlays.validate()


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
