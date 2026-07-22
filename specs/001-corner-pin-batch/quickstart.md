# Quickstart and Acceptance Run

1. Crear el entorno e instalar `requirements.txt`; confirmar `ffmpeg` y `ffprobe`.
2. Ejecutar `python chroma_tv.py`.
3. Activar detección chroma y cargar `assets/background.png`; confirmar 4 zonas.
4. Cambiar el selector a 2 y comprobar que se crean solo 2 zonas manuales.
5. Volver a detectar, cargar `video/input.mp4` y revisar el encuadre centrado.
6. Ajustar una esquina, mover un polígono, rotarlo y guardar el perfil `Principal`.
7. Cambiar el video y confirmar que los vértices permanecen.
8. Probar las siete transiciones y previsualizar la secuencia.
9. Renderizar y confirmar que solo existe `<nombre-del-video>.mp4`, con duración
   y audio.
10. Añadir dos videos al batch, ejecutar y comprobar una subcarpeta por entrada.
11. Ejecutar `python -m unittest discover -s tests -v`.
