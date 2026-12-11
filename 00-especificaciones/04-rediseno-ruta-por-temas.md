# Rediseño: ruta de aprendizaje por temas

Borrador v4 · 2026-11-15 · Reemplaza la experiencia actual del panel (barra de Bloom global, "afinidad %", "riesgo académico X %" y 3 tarjetas sueltas).

Cambios de la v2: el estudiante usa la extensión de forma autónoma y él mismo carga el sílabo. No hay revisión docente, que se reemplaza por una autocorrección de la IA. El modelo es Gemini en su nivel gratuito.

Cambios de la v3: registro de cursos con el sílabo del periodo y la malla curricular, manejo de versiones del sílabo (desfase de los datos de pares), retiro de los datos del docente antes de enviar a Gemini, verificación según el tipo de curso y hallazgos en los sílabos reales (sección 4.3).

Cambios de la v4: los cursos se registran desde Google Classroom, los prerrequisitos se dan por aprobados y la nivelación es opcional (4.1). La malla curricular quedó transcrita (4.4). La clave de Gemini está configurada y se eligieron los modelos (5.1). No hay un único curso piloto: cada participante registra los cursos de su semestre.

## 1. Por qué se rediseña

- El panel muestra lo que el modelo piensa del estudiante, no qué debe hacer a continuación.
- El nivel de Bloom es uno solo para todo el curso y sube por permanencia (abrir 3 recursos más de 2 s), sin ninguna evaluación.
- El riesgo se muestra como etiqueta ("alto 59 %"), lo que contradice la intervención "sin estigmatización explícita" de la tesis (p. 12).
- El diagnóstico inicial es una encuesta de preferencias y no mide conocimiento.

## 2. Decisiones tomadas

| Tema | Decisión |
|---|---|
| Uso | **Autónomo.** El estudiante instala la extensión y la usa sin intermediarios. |
| Origen de los temas | **El sílabo, que carga el propio estudiante.** Se asume que ya fue revisado por la institución. |
| Registro de cursos | Cada estudiante empieza sin cursos. **Los agrega desde su lista de Google Classroom**, eligiendo los de su semestre actual. Cada curso necesita el sílabo del periodo; si otro estudiante ya lo cargó, se reutiliza (sección 4.1). |
| Prerrequisitos | Si el estudiante está matriculado en el curso, **ya aprobó sus prerrequisitos**. No hay diagnóstico obligatorio. |
| Nivelación | **Opcional.** Si el estudiante no tiene claros temas de cursos anteriores, puede tomar temas de nivelación. |
| Malla curricular | Una por carrera, compartida. La de Ingeniería de Software ya está transcrita (sección 4.4). |
| Curso piloto | **No hay uno solo:** cada participante registra los cursos de su semestre. |
| Versiones | El sílabo cambia entre periodos. Los datos de pares no deben arrastrarse a ciegas de una versión a otra (sección 4.2). |
| Clave de Gemini | **Una clave del proyecto en el backend, con caché por sílabo.** Si se agota la cuota, cada estudiante podrá agregar su propia clave gratuita. |
| Participantes del piloto | **Mayores de 18 años** (confirmado). |
| Preguntas y ejercicios | Los genera la IA a partir del sílabo. |
| Material | Material de Classroom, material generado por la IA o búsqueda en internet. Adaptado al nivel del estudiante. |
| Revisión del contenido | **No hay revisor humano.** La IA aplica una estructura de autocorrección antes de entregar la versión final (sección 5). |
| Modelo | **Gemini (Google), nivel gratuito**, para que el costo no crezca con el número de usuarios. |
| Almacenamiento | La estructura generada se guarda y debe ocupar poco espacio. |
| Quizzes | Viven dentro del panel. Sus resultados se guardan para dar retroalimentación. |
| Riesgo | No se muestra abiertamente. Al terminar un tema se muestra el nivel alcanzado frente al esperado. |
| Ruta | Se puede re-alinear (repasar, cambiar el orden) y se pueden saltar temas que el estudiante ya entiende. |

## 3. Modelo pedagógico

