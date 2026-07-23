# ChromaTV

Aplicación de escritorio para proyectar un video sobre cuatro pantallas CRT,
guardar calibraciones reutilizables y generar másteres multicámara.
No usa chroma key: cada superficie se define con cuatro vértices.

## Requisitos

- Python 3.8 o superior con Tkinter
- OpenCV y NumPy (`pip install -r requirements.txt`)
- `ffmpeg` y `ffprobe` disponibles en `PATH`

## Uso

```bash
python chroma_tv.py
```

1. Elige entre 1 y 12 pantallas y carga una imagen de fondo y un video.
   Si `Detectar pantallas chroma al cargar` está activo, las superficies verdes
   se detectan y el selector se actualiza automáticamente.
2. Selecciona una pantalla y arrastra sus esquinas o el polígono completo.
3. Usa los campos X/Y, traslación, escala o rotación para ajustes exactos.
4. Guarda la calibración con un nombre. Cambiar el video conserva sus puntos.
5. Configura patrón, zoom y transición; usa `Previsualizar máster`.
6. Genera un único MP4 con el nombre del video fuente cuando el montaje esté listo.

El panel derecho tiene desplazamiento vertical. Si la ventana o pantalla no
muestra todos los controles, usa la barra lateral o la rueda/trackpad.

En `Procesamiento por lote`, agrega varios videos. El programa crea
`<nombre-del-video>/<nombre-del-video>.mp4` para cada uno con el perfil y patrón
actuales. Un fallo no detiene los demás elementos.

Los perfiles se guardan en `config_vertices.json`. Cada perfil conserva la ruta
completa del fondo, la calibración, los encuadres y sus overlays de
texto/suscripción, logo y marquee; no guarda el video ni el destino. Al cargar
un perfil, el fondo y esos overlays se restauran automáticamente. Las últimas
opciones del máster se guardan aparte en `app_settings.json`. Ambos archivos son
datos locales ignorados por Git.

El marquee acepta exclusivamente archivos PNG con canal alfa. Desde la pestaña
`Overlays` puede posicionarse mediante porcentajes o editarse directamente sobre
el canvas con la tecla `M`: arrastra el cuerpo para moverlo y cualquiera de las
cuatro esquinas para cambiar libremente ancho y alto. Se aplica después de la
cámara y del zoom, por lo que permanece fijo sobre la imagen final.

## Máster

- **Secuencial**: 1, 2, 3, 4 y vuelve a comenzar.
- **Personalizado**: una lista como `1,3,2,4,1`.
- **Aleatorio**: reproducible con semilla y sin cámaras consecutivas iguales.

El intervalo y la duración de transición se expresan en segundos.
También se puede aplicar zoom progresivo por toma, fundido cruzado o fundido a
negro, barrido horizontal, deslizamiento, zoom cruzado o desenfoque cruzado. La
duración de una transición debe ser menor que la toma.

Cada toma del máster es un recorte de media imagen centrado automáticamente en
la pantalla activa. El rectángulo cian muestra exactamente qué entrará en la
toma; `Margen encuadre %` permite acercarlo o alejarlo para excluir otros CRT.
La detección automática requiere una superficie verde; para
fotografías sin chroma se crean zonas iniciales que deben corregirse manualmente.
Con `Video detrás del vidrio/reflejos`, el verde se reemplaza por video y los
brillos no verdes del CRT vuelven a superponerse. La opción solo se aplica cuando
la superficie contiene suficiente chroma para separar ambas capas.

`Render rápido (VideoToolbox)` acelera únicamente la generación final en macOS
y produce H.264 con audio AAC. Si el encoder de hardware no está disponible, el
programa repite automáticamente el trabajo mediante el pipeline compatible por
software; la previsualización no cambia.

## Pruebas

```bash
python -m unittest discover -s tests -v
```

La especificación y el diseño se encuentran en
[`specs/001-corner-pin-batch`](specs/001-corner-pin-batch/).
