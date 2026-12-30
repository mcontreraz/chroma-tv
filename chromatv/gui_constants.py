"""Shared labels, mode maps and geometry helpers for the ChromaTV GUI."""

from typing import Tuple

from .geometry import normalize_rect


MODE_LABELS = {
    "Sequential": "sequential",
    "Custom": "custom",
    "Random": "random",
}
MODE_NAMES = {value: key for key, value in MODE_LABELS.items()}
TRANSITION_LABELS = {
    "Hard cut": "cut",
    "Crossfade": "crossfade",
    "Fade to black": "fade_black",
    "Wipe": "wipe",
    "Slide": "slide",
    "Zoom cross": "zoom_cross",
    "Blur cross": "blur_cross",
}
TRANSITION_NAMES = {value: key for key, value in TRANSITION_LABELS.items()}
POINT_NAMES = ("TL", "TR", "BR", "BL")


def point_in_rect(point: Tuple[float, float], rect: Tuple[float, float, float, float]) -> bool:
    x0, y0, x1, y1 = normalize_rect(rect)
    return x0 <= point[0] <= x1 and y0 <= point[1] <= y1