```
Curso (sílabo)
 └─ Unidad
     └─ Tema ── prerrequisitos ──> otros temas
         ├─ nivel esperado (Bloom, según el resultado de aprendizaje del sílabo)
         ├─ variantes por nivel del estudiante: básico · intermedio · avanzado
         └─ Pasos
             1. Aprender    (Recordar/Comprender) explicación y material en la variante del nivel
             2. Comprobar   (Comprender)          quiz de 3–5 preguntas, cada una asociada a un concepto
             3. Practicar   (Aplicar/Analizar)    ejercicio con pistas graduadas
             4. Demostrar   (Evaluar/Crear)       reto integrador al cierre de la UNIDAD
```

Estados de un tema: `bloqueado` → `disponible` → `en_curso` → `completado` (con un nivel alcanzado) o `saltado_por_suficiencia`.

## 4. Arquitectura: el costo escala por sílabo, no por estudiante

Idea clave: **el contenido se genera una vez por sílabo, en los tres niveles, y se reutiliza.** Treinta estudiantes del mismo curso cargan el mismo sílabo: solo el primero dispara la generación y los demás reciben la estructura ya guardada. La personalización por estudiante la hacen los modelos locales (TF-IDF + coseno y Random Forest), sin llamar a la IA generativa.

```
Estudiante carga el sílabo (PDF)
   │
   ▼
Backend FastAPI ── identidad del sílabo (4.1) ── ¿ya existe en la caché? ──sí──> devuelve la estructura (0 llamadas a la IA)
   │ no
   ▼
Pipeline de generación con Gemini (sección 5) ──> estructura validada ──> PostgreSQL (caché por hash)
   │
   ▼
Panel del estudiante: ruta, pasos y quizzes servidos desde la caché
Ciclo adaptativo local: evidencia ─> TF-IDF/coseno + Random Forest ─> ajuste de la ruta (< 200 ms)
```

- **La clave de la API vive en el backend**, nunca en la extensión: cualquiera puede extraer una clave del código de una extensión.
- **Contenido extra durante el uso:** si un estudiante agota las preguntas de un concepto, se genera un lote nuevo, pasa por la misma autocorrección y **se agrega al banco compartido de ese sílabo**. Así el siguiente estudiante ya no lo genera.
- **Tamaño estimado por sílabo** (16 temas × 3 niveles × ~8 preguntas + explicaciones): unos **0,5–1 MB en JSON**. Es despreciable.
- **Si se agota la cuota gratuita:** opción de que el estudiante agregue su propia clave gratuita de Google AI Studio (ver pendientes).
- **El Gemini integrado en Classroom** (función de Google Workspace) no se puede invocar desde una extensión. Lo que se usa es la API de Gemini de Google AI Studio.
- **Gemini Nano dentro de Chrome** (gratuito, local, sin clave) exige 16 GB de RAM o una GPU con más de 4 GB de VRAM, además de 22 GB libres en disco. No corre en el equipo de referencia de la tesis (i5 con 8 GB), así que no puede ser la base. Queda como mejora opcional.

### 4.1 Registro de un curso desde Classroom

Cada estudiante empieza sin cursos. Como la extensión vive dentro de Classroom, los cursos se toman de ahí:

1. **Elegir cursos.** En la página principal de Classroom, la extensión lee las tarjetas de los cursos (nombre y sección) y muestra la lista. El estudiante marca los de su semestre actual, porque Classroom también conserva cursos de semestres pasados.
2. **Emparejar con la malla.** Cada curso elegido se busca en la malla: primero por código, si el nombre o la sección lo incluyen (por ejemplo, 3.5.1.21), y si no, por similitud de nombre (TF-IDF + coseno). El estudiante confirma el emparejamiento y el periodo, que se propone a partir de la fecha (por ejemplo, 2026-II).
3. **Sílabo.** Si el sílabo de ese curso y periodo ya está en la caché porque otro estudiante lo cargó, el curso queda listo al instante. Si no, el estudiante sube el PDF. Normalmente el docente lo publica en "Trabajo de clase"; la extensión puede detectar un material titulado "sílabo" y señalarlo, pero la descarga y la subida las hace el estudiante.
4. **Prerrequisitos.** Estar matriculado implica haber aprobado los prerrequisitos, así que no hay diagnóstico obligatorio y los temas de la unidad I quedan disponibles.
5. **Nivelación opcional.** Se muestran los cursos prerrequisito (los que declara el sílabo, complementados con la malla) y las "competencias previas necesarias" del sílabo. Para cada uno, el estudiante elige "Lo tengo claro" o "Quiero repasar"; si duda, puede hacer una comprobación corta de 5 preguntas. Lo que elija repasar se agrega como **temas de nivelación** antes de la unidad I. Esos temas son opcionales: no bloquean nada.
6. **Nivelación durante el curso.** Si en un quiz el estudiante falla conceptos que dependen de una competencia previa (por ejemplo, despejar inecuaciones en Funciones), el cierre de tema le ofrece el tema de nivelación correspondiente.
7. **Registro a mitad de semestre.** Con el calendario del sílabo, los temas de semanas ya pasadas se marcan como "visto en clase": siguen disponibles, pero la ruta prioriza los temas de la próxima evaluación.

