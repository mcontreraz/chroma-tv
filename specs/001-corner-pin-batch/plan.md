# Implementation Plan: Editor CRT Multicámara y Batch

**Branch**: `001-corner-pin-batch` | **Date**: 2026-07-21 | **Spec**: [spec.md](spec.md)

## Summary

Transformar el prototipo lineal en una aplicación de escritorio por capas. Un
canvas Tkinter presenta calibración y reproducción del máster, módulos puros
validan geometría y efectos, y un worker OpenCV genera solo el máster. FFmpeg
codifica directamente con VideoToolbox e integra audio cuando está disponible,
con fallback al escritor OpenCV y multiplexado posterior. Los perfiles se guardan como JSON
atómico; el batch reutiliza exactamente la misma solicitud por cada fuente.

## Technical Context

**Language/Version**: Python 3.8+

**Primary Dependencies**: tkinter/ttk, OpenCV 4.8+, NumPy 1.24+, FFmpeg/ffprobe,
VideoToolbox opcional en macOS

**Storage**: `config_vertices.json` para ruta de fondo, geometría y overlays de
perfil; `app_settings.json` para las últimas preferencias del máster

**Testing**: `unittest`, videos/imágenes sintéticos, `ffprobe`

**Target Platform**: macOS actual; código compatible con Windows y Linux

**Project Type**: aplicación de escritorio local

**Performance Goals**: preview interactivo en menos de 150 ms para el fondo de
ejemplo; memoria acotada a un frame compuesto y sus cuatro cuadrantes

**Constraints**: UI nunca bloqueada por render, un worker a la vez, procesamiento
offline, compatibilidad Python 3.8, salida transaccional; marquee limitado a PNG
con alfa y compuesto en coordenadas normalizadas después del zoom

**Scale/Scope**: 1–12 superficies, hasta 20 videos por lote verificado

## Constitution Check

- Layered Desktop Architecture: PASS; GUI, geometría, persistencia y render son
  módulos separados con requests/eventos.
- Deterministic Geometry: PASS; una validación compartida gobierna preview,
  perfiles y render.
- Responsive and Safe UI: PASS; worker, cola y eventos de cancelación.
- Transactional Media Outputs: PASS; temporales por trabajo y publicación final.
- Tests as Release Gates: PASS; unitarias, integración y render real incluidos.

Post-design check: PASS. No se requieren excepciones constitucionales.

## Project Structure

```text
chroma_tv.py
chromatv/
├── __init__.py
├── models.py
├── geometry.py
├── persistence.py
├── renderer.py
└── gui.py
tests/
├── test_geometry.py
├── test_persistence.py
├── test_sequencing.py
└── test_renderer.py
```

**Structure Decision**: paquete único de aplicación. `chroma_tv.py` queda como
entrypoint compatible; toda lógica comprobable vive fuera de Tkinter.

## Complexity Tracking

No hay violaciones. La separación en cinco módulos responde directamente a los
límites entre UI, datos, geometría y trabajo multimedia.
