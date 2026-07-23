"""Pure geometry and frame composition helpers."""

import math
from typing import Sequence, Tuple

import cv2
import numpy as np

from .models import FramingRect, Vertices, freeze_vertices


MIN_POLYGON_AREA = 25.0
MIN_RECT_SIDE = 2.0
ASPECT_TOLERANCE = 0.02


def normalize_rect(rect: Sequence[float]) -> FramingRect:
    """Return a rect as (x0, y0, x1, y1) with x0 <= x1 and y0 <= y1."""
    x0, y0, x1, y1 = (float(value) for value in rect)
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def clamp_rect(rect: FramingRect, image_size: Tuple[int, int]) -> FramingRect:
    """Clamp a rect to image bounds without changing its size when possible."""
    width, height = image_size
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    if w > width:
        x0, x1 = 0.0, float(width)
    else:
        x0 = max(0.0, min(x0, width - w))
        x1 = x0 + w
    if h > height:
        y0, y1 = 0.0, float(height)
    else:
        y0 = max(0.0, min(y0, height - h))
        y1 = y0 + h
    return (x0, y0, x1, y1)


def fit_rect_to_aspect(
    rect: Sequence[float], image_size: Tuple[int, int], aspect_ratio: float
) -> FramingRect:
    """Adjust a framing rect to an aspect ratio while preserving its center."""
    width, height = image_size
    if aspect_ratio <= 0 or not math.isfinite(aspect_ratio):
        raise ValueError("La relación de aspecto del encuadre debe ser positiva.")
    if len(rect) != 4 or not all(math.isfinite(float(value)) for value in rect):
        raise ValueError("El encuadre tiene coordenadas inválidas.")
    x0, y0, x1, y1 = normalize_rect(rect)
    rect_width = x1 - x0
    rect_height = y1 - y0
    if rect_width < MIN_RECT_SIDE or rect_height < MIN_RECT_SIDE:
        raise ValueError("El encuadre es demasiado pequeño.")
    if rect_width > width or rect_height > height:
        raise ValueError("El encuadre es mayor que el fondo.")
    current_ratio = rect_width / rect_height
    if abs(current_ratio - aspect_ratio) / aspect_ratio <= ASPECT_TOLERANCE:
        return clamp_rect((x0, y0, x1, y1), image_size)

    center_x = (x0 + x1) / 2.0
    center_y = (y0 + y1) / 2.0
    if current_ratio > aspect_ratio:
        target_width = rect_width
        target_height = target_width / aspect_ratio
        if target_height > height:
            target_height = float(height)
            target_width = target_height * aspect_ratio
    else:
        target_height = rect_height
        target_width = target_height * aspect_ratio
        if target_width > width:
            target_width = float(width)
            target_height = target_width / aspect_ratio
    fitted = (
        center_x - target_width / 2.0,
        center_y - target_height / 2.0,
        center_x + target_width / 2.0,
        center_y + target_height / 2.0,
    )
    return clamp_rect(fitted, image_size)


def translate_rect(
    rect: FramingRect, dx: float, dy: float, image_size: Tuple[int, int]
) -> FramingRect:
    """Translate a rect by (dx, dy) keeping it inside the image."""
    width, height = image_size
    x0, y0, x1, y1 = normalize_rect(rect)
    w, h = x1 - x0, y1 - y0
    if not math.isfinite(dx) or not math.isfinite(dy):
        raise ValueError("El desplazamiento del encuadre debe ser finito.")
    x0 = max(0.0, min(x0 + dx, width - w))
    y0 = max(0.0, min(y0 + dy, height - h))
    return (x0, y0, x0 + w, y0 + h)


_RECT_CORNERS = ((0, 1), (2, 1), (2, 3), (0, 3))  # TL, TR, BR, BL index into (x0,y0,x1,y1)
_DIAGONAL = {0: 2, 1: 3, 2: 0, 3: 1}