**Por qué no se usan las API de Classroom ni de Drive:** listar cursos con la API exige OAuth y que Google verifique la aplicación, y leer el PDF del sílabo exige un permiso restringido de Drive con una verificación aún más estricta. Para el piloto basta con leer la página, que la extensión ya observa, y con que el estudiante suba el archivo.

**De dónde salen los temas de nivelación:**

- Si el sílabo del curso prerrequisito ya está en la caché (por ejemplo, porque un estudiante de otro semestre lo registró), se toman sus temas más cercanos a la competencia previa (TF-IDF + coseno).
- Si no, se generan con el mismo pipeline a partir del texto de la competencia previa y del nombre del curso prerrequisito. La cita textual que ancla el tema es la frase de la competencia previa.
- Un tema de nivelación tiene solo los pasos Aprender y Comprobar.

**Identidad del sílabo (clave de la caché):** (institución, código del curso según la malla, periodo) + hash del texto normalizado. Se usa el texto y no el archivo para que dos copias distintas del mismo sílabo (por ejemplo, una escaneada) no se generen dos veces.

### 4.2 Versiones del sílabo y desfase de los datos de pares

Los sílabos cambian entre periodos, así que los datos de otros estudiantes (pares) pueden quedar desfasados con los años. Reglas:

- **Cada periodo es una versión distinta.** Su estructura se genera aparte y, por defecto, los datos de pares solo cuentan dentro de la misma versión.
- **Herencia solo por equivalencia.** Al generar una versión nueva, cada tema se compara con los de la versión anterior del mismo curso (TF-IDF + coseno sobre el nombre, la cita y los conceptos). Si un tema es equivalente (similitud igual o mayor que un umbral), hereda las estadísticas de sus preguntas y los datos de pares. Si es nuevo o cambió, empieza sin datos de pares y se apoya en el filtrado basado en contenido, que no depende de otros estudiantes.
- **Decaimiento temporal.** Los datos heredados pesan menos cuanto más antiguo es el periodo (por ejemplo, la mitad por cada año).
- **El Random Forest es menos sensible al cambio**, porque sus variables son conductuales (intentos, tiempo atascado, pistas, nota) y no dependen del contenido del sílabo. Aun así, se reentrena por periodo y se registra la versión del modelo.
- Así se resuelve el componente colaborativo del recomendador híbrido de la tesis (p. 8): el filtrado colaborativo solo se aplica donde hay datos de pares vigentes; donde no los hay, se usa el filtrado por contenido.

### 4.3 Hallazgos en los sílabos reales

Sílabos revisados: `Silabos/1-SILABO DE ING- CALCULO I-2022-II.pdf` y `Silabos/Silabo-241-ARQUITECTURA.pdf`.

| | Cálculo I (2022-II) | Arquitectura de Software (2024-I) |
|---|---|---|
| Estructura | 4 unidades, un tema por semana (16 semanas + examen) | 4 unidades; los temas vienen juntos en un párrafo por bloque de 4 semanas |
| Nivel esperado | "Desarrollar habilidades para aplicar / resolver" → Aplicar | Verbos del desempeño: conocer, entender, distinguir, identificar, elaborar → de Recordar a Crear |
| Tipo de contenido | Procedimental y numérico (límites, derivadas) | Conceptual y de diseño (vistas, estilos, patrones) |
| Material citado | Libro obligatorio con capítulo y páginas por unidad, con enlace | Libros con capítulos por unidad, sin enlace |
| Evaluación | Prácticas escritas de 5 preguntas por unidad, con fechas | Preguntas abiertas y desarrollo de casos |

Consecuencias de diseño:

