# Quickstart and Acceptance Run

1. Crear el entorno e instalar `requirements.txt`; confirmar `ffmpeg` y `ffprobe`.
2. Ejecutar `python chroma_tv.py`.
3. Cargar `assets/background.png` y `video/input.mp4`.
4. Ajustar una esquina, mover un polígono, rotarlo y guardar el perfil `Principal`.
5. Cambiar el video y confirmar que los vértices permanecen.
6. Renderizar individual con secuencia `1,2,3,4`, intervalo de 2 segundos.
7. Confirmar las cinco salidas, sus dimensiones, duración y audio.
8. Añadir dos videos al batch, ejecutar y comprobar una subcarpeta por entrada.
9. Ejecutar `python -m unittest discover -s tests -v`.