def resize_rect_keep_aspect(
    rect: FramingRect,
    corner_index: int,
    point: Tuple[float, float],
    image_size: Tuple[int, int],
    aspect_ratio: float,
) -> FramingRect:
    """Resize a rect by moving one corner, keeping the opposite fixed and the
    output aspect ratio locked. The result stays inside the image bounds."""
    if corner_index not in (0, 1, 2, 3):
        raise ValueError("El vértice de encuadre debe estar entre 0 y 3.")
    if aspect_ratio <= 0 or not math.isfinite(aspect_ratio):
        raise ValueError("La relación de aspecto del encuadre debe ser positiva.")
    width, height = image_size
    x0, y0, x1, y1 = normalize_rect(rect)
    points = (x0, y0, x1, y1)
    opp = _DIAGONAL[corner_index]
    ox, oy = points[_RECT_CORNERS[opp][0]], points[_RECT_CORNERS[opp][1]]
    corner_x, corner_y = points[_RECT_CORNERS[corner_index][0]], points[_RECT_CORNERS[corner_index][1]]
    sign_x = 1.0 if corner_x >= ox else -1.0
    sign_y = 1.0 if corner_y >= oy else -1.0
    desired_w = abs(point[0] - ox)
    desired_h = abs(point[1] - oy)
    if desired_w >= desired_h * aspect_ratio:
        w = desired_w if desired_w > 0 else MIN_RECT_SIDE
    else:
        w = (desired_h if desired_h > 0 else MIN_RECT_SIDE) * aspect_ratio
    w = max(MIN_RECT_SIDE, w)
    # Clamp to image bounds while preserving aspect (shrink the paired dimension).
    if sign_x > 0:
        w = min(w, float(width) - ox)
    else:
        w = min(w, ox)
    if sign_y > 0:
        w = min(w, (float(height) - oy) * aspect_ratio)
    else:
        w = min(w, oy * aspect_ratio)
    w = max(max(MIN_RECT_SIDE, MIN_RECT_SIDE * aspect_ratio), w)
    h = w / aspect_ratio
    nx = ox + sign_x * w
    ny = oy + sign_y * h
    x0, y0, x1, y1 = (min(ox, nx), min(oy, ny), max(ox, nx), max(oy, ny))
    return clamp_rect((x0, y0, x1, y1), image_size)


def resize_rect_by_bottom_edge(
    rect: FramingRect,
    point: Tuple[float, float],
    image_size: Tuple[int, int],
    aspect_ratio: float,
) -> FramingRect:
    """Resize a rect by dragging its bottom edge, keeping aspect ratio.

    The top edge stays fixed. The width grows to match the new height
    (or shrinks if pulled up), anchored at the horizontal center.
    The result stays inside the image bounds.
    """
    if aspect_ratio <= 0 or not math.isfinite(aspect_ratio):
        raise ValueError("La relación de aspecto del encuadre debe ser positiva.")
    width, height = image_size
    x0, y0, x1, y1 = normalize_rect(rect)
    cx = (x0 + x1) / 2.0
    top = y0
    bottom = point[1]
    desired_h = bottom - top
    if desired_h < MIN_RECT_SIDE:
        desired_h = MIN_RECT_SIDE
    desired_w = desired_h * aspect_ratio
    # Clamp height to image bounds, then width accordingly.
    max_h = float(height) - top
    desired_h = min(desired_h, max_h)
    desired_w = desired_h * aspect_ratio
    # Clamp width to image bounds, shrinking height if needed.
    max_w = float(width)
    if desired_w > max_w:
        desired_w = max_w
        desired_h = desired_w / aspect_ratio
    desired_w = max(MIN_RECT_SIDE * aspect_ratio, desired_w)
    desired_h = desired_w / aspect_ratio
    new_x0 = cx - desired_w / 2.0
    new_x1 = cx + desired_w / 2.0
    new_y0 = top
    new_y1 = top + desired_h
    new_x0 = max(0.0, new_x0)
    new_x1 = min(float(width), new_x1)
    new_y0 = max(0.0, new_y0)
    new_y1 = min(float(height), new_y1)
    new_w = new_x1 - new_x0
    new_h = new_y1 - new_y0
    if new_w < MIN_RECT_SIDE * aspect_ratio or new_h < MIN_RECT_SIDE:
        # Fall back to the original rect if the constrained resize is too small.
        return clamp_rect(rect, image_size)
    return (new_x0, new_y0, new_x1, new_y1)


