# Feature Specification: Editor CRT Multicámara y Batch

**Feature Branch**: `001-corner-pin-batch`

**Created**: 2026-07-21

**Status**: Approved

**Input**: Aplicación de escritorio para calibrar cuatro superficies CRT,
reutilizar ajustes con otros videos, generar cámaras y un máster multicámara, y
procesar lotes de videos con una configuración guardada.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Calibrar visualmente cuatro CRT (Priority: P1)

Como creador audiovisual, quiero cargar un fondo y un video, ver el contenido
proyectado y ajustar cada pantalla desde una misma interfaz para obtener una
composición precisa sin depender de pantallas verdes.

**Why this priority**: Toda salida depende de una geometría correcta y visible.

**Independent Test**: Cargar el fondo de ejemplo y un video, mover y transformar
los cuatro cuadriláteros y comprobar que la vista previa coincide con los puntos.

**Acceptance Scenarios**:

1. **Given** un fondo y un video válidos, **When** el usuario selecciona y mueve
   vértices, **Then** la proyección se actualiza sin bloquear la interfaz.
2. **Given** una transformación inválida, **When** intenta aplicarla, **Then** el
   último cuadrilátero válido se conserva y se explica el problema.
3. **Given** una sesión de render activa, **When** el usuario observa los
   controles, **Then** las acciones que crearían conflictos están deshabilitadas.

---

### User Story 2 - Guardar y reutilizar perfiles (Priority: P1)

Como creador audiovisual, quiero guardar calibraciones con nombre para aplicar
los mismos ajustes a otros videos sin volver a posicionar las pantallas.

**Why this priority**: La reutilización es el principal ahorro de trabajo.

**Independent Test**: Guardar un perfil, cambiar el video, reiniciar la
aplicación y cargar el perfil comprobando coordenadas idénticas.

**Acceptance Scenarios**:

1. **Given** ajustes válidos, **When** se guardan con un nombre único, **Then**
   permanecen disponibles en la próxima sesión y no incluyen el video fuente.
2. **Given** un perfil cargado, **When** se cambia solamente el video, **Then**
   los puntos no cambian y la vista previa usa el nuevo contenido.
3. **Given** cambios sin guardar, **When** se cambia de fondo, perfil o se cierra,
   **Then** se puede guardar, descartar o cancelar la acción.

---

### User Story 3 - Render individual multicámara (Priority: P2)

Como editor, quiero generar cuatro cámaras y un máster opcional que alterne entre
ellas para usar inmediatamente el material en reproducción o postproducción.

**Why this priority**: Convierte una calibración en entregables audiovisuales.

**Independent Test**: Renderizar un video corto con una secuencia conocida y
comprobar cámaras, cortes, duración y audio.

**Acceptance Scenarios**:

1. **Given** entradas válidas, **When** se renderiza, **Then** se crean cuatro
   cámaras sincronizadas y, si está habilitado, un máster de igual duración.
2. **Given** modo secuencial, personalizado o aleatorio, **When** transcurre el
   intervalo configurado, **Then** el máster cambia al cuadrante esperado.
3. **Given** salidas existentes, **When** se inicia el trabajo, **Then** se pide
   confirmación y las versiones anteriores sobreviven a fallos o cancelaciones.

---

### User Story 4 - Procesar un lote de videos (Priority: P2)

Como creador con múltiples piezas, quiero cargar N videos y generar N másteres
con el mismo perfil y patrón de cortes para evitar trabajo repetitivo.

**Why this priority**: Escala el flujo aprobado a colecciones de contenido.

**Independent Test**: Procesar tres videos, incluyendo uno inválido, y verificar
dos másteres correctos, un error aislado y un resumen completo.

**Acceptance Scenarios**:

1. **Given** N videos y un perfil, **When** se inicia el lote, **Then** se crea un
   máster por video dentro de una subcarpeta propia.
2. **Given** modo aleatorio y una semilla, **When** se procesan varios videos,
   **Then** comparten el mismo patrón de cámaras sin repeticiones consecutivas.
3. **Given** un elemento fallido, **When** se limpia su trabajo parcial, **Then**
   el lote continúa y el fallo aparece en el resumen.
4. **Given** un elemento activo, **When** se cancela el elemento o todo el lote,
   **Then** se detiene el alcance solicitado sin dañar resultados anteriores.

### Edge Cases

- Fondo con dimensiones impares, canal alfa o archivo corrupto.
- Video sin audio, FPS informado como cero, cantidad de frames desconocida o
  imposibilidad de abrir el escritor de salida.
