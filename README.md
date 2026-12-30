# ChromaTV

Aplicación de escritorio para **proyectar un video sobre las pantallas de una
fotografía** (p. ej. una pared de televisores CRT) y exportar un único MP4
editado como si fuera una grabación multicámara real.

Sirve para producir ese efecto sin filmar las pantallas: calibras dónde está
cada pantalla en la foto, la app deforma el video sobre cada superficie con
perspectiva (*corner pin*), y luego cambia automáticamente de una pantalla a
otra como lo haría un montaje multicámara — con zoom, transiciones, efectos
CRT y overlays — generando un máster final con el audio del video original.

> No reemplaza el video por chroma key: cada pantalla se define con cuatro
> vértices y el video se proyecta sobre ese cuadrilátero. La detección de
> superficies verdes es solo una ayuda opcional para ubicar esos vértices.

## ¿Para qué sirve?

- **Simular una instalación de CRTs**: que un video parezca estar sonando en
  televisores viejos de una foto, con los brillos del vidrio incluidos.
- **Montaje multicámara automático**: una sola pasada genera un video editado
  que salta entre pantallas con un patrón, transiciones y efectos.
- **Reutilizar calibraciones**: calibras una foto una vez (un *perfil*) y
  aplicas el mismo montaje a decenas de videos, en lote, sin recalibrar.

## Cómo funciona

Hay dos conceptos de geometría **separados** (es la idea central del diseño,
ver [`docs/ADR-0001-architecture.md`](docs/ADR-0001-architecture.md)):

1. **Proyección** — el cuadrilátero de 4 vértices de cada pantalla. Define
   dónde aparece el video *dentro* de la foto. Se edita arrastrando esquinas
   o con valores X/Y exactos (traslación, escala, rotación).
2. **Encuadre de toma** — un rectángulo por pantalla (el rectángulo cian del
   editor) que define qué porción de la foto se convierte en la toma de esa
   cámara en el máster. Es arrastrable, conserva siempre el aspecto de la
   resolución de salida y se guarda en el perfil, independiente de la
   proyección.

El render procesa cada frame así: proyecta el video sobre todas las
pantallas → recorta la vista de la cámara activa según su encuadre →
`MasterDirector` aplica corte/transición, zoom progresivo y Ken Burns →
efectos CRT → overlays fijos → codificación H.264/AAC. La previsualización
usa **exactamente el mismo director y los mismos efectos** que el render
final, así que lo que ves es lo que se exporta.

## Funciones principales

- **1 a 12 pantallas** calibradas con corner pin; detección automática
  opcional de superficies verdes chroma al cargar la foto (actualiza el
  número de pantallas solo).
- **Perfiles reutilizables** con nombre: guardan foto de fondo, calibración,
  encuadres y overlays. Cambiar de video conserva la calibración.
- **Máster multicámara**: patrones secuencial, personalizado
  (`1,3,2,4,1`) y aleatorio reproducible con semilla (sin cámaras repetidas
  consecutivas); intervalo y transición en segundos; 7 transiciones
  (corte, fundido cruzado, fundido a negro, barrido, deslizamiento, zoom
  cruzado y desenfoque cruzado, también sorteables al azar).
- **Movimiento por toma**: zoom progresivo y efecto Ken Burns (zoom + paneo
  con semilla propia, reiniciado en cada corte).
- **Efectos CRT** opcionales: scanlines, brillo de fósforo (*glow*) y
  curvatura de pantalla, cada uno con intensidad ajustable.
- **Video detrás del vidrio/reflejos**: el video reemplaza el verde, pero los
  reflejos y brillos no verdes del CRT quedan por encima (solo cuando la
  superficie tiene suficiente chroma para separar ambas capas).
- **Overlays** sobre la imagen final (tras cámara y zoom, por lo que quedan
  fijos): texto/suscripción con ventana de tiempo, logo con alfa y marquee
  PNG transparente redimensionable libremente (tecla `M` en el canvas).
- **Audio preservado**: el audio del video fuente se copia como AAC en el
  MP4 final.
- **Por lote**: una cola de videos genera `<nombre>/<nombre>.mp4` por video
  con el perfil y patrón actuales — o con un perfil guardado al azar por
  video si activas esa opción —; acepta rutas pegadas como texto y un fallo
  no detiene el resto.
- **Render rápido (VideoToolbox)** en macOS: H.264 ~12 Mbps por hardware,
  con reintento automático por software si el encoder no está disponible.
- **Seguro ante fallos**: la publicación es transaccional (el MP4 anterior
  sobrevive si el render se cancela o falla) y la UI nunca se bloquea
  durante el procesamiento.