def validate_framing_rects(
    rects: Sequence[Sequence[float]],
    image_size: Tuple[int, int],
    aspect_ratio: float,
    screen_count: int,
) -> Tuple[FramingRect, ...]:
    """Validate per-screen camera rectangles and return them normalized."""
    width, height = image_size
    if width < 2 or height < 2:
        raise ValueError("Las dimensiones del fondo no son válidas.")
    if aspect_ratio <= 0:
        raise ValueError("La relación de aspecto del encuadre debe ser positiva.")
    if not 1 <= screen_count <= 12:
        raise ValueError("El número de pantallas debe estar entre 1 y 12.")
    rects_list = list(rects)
    if len(rects_list) != screen_count:
        raise ValueError(
            "Se esperaban %d encuadres pero se recibieron %d."
            % (screen_count, len(rects_list))
        )
    normalized = []
    for index, rect in enumerate(rects_list):
        if len(rect) != 4 or not all(math.isfinite(float(v)) for v in rect):
            raise ValueError("El encuadre %d tiene coordenadas inválidas." % (index + 1))
        x0, y0, x1, y1 = normalize_rect(rect)
        w, h = x1 - x0, y1 - y0
        if w < MIN_RECT_SIDE or h < MIN_RECT_SIDE:
            raise ValueError("El encuadre %d es demasiado pequeño." % (index + 1))
        if x0 < 0 or y0 < 0 or x1 > width or y1 > height:
            raise ValueError("El encuadre %d queda fuera del fondo." % (index + 1))
        ratio = w / h
        if abs(ratio - aspect_ratio) / aspect_ratio > ASPECT_TOLERANCE:
            raise ValueError(
                "El encuadre %d no respeta la relación de aspecto de salida." % (index + 1)
            )
        normalized.append((x0, y0, x1, y1))
    return tuple(normalized)


def as_array(vertices: Sequence[Sequence[Sequence[float]]]) -> np.ndarray:
    array = np.asarray(vertices, dtype=np.float32)
    if array.ndim != 3 or not 1 <= array.shape[0] <= 12 or array.shape[1:] != (4, 2):
        raise ValueError("La calibración debe contener entre 1 y 12 pantallas de 4 puntos.")
    return array


def validate_vertices(
    vertices: Sequence[Sequence[Sequence[float]]],
    image_size: Tuple[int, int],
    minimum_area: float = MIN_POLYGON_AREA,
) -> np.ndarray:
    """Validate and return vertices as float32 without mutating the input."""
    width, height = image_size
    if width < 2 or height < 2:
        raise ValueError("Las dimensiones del fondo no son válidas.")
    array = as_array(vertices).copy()
    if not np.isfinite(array).all():
        raise ValueError("Las coordenadas deben ser finitas.")
    if (
        (array[:, :, 0] < 0).any()
        or (array[:, :, 0] > width - 1).any()
        or (array[:, :, 1] < 0).any()
        or (array[:, :, 1] > height - 1).any()
    ):
        raise ValueError("Todos los vértices deben permanecer dentro del fondo.")
    for index, polygon in enumerate(array):
        contour = np.rint(polygon).astype(np.int32).reshape((-1, 1, 2))
        if abs(cv2.contourArea(polygon)) < minimum_area:
            raise ValueError("La pantalla %d es demasiado pequeña." % (index + 1))
        if not cv2.isContourConvex(contour):
            raise ValueError("La pantalla %d debe ser un cuadrilátero convexo." % (index + 1))
    return array