1. **Los verbos del sílabo fijan el nivel esperado.** Una tabla de verbos de Bloom en español lo asigna por código: conocer → Recordar, entender → Comprender, aplicar/resolver → Aplicar, distinguir/identificar → Analizar, elaborar/diseñar → Crear. Gemini solo propone el nivel cuando no hay un verbo claro.
2. **Hay que partir los temas.** En Arquitectura, el párrafo "Vistas de módulos. Estilos de módulos. Vistas de componente-conector…" debe dividirse en temas separados, cada uno con su propia cita textual.
3. **La verificación depende del tipo de curso.** En cursos procedimentales como Cálculo, cada ejercicio se genera con su respuesta simbólica y **se verifica con SymPy** en el backend: es una comprobación exacta, más confiable que la resolución a ciegas. En cursos conceptuales como Arquitectura no existe verificación exacta, así que se usan la resolución a ciegas y la crítica con rúbrica, y el paso "Demostrar" es un mini caso de diseño.
4. **El panel debe mostrar notación matemática** (KaTeX dentro del Shadow DOM).
5. **Material sin depender de la búsqueda web:** las lecturas que cita el sílabo (capítulo y páginas por unidad) se muestran como material del paso 1, junto con la explicación generada. La búsqueda web, limitada en el nivel gratuito, queda como complemento.
6. **Calendario:** el sílabo trae las semanas y las fechas de evaluación. La ruta puede marcar "semana 6 del curso" y priorizar los temas que entran en la próxima evaluación. La fecha de inicio la confirma el estudiante, porque cambia cada periodo.
7. **Los sílabos revisados también tienen errores.** En Cálculo I, la Evidencia 4 evalúa la unidad "Funciones de varias variables", que no existe en el sílabo (las unidades III y IV son derivadas y sus aplicaciones). El validador de citas textuales y de cobertura debe detectar estas inconsistencias y no crear temas a partir de ellas.
8. **El sílabo contiene datos personales del docente** (nombre y correo). Se eliminan con código antes de enviar el texto a Gemini (sección 11).

### 4.4 La malla curricular

Transcrita en `Malla/malla-ingenieria-software-plan21.json` a partir de las capturas del portal del estudiante: 73 cursos en 10 semestres, con créditos, horas y prerrequisitos. No incluye el avance personal del estudiante (periodos ni notas).

- **Coincide con los sílabos.** Los códigos de la malla son los mismos que traen los sílabos (3.2.4.21 Cálculo I, 3.5.1.21 Arquitectura de Software), y los prerrequisitos que declaran ambos sílabos coinciden con el grafo. El código sirve como enlace exacto entre Classroom, la malla y el sílabo.
- **Prevalece el sílabo.** Si el prerrequisito que declara un sílabo difiere de la malla, se usa el del sílabo, porque es del periodo vigente.
- **41 prerrequisitos, todos confirmados.** Las líneas que se cruzaban detrás de otras cajas se resolvieron con el resaltado de prerrequisitos del portal. Ese resaltado corrigió 7 aristas de la primera lectura: por ejemplo, Metodología de la Investigación Científica solo exige Inglés Aplicado, Ciberseguridad exige Auditoría de Sistemas de Información y Gestión de Proyectos de Software no tiene prerrequisitos.
- **Electivos:** Creatividad e Innovación de Empresas Tecnológicas (3.8.7.21), Comercio Electrónico (3.9.8.21) y Realidad Virtual y Aumentada (3.10.8.21) aún no se abren para este plan, pero pueden abrirse después. Si un estudiante los tiene en Classroom, se emparejan por código como cualquier otro curso.
- **Falta un dato:** Teoría de la Computación (3.4.6.21) está en el grafo pero no en las tarjetas de la malla, así que no tiene créditos ni horas. No afecta la ruta.
- **Otras carreras:** la primera vez que un estudiante de otra carrera registra un curso, sube su malla (PDF o captura). Gemini la transcribe y la validación determinista revisa que los prerrequisitos apunten a semestres anteriores y no formen ciclos.

## 5. Estructura de autocorrección (reemplaza la revisión humana)

Cada etapa produce JSON con un esquema obligatorio (salida estructurada de Gemini). Nada llega al estudiante sin pasar todos los filtros.

