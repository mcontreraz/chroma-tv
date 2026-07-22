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
6. Genera únicamente `master.mp4` cuando el montaje esté listo.

El panel derecho tiene desplazamiento vertical. Si la ventana o pantalla no
muestra todos los controles, usa la barra lateral o la rueda/trackpad.

En `Procesamiento por lote`, agrega varios videos. El programa crea
`<nombre-del-video>/master.mp4` para cada uno con el perfil y patrón actuales.
Un fallo no detiene los demás elementos.

Los perfiles se guardan en `config_vertices.json` y las últimas opciones del
máster en `app_settings.json`. Ambos son datos locales ignorados por Git.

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

## Pruebas

```bash
python -m unittest discover -s tests -v
```

La especificación y el diseño se encuentran en
[`specs/001-corner-pin-batch`](specs/001-corner-pin-batch/).
