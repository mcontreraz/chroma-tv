# Data Model

## CalibrationProfile

- `id`: UUID string estable.
- `name`: string no vacío, único sin distinguir mayúsculas.
- `background_name`: nombre informativo del archivo.
- `background_size`: `[width, height]`, enteros positivos.
- `vertices`: entre 1 y 12 polígonos; cada uno tiene cuatro pares `[x, y]` finitos.

Estados: creado → modificado (dirty) → guardado; puede eliminarse excepto durante
un render que use su snapshot.

## MasterEditSettings

- `mode`: `sequential`, `custom` o `random`.
- `interval_seconds`: número finito mayor que cero.
- `custom_sequence`: lista no vacía de enteros 1–4.
- `seed`: entero.
- `transition`: `cut`, `crossfade`, `fade_black`, `wipe`, `slide`, `zoom_cross`
  o `blur_cross`.
- `transition_seconds`: número no negativo y menor que la toma.
- `zoom_enabled`: booleano.
- `zoom_percent`: número entre 0 y 50.
- `video_behind_screen`: conserva detalles no verdes sobre el video cuando el
  polígono contiene chroma suficiente.
- `framing_padding_percent`: expansión del encuadre alrededor del polígono entre
  0 y 200 antes de imponer la relación de aspecto de salida.
- `output_size`: `[width, height]` pares enteros, mínimo 2×2; define la resolución
  fija del video de salida independientemente del fondo.
- `ken_burns_enabled`, `ken_burns_zoom_start`, `ken_burns_zoom_end`, `ken_burns_seed`:
  activan y configuran un efecto Ken Burns (zoom+pan sutil) sobre el máster
- `fast_render_enabled`: solicita codificación H.264 por VideoToolbox con fallback
  automático al pipeline compatible por software.
  final, reproducible en preview y render.
- `crt_scanlines_enabled`, `crt_scanlines_intensity`, `crt_glow_enabled`,
  `crt_glow_intensity`, `crt_curvature_enabled`, `crt_curvature_amount`:
  activan efectos CRT sobre el video fuente antes de componerlo en las pantallas,
  sin afectar la foto de fondo.

## RenderRequest

- rutas de fondo, fuente y directorio de salida;
- snapshot inmutable de `vertices`;
- `MasterEditSettings`; toda solicitud produce únicamente `<video-name>.mp4`;
- política de reemplazo ya resuelta por la UI.

## RenderEvent

- `kind`: `status`, `progress`, `completed`, `failed` o `cancelled`;
- `progress`: 0–100 cuando aplica;
- `message` y lista opcional de salidas.

## BatchItem

- ruta fuente y subcarpeta de destino;
- estado: pending → processing → completed/failed/skipped/cancelled;
- progreso, mensaje y frame count estimado.

## Persisted Stores

`config_vertices.json` contiene `version`, `active_profile` y `profiles`.
`app_settings.json` contiene `version` y las preferencias de máster. Ningún store
contiene rutas de videos de entrada ni la cola batch.