| Etapa | Quién la hace | Qué verifica |
|---|---|---|
| 0. Preparación | Código (sin IA) | Extrae el texto del PDF, elimina el nombre y el correo del docente, normaliza el texto y calcula la identidad del sílabo (4.1). Clasifica el curso como procedimental o conceptual. |
| 1. Borrador | Gemini (generador) | Extrae del sílabo las unidades, los temas, los resultados de aprendizaje, el nivel de Bloom y los prerrequisitos. **Cada tema debe incluir una cita textual del sílabo.** |
| 2. Validación determinista | Código (sin IA) | La cita existe **literalmente** en el sílabo (anclaje que evita inventar temas). Cada unidad del sílabo tiene al menos un tema. Los prerrequisitos forman un grafo **sin ciclos**. Los niveles de Bloom son válidos. Cada pregunta tiene 4 opciones distintas y una sola correcta, y su concepto pertenece al tema. Las URL responden. |
| 3. Verificación de respuestas | SymPy (cursos procedimentales) o Gemini en una llamada independiente (cursos conceptuales) | En los cursos procedimentales, la respuesta se comprueba de forma simbólica y exacta. En los conceptuales, Gemini responde cada pregunta **sin ver la respuesta correcta**. Si no coincide con la clave, la pregunta se marca como dudosa. |
| 4. Crítica con rúbrica | Gemini (rol revisor, idealmente otro modelo gratuito) | Fidelidad al sílabo, adecuación al nivel (básico, intermedio o avanzado), claridad y ausencia de ambigüedad. Devuelve una lista de problemas por ítem. |
| 5. Reparación | Gemini (generador) | Recibe solo los ítems que fallaron, junto con sus problemas. Hace como máximo 2 rondas. Lo que sigue fallando **se descarta**. |
| 6. Umbral mínimo | Código | Si un tema queda con menos preguntas válidas que el mínimo, se marca como "contenido limitado" y solo muestra el material. |
| 7. Control durante el uso | Estudiantes + estadística | Botón "reportar pregunta". Si una pregunta acumula reportes o una tasa de error anómala (la fallan estudiantes que dominan el resto del tema), se retira sola y se regenera. |

La etapa 7 cumple el papel del control humano que pide el enfoque HCAI, sin depender de un docente: lo ejercen los propios estudiantes.

### 5.1 Modelos elegidos

La clave del proyecto está en `01-backend/.env`. Se probó el 2026-11-15 con una consulta mínima, sin datos del sílabo:

| Rol | Modelo | Respuesta de prueba |
|---|---|---|
| Generador (etapas 1 y 5) | `gemini-3.8-flash` | 32 s, porque razona antes de responder. Sirve, porque la generación ocurre una vez por sílabo y no en tiempo real. |
| Revisor y resolución a ciegas (etapas 3 y 4) | `gemini-3.5-flash-lite` | 2 s |
| Respaldo si se agota la cuota | `gemini-3.1-flash-lite` | 1 s |

Un modelo distinto como revisor reduce el riesgo de que repita los errores del generador. Los límites gratuitos de cada modelo se revisan en AI Studio, porque Google los cambia sin aviso.

**Para validar la tesis (una sola vez, no como operación):** el investigador evalúa una muestra aleatoria (por ejemplo, 50 preguntas y el grafo de temas de 2 o 3 sílabos) para medir qué tanto acierta la autocorrección. Métricas: % de ítems que pasan en la primera ronda, % descartados, coincidencia entre la resolución a ciegas y la clave, y precisión de la muestra revisada. Sin esa medición no se puede afirmar que la autocorrección funciona. Conviene tomar la muestra de cursos que el investigador ya aprobó (Cálculo I, Arquitectura de Software), porque puede juzgar si las preguntas son correctas.

## 6. Qué ve el estudiante

0. **Mis cursos:** la lista de cursos de Classroom con casillas para marcar los del semestre actual. Cada curso muestra "Listo" si su sílabo ya está en la caché, o "Sube el sílabo" y luego el avance de la generación ("Leyendo sílabo… Verificando temas… Listo: 16 temas en 4 unidades"). El estudiante confirma el código, el periodo y la fecha de inicio de clases, y pasa a la nivelación opcional ("¿Cómo te sientes con Álgebra y Geometría? Lo tengo claro · Quiero repasar · Comprobarlo").
1. **Mi ruta:** arriba, el siguiente paso con un botón "Continuar". Debajo, la lista de temas con su estado y el progreso ("3 de 16").
2. **Tema:** los pasos del tema, con el paso actual destacado.
3. **Quiz:** una pregunta a la vez. Al responder ve la explicación de la opción elegida y tiene el botón "reportar pregunta".
4. **Cierre de tema** (es el reemplazo de la etiqueta de riesgo):