def default_vertices(
    image_size: Tuple[int, int], screen_count: int = 4, margin_ratio: float = 0.16
) -> Vertices:
    if not 1 <= screen_count <= 12:
        raise ValueError("El número de pantallas debe estar entre 1 y 12.")
    width, height = image_size
    columns = int(math.ceil(math.sqrt(screen_count)))
    rows = int(math.ceil(screen_count / columns))
    cell_w, cell_h = width / float(columns), height / float(rows)
    result = []
    for index in range(screen_count):
        row, col = divmod(index, columns)
        x0, y0 = col * cell_w, row * cell_h
        mx, my = cell_w * margin_ratio, cell_h * margin_ratio
        x1, y1 = x0 + cell_w - mx, y0 + cell_h - my
        x0, y0 = x0 + mx, y0 + my
        result.append(((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    return freeze_vertices(result)


def order_quad(points: Sequence[Sequence[float]]) -> np.ndarray:
    points_array = np.asarray(points, dtype=np.float32).reshape(4, 2)
    sums = points_array.sum(axis=1)
    differences = np.diff(points_array, axis=1).reshape(-1)
    return np.array(
        [
            points_array[np.argmin(sums)],
            points_array[np.argmin(differences)],
            points_array[np.argmax(sums)],
            points_array[np.argmax(differences)],
        ],
        dtype=np.float32,
    )


def detect_chroma_screens(background: np.ndarray, maximum: int = 12) -> Vertices:
    """Detect green chroma regions and return ordered quadrilaterals."""
    if background is None or background.ndim != 3:
        raise ValueError("El fondo no es válido para detección chroma.")
    hsv = cv2.cvtColor(background[:, :, :3], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([35, 55, 45]), np.array([90, 255, 255]))
    kernel = np.ones((7, 7), dtype=np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    minimum_area = background.shape[0] * background.shape[1] * 0.001
    candidates = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < minimum_area:
            continue
        approximation = cv2.approxPolyDP(contour, 0.025 * cv2.arcLength(contour, True), True)
        if len(approximation) == 4:
            quad = order_quad(approximation.reshape(4, 2))
        else:
            quad = order_quad(cv2.boxPoints(cv2.minAreaRect(contour)))
        candidates.append((area, quad))
    candidates.sort(key=lambda item: item[0], reverse=True)
    quads = [item[1] for item in candidates[:maximum]]
    if not quads:
        raise ValueError("No se encontraron superficies verdes suficientemente grandes.")
    median_height = float(np.median([np.ptp(quad[:, 1]) for quad in quads]))
    row_tolerance = max(20.0, median_height * 0.6)
    rows = []
    for quad in sorted(quads, key=lambda item: float(item[:, 1].mean())):
        center_y = float(quad[:, 1].mean())
        if rows and abs(center_y - np.mean([float(item[:, 1].mean()) for item in rows[-1]])) <= row_tolerance:
            rows[-1].append(quad)
        else:
            rows.append([quad])
    ordered = []
    for row in rows:
        ordered.extend(sorted(row, key=lambda item: float(item[:, 0].mean())))
    return freeze_vertices(ordered)


def replace_point(
    vertices: Sequence[Sequence[Sequence[float]]],
    screen: int,
    point: int,
    value: Tuple[float, float],
    image_size: Tuple[int, int],
) -> Vertices:
    array = as_array(vertices).copy()
    array[screen, point] = value
    validate_vertices(array, image_size)
    return freeze_vertices(array)


def translate_polygon(
    vertices: Sequence[Sequence[Sequence[float]]],
    screen: int,
    dx: float,
    dy: float,
    image_size: Tuple[int, int],
) -> Vertices:
    array = as_array(vertices).copy()
    array[screen] += np.array([dx, dy], dtype=np.float32)
    validate_vertices(array, image_size)
    return freeze_vertices(array)


def scale_polygon(
    vertices: Sequence[Sequence[Sequence[float]]],
    screen: int,
    factor: float,
    image_size: Tuple[int, int],
) -> Vertices:
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("La escala debe ser mayor que cero.")
    array = as_array(vertices).copy()
    center = array[screen].mean(axis=0)
    array[screen] = center + (array[screen] - center) * factor
    validate_vertices(array, image_size)
    return freeze_vertices(array)


def rotate_polygon(
    vertices: Sequence[Sequence[Sequence[float]]],
    screen: int,
    degrees: float,
    image_size: Tuple[int, int],
) -> Vertices:
    if not math.isfinite(degrees):
        raise ValueError("El ángulo debe ser finito.")
    array = as_array(vertices).copy()
    center = array[screen].mean(axis=0)
    radians = math.radians(degrees)
    rotation = np.array(
        [[math.cos(radians), -math.sin(radians)], [math.sin(radians), math.cos(radians)]],
        dtype=np.float32,
    )
    array[screen] = np.dot(array[screen] - center, rotation.T) + center
    validate_vertices(array, image_size)
    return freeze_vertices(array)


def point_in_polygon(point: Tuple[float, float], polygon: Sequence[Sequence[float]]) -> bool:
    contour = np.asarray(polygon, dtype=np.float32)
    return cv2.pointPolygonTest(contour, point, False) >= 0


def compose_frame(
    background: np.ndarray,
    frame: np.ndarray,
    vertices: Sequence[Sequence[Sequence[float]]],
    preserve_screen_foreground: bool = False,
) -> np.ndarray:
    """Project one frame into every calibrated polygon."""
    return FrameCompositor(
        background,
        vertices,
        preserve_screen_foreground=preserve_screen_foreground,
    ).compose(frame)


class FrameCompositor:
    """Prepared perspective compositor for a fixed background and calibration."""

    def __init__(
        self,
        background: np.ndarray,
        vertices: Sequence[Sequence[Sequence[float]]],
        preserve_screen_foreground: bool = False,
    ):
        if background is None or background.ndim != 3:
            raise ValueError("El fondo no es válido.")
        height = background.shape[0] - background.shape[0] % 2
        width = background.shape[1] - background.shape[1] % 2
        self.background = background[:height, :width, :3]
        self.height = height
        self.width = width
        self.points = validate_vertices(vertices, (width, height))
        self._source_size = None
        self._matrices = ()
        self._masks = []
        self._restore_masks = []

        chroma_mask = None
        if preserve_screen_foreground:
            hsv = cv2.cvtColor(self.background, cv2.COLOR_BGR2HSV)
            chroma_mask = cv2.inRange(
                hsv, np.array([35, 55, 45]), np.array([90, 255, 255])
            )
            # Apply morphological open to remove small green noise, matching
            # the cleanup done by detect_chroma_screens. We deliberately skip
            # CLOSE here — it would fill small non-green holes (reflections,
            # glare) that the "video behind glass" feature is meant to preserve.
            kernel = np.ones((7, 7), dtype=np.uint8)
            chroma_mask = cv2.morphologyEx(chroma_mask, cv2.MORPH_OPEN, kernel)
        for polygon in self.points:
            mask = np.zeros((height, width), dtype=np.uint8)
            cv2.fillPoly(mask, [np.rint(polygon).astype(np.int32)], 255)

            restore_mask = None
            if chroma_mask is not None:
                inside = mask > 0
                area = int(np.count_nonzero(inside))
                green_inside = inside & (chroma_mask > 0)
                if area and np.count_nonzero(green_inside) / float(area) >= 0.15:
                    # Build a non-green foreground mask inside the polygon and
                    # erode it by 2 px so borderline pixels (green bleeding at
                    # edges) don't punch through the projected video.
                    non_green = (inside & (chroma_mask == 0)).astype(np.uint8) * 255
                    restore_mask = cv2.erode(
                        non_green, np.ones((3, 3), dtype=np.uint8),
                    )
            self._restore_masks.append(restore_mask)

            # Erode the projection mask by 1 px so the video stays strictly
            # inside the polygon, away from green→non-green edge gradients
            # that cause ghost borders.
            mask = cv2.erode(mask, np.ones((3, 3), dtype=np.uint8))
            self._masks.append(mask)

    def _perspective_matrices(self, frame_width: int, frame_height: int):
        source_size = (frame_width, frame_height)
        if source_size != self._source_size:
            source = np.array(
                [
                    [0, 0],
                    [frame_width - 1, 0],
                    [frame_width - 1, frame_height - 1],
                    [0, frame_height - 1],
                ],
                dtype=np.float32,
            )
            self._matrices = tuple(
                cv2.getPerspectiveTransform(source, polygon) for polygon in self.points
            )
            self._source_size = source_size
        return self._matrices

    def compose(self, frame: np.ndarray) -> np.ndarray:
        """Project a source frame using cached geometry and foreground masks."""
        frame_height, frame_width = frame.shape[:2]
        if frame_width < 2 or frame_height < 2:
            raise ValueError("El frame de video no tiene dimensiones válidas.")
        canvas = self.background.copy()
        matrices = self._perspective_matrices(frame_width, frame_height)
        for matrix, mask, restore_mask in zip(matrices, self._masks, self._restore_masks):
            warped = cv2.warpPerspective(frame, matrix, (self.width, self.height))
            cv2.copyTo(warped, mask, canvas)
            if restore_mask is not None:
                cv2.copyTo(self.background, restore_mask, canvas)
        return canvas


def default_framing_rects(
    image_size: Tuple[int, int],
    vertices: Sequence[Sequence[Sequence[float]]],
    aspect_ratio: float,
    padding_percent: float = 35.0,
) -> Tuple[FramingRect, ...]:
    """Derive default per-screen framing rectangles from the screen polygons."""
    return screen_view_rects(image_size, vertices, aspect_ratio, padding_percent)


def camera_views(
    frame: np.ndarray,
    rects: Sequence[Sequence[float]],
    output_size: Tuple[int, int],
    indices: Sequence[int] = None,
):
    """Crop requested framing rectangles and resize them to output size."""
    height, width = frame.shape[:2]
    out_width, out_height = output_size
    if out_width < 2 or out_height < 2:
        raise ValueError("La resolución de salida es demasiado pequeña.")
    requested = set(range(len(rects))) if indices is None else set(indices)
    if any(index < 0 or index >= len(rects) for index in requested):
        raise ValueError("El índice de cámara queda fuera del rango disponible.")
    views = [None] * len(rects)
    interpolation = cv2.INTER_AREA if out_width <= width and out_height <= height else cv2.INTER_LANCZOS4
    for index, (x0, y0, x1, y1) in enumerate(rects):
        if index not in requested:
            continue
        ix0 = max(0, int(round(x0)))
        iy0 = max(0, int(round(y0)))
        ix1 = min(width, max(ix0 + 2, int(round(x1))))
        iy1 = min(height, max(iy0 + 2, int(round(y1))))
        crop = frame[iy0:iy1, ix0:ix1]
        views[index] = cv2.resize(
            crop, (out_width, out_height), interpolation=interpolation
        )
    return tuple(views)


def centered_screen_views(
    frame: np.ndarray,
    vertices: Sequence[Sequence[Sequence[float]]],
    output_size: Tuple[int, int] = None,
    padding_percent: float = 35.0,
):
    """Create equal-size camera views tightly framed around every screen."""
    height, width = frame.shape[:2]
    out_width, out_height = output_size or (width // 2, height // 2)
    if out_width < 2 or out_height < 2:
        raise ValueError("La resolución de salida es demasiado pequeña.")
    rectangles = screen_view_rects(
        (width, height),
        vertices,
        out_width / float(out_height),
        padding_percent,
    )
    interpolation = cv2.INTER_AREA if out_width <= width and out_height <= height else cv2.INTER_LANCZOS4
    views = []
    for x0, y0, x1, y1 in rectangles:
        crop = frame[y0:y1, x0:x1]
        views.append(cv2.resize(crop, (out_width, out_height), interpolation=interpolation))
    return tuple(views)


def screen_view_rects(
    image_size: Tuple[int, int],
    vertices: Sequence[Sequence[Sequence[float]]],
    aspect_ratio: float,
    padding_percent: float = 35.0,
):
    """Return in-bounds camera rectangles containing each screen polygon."""
    width, height = image_size
    if aspect_ratio <= 0:
        raise ValueError("La relación de aspecto del encuadre debe ser positiva.")
    if not 0 <= padding_percent <= 200:
        raise ValueError("El margen de encuadre debe estar entre 0% y 200%.")
    rectangles = []
    expansion = 1.0 + padding_percent / 100.0
    for polygon in as_array(vertices):
        min_x, min_y = polygon.min(axis=0)
        max_x, max_y = polygon.max(axis=0)
        center_x, center_y = polygon.mean(axis=0)
        crop_width = max(2.0, (max_x - min_x) * expansion)
        crop_height = max(2.0, (max_y - min_y) * expansion)
        if crop_width / crop_height < aspect_ratio:
            crop_width = crop_height * aspect_ratio
        else:
            crop_height = crop_width / aspect_ratio
        if crop_width > width:
            crop_width = float(width)
            crop_height = crop_width / aspect_ratio
        if crop_height > height:
            crop_height = float(height)
            crop_width = crop_height * aspect_ratio
        x0 = min(max(0, int(round(center_x - crop_width / 2.0))), max(0, int(width - crop_width)))
        y0 = min(max(0, int(round(center_y - crop_height / 2.0))), max(0, int(height - crop_height)))
        x1 = min(width, max(x0 + 2, int(round(x0 + crop_width))))
        y1 = min(height, max(y0 + 2, int(round(y0 + crop_height))))
        rectangles.append((x0, y0, x1, y1))
    return tuple(rectangles)