- Perfil antiguo, JSON corrupto, coordenadas no finitas, fuera de límites o
  asociado a dimensiones distintas.
- Secuencia personalizada vacía, con valores fuera de 1–4, intervalo no positivo
  o semilla no entera.
- Videos con el mismo nombre base, conflictos preexistentes y nombres no válidos
  para el sistema de archivos.
- Cancelación durante composición o multiplexado de audio.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST permitir seleccionar fondo, video y destino.
- **FR-002**: El sistema MUST mostrar una vista previa del primer frame proyectado
  en cuatro cuadriláteros editables.
- **FR-003**: El usuario MUST poder arrastrar vértices o polígonos y aplicar
  traslación, escala uniforme, rotación, coordenadas exactas y restauración.
- **FR-004**: El sistema MUST aceptar únicamente cuadriláteros convexos, finitos,
  no autointersectados, suficientemente grandes y contenidos en el fondo.
- **FR-005**: El sistema MUST ofrecer perfiles nombrados que se puedan crear,
  guardar, duplicar, cargar y eliminar.
- **FR-006**: Los perfiles MUST guardar dimensiones del fondo y cuatro conjuntos
  TL, TR, BR, BL, sin almacenar el video fuente.
- **FR-007**: El sistema MUST advertir sobre cambios de perfil sin guardar y
  recuperar de forma segura una configuración ausente o corrupta.
- **FR-008**: El render individual MUST crear cuatro cámaras correspondientes a
  los cuadrantes superior izquierdo, superior derecho, inferior izquierdo e
  inferior derecho.
- **FR-009**: El sistema MUST poder crear un máster opcional mediante cortes
  directos en modo secuencial, personalizado o aleatorio reproducible.
- **FR-010**: El intervalo de corte MUST ser configurable en segundos y el último
  tramo MUST limitarse a la duración restante.
- **FR-011**: Las salidas MUST conservar la duración, velocidad y audio de la
  fuente cuando exista audio.
- **FR-012**: El batch MUST aceptar múltiples videos, un perfil y una ubicación,
  y crear exclusivamente un máster por entrada.
- **FR-013**: El batch MUST procesar elementos secuencialmente, aislar fallos y
  mostrar progreso individual, progreso global y resumen final.
- **FR-014**: El usuario MUST poder cancelar solo el elemento actual o todo el
  lote.
- **FR-015**: Los resultados MUST publicarse desde temporales únicamente tras
  finalizar correctamente, preservando archivos anteriores ante un fallo.
- **FR-016**: El sistema MUST detectar conflictos antes del lote y permitir
  reemplazar todos, omitir todos o cancelar.
- **FR-017**: El sistema MUST recordar las últimas preferencias del máster sin
  mezclarlas con perfiles geométricos.
- **FR-018**: El procesamiento MUST mantener la interfaz receptiva y bloquear
  acciones incompatibles mientras existe un trabajo activo.

### Key Entities

- **Perfil de calibración**: Identidad, nombre único, dimensiones de fondo y
  cuatro cuadriláteros ordenados.
- **Configuración de máster**: Activación, modo, intervalo, secuencia y semilla.
- **Solicitud de render**: Fuente, fondo, destino, geometría y salidas requeridas.
- **Elemento batch**: Video, carpeta asignada, estado, progreso y mensaje.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Un usuario puede cargar medios, ajustar una pantalla y guardar un
  perfil en menos de tres minutos sin abandonar la ventana principal.
- **SC-002**: Un perfil guardado reproduce las mismas 32 coordenadas numéricas al
  cargarlo después o al cambiar de video.
- **SC-003**: Todas las salidas completadas difieren de la fuente en menos de un
  frame de duración y mantienen audio sincronizado cuando la entrada tiene audio.
- **SC-004**: Un lote de 20 videos puede continuar tras errores individuales y
  produce un resumen con el estado de los 20 elementos.
- **SC-005**: Cancelar un trabajo deja cero archivos temporales y no modifica
  resultados publicados previamente.
- **SC-006**: El 100% de las secuencias aleatorias con semilla se reproducen de
  forma idéntica y nunca repiten cámara en cortes consecutivos.

## Assumptions

- Una fuente se proyecta simultáneamente sobre los cuatro CRT.
- El máster muestra el cuadrante completo, incluyendo CRT y entorno.
- El render individual produce cámaras y un máster opcional; el batch solo máster.
- El patrón aleatorio usa la misma semilla para todos los videos del lote.
- Los medios permanecen locales y el usuario dispone de espacio suficiente.
- Fundidos, timeline manual, render paralelo e instalador quedan fuera de alcance.