```
┌─ Terminaste: Bucles ─────────────────┐
│ Nivel esperado     Aplicar           │
│ Nivel alcanzado    Comprender        │
│                                      │
│ Dominas:      for, while             │
│ Por reforzar: condición de parada    │
│                                      │
│ [ Repasar condición de parada · 10m ]│
│ [ Continuar a Cadenas ]              │
│   ¿Por qué me sugieren repasar?      │
└──────────────────────────────────────┘
```

5. **"Ya lo sé":** desde cualquier tema disponible el estudiante puede pedir una prueba de suficiencia (5 preguntas del nivel esperado). Si la aprueba, salta el tema.

## 7. Reglas de re-alineación y salto

- **Saltar:** se puede con la prueba de suficiencia ("Ya lo sé"). Si el estudiante alcanza el nivel esperado o uno mayor, el tema queda como `saltado_por_suficiencia` y desbloquea a los que dependen de él.
- **Nivelar:** los temas de nivelación se agregan al registrar el curso o cuando un quiz revela vacíos en una competencia previa (4.1). Nunca bloquean los temas del curso.
- **Repasar:** si el nivel alcanzado queda por debajo del esperado, se ofrece un repaso centrado en los conceptos fallados (7.1). El Random Forest decide si el repaso aparece como **opción recomendada** o solo como opción secundaria.
- **Reordenar:** si el siguiente tema depende de uno que quedó por debajo de lo esperado, se sugiere primero el repaso o un tema disponible sin esa dependencia.
- **El estudiante siempre decide** (cuadrante Q4 de Shneiderman): todo repaso se puede omitir y cada decisión se registra.

### 7.1 Repaso adaptativo: modelo por concepto y escalera de apoyo (implementado el 2026-12-11)

Repetir el mismo tema con las mismas preguntas no enseña nada nuevo y permite aprobar memorizando. Por eso el repaso trabaja **por concepto** y cambia la forma de enseñar cada vez que el estudiante no lo logra.

- **Modelo del estudiante por concepto** (tabla `dominio_concepto`). Cada respuesta actualiza el concepto que evalúa la pregunta. Un concepto que nunca se falló queda dominado con el primer acierto. Uno fallado queda «por reforzar» y para recuperarlo hacen falta **2 aciertos seguidos**.
- **Material alternativo por concepto.** La primera vez que alguien falla un concepto, Gemini genera en segundo plano otra explicación de ese concepto, más simple, con una analogía y nombrando el error frecuente. Incluye un ejemplo resuelto por pasos y 4 preguntas un nivel de Bloom por debajo del esperado. Pasa por la misma autocorrección de la sección 5. Queda en caché para todos los estudiantes del sílabo, así que el costo crece con los conceptos difíciles, no con los estudiantes. Sin cuota, o mientras se genera, el repaso usa lo que el propio tema dice del concepto y las explicaciones de las preguntas falladas.
- **Preguntas no vistas.** Cada ronda toma 2 preguntas por concepto: primero las del material de repaso, luego las del tema que el estudiante no ha respondido. Solo repite una ya vista si no quedan nuevas, y lo indica.
- **Escalera de apoyo.** Cada ronda que no recupera el concepto sube un escalón, sin bloquear nunca la ruta:

| Escalón | Qué se agrega |
|---|---|
| 1. Otra explicación | Explicación alternativa, ejemplo por pasos y preguntas nuevas |
| 2. Práctica guiada | Primero las preguntas con pistas graduadas, y el ejemplo del tema |
| 3. Ir a la causa | Temas prerrequisito del grafo, nivelación, lectura del sílabo y la sugerencia de consultar a una persona |

- **Repaso espaciado.** Un concepto recuperado vuelve a preguntarse a los **1, 3, 7 y 14 días**. Si se falla, vuelve a «por reforzar» en el escalón siguiente. La ruta muestra «Para repasar» con lo pendiente y lo que toca recordar.
- **Apoyo previo.** Al abrir un tema cuyos temas prerrequisito dejaron conceptos por reforzar, se sugiere repasarlos primero (regla «Reordenar», sin bloquear).
- **Nivel tras el repaso.** Al cerrar una ronda se recalcula el nivel alcanzado del tema con las respuestas del repaso; nunca baja. Las respuestas se guardan con `tipo = 'repaso'`, lo que permite medir en el piloto cuántos estudiantes alcanzan el nivel esperado después del repaso.

