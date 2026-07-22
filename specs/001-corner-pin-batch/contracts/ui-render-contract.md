# UI and Renderer Contract

## GUI → Renderer

La GUI entrega un `RenderRequest` completamente validado y un `threading.Event`.
Después de iniciar el worker no modifica el request. Solo puede solicitar
cancelación activando el evento.

## Renderer → GUI

El renderer invoca un callback con `RenderEvent`; el callback se limita a poner
el evento en una cola. La GUI consume esa cola en el hilo principal.

Progreso de un render: composición ocupa 0–90 y multiplexado 90–100. El batch
calcula progreso global ponderado por frames conocidos; si faltan, usa elementos
completados.

## Output Contract

- Individual: `cam1.mp4`, `cam2.mp4`, `cam3.mp4`, `cam4.mp4` y opcionalmente
  `master.mp4`.
- Batch: `<input-stem>/master.mp4`.
- Una salida publicada es un MP4 reproducible con resolución de medio fondo,
  FPS de fuente (o 30 si falta) y audio AAC cuando la fuente contiene audio.
- No quedan archivos `.part`, temporales o directorios de trabajo al terminar.

## Failure Contract

Errores se convierten en un evento `failed` con mensaje para el usuario. Un fallo
de batch no modifica el estado de otros elementos. La cancelación produce
`cancelled`, nunca `failed`.
