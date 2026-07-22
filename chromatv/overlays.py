"""Text, logo and fixed marquee overlays composited onto master frames."""

from typing import Tuple

import cv2
import numpy as np

from .models import MarqueeOverlay, LogoOverlay, OverlaySettings, TextOverlay, OVERLAY_ANCHORS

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


def _load_transparent_png(path: str) -> np.ndarray:
    if not path.lower().endswith(".png"):
        raise ValueError("El marquee debe ser un archivo PNG transparente.")
    image = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError("No se pudo cargar el marquee: %s" % path)
    if image.ndim != 3 or image.shape[2] != 4:
        raise ValueError("El marquee debe ser un PNG con canal alfa/transparencia.")
    return image


def compose_marquee(frame: np.ndarray, marquee: MarqueeOverlay) -> np.ndarray:
    """Composite a freely stretched marquee in normalized frame coordinates."""
    marquee.validate()
    raw = _load_transparent_png(marquee.path)
    frame_h, frame_w = frame.shape[:2]
    x0 = int(round(marquee.x * frame_w))
    y0 = int(round(marquee.y * frame_h))
    x1 = int(round((marquee.x + marquee.width) * frame_w))
    y1 = int(round((marquee.y + marquee.height) * frame_h))
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(frame_w, x1), min(frame_h, y1)
    if x1 <= x0 or y1 <= y0:
        return frame
    resized = cv2.resize(raw, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
    rgb = resized[:, :, :3].astype(np.float32)
    alpha = resized[:, :, 3:4].astype(np.float32) / 255.0
    region = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = (rgb * alpha + region * (1.0 - alpha)).astype(np.uint8)
    return frame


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

    # Clip both the destination and matching logo source to frame bounds.
    # Bottom/right anchored logos can start at a negative coordinate when the
    # scaled image is larger than the output frame.
    frame_x0 = max(0, x0)
    frame_y0 = max(0, y0)
    frame_x1 = min(width, x0 + new_w)
    frame_y1 = min(height, y0 + new_h)
    if frame_x1 <= frame_x0 or frame_y1 <= frame_y0:
        return frame

    logo_x0 = frame_x0 - x0
    logo_y0 = frame_y0 - y0
    logo_x1 = logo_x0 + (frame_x1 - frame_x0)
    logo_y1 = logo_y0 + (frame_y1 - frame_y0)
    region = frame[frame_y0:frame_y1, frame_x0:frame_x1]
    alpha_region = alpha[logo_y0:logo_y1, logo_x0:logo_x1]
    rgb_region = rgb[logo_y0:logo_y1, logo_x0:logo_x1]
    blended = (rgb_region.astype(np.float32) * alpha_region + region.astype(np.float32) * (1.0 - alpha_region))
    frame[frame_y0:frame_y1, frame_x0:frame_x1] = blended.astype(np.uint8)
    return frame


def compose_overlays(
    frame: np.ndarray,
    settings: OverlaySettings,
    frame_index: int,
    fps: float,
) -> np.ndarray:
    """Apply overlays in-place after camera direction/zoom and return the frame.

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
    if settings.marquee is not None:
        compose_marquee(frame, settings.marquee)
    return frame