## 8. Rol de cada componente

| Componente | Dónde actúa | Entrada | Salida |
|---|---|---|---|
| Gemini (nivel gratuito) | Pipeline de generación (sección 5), una vez por sílabo, más lotes extra puntuales: el material de repaso de cada concepto fallado (7.1) | Sílabo | Grafo de temas, explicaciones, banco de preguntas y ejercicios; explicación alternativa por concepto |
| Validadores deterministas | Entre las etapas de generación | JSON generado y texto del sílabo | Ítems aceptados o rechazados con su motivo |
| TF-IDF + coseno | Al elegir el material del paso 1 y del repaso | Vector de vacíos = conceptos de las preguntas falladas | El material más cercano, en la variante del nivel |
| Random Forest | En el cierre de tema y antes de abrir el siguiente | Intentos fallidos, tiempo atascado, pistas pedidas, nota del quiz, temas de nivelación tomados | Si el repaso va como recomendación principal (nunca se muestra como "riesgo") |
| Nivelación opcional (cold-start) | Registro del curso | Autoevaluación por competencia previa y, si la pide, una comprobación corta | Temas de nivelación agregados; punto de partida del estudiante |

En la implementación, el material del repaso se elige por el concepto fallado (coincidencia directa con el concepto de cada pregunta), no por TF-IDF: los conceptos ya vienen etiquetados en cada pregunta, así que no hace falta una búsqueda por similitud.

El piloto genera **etiquetas reales** (¿aprobó el siguiente quiz después del repaso?) para volver a entrenar y validar el Random Forest, que hoy usa un dataset sintético.

## 9. Datos (PostgreSQL)

- `mallas` (institución, carrera, versión, cursos, prerrequisitos entre cursos)
- `silabos` (institución, código del curso, periodo, hash SHA-256 del texto normalizado, tipo `procedimental|conceptual`, calendario, versión anterior, versión del pipeline, métricas de autocorrección)
- `cursos_estudiante` (id_hash, sílabo, código de la malla, fecha de inicio confirmada, competencias previas marcadas para repasar). Del curso de Classroom no se guarda nada más.
- `equivalencias_tema` (tema de la versión anterior, tema de la versión nueva, similitud), usada para heredar los datos de pares (4.2)
- `temas` (sílabo, unidad, nivel esperado, cita textual, origen `silabo|nivelacion`), `tema_prerrequisitos`
- `materiales` (tema, nivel, origen `ia|web|classroom`, texto o url, vector_tfidf)
- `preguntas` (tema, nivel, concepto, Bloom, opciones, correcta, explicación por opción, estado `activa|retirada`, reportes, tasa de error)
- `progreso_tema` (id_hash, tema, estado, nivel_alcanzado, fecha)
- `resultados_quiz` (id_hash, pregunta, opción elegida, correcta, intento, tiempo_ms, tipo `nivelacion|tema|suficiencia|repaso`)
- `dominio_concepto` (id_hash, sílabo, tema, concepto, aciertos, fallos, aciertos seguidos, estado `dominado|en_progreso|por_reforzar`, rondas de repaso, próximo repaso espaciado): el modelo del estudiante por concepto (7.1). El material de repaso de cada concepto se guarda en `contenido_ruta` con la clave `repaso:<tema>:<huella del concepto>`.
- Se mantienen `usuarios_anonimizados` y `telemetria_logs`. Se agregan eventos `SYLLABUS_UPLOADED`, `STEP_STARTED`, `STEP_COMPLETED`, `QUIZ_ANSWERED`, `HINT_REQUESTED`, `REVIEW_ACCEPTED`, `REVIEW_SKIPPED` y `QUESTION_REPORTED`.

## 10. Retroalimentación

- **Estudiante:** la explicación de cada respuesta al instante, el cierre de tema (nivel alcanzado frente al esperado, conceptos dominados y por reforzar) y su historial de quizzes.
- **Sistema:** los resultados agregados de todos los estudiantes de un sílabo alimentan el retiro y la regeneración de preguntas defectuosas (etapa 7) y el reentrenamiento del Random Forest.

## 11. Privacidad y condiciones del nivel gratuito de Gemini

