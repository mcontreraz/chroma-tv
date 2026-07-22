#!/usr/bin/env python3
"""Genera un fondo de ejemplo (1280x720) con dos pantallas verdes."""
import cv2
import numpy as np

W, H = 1280, 720
VERDE = (0, 255, 0)  # BGR

fondo = np.full((H, W, 3), 30, dtype=np.uint8)

p1 = [(80, 80), (580, 80), (580, 360), (80, 360)]
p2 = [(680, 200), (1200, 200), (1200, 560), (680, 560)]
for poly in (p1, p2):
    cv2.fillPoly(fondo, [np.array(poly, dtype=np.int32)], VERDE)

cv2.rectangle(fondo, (0, 0), (W, H), (50, 50, 50), 4)
cv2.putText(fondo, "ChromaTV - sample bg", (40, 700),
            cv2.FONT_HERSHEY_SIMPLEX, 1.0, (200, 200, 200), 2)

cv2.imwrite("background.png", fondo)
print("background.png escrito", fondo.shape)