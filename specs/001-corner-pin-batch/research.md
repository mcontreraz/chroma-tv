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