Según las condiciones de la API de Gemini para servicios no pagados:

- Google **usa el contenido enviado para mejorar sus productos** y **revisores humanos pueden leerlo**. Google pide no enviar información personal ni sensible.
- **El usuario debe tener 18 años o más**, y no se permiten aplicaciones dirigidas a menores de 18 o que probablemente sean usadas por ellos.
- En la UE, Suiza y el Reino Unido solo se permiten servicios pagados para aplicaciones de cara a usuarios. Perú no está afectado.

Consecuencias de diseño:

1. A Gemini **solo se envía el sílabo, sin el nombre ni el correo del docente** (se eliminan con código en la etapa 0). Nunca se envían identidades, respuestas ni telemetría de estudiantes.
2. **De Classroom solo se leen el nombre y la sección de los cursos**, en el navegador del estudiante. Las tarjetas también muestran el nombre y la foto del docente, que no se leen ni se guardan. Al backend solo llegan el código del curso según la malla y el periodo.
3. El material de Classroom (archivos del docente) **no se envía** a Gemini. Del material de Classroom solo se usan los títulos para vincularlo con los temas.
4. El piloto debe limitarse a **participantes mayores de 18 años**, con consentimiento informado. Esto debe ir al comité de ética.
5. La anonimización con SHA-256 se mantiene sin cambios.

## 12. Impacto en el documento de tesis

- **RNF-04** ("sin infraestructura pagada en la nube"): **se mantiene**, porque el nivel gratuito no es pagado. Conviene precisar que el ciclo adaptativo es local y la generación usa un servicio gratuito en la nube.
- **Justificación (p. 11):** decía "al margen de infraestructuras en la nube". Debe matizarse en el mismo sentido.
- **Actores:** ACT-02 (docente) deja de intervenir en el sistema y queda solo como autor del sílabo. Actualizar la tabla 3 de viabilidad operativa, donde los docentes "validan mallas y rutas".
- **Requisitos nuevos:**
  - RF-10: carga del sílabo y generación de la estructura con autocorrección.
  - RF-11: evaluación formativa y registro de resultados.
  - RF-12: cierre de tema, re-alineación y salto por suficiencia.
  - RF-13: reporte de preguntas y retiro automático.
  - RF-14: registro de cursos desde Classroom, con sílabo del periodo, malla curricular, versiones y nivelación opcional.
- **Recomendador híbrido (p. 8):** precisar que el filtrado colaborativo usa solo datos de pares de la misma versión del sílabo o de temas equivalentes, con decaimiento temporal (4.2).
- **RNF nuevo:** privacidad hacia el proveedor de IA (solo se envía el sílabo) y degradación controlada si se agota la cuota.
- **Requisitos con redacción ajustada:** RF-02 (ruta por temas), RF-03 (material por paso y nivel), RF-04 (nivelación opcional en vez de encuesta), RF-06 (vector de vacíos tomado de las preguntas falladas), RF-07 (el riesgo decide la recomendación de repaso, no se muestra).
- **CRISP-DM:** la fase de Evaluación incorpora las métricas de autocorrección de la sección 5.
- **Capítulo IV:** nuevos casos de prueba para el pipeline (validadores deterministas, resolución a ciegas, caché por hash). Cambian CP-SYS-01 y CP-INT-02. CP-UNIT-01, CP-INT-01 y CP-NF-01/02 se mantienen.

## 13. Pendientes

1. **Momento del piloto.** Según el calendario del sílabo de Arquitectura, el semestre I va de marzo a julio, así que a mediados de noviembre el 2026-II está por terminar. Si el piloto es en 2027-I, los participantes cargarán los sílabos de ese periodo al registrar sus cursos.
2. **Participantes.** Conviene reclutarlos de uno o pocos semestres para que compartan cursos. Así la caché por sílabo rinde y hay datos de pares suficientes.
3. Umbrales: los del repaso adaptativo (2 aciertos seguidos para recuperar un concepto, 2 preguntas por concepto en cada ronda, intervalos de 1, 3, 7 y 14 días, 3 escalones), qué cuenta como "nivel alcanzado" en cada paso, cuántas preguntas tiene la prueba de suficiencia, el mínimo de preguntas válidas por tema y la similitud mínima para considerar equivalentes dos temas entre versiones.
4. Selectores del DOM de Classroom para leer las tarjetas de cursos (el README ya los lista como pendientes).
