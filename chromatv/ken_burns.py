"""Ken Burns effect: slow zoom and pan over the final composed frame."""

import random
from typing import Tuple

import cv2
import numpy as np


def _random_offsets(seed: int) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Return two reproducible normalized offsets in [-1, 1] for pan start/end."""
    rng = random.Random(seed)
    start = (rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0))
    end = (rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0))
    return start, end


def _interpolate(value_a: float, value_b: float, progress: float) -> float:
    """Linear interpolation between two values."""
    return value_a + (value_b - value_a) * max(0.0, min(1.0, progress))


def apply_ken_burns(
    frame: np.ndarray,
    progress: float,
    enabled: bool,
    zoom_start: float,
    zoom_end: float,
    seed: int,
) -> np.ndarray:
    """Apply a subtle zoom+pan transform to the frame.

    Parameters
    ----------
    frame:
        Input image (BGR or BGRA).
    progress:
        0.0 at the beginning of the clip, 1.0 at the end.
    enabled:
        If False, returns the frame unchanged.
    zoom_start, zoom_end:
        Scale factors. 1.0 means no zoom; values greater than 1.0 zoom in.
    seed:
        Seed for reproducible random pan direction.

    Returns
    -------
    Transformed frame with the same shape as the input.
    """
    if not enabled:
        return frame
    height, width = frame.shape[:2]
    if width < 2 or height < 2:
        return frame
    scale = _interpolate(zoom_start, zoom_end, progress)
    if scale <= 1.0:
        return frame
    (start_x, start_y), (end_x, end_y) = _random_offsets(seed)
    offset_x = _interpolate(start_x, end_x, progress)
    offset_y = _interpolate(start_y, end_y, progress)
    # Translate the enlarged image back toward the output origin. Offsets in
    # [-1, 1] select a crop between the two extremes without exposing borders.
    tx = -(offset_x + 1.0) / 2.0 * (scale - 1.0) * width
    ty = -(offset_y + 1.0) / 2.0 * (scale - 1.0) * height
    matrix = np.array(
        [[scale, 0.0, tx], [0.0, scale, ty]], dtype=np.float32
    )
    return cv2.warpAffine(
        frame, matrix, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )
