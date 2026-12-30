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
            raise ValueError("The overlay text cannot be empty.")
        if self.anchor not in OVERLAY_ANCHORS:
            raise ValueError("Invalid text anchor: %s" % self.anchor)
        if self.font_scale <= 0:
            raise ValueError("The font size must be positive.")
        if self.thickness < 1:
            raise ValueError("The thickness must be at least 1.")
        if self.start_seconds < 0 or self.end_seconds < 0:
            raise ValueError("Times cannot be negative.")
        if self.end_seconds > 0 and self.end_seconds < self.start_seconds:
            raise ValueError("The text end cannot be before its start.")
        if len(self.color) != 3 or not all(0 <= c <= 255 for c in self.color):
            raise ValueError("The color must be (B, G, R) with values 0-255.")


@dataclass(frozen=True)
class LogoOverlay:
    path: str = ""
    anchor: str = "BR"
    scale_percent: float = 100.0
    opacity: float = 1.0
    padding: int = 10

    def validate(self) -> None:
        if not self.path.strip():
            raise ValueError("The logo path cannot be empty.")
        if self.anchor not in OVERLAY_ANCHORS:
            raise ValueError("Invalid logo anchor: %s" % self.anchor)
        if self.scale_percent <= 0:
            raise ValueError("The logo scale must be positive.")
        if not 0.0 < self.opacity <= 1.0:
            raise ValueError("Opacity must be between 0 and 1.")
        if self.padding < 0:
            raise ValueError("Padding cannot be negative.")


@dataclass(frozen=True)
class MarqueeOverlay:
    path: str = ""
    x: float = 0.05
    y: float = 0.05
    width: float = 0.9
    height: float = 0.9

    def validate(self) -> None:
        if not self.path.strip():
            raise ValueError("The marquee path cannot be empty.")
        if not self.path.lower().endswith(".png"):
            raise ValueError("The marquee must be a transparent PNG file.")
        values = (self.x, self.y, self.width, self.height)
        if not all(isinstance(value, (int, float)) for value in values):
            raise ValueError("The marquee position and size must be numeric.")
        if self.x < 0 or self.y < 0 or self.width <= 0 or self.height <= 0:
            raise ValueError("The marquee position and size are invalid.")
        if self.x + self.width > 1.0 or self.y + self.height > 1.0:
            raise ValueError("The marquee must stay within the image.")


@dataclass(frozen=True)
class OverlaySettings:
    text_items: Tuple[TextOverlay, ...] = ()
    logo: Optional[LogoOverlay] = None
    marquee: Optional[MarqueeOverlay] = None

    def validate(self) -> None:
        for item in self.text_items:
            item.validate()
        if self.logo is not None:
            self.logo.validate()
        if self.marquee is not None:
            self.marquee.validate()

    @property
    def is_empty(self) -> bool:
        return not self.text_items and self.logo is None and self.marquee is None


class BatchStatus(str, Enum):
    PENDING = "Pending"
    PROCESSING = "Processing"
    COMPLETED = "Completed"
    FAILED = "Failed"
    SKIPPED = "Skipped"
    CANCELLED = "Canceled"


@dataclass(frozen=True)
class CalibrationProfile:
    id: str
    name: str
    background_name: str
    background_size: Tuple[int, int]
    vertices: Vertices
    framing_rects: Tuple[FramingRect, ...] = ()
    background_path: str = ""
    overlays: OverlaySettings = field(default_factory=OverlaySettings)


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
    output_size: Tuple[int, int] = (1920, 1080)
    ken_burns_enabled: bool = False
    ken_burns_zoom_start: float = 1.0
    ken_burns_zoom_end: float = 1.05
    ken_burns_seed: int = 42
    crt_scanlines_enabled: bool = False
    crt_scanlines_intensity: float = 0.3
    crt_glow_enabled: bool = False
    crt_glow_intensity: float = 0.3
    crt_curvature_enabled: bool = False
    crt_curvature_amount: float = 0.05
    fast_render_enabled: bool = True
    overlays: OverlaySettings = field(default_factory=OverlaySettings)

    def validate(self) -> None:
        if self.mode not in ("sequential", "custom", "random"):
            raise ValueError("Invalid master mode.")
        if self.interval_seconds <= 0:
            raise ValueError("The interval must be greater than zero.")
        if self.mode == "custom" and (
            not self.custom_sequence or any(c < 1 for c in self.custom_sequence)
        ):
            raise ValueError("The sequence must contain positive screen numbers.")
        if self.transition not in ALL_TRANSITIONS:
            raise ValueError("The selected transition is invalid.")
        if self.transition_seconds < 0:
            raise ValueError("The transition cannot have a negative duration.")
        if self.transition != "cut" and self.transition_seconds >= self.interval_seconds:
            raise ValueError("The transition must be shorter than each shot.")
        if not 0 <= self.zoom_percent <= 50:
            raise ValueError("Zoom must be between 0% and 50%.")
        if not 0 <= self.framing_padding_percent <= 200:
            raise ValueError("The framing margin must be between 0% and 200%.")
        if not isinstance(self.output_size, (list, tuple)) or len(self.output_size) != 2:
            raise ValueError("The output resolution must be (width, height).")
        out_w, out_h = int(self.output_size[0]), int(self.output_size[1])
        if out_w < 2 or out_h < 2:
            raise ValueError("The output resolution must be at least 2x2.")
        if out_w % 2 != 0 or out_h % 2 != 0:
            raise ValueError("The output resolution requires even dimensions.")
        if self.ken_burns_zoom_start < 1.0 or self.ken_burns_zoom_end < 1.0:
            raise ValueError("Ken Burns zoom must be at least 1.0 (no zoom).")
        if self.ken_burns_zoom_start > 2.0 or self.ken_burns_zoom_end > 2.0:
            raise ValueError("Ken Burns zoom cannot exceed 2.0.")
        if not 0.0 <= self.crt_scanlines_intensity <= 1.0:
            raise ValueError("Scanlines intensity must be between 0 and 1.")
        if not 0.0 <= self.crt_glow_intensity <= 1.0:
            raise ValueError("Glow intensity must be between 0 and 1.")
        if not 0.0 <= self.crt_curvature_amount <= 0.5:
            raise ValueError("Curvature must be between 0 and 0.5.")
        if self.random_transitions:
            if not 1 <= len(self.random_transition_pool) <= len(ALL_TRANSITIONS):
                raise ValueError(
                    "Select at least one transition for the random draw."
                )
            invalid = [
                name
                for name in self.random_transition_pool
                if name not in ALL_TRANSITIONS
            ]
            if invalid:
                raise ValueError(
                    "Invalid random-draw transitions: %s" % ", ".join(sorted(invalid))
                )
            has_blend = any(
                name != "cut" for name in self.random_transition_pool
            )
            if has_blend and self.transition_seconds >= self.interval_seconds:
                raise ValueError(
                    "The transition duration must be shorter than each shot."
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
    profile_name: str = ""


def freeze_vertices(vertices: Sequence[Sequence[Sequence[float]]]) -> Vertices:
    """Convert a 1–12 screen sequence into the immutable public shape."""
    polygons: List[Polygon] = []
    if not 1 <= len(vertices) <= 12:
        raise ValueError("Between 1 and 12 screens are required.")
    for polygon in vertices:
        if len(polygon) != 4:
            raise ValueError("Each screen requires four vertices.")
        points = tuple((float(p[0]), float(p[1])) for p in polygon)
        polygons.append(points)  # type: ignore[arg-type]
    return tuple(polygons)  # type: ignore[return-value]
