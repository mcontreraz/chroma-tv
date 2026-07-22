# Data Model

## CalibrationProfile

- `id`: UUID string estable.
- `name`: string no vacío, único sin distinguir mayúsculas.
- `background_name`: nombre informativo del archivo.
- `background_size`: `[width, height]`, enteros positivos.
- `vertices`: cuatro polígonos; cada uno tiene cuatro pares `[x, y]` finitos.

Estados: creado → modificado (dirty) → guardado; puede eliminarse excepto durante
un render que use su snapshot.

## MasterEditSettings

- `generate_master`: booleano.
- `mode`: `sequential`, `custom` o `random`.
- `interval_seconds`: número finito mayor que cero.
- `custom_sequence`: lista no vacía de enteros 1–4.
- `seed`: entero.

## RenderRequest

- rutas de fondo, fuente y directorio de salida;
- snapshot inmutable de `vertices`;
- `MasterEditSettings`;
- `output_mode`: `individual` o `master_only`;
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
