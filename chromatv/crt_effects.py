"""CRT-style effects applied to source video frames before screen compositing."""

from typing import Optional

import cv2
import numpy as np


def _apply_scanlines(frame: np.ndarray, intensity: float) -> np.ndarray:
    """Darken every other horizontal line to simulate CRT scanlines."""
    if intensity <= 0.0:
        return frame
    result = frame.astype(np.float32)
    mask = np.ones_like(result)
    mask[1::2, :] *= max(0.0, 1.0 - intensity)
    result = result * mask
    return np.clip(result, 0, 255).astype(np.uint8)


def _apply_glow(frame: np.ndarray, intensity: float) -> np.ndarray:
    """Add a blurred copy on top to simulate phosphor glow."""
    if intensity <= 0.0:
        return frame
    blurred = cv2.GaussianBlur(frame, (0, 0), sigmaX=3.0)
    result = frame.astype(np.float32) * (1.0 + intensity * 0.5) + blurred.astype(np.float32) * intensity
    return np.clip(result, 0, 255).astype(np.uint8)


def _apply_curvature(frame: np.ndarray, amount: float) -> np.ndarray:
    """Apply a subtle barrel distortion to the frame."""
    if amount <= 0.0:
        return frame
    height, width = frame.shape[:2]
    center_x, center_y = width / 2.0, height / 2.0
    max_radius = np.sqrt(center_x**2 + center_y**2)
    xs = np.arange(width, dtype=np.float32)
    ys = np.arange(height, dtype=np.float32)
    x_grid, y_grid = np.meshgrid(xs, ys)
    dx = (x_grid - center_x) / max_radius
    dy = (y_grid - center_y) / max_radius
    radius = np.sqrt(dx * dx + dy * dy)
    factor = 1.0 + amount * (radius * radius)
    map_x = center_x + dx * max_radius * factor
    map_y = center_y + dy * max_radius * factor
    return cv2.remap(frame, map_x.astype(np.float32), map_y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def apply_crt_effects(
    frame: np.ndarray,
    scanlines_enabled: bool,
    scanlines_intensity: float,
    glow_enabled: bool,
    glow_intensity: float,
    curvature_enabled: bool,
    curvature_amount: float,
) -> np.ndarray:
    """Apply selected CRT effects to a single video frame.

    The effects are applied to the source video before it is composited into
    the CRT screens, so the static background photo remains unaffected.
    """
    if not any((scanlines_enabled, glow_enabled, curvature_enabled)):
        return frame
    result = frame
    if curvature_enabled:
        result = _apply_curvature(result, curvature_amount)
    if glow_enabled:
        result = _apply_glow(result, glow_intensity)
    if scanlines_enabled:
        result = _apply_scanlines(result, scanlines_intensity)
    return result
