"""Text and logo overlays composited onto master frames."""

from typing import Tuple

import cv2
import numpy as np

from .models import LogoOverlay, OverlaySettings, TextOverlay, OVERLAY_ANCHORS

_FONT = cv2.FONT_HERSHEY_SIMPLEX


def _anchor_position(
    anchor: str,
    frame_w: int,
    frame_h: int,
    text_size: Tuple[int, int],
    padding: int,
) -> Tuple[int, int]:
    """Return (x, y) baseline for text / top-left for logo at the given anchor."""
    tw, th = text_size
    if anchor == "TL":
        return padding, padding + th
    if anchor == "TR":
        return frame_w - tw - padding, padding + th
    if anchor == "BL":
        return padding, frame_h - padding
    if anchor == "BR":
        return frame_w - tw - padding, frame_h - padding
    # C — center
    return (frame_w - tw) // 2, (frame_h + th) // 2


def _draw_text(frame: np.ndarray, item: TextOverlay, padding: int = 12) -> np.ndarray:
    height, width = frame.shape[:2]
    (tw, th), baseline = cv2.getTextSize(item.text, _FONT, item.font_scale, item.thickness)
    x, y = _anchor_position(item.anchor, width, height, (tw, th), padding)
    # Outline (black) for readability
    cv2.putText(frame, item.text, (x, y), _FONT, item.font_scale, (0, 0, 0), item.thickness + 2, cv2.LINE_AA)
    # Actual text
    b, g, r = item.color
    cv2.putText(frame, item.text, (x, y), _FONT, item.font_scale, (b, g, r), item.thickness, cv2.LINE_AA)
    return frame


def _load_logo(path: str) -> np.ndarray:
    logo = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if logo is None:
        raise ValueError("No se pudo cargar el logo: %s" % path)
    return logo


def _draw_logo(frame: np.ndarray, logo: LogoOverlay) -> np.ndarray:
    height, width = frame.shape[:2]
    raw = _load_logo(logo.path)
    orig_h, orig_w = raw.shape[:2]
    new_w = max(2, int(round(orig_w * logo.scale_percent / 100.0)))
    new_h = max(2, int(round(orig_h * logo.scale_percent / 100.0)))
    resized = cv2.resize(raw, (new_w, new_h), interpolation=cv2.INTER_AREA)

    has_alpha = resized.ndim == 3 and resized.shape[2] == 4
    if has_alpha:
        alpha = resized[:, :, 3:4].astype(np.float32) / 255.0 * logo.opacity
        rgb = resized[:, :, :3]
    else:
        alpha = np.full((new_h, new_w, 1), logo.opacity, dtype=np.float32)
        rgb = resized

    # Position
    pad = logo.padding
    if logo.anchor == "TL":
        x0, y0 = pad, pad
    elif logo.anchor == "TR":
        x0, y0 = width - new_w - pad, pad
    elif logo.anchor == "BL":
        x0, y0 = pad, height - new_h - pad
    elif logo.anchor == "BR":
        x0, y0 = width - new_w - pad, height - new_h - pad
    else:  # C
        x0, y0 = (width - new_w) // 2, (height - new_h) // 2

    # Clip to frame bounds
    x1 = min(width, x0 + new_w)
    y1 = min(height, y0 + new_h)
    cx1 = x1 - x0
    cy1 = y1 - y0
    if cx1 <= 0 or cy1 <= 0:
        return frame
    region = frame[y0:y1, x0:x1]
    alpha_region = alpha[:cy1, :cx1]
    rgb_region = rgb[:cy1, :cx1]
    blended = (rgb_region.astype(np.float32) * alpha_region + region.astype(np.float32) * (1.0 - alpha_region))
    frame[y0:y1, x0:x1] = blended.astype(np.uint8)
    return frame


def compose_overlays(
    frame: np.ndarray,
    settings: OverlaySettings,
    frame_index: int,
    fps: float,
) -> np.ndarray:
    """Apply text and logo overlays in-place and return the frame.

    Skips items that are out of their time window (end_seconds=0 means until end).
    """
    if settings.is_empty:
        return frame
    seconds = frame_index / fps if fps > 0 else 0.0
    for item in settings.text_items:
        if item.end_seconds > 0 and seconds > item.end_seconds:
            continue
        if seconds < item.start_seconds:
            continue
        _draw_text(frame, item)
    if settings.logo is not None:
        _draw_logo(frame, settings.logo)
    return frame