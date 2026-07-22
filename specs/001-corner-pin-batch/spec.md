# Feature Specification: Editor CRT Multicámara y Batch

**Feature Branch**: `001-corner-pin-batch`

**Created**: 2026-07-21

**Status**: Approved

**Input**: Aplicación de escritorio para calibrar entre una y doce superficies CRT,
reutilizar ajustes con otros videos, previsualizar y generar un máster multicámara, y
procesar lotes de videos con una configuración guardada.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Calibrar visualmente cuatro CRT (Priority: P1)

Como creador audiovisual, quiero elegir entre 1 y 12 pantallas, cargar un fondo y
un video, ver el contenido proyectado y ajustar cada pantalla para obtener una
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
4. **Given** una foto con superficies verdes y detección chroma activa, **When**
   se carga el fondo, **Then** se crean y ordenan automáticamente sus polígonos y
   el selector refleja la cantidad encontrada.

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

### User Story 3 - Previsualizar y generar el máster (Priority: P2)

Como editor, quiero reproducir el montaje dentro de la aplicación y generar un
único máster con cambios de cámara, zoom y transiciones.

**Why this priority**: Convierte una calibración en entregables audiovisuales.

**Independent Test**: Previsualizar y renderizar un video corto con una secuencia
conocida, comprobando que ambos muestran los mismos cortes y efectos.

**Acceptance Scenarios**:

1. **Given** entradas válidas, **When** se reproduce la vista previa, **Then** el
   canvas muestra el máster, la cámara activa y el tiempo sin crear archivos.
2. **Given** modo secuencial, personalizado o aleatorio, **When** transcurre el
   intervalo configurado, **Then** el máster cambia al cuadrante esperado.
3. **Given** salidas existentes, **When** se inicia el trabajo, **Then** se pide
   confirmación y las versiones anteriores sobreviven a fallos o cancelaciones.
4. **Given** zoom o una transición configurada, **When** se previsualiza y
   renderiza, **Then** ambos aplican el mismo efecto y temporización.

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
- **FR-006**: Los perfiles MUST guardar la ruta y dimensiones del fondo, entre 1
  y 12 conjuntos TL, TR, BR, BL, los encuadres y únicamente los overlays de
  texto/suscripción, logo y marquee, sin almacenar el video fuente ni el destino.
- **FR-007**: El sistema MUST advertir sobre cambios de perfil sin guardar y
  recuperar de forma segura una configuración ausente o corrupta.
- **FR-008**: Todo render MUST crear exclusivamente un MP4 cuyo nombre derive
  del video fuente; los cuadrantes son internos y no se publican por separado.
- **FR-009**: El sistema MUST crear el máster mediante cambios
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
- **FR-019**: El usuario MUST poder reproducir y detener una vista previa del
  máster dentro del canvas antes de renderizar.
- **FR-020**: El sistema MUST ofrecer corte directo, fundido cruzado y fundido a
  negro con duración configurable menor que la toma.
- **FR-021**: El sistema MUST ofrecer zoom central progresivo por toma entre 0%
  y 50%, usando la misma implementación para preview y salida.
- **FR-022**: El usuario MUST poder seleccionar entre 1 y 12 pantallas; perfiles,
  secuencias y render MUST admitir esa cantidad variable.
- **FR-023**: Un check MUST activar la detección de regiones chroma al cargar el
  fondo y un botón MUST permitir repetirla manualmente.
- **FR-024**: La detección MUST actualizar el número encontrado, ordenar las
  pantallas espacialmente y mantener edición manual posterior.
- **FR-025**: Cada toma del máster MUST usar una vista de tamaño uniforme centrada
  en el centro geométrico de la pantalla activa, independientemente de su lugar
  en la fotografía.
- **FR-026**: Las transiciones MUST incluir también barrido horizontal,
  deslizamiento, zoom cruzado y desenfoque cruzado.
- **FR-027**: La previsualización MUST procesar video fuera del hilo de interfaz,
  descartar frames atrasados y permanecer cancelable mientras reproduce.
- **FR-028**: El panel de controles MUST ofrecer desplazamiento vertical para que
  preview, efectos y render sean accesibles en cualquier altura de ventana.
- **FR-029**: Para superficies con chroma suficiente, el usuario MUST poder
  colocar el video detrás de los detalles no verdes del vidrio, preservando
  reflejos y brillos del fondo.
- **FR-030**: Cada pantalla MUST mostrar en el editor un rectángulo de encuadre
  independiente del polígono de proyección.
- **FR-031**: El usuario MUST poder ajustar globalmente el margen del encuadre
  entre 0% y 200%; preview y render MUST recortar y escalar ese mismo rectángulo.
- **FR-032**: El encuadre MUST conservar la relación de aspecto de salida y ser
  suficientemente estrecho para excluir pantallas vecinas cuando el margen lo
  permita.
- **FR-033**: El usuario MUST poder agregar un marquee que acepte exclusivamente
  PNG con canal alfa, moverlo y redimensionar libremente ancho y alto; preview y
  render MUST componerlo después de la dirección y el zoom para mantenerlo fijo.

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
- **SC-007**: Para una misma configuración, preview y render seleccionan la misma
  cámara y el mismo estado de efecto en cada índice de frame.
- **SC-008**: Una imagen sintética con N regiones verdes grandes produce N
  polígonos editables y ninguna salida de cámara adicional.
- **SC-009**: Durante 1 segundo de preview pesado, el event loop procesa al menos
  20 actualizaciones independientes y Detener responde sin esperar el render.
- **SC-010**: Para dos pantallas separadas, el encuadre predeterminado de una no
  contiene píxeles pertenecientes a la otra.

## Assumptions

- Una fuente se proyecta simultáneamente sobre los cuatro CRT.
- El máster muestra el cuadrante completo, incluyendo CRT y entorno.
- Todo flujo produce exclusivamente un máster; no se guardan cámaras separadas.
- El patrón aleatorio usa la misma semilla para todos los videos del lote.
- La autodetección se limita a chroma verde; fotos sin chroma requieren ajuste
  manual desde las N zonas iniciales.
- Los medios permanecen locales y el usuario dispone de espacio suficiente.
- Fundidos, timeline manual, render paralelo e instalador quedan fuera de alcance.
