#!/usr/bin/env python3
"""
ChromaTV - Compone un video sobre multiples pantallas marcadas con verde
en una imagen de fondo (tecnica de chroma key para ubicar pantallas).

Flujo:
  1. Carga el fondo y detecta las zonas verdes (chroma).
  2. Quita el verde del fondo -> bg_sin_verde.
  3. Para cada frame del video, lo deforma con transformacion de perspectiva
     hacia cada pantalla y lo suma en un lienzo.
  4. Enmascara el lienzo con la mascara verde y lo compone sobre el fondo.
"""

import cv2
import numpy as np

# --- Configuracion ---
INPUT_VIDEO = "video/input.mp4"
BACKGROUND_IMG = "assets/background.png"
OUTPUT_VIDEO = "output.mp4"

# Pantallas manuales (opcional): cuadrilateros destino en coordenadas
# del fondo, con 4 esquinas (TL, TR, BR, BL). Si la lista esta vacia,
# se autodetectan desde el verde chroma.
PANTALLAS_MANUALES = [
    # np.array([[100, 100], [400, 100], [400, 300], [100, 300]], dtype=np.float32),
]

# Rangos HSV del verde chroma
VERDE_INF = np.array([40, 40, 40], dtype=np.uint8)
VERDE_SUP = np.array([80, 255, 255], dtype=np.uint8)

AREA_MINIMA = 1000  # area minima de un contorno verde para considerarlo pantalla


def extraer_verde(fondo_bgr):
    """Devuelve (mascara_verde, fondo_sin_verde)."""
    hsv = cv2.cvtColor(fondo_bgr, cv2.COLOR_BGR2HSV)
    mascara = cv2.inRange(hsv, VERDE_INF, VERDE_SUP)
    kernel = np.ones((5, 5), np.uint8)
    mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, kernel)
    mascara = cv2.morphologyEx(mascara, cv2.MORPH_CLOSE, kernel)
    fondo_sin_verde = fondo_bgr.copy()
    fondo_sin_verde[mascara > 0] = 0
    return mascara, fondo_sin_verde


def ordenar_esquinas(pts):
    """Ordena 4 puntos como TL, TR, BR, BL (sentido horario desde TL)."""
    pts = np.array(pts, dtype=np.float32).reshape(4, 2)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).sum(axis=1)
    tl = pts[np.argmin(s)]
    br = pts[np.argmax(s)]
    tr = pts[np.argmin(d)]
    bl = pts[np.argmax(d)]
    return np.array([tl, tr, br, bl], dtype=np.float32)


def detectar_pantallas(mascara_verde):
    """Autodetecta cuadrilateros desde los contornos verdes."""
    contornos, _ = cv2.findContours(
        mascara_verde, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    pantallas = []
    for c in contornos:
        if cv2.contourArea(c) < AREA_MINIMA:
            continue
        eps = 0.02 * cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, eps, True)
        if len(approx) == 4:
            pantallas.append(ordenar_esquinas(approx.reshape(4, 2)))
    return pantallas


def procesar_composicion():
    cap = cv2.VideoCapture(INPUT_VIDEO)
    if not cap.isOpened():
        raise RuntimeError(f"No se pudo abrir el video: {INPUT_VIDEO}")

    fondo = cv2.imread(BACKGROUND_IMG)
    if fondo is None:
        raise RuntimeError(f"No se pudo leer el fondo: {BACKGROUND_IMG}")
    alto_bg, ancho_bg = fondo.shape[:2]

    mascara_verde, bg_sin_verde = extraer_verde(fondo)
    dst_pts_list = PANTALLAS_MANUALES or detectar_pantallas(mascara_verde)
    if not dst_pts_list:
        raise RuntimeError("No se definieron ni detectaron pantallas destino.")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    out = cv2.VideoWriter(
        OUTPUT_VIDEO,
        cv2.VideoWriter_fourcc(*'mp4v'),
        fps,
        (ancho_bg, alto_bg),
    )

    # Bucle de procesamiento de frames
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        alto_f, ancho_f = frame.shape[:2]
        src_pts = np.array(
            [[0, 0], [ancho_f, 0], [ancho_f, alto_f], [0, alto_f]],
            dtype=np.float32,
        )
        lienzo = np.zeros((alto_bg, ancho_bg, 3), dtype=np.uint8)

        # Iteracion sobre topologia de pantallas
        for dst_pts in dst_pts_list:
            matriz = cv2.getPerspectiveTransform(src_pts, dst_pts)
            frame_warped = cv2.warpPerspective(frame, matriz, (ancho_bg, alto_bg))
            lienzo = cv2.add(lienzo, frame_warped)

        # Composicion Final
        videos_masked = cv2.bitwise_and(lienzo, lienzo, mask=mascara_verde)
        out.write(cv2.add(bg_sin_verde, videos_masked))

    # Liberacion de memoria
    cap.release()
    out.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    procesar_composicion()