Genera **exactamente un MP4 por trabajo**, nombrado desde el video fuente
(`<nombre-del-video>.mp4`).

## Requisitos

- Python 3.8 o superior con Tkinter
- OpenCV y NumPy: `pip install -r requirements.txt`
- `ffmpeg` y `ffprobe` disponibles en `PATH`

## Uso

```bash
python chroma_tv.py
```

1. Elige entre 1 y 12 pantallas y carga una imagen de fondo y un video.
2. Si `Detectar pantallas chroma al cargar` está activo, las superficies
   verdes se detectan y el selector se actualiza automáticamente; si no,
   calza las zonas iniciales a mano.
3. Selecciona una pantalla (o cicla con `Tab` / `Shift+Tab`) y arrastra sus
   esquinas o el polígono completo; usa los campos X/Y y los controles de
   traslación, escala y rotación para ajustes exactos.
4. Ajusta el rectángulo cian de encuadre de cada pantalla: es exactamente lo
   que entrará en su toma (`Margen por defecto %` y `Restablecer encuadre
   activo` lo regeneran desde el polígono).
5. Guarda la calibración con un nombre. Cambiar el video conserva sus puntos.
6. Configura patrón, zoom, transición, efectos CRT y overlays; usa
   `Previsualizar máster` (sin audio) para revisar el montaje.
7. Genera el máster con `Renderizar máster`, un único MP4 con el nombre del
   video fuente.

El panel derecho tiene desplazamiento vertical. Si la ventana o pantalla no
muestra todos los controles, usa la barra lateral o la rueda/trackpad.

## Perfiles y datos locales

Los perfiles se guardan en `config_vertices.json` (versionado, con migración
automática de versiones anteriores). Cada perfil conserva la ruta completa
del fondo, la calibración, los encuadres por pantalla y sus overlays
(texto/suscripción, logo y marquee); **no** guarda el video ni el destino.
Al cargar un perfil, el fondo y los overlays se restauran automáticamente.
Las últimas opciones del máster se guardan aparte en `app_settings.json`.
Ambos archivos son datos locales ignorados por Git y se escriben de forma
atómica.

El marquee acepta exclusivamente archivos PNG con canal alfa. Desde la
pestaña `Overlays` puede posicionarse mediante porcentajes o editarse
directamente sobre el canvas con la tecla `M`: arrastra el cuerpo para
moverlo y cualquiera de las cuatro esquinas para cambiar libremente ancho
y alto.

## Limitaciones conocidas

- La detección automática solo funciona con superficies verdes chroma; en
  fotos sin chroma la calibración es manual.
- La previsualización no tiene audio ni pausa/seeking; el audio va solo en
  el MP4 renderizado.
- El video siempre **rellena** el cuadrilátero destino: aún no hay modos
  contain/cover que conserven el aspecto del video fuente.
- La resolución de salida es configurable (`output_size`, por defecto
  1920×1080) e independiente de la resolución del fondo; los recortes
  pequeños se escalan Lanczos/Cúbico.
- Ken Burns usa easing lineal; no hay curvas de aceleración.
- Sin instalador: se ejecuta desde el código fuente.

## Arquitectura

Tkinter solo en el hilo principal; toda la composición de video ocurre fuera
de la UI (cola de 2 frames, los obsoletos se descartan). Preview y render
comparten `MasterDirector` y la misma cadena de efectos.

| Módulo | Responsabilidad |
|---|---|
| `chromatv/gui.py` + mixins `gui_*` | Shell de la app y paneles (canvas, perfiles, máster, lote, overlays) |
| `chromatv/geometry.py` | Validación, detección chroma, proyección perspectiva y vistas de cámara |
| `chromatv/renderer.py` | Secuenciación, transiciones, escritura, audio FFmpeg, publicación transaccional |
| `chromatv/crt_effects.py` / `ken_burns.py` / `overlays.py` | Efectos posteriores y composición de overlays |
| `chromatv/persistence.py` | Stores JSON versionados y atómicos |
| `chromatv/models.py` | Contratos inmutables de settings, perfiles y requests |

La decisión y sus consecuencias están en
[`docs/ADR-0001-architecture.md`](docs/ADR-0001-architecture.md); el estado
vigente del proyecto, en [`docs/HANDOFF.md`](docs/HANDOFF.md).

## Pruebas

Las pruebas corren headless desde CLI (no abren ventanas):

```bash
python -m unittest discover -s tests -v
```

La especificación y el diseño se encuentran en
[`specs/001-corner-pin-batch`](specs/001-corner-pin-batch/).

## Licencia

Publicado bajo la licencia MIT — ver [`LICENSE`](LICENSE).
