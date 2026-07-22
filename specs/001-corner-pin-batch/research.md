# Research: Editor CRT Multicámara y Batch

## Vista previa sin Pillow

**Decision**: convertir frames BGR a RGB, redimensionarlos con OpenCV y entregar
PPM en memoria a `tkinter.PhotoImage`.

**Rationale**: mantiene las dependencias del SDD y funciona desde Python 3.8.

**Alternatives considered**: Pillow facilita la conversión, pero agrega una
dependencia que no es necesaria.

## Audio

**Decision**: OpenCV escribe video temporal y FFmpeg copia ese stream mientras
codifica la pista de audio original a AAC con mapeo opcional.

**Rationale**: OpenCV no conserva audio; el mapeo opcional también soporta
fuentes silenciosas.

**Alternatives considered**: PyAV agrega complejidad; omitir audio contradice el
requisito.

## Máster

**Decision**: seleccionar el cuadrante durante la misma pasada de composición y
escribir únicamente el frame elegido cuando la salida es master-only.

**Rationale**: evita crear y releer 4×N cámaras en batch.

**Alternatives considered**: concatenar cámaras al final multiplica I/O y espacio.

## Preview y efectos

**Decision**: usar un único `MasterDirector` para seleccionar cámara, aplicar zoom
central progresivo y componer corte, crossfade o fade a negro tanto en preview
como en render.

**Rationale**: evita divergencias entre aprobación visual y archivo final.

**Alternatives considered**: filtros FFmpeg posteriores no permiten reutilizar la
misma representación visual de forma simple en el canvas.

## Cantidad variable y detección

**Decision**: admitir 1–12 polígonos. Cuando el usuario habilita chroma, segmentar
verde en HSV, limpiar la máscara, obtener contornos grandes, aproximar cuatro
esquinas y ordenarlos por filas. Sin chroma se usa una cuadrícula editable.

**Rationale**: la segmentación por color es determinista para las imágenes del
proyecto; la detección genérica de “pantallas” confundiría otros rectángulos.

**Alternatives considered**: detección universal por bordes no ofrece confianza
suficiente sin un modelo especializado.

## Encuadre automático

**Decision**: calcular un rectángulo ajustado al bounding box del polígono,
expandirlo con un margen configurable, imponer el aspect ratio de salida y
escalar el recorte a la resolución fija configurada en `output_size`. Mostrar el
rectángulo en cian en el editor.

**Rationale**: conserva la resolución previa, elimina la dependencia del grid 2×2
y evita incluir CRT vecinos en una misma toma.

## Preview no bloqueante

**Decision**: capturar, componer y dirigir frames en un worker daemon; entregar a
Tkinter mediante una cola de tamaño dos que descarta frames atrasados.

**Rationale**: el canvas permanece interactivo aunque la composición sea más
lenta que el FPS fuente y la memoria queda acotada.

## Video detrás del CRT

**Decision**: dentro de cada polígono con cobertura chroma suficiente, reemplazar
verde con el frame proyectado y restaurar encima los píxeles no verdes originales.

**Rationale**: conserva reflejos y marcas del vidrio sin permitir que una pantalla
no-chroma tape completamente el video.

## Persistencia

**Decision**: JSON versionado escrito a un archivo hermano temporal seguido por
reemplazo atómico.

**Rationale**: una interrupción no puede truncar perfiles válidos.

**Alternatives considered**: un archivo por perfil complica selección y migración.

## Concurrencia

**Decision**: un worker `threading.Thread`, eventos de cancelación y una cola de
eventos consultada mediante `root.after`.

**Rationale**: Tkinter exige acceso a widgets desde el hilo principal.

**Alternatives considered**: multiproceso agrega serialización de frames y no es
necesario para un único trabajo activo.
