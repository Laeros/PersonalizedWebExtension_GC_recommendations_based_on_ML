# Implementación del rediseño: ruta de aprendizaje por temas generada a partir del sílabo

Documento técnico para integrar en la tesis «Módulo extensible de tutoría personalizada para Google Classroom con recomendaciones inteligentes basadas en machine learning: caso de estudio de la Universidad La Salle».

Este documento describe todo lo realizado después del Módulo 1 (telemetría, anonimización y panel inicial). Comprende el rediseño del panel, el pipeline que convierte un sílabo en una ruta de temas con autocorrección de la IA, la persistencia y la API del backend, el panel nuevo de la extensión y el demo ejecutable. Cada fragmento de código importante se presenta como una captura con sus números de línea reales y una explicación de su funcionamiento.

Todas las capturas de código se generaron leyendo directamente los archivos fuente con `herramientas/generar_capturas_codigo.py`, de modo que el código y los números de línea de cada figura coinciden con el repositorio. Las capturas de la interfaz provienen del recorrido automático de la extensión real en Chromium.

---

## Índice

1. Motivación del rediseño
2. Cronología del trabajo realizado
3. Arquitectura general
4. Backend: pipeline del sílabo con autocorrección
5. Backend: persistencia, reglas de la ruta y API
6. Frontend: extensión de Chrome y panel de la ruta
7. Demo ejecutable
8. Interfaz resultante
9. Contenido generado y métricas de la autocorrección
10. Pruebas realizadas
11. Decisiones técnicas y su justificación
12. Limitaciones y trabajo pendiente
13. Cómo reproducir
14. Índice de archivos y figuras

---

## 1. Motivación del rediseño

El Módulo 1 cumplió sus requisitos técnicos (anonimización, ingesta de telemetría, latencia menor a 200 ms y aislamiento visual), pero al recorrer el panel resultante se identificaron cuatro problemas que las pruebas técnicas no podían detectar:

1. El panel mostraba lo que el modelo pensaba del estudiante (porcentaje de afinidad y probabilidad de riesgo), no qué debía hacer a continuación.
2. El nivel de la taxonomía de Bloom era uno solo para todo el curso y subía por permanencia en los recursos, sin ninguna evaluación.
3. La etiqueta «riesgo alto 59 %» contradecía el objetivo de intervenir sin estigmatizar al estudiante.
4. El diagnóstico inicial medía preferencias del estudiante, no su conocimiento.

El rediseño (especificación `00-especificaciones/04-rediseno-ruta-por-temas.md`, versión 4) reemplaza ese panel por una **ruta de aprendizaje por temas** que se obtiene del sílabo oficial de cada curso. Cada tema tiene cuatro pasos (Aprender, Comprobar, Practicar y, al cerrar la unidad, Demostrar). Al terminar un tema, el estudiante ve el nivel de Bloom que alcanzó frente al nivel que exige el sílabo, en lugar de una etiqueta de riesgo.

Decisiones tomadas por el autor que condicionan la implementación:

| Tema | Decisión |
|---|---|
| Uso | Autónomo: el estudiante instala la extensión y la usa sin intermediarios. No hay docente revisor del contenido. |
| Origen de los temas | El sílabo del curso, que sube el propio estudiante o que ya está en caché. |
| Registro de cursos | Desde las tarjetas de cursos de Google Classroom, sin usar la API de Classroom ni OAuth. |
| Prerrequisitos | Estar matriculado implica haberlos aprobado; no hay diagnóstico obligatorio. La nivelación es opcional y nunca bloquea los temas del curso. |
| Modelo de lenguaje | Gemini en su nivel gratuito, con una clave del proyecto en el backend y caché por sílabo. |
| Revisión del contenido | La IA aplica una estructura de autocorrección; lo que no la supera se descarta. |
| Riesgo | No se muestra. El clasificador Random Forest solo decide si el repaso aparece como recomendación principal o secundaria. |
| Participantes del piloto | Mayores de 18 años (condición del nivel gratuito de Gemini). |

---

## 2. Cronología del trabajo realizado

| Fecha | Trabajo |
|---|---|
| 10 de noviembre de 2026 | Ejecución local de las pruebas del Módulo 1 (Capítulo IV): 81 pruebas, 79 aprobadas, 1 fallida (CP-IA-02) y 1 omitida (SUS real). |
| Hasta el 15 de noviembre de 2026 | Especificación del rediseño (versiones 2 a 4). Transcripción de la malla curricular de Ingeniería de Software (plan 2021): 73 cursos y 41 prerrequisitos confirmados. |
| 15 de noviembre de 2026 | Pipeline determinista del sílabo (etapas 0, 2 y 3), cliente de Gemini con cadena de respaldo, generación real de las rutas de Arquitectura de Software (19 temas) y Cálculo I (21 temas), y prototipo navegable del panel. |
| 23 de noviembre de 2026 | Prototipo trasladado al repositorio (`00-especificaciones/prototipo-ruta-por-temas/`) y archivo `CLAUDE.md` con el estado del proyecto. |
| 24 de noviembre de 2026 | Documentación del Capítulo IV con las 134 pruebas ejecutadas y su análisis estadístico. Ajuste de la paleta y reducción de texto del prototipo. |
| 1 de diciembre de 2026 | Demo ejecutable: contenido de los pasos de cada tema, persistencia y API de la ruta, panel nuevo de la extensión, maqueta local de Classroom y PostgreSQL propio del demo. Recorrido completo probado con la extensión real en Chromium. |
| 4 de diciembre de 2026 | Generación completa del contenido del demo (40 temas, 7 temas de nivelación y 8 retos; 339 preguntas aceptadas). Este documento, con 25 capturas de código y 8 capturas de la interfaz. |

---

## 3. Arquitectura general

El sistema mantiene la arquitectura desacoplada de tres capas del Módulo 1 y le agrega el pipeline del sílabo.

| Capa | Componente | Responsabilidad | Ubicación |
|---|---|---|---|
| Cliente | Content script | Lee el contexto de Classroom (curso, vista, correo) y las tarjetas de cursos; monta el panel en un Shadow DOM | `02-extension-frontend/src/content/` |
| Cliente | Panel de la ruta (React) | Pantallas Mis cursos, Nivelación, Mi ruta, Tema, Comprobar, Practicar, Cierre y Demostrar | `02-extension-frontend/src/components/ruta/` |
| Cliente | Service worker (Manifest V3) | Único punto que habla con el backend; valida el origen y cada mensaje | `02-extension-frontend/src/background/serviceWorker.ts` |
| Servidor | API FastAPI | Endpoints de telemetría (Módulo 1), de la ruta y de sílabos | `01-backend/app/api/v1/endpoints/` |
| Servidor | Servicios | Reglas de la ruta, corrección de respuestas, cierre de tema, alta de sílabos | `01-backend/app/services/` |
| Servidor | Pipeline del sílabo | Etapas 0 a 6: preparación, generación con Gemini, validación, verificación, crítica, reparación y umbral mínimo | `01-backend/app/services/silabo/` |
| Datos | PostgreSQL | Sílabos y su contenido en JSONB (caché compartida), progreso y respuestas por estudiante seudonimizado | `01-backend/app/models/` |
| Externo | Gemini (nivel gratuito) | Genera el grafo de temas, las explicaciones y las preguntas; actúa como revisor | `01-backend/app/services/silabo/gemini.py` |

Flujo principal:

1. El estudiante abre Classroom. El content script lee las tarjetas de cursos y el correo de la cuenta.
2. El panel pide al backend, a través del service worker, el seudónimo del estudiante (HMAC-SHA256 del correo) y empareja los nombres de los cursos con la malla.
3. Si el sílabo del curso ya está en caché, el curso queda listo al instante. Si no, el estudiante sube el PDF y el backend ejecuta el pipeline en segundo plano, una sola vez para todos los estudiantes de ese sílabo.
4. Durante el curso, la ruta, el contenido y las preguntas se sirven desde PostgreSQL sin volver a llamar a Gemini. Las respuestas se corrigen en el servidor y se guardan para la retroalimentación.

---

## 4. Backend: pipeline del sílabo con autocorrección

El pipeline convierte un PDF de sílabo en un grafo de temas con contenido verificado. Como no hay un docente que revise lo que genera la IA, cada etapa produce JSON con un esquema obligatorio y nada llega al estudiante sin pasar todos los filtros.

| Etapa | Quién la hace | Qué hace | Módulo |
|---|---|---|---|
| 0. Preparación | Código | Extrae el texto, retira los datos del docente, detecta metadatos, calcula la identidad del sílabo y clasifica el curso como procedimental o conceptual | `preparacion.py` |
| Nivel esperado | Código | Asigna el nivel de Bloom por los verbos del desempeño | `bloom.py` |
| 1. Borrador | Gemini | Propone unidades y temas, cada uno con una cita textual del sílabo | `generacion.py` |
| 2. Validación | Código | Citas literales, citas repetidas, unidades inventadas o vacías, ciclos, formato de preguntas | `validacion.py` |
| 3. Verificación | SymPy o Gemini | Respuesta exacta con SymPy (procedimental) o resolución a ciegas por otro modelo (conceptual) | `verificacion_sympy.py`, `generacion.py` |
| 4. Crítica | Gemini (revisor) | Rúbrica: fidelidad al tema, una sola respuesta correcta, claridad, distractores plausibles | `generacion.py` |
| 5. Reparación | Gemini | Corrige solo lo que falló, como máximo 2 rondas; lo que sigue fallando se descarta | `generacion.py`, `contenido.py` |
| 6. Umbral mínimo | Código | Un tema con menos de 3 preguntas válidas queda como «contenido limitado» | `contenido.py` |
| 7. Control en uso | Estudiantes | Botón «Reportar pregunta»; con 3 reportes la pregunta se retira sola | `ruta_service.py` |

### 4.1 Etapa 0: retiro de los datos personales del docente

![Figura 1](capturas/B01_redaccion_docente.png)

*Figura 1. Funciones `_nombres_docente` y `redactar`. Fuente: elaboración propia, `01-backend/app/services/silabo/preparacion.py`, líneas 123 a 162.*

Las condiciones del nivel gratuito de Gemini piden no enviar datos personales. Los sílabos reales incluyen el nombre y el correo del docente, así que se eliminan con código antes de que el texto salga del backend.

- `_nombres_docente` (líneas 123 a 143) busca cada rótulo «Docente:» o «Docentes:» y toma el nombre que lo sigue. La línea 126 descarta el rótulo «Firma del docente», que no va seguido de un nombre. Un nombre se acepta aunque lo preceda un título académico como «Mg.» o «Dr.».
- `redactar` (líneas 145 a 162) reemplaza los correos por `[CORREO]` y los teléfonos por `[TELÉFONO]` (líneas 153 y 154). Luego reemplaza el nombre completo por `[DOCENTE]` admitiendo saltos de línea entre palabras, y también cada apellido suelto que aparezca en otras partes del sílabo (líneas 158 a 160). La última sustitución une marcadores consecutivos para que el texto siga siendo legible.
- Del primer correo se obtiene el dominio institucional (por ejemplo, `ulasalle.edu.pe`), que forma parte de la identidad del sílabo.

Con los dos sílabos reales, la función eliminó el nombre y el correo del docente, incluido un correo de Cálculo I que el PDF partía en dos líneas. Por privacidad, las pruebas no contienen nombres de docentes: comprueban que el nombre detectado en el original desaparece del texto redactado.

### 4.2 Etapa 0: identidad del sílabo y caché

![Figura 2](capturas/B02_identidad_silabo.png)

*Figura 2. Funciones `hash_texto` y `preparar`. Fuente: elaboración propia, `01-backend/app/services/silabo/preparacion.py`, líneas 235 a 252.*

`preparar` encadena toda la etapa 0: extrae y limpia el texto del PDF, lo redacta, detecta los metadatos (código, periodo, unidades, competencias previas, prerrequisito declarado) y clasifica el curso. `hash_texto` calcula el SHA-256 del texto ya normalizado (sin tildes, en minúsculas y con espacios uniformes).

La identidad de un sílabo es la tupla (institución, código, periodo, hash). Gracias a la normalización, el hash no cambia si el mismo sílabo se exporta con otros saltos de línea o mayúsculas, pero sí cambia si se agrega o modifica un contenido. Esta identidad es la clave de la caché: el costo de generar con Gemini crece con el número de sílabos distintos y no con el número de estudiantes.

### 4.3 Nivel de Bloom esperado por los verbos del sílabo

![Figura 3](capturas/B03_bloom_verbos.png)

*Figura 3. Funciones `nivel_por_verbo` y `nivel_maximo`. Fuente: elaboración propia, `01-backend/app/services/silabo/bloom.py`, líneas 53 a 69.*

Los sílabos de La Salle redactan los desempeños con verbos de la taxonomía de Bloom («conocer», «distinguir», «elaborar»). En lugar de pedirle el nivel a la IA, una tabla de verbos en infinitivo y tercera persona asigna el nivel con código. Se usan formas exactas y no raíces para no confundir verbos con sustantivos («diseñar» frente a «diseño»).

- Primero se busca el patrón introductor «habilidades para…» o «capacidad de…», porque en frases como «Desarrollar en el estudiante habilidades para aplicar las funciones» el verbo relevante es «aplicar» y no «desarrollar».
- Si no hay introductor, se quita el prefijo «Desarrollar en el estudiante» y se toma el primer verbo de la tabla.
- Si no hay un verbo claro, la función devuelve `None` y se usa el nivel que propuso Gemini. En la generación real, el 90 % de los niveles (36 de 40 temas) se asignó por verbos.

`nivel_maximo` toma el nivel más alto entre los desempeños de una unidad; se usa para el reto integrador.

### 4.4 Etapa 2: anclaje por cita literal y detección de ciclos

![Figura 4](capturas/B04_cita_literal_ciclos.png)

*Figura 4. Funciones `cita_literal` y `_ciclo`. Fuente: elaboración propia, `01-backend/app/services/silabo/validacion.py`, líneas 28 a 58.*

`cita_literal` es la defensa principal contra temas inventados. Cada tema que propone Gemini debe traer un fragmento copiado del sílabo; la función normaliza ambos textos y exige que la cita aparezca tal cual y que tenga al menos 12 caracteres, para que una sola palabra no sirva de ancla. La normalización también une las palabras que el PDF parte con un guion al final de línea («Modelo-Vista-\nControlador»), un caso real que se detectó en el sílabo de Arquitectura.

`_ciclo` detecta ciclos en el grafo de prerrequisitos con una búsqueda en profundidad de tres colores: blanco (no visitado), gris (en la pila actual, línea 40) y negro (terminado). Encontrar un vecino gris significa que hay un ciclo, y la línea 44 devuelve el recorrido exacto del ciclo para poder corregirlo. Un grafo con ciclos haría imposible desbloquear algunos temas.

### 4.5 Etapa 2: validación determinista del grafo de temas

![Figura 5](capturas/B05_validar_estructura.png)

*Figura 5. Función `validar_estructura`. Fuente: elaboración propia, `01-backend/app/services/silabo/validacion.py`, líneas 61 a 111.*

Esta función revisa el borrador completo y devuelve una lista de problemas, cada uno con el elemento afectado y la regla incumplida. Las reglas son:

| Regla | Qué detecta |
|---|---|
| `unidad_inexistente` | Una unidad que el sílabo no tiene. Caso real: la evaluación de Cálculo I menciona «Funciones de varias variables», que no es una unidad del curso. |
| `cita_no_literal` | La cita no aparece literalmente en el sílabo. |
| `nivel_invalido` | Un nivel que no pertenece a la taxonomía de Bloom. |
| `cita_repetida` (línea 94) | Dos temas anclados en el mismo fragmento. Caso real: al reparar el tema MVC, Gemini tomó la cita del tema «Arquitectura de capas», que era literal pero ajena. |
| `unidad_sin_temas` (línea 98) | Una unidad del sílabo que quedó sin temas. |
| `prerrequisito_inexistente` y `prerrequisito_propio` | Referencias a temas que no existen o a sí mismo. |
| `ciclo` (línea 108) | Prerrequisitos circulares. |

Como la validación es código y no IA, su resultado es reproducible y se puede probar con casos sembrados (prueba CP-IA-03).

### 4.6 Etapas 2 y 5: bucle de autocorrección

![Figura 6](capturas/B06_autocorreccion.png)

*Figura 6. Función `autocorregir`. Fuente: elaboración propia, `01-backend/app/services/silabo/generacion.py`, líneas 126 a 173.*

Esta función implementa la estructura de autocorrección que reemplaza la revisión humana:

1. Valida el borrador y registra cuántos problemas hubo en cada ronda (métricas para la evaluación de CRISP-DM).
2. Aplica las correcciones que no necesitan IA (línea 133): elimina unidades inventadas y rompe ciclos quitando la última arista del ciclo detectado.
3. Si quedan problemas, reenvía a Gemini **solo los temas que fallaron** (línea 140) con la descripción exacta de cada problema, y pide los temas de las unidades vacías (línea 152). Reenviar el borrador completo agotaba el tiempo de espera en la primera prueba real.
4. Repite como máximo dos rondas (`RONDAS_REPARACION = 2`).
5. Lo que sigue fallando se descarta (línea 163). La validación no se relaja para que el contenido pase.
6. Asigna el nivel esperado por verbos o, si no hay verbo claro, el propuesto por la IA, y deja registrado el origen en `fuente_nivel` (línea 172).

### 4.7 Etapa 3 en cursos procedimentales: verificación exacta con SymPy

![Figura 7](capturas/B07_sympy.png)

*Figura 7. Función `verificar_ejercicio`. Fuente: elaboración propia, `01-backend/app/services/silabo/verificacion_sympy.py`, líneas 125 a 165.*

En Cálculo I las preguntas tienen respuesta exacta, y comprobarla con un sistema de álgebra computacional es más confiable que pedirle a la IA que la resuelva. Gemini entrega cada ejercicio con una especificación verificable (operación, expresión, punto, lado del límite y las cuatro opciones en sintaxis de SymPy), y esta función:

- Resuelve el ejercicio con SymPy (derivada, límite, integral indefinida, evaluación o ecuación) y compara la clave por equivalencia simbólica, con respaldo numérico en puntos aleatorios. En las integrales acepta cualquier constante.
- Comprueba que **ningún distractor sea también correcto**. Un caso detectado en las pruebas: el distractor `3*x*x` es equivalente a la clave `3x^2`.
- Trata aparte los límites bilaterales que no existen: la clave debe decir «no existe» y ningún distractor puede decirlo.
- Convierte cualquier error de análisis en un rechazo con su motivo, en lugar de una excepción.

Como las expresiones vienen de la IA, la función auxiliar `analizar` (mismo archivo) solo admite caracteres matemáticos, rechaza el doble guion bajo y cualquier nombre que no esté en una lista blanca de funciones y símbolos. Las pruebas confirman que `__import__('os')`, `open(1)` o `exec(1)` se bloquean.

### 4.8 Etapas 2 a 4: verificación de cada lote de preguntas

![Figura 8](capturas/B08_verificar_preguntas.png)

*Figura 8. Función `verificar_preguntas`. Fuente: elaboración propia, `01-backend/app/services/silabo/generacion.py`, líneas 276 a 336.*

Cada lote de preguntas pasa por tres filtros en orden:

1. **Formato** (línea 282): exactamente 4 opciones distintas, una clave válida, una explicación por opción, un concepto y un tema existente.
2. **Verificación de la respuesta.** En un curso procedimental (línea 287) la pregunta se verifica con SymPy (línea 296). Si la pregunta no admite una operación exacta (por ejemplo, la paridad de una función o la interpretación del teorema de Rolle), Gemini la marca como `operacion: "conceptual"` y se verifica a ciegas, igual que en un curso conceptual. La resolución a ciegas (líneas 305 a 310) consiste en que otro modelo, el revisor, responde las preguntas sin ver la clave; si no coincide, la pregunta se rechaza.
3. **Crítica con rúbrica** (línea 328): el revisor evalúa fidelidad al tema, una sola respuesta correcta, ausencia de ambigüedad, distractores plausibles y claridad.

Las preguntas aceptadas se reordenan con una permutación fija por pregunta (línea 333), porque en el primer lote real la respuesta correcta estaba siempre en la primera opción.

### 4.9 Contenido de cada tema con reposición acotada

![Figura 9](capturas/B09_contenido_tema.png)

*Figura 9. Funciones `_con_reparacion` y `contenido_tema`. Fuente: elaboración propia, `01-backend/app/services/silabo/contenido.py`, líneas 19 a 61.*

`_con_reparacion` pide a Gemini la explicación, el ejemplo y las preguntas de un tema, los verifica y, si se rechazaron preguntas, **pide solo las que faltan** (líneas 29 a 32), indicando las ya aceptadas para que no se repitan. Como en la estructura, hay como máximo dos rondas. El registro guarda cuántas preguntas se generaron, cuántas se aceptaron en la primera ronda y qué modelos respondieron.

`contenido_tema` arma los pasos del tema: 5 preguntas para Comprobar y 2 para Practicar. Las de Practicar deben traer las tres pistas graduadas (línea 53): la primera orienta sin dar datos, la segunda señala el paso clave y la tercera deja la respuesta a un paso. Si quedan menos de 3 preguntas válidas, el tema se marca como «contenido limitado» (línea 59) y el panel muestra solo el material. El mismo mecanismo genera los temas de nivelación (una por cada curso prerrequisito y competencia previa) y el caso integrador de cada unidad para el paso Demostrar.

### 4.10 Cliente de Gemini con cadena de respaldo

![Figura 10](capturas/B10_gemini_respaldo.png)

*Figura 10. Cadena de modelos y función `generar_json`. Fuente: elaboración propia, `01-backend/app/services/silabo/gemini.py`, líneas 42 a 61.*

El nivel gratuito de Gemini se satura con frecuencia (respuestas HTTP 503) y tiene cuotas que Google cambia sin aviso. `generar_json` recorre una cadena de modelos gratuitos (línea 54): si un modelo falla tras sus reintentos, prueba el siguiente; si ninguno responde, lanza un error con el detalle de cada intento (línea 61). Todas las llamadas usan salida estructurada: Gemini debe devolver JSON que cumpla un esquema, y los campos que la verificación necesita son obligatorios, porque se comprobó que el modelo omite los campos opcionales.

El generador es `gemini-3.8-flash`, con `gemini-3.6-flash` como respaldo; el revisor es `gemini-3.5-flash-lite`. Usar un modelo distinto como revisor reduce la probabilidad de que el revisor repita los errores del generador. La clave se lee de `01-backend/.env` y nunca sale del backend; solo se envía texto de sílabos ya redactado.

---

## 5. Backend: persistencia, reglas de la ruta y API

### 5.1 Modelo de datos

![Figura 11](capturas/B11_modelos_ruta.png)

*Figura 11. Modelos `Silabo`, `ContenidoRuta`, `CursoEstudiante` y `ProgresoTema`. Fuente: elaboración propia, `01-backend/app/models/ruta.py`, líneas 25 a 80.*

| Tabla | Clave | Contenido | Compartida |
|---|---|---|---|
| `silabos` | `id`; única por (institución, código, periodo, hash), línea 43 | Nombre, tipo, estado (`generando`, `listo`, `error`) y en JSONB las unidades con sus temas, competencias previas, prerrequisitos, lectura y métricas de autocorrección | Sí: caché entre estudiantes |
| `contenido_ruta` | (`silabo_id`, `clave`) | Un documento JSONB por elemento: `tema:t1`, `nivelacion:n1` o `reto:I`, con su explicación, preguntas, pistas y registro | Sí |
| `cursos_estudiante` | (`id_hash`, `silabo_id`) | Curso de Classroom asociado, fecha de inicio y elecciones de nivelación | No |
| `progreso_tema` | (`id_hash`, `silabo_id`, `clave`) | Estado (`en_curso`, `completado`, `saltado_por_suficiencia`), paso actual, nivel alcanzado y si el repaso fue recomendado | No |
| `resultados_quiz` | `id` | Cada respuesta: pregunta, tipo de quiz, opción elegida, acierto, intento, pistas usadas y tiempo | No |
| `reportes_pregunta` | `id`; único por estudiante y pregunta (línea 113) | Reportes de la etapa 7 | No |

El contenido se guarda como documentos JSONB por elemento y no como filas por pregunta. Así se mantiene en un solo lugar lo que la autocorrección aceptó, y una consulta trae todo el contenido de un tema. Las tablas por estudiante referencian `usuarios_anonimizados.id_hash` con borrado en cascada, de modo que el derecho de supresión elimina también su progreso y sus respuestas. Ninguna tabla guarda el correo.

### 5.2 Reglas de la ruta: desbloqueo y siguiente paso

![Figura 12](capturas/B12_reglas_ruta.png)

*Figura 12. Funciones `estados_temas` y `siguiente_tema`. Fuente: elaboración propia, `01-backend/app/services/ruta_logica.py`, líneas 25 a 57.*

Las reglas de la ruta están en funciones puras, sin base de datos, para poder probarlas de forma aislada (`tests/test_ruta_logica.py`).

- `estados_temas` calcula el estado visible de cada tema. Un tema se desbloquea cuando **todos** sus prerrequisitos están completados o saltados por suficiencia (línea 38). Saltar un tema con la prueba «Ya lo sé» desbloquea igual que completarlo.
- `siguiente_tema` decide qué muestra la tarjeta «Siguiente paso»: el tema en curso si lo hay; si no, el primer disponible. Admite una prioridad (línea 53) para adelantar los temas de la próxima evaluación según el calendario del sílabo.

### 5.3 Nivel alcanzado y decisión del repaso

![Figura 13](capturas/B13_nivel_repaso.png)

*Figura 13. Funciones `nivel_alcanzado`, `alcanza`, `conceptos`, `decidir_repaso` y `pregunta_publica`. Fuente: elaboración propia, `01-backend/app/services/ruta_logica.py`, líneas 76 a 127.*

- `nivel_alcanzado` (línea 76) traduce la fracción de aciertos al nivel de Bloom alcanzado frente al esperado: con 80 % o más se alcanza el nivel esperado; entre 50 % y 80 %, un nivel menos; por debajo de 50 %, dos niveles menos. Estos umbrales son **provisionales**: la especificación los deja pendientes de la validación con el piloto.
- `conceptos` (línea 93) separa los conceptos dominados de los que hay que reforzar; un concepto se refuerza si se falló alguna de sus preguntas.
- `decidir_repaso` (línea 106) es el único lugar donde interviene el Random Forest. Sin conceptos fallados no hay repaso. Por debajo de 50 % el repaso es la recomendación principal. En la franja intermedia, el repaso pasa a ser principal si el clasificador infiere riesgo o si el estudiante usó muchas pistas o falló varios intentos (línea 115); si no, es secundario. El resultado nunca se muestra como «riesgo» y el estudiante siempre puede seguir sin repasar.
- `pregunta_publica` (línea 120) quita la clave y las explicaciones antes de enviar una pregunta al navegador.

### 5.4 Corrección de respuestas en el servidor

![Figura 14](capturas/B14_responder.png)

*Figura 14. Método `RutaService.responder`. Fuente: elaboración propia, `01-backend/app/services/ruta_service.py`, líneas 228 a 244.*

La clave de cada pregunta nunca llega al navegador: el panel envía la opción elegida y el servidor la corrige. El método verifica que el estudiante tenga el curso registrado, busca la pregunta en el contenido verificado, valida la opción, cuenta los intentos previos de esa pregunta y guarda la respuesta con las pistas usadas y el tiempo. Devuelve si la respuesta fue correcta, el índice correcto y las explicaciones de la opción elegida y de la correcta. Estos registros son la materia prima de la retroalimentación y del futuro reentrenamiento del clasificador con datos reales.

### 5.5 Cierre de tema y prueba de suficiencia

![Figura 15](capturas/B15_cerrar_tema.png)

*Figura 15. Método `RutaService.cerrar`. Fuente: elaboración propia, `01-backend/app/services/ruta_service.py`, líneas 246 a 311.*

El cierre reemplaza a la etiqueta de riesgo del panel anterior:

- Para la prueba de suficiencia cuenta solo el **primer intento** de cada pregunta (líneas 257 a 260), para que no se pueda saltar un tema reintentando; en los demás casos cuenta la última respuesta (línea 262).
- Rechaza el cierre si no se respondió ninguna pregunta (línea 265). Este fallo se encontró en la prueba de la API: antes se podía completar un tema con 0 de 0 respuestas.
- Calcula el nivel alcanzado (línea 273). En la suficiencia, el tema queda como `saltado_por_suficiencia` solo si se alcanza el nivel esperado (línea 278); si no, sigue en curso y la ruta no se bloquea.
- Para decidir el repaso (línea 289) reúne las pistas usadas, los intentos fallidos y la inferencia del Random Forest sobre la telemetría del estudiante.
- Guarda el progreso con una inserción idempotente (línea 294) y devuelve el siguiente tema, indicando si depende del que se acaba de cerrar, para explicar al estudiante por qué se le sugiere repasar.

### 5.6 Sílabo nuevo: caché por identidad y generación en segundo plano

![Figura 16](capturas/B16_silabo_nuevo.png)

*Figura 16. Funciones `recibir_pdf` y `generar_en_segundo_plano`. Fuente: elaboración propia, `01-backend/app/services/silabo_service.py`, líneas 59 a 117.*

Cuando un estudiante sube un sílabo:

1. `recibir_pdf` ejecuta la etapa 0 en un hilo aparte (línea 61), para no bloquear el servidor asíncrono mientras se lee el PDF.
2. Consulta la caché por la identidad completa (líneas 68 a 72). Si otro estudiante ya cargó ese sílabo, el curso queda listo al instante.
3. Si no existe, crea el sílabo en estado `generando` (línea 77) y responde de inmediato con HTTP 202. El endpoint programa `generar_en_segundo_plano`.
4. `generar_en_segundo_plano` genera y autocorrige la estructura (línea 104) y luego el contenido de cada tema (línea 109), guardando el avance después de cada uno para que el panel muestre «Generando temas: 7 de 19». Al terminar marca el sílabo como `listo` (línea 114) o, si algo falla, como `error` (línea 117).

### 5.7 Endpoints de la API

![Figura 17](capturas/B17_endpoints.png)

*Figura 17. Endpoints de sesión, emparejamiento, registro, nivelación y ruta. Fuente: elaboración propia, `01-backend/app/api/v1/endpoints/ruta.py`, líneas 33 a 64.*

| Método y ruta | Función |
|---|---|
| `POST /api/v1/ruta/sesion` | Seudonimiza el correo con HMAC-SHA256 y devuelve el `id_hash` |
| `POST /api/v1/ruta/cursos/emparejar` | Empareja los nombres de las tarjetas de Classroom con la malla y con los sílabos en caché |
| `POST /api/v1/ruta/cursos` | Registra un curso para el estudiante (201 Created) |
| `GET /api/v1/ruta/cursos/{id_hash}` | Cursos registrados con su avance |
| `POST /api/v1/ruta/nivelacion` | Guarda las elecciones de nivelación |
| `GET /api/v1/ruta/{id_hash}/{silabo_id}` | Ruta completa: siguiente paso, unidades, temas con estado y nivelación |
| `GET /api/v1/ruta/{id_hash}/{silabo_id}/contenido/{clave}` | Contenido de un tema, nivelación o reto, sin claves |
| `POST /api/v1/ruta/avanzar` | Registra el paso actual del tema |
| `POST /api/v1/ruta/respuestas` | Corrige una respuesta y la guarda |
| `POST /api/v1/ruta/cerrar` | Cierre de tema, suficiencia, nivelación o reto |
| `POST /api/v1/ruta/reportes` | Reporta una pregunta (etapa 7) |
| `POST /api/v1/silabos` | Sube un PDF (202 Accepted): caché o generación en segundo plano |
| `GET /api/v1/silabos/{silabo_id}` | Estado y avance de la generación |

Cada endpoint traduce los errores del servicio a códigos HTTP con la función `_ejecutar`: un elemento inexistente da 404 y una solicitud inválida, 400. Los identificadores se validan con expresiones regulares en la ruta (`id_hash` de 64 caracteres hexadecimales; claves como `tema:t13`).

---

## 6. Frontend: extensión de Chrome y panel de la ruta

La extensión es Manifest V3 y está escrita en TypeScript con React 18. Tiene dos piezas que se compilan por separado: el content script, que vive dentro de la página de Classroom, y el service worker, que es el único que puede comunicarse con el backend. El panel nuevo reemplaza al del Módulo 1 en `content/index.ts`; el panel anterior se conserva en el repositorio porque lo usan las pruebas ya ejecutadas del Capítulo IV.

### 6.1 Lectura de las tarjetas de cursos de Classroom

![Figura 18](capturas/F01_leer_cursos.png)

*Figura 18. Función `leerCursosClassroom`. Fuente: elaboración propia, `02-extension-frontend/src/content/domObserver.ts`, líneas 115 a 130.*

Para registrar cursos sin la API de Classroom (que exige OAuth y la verificación de la aplicación por parte de Google), la extensión lee los enlaces de la página principal. Toma los enlaces que apuntan a la raíz de un curso (`/c/<id>`), obtiene el nombre del texto o del atributo `aria-label`, descarta los repetidos y los textos demasiado largos, y limita el resultado a 40 cursos. La lectura es pasiva: no modifica el DOM de Classroom. Los nombres se emparejan después con la malla en el backend. Los selectores están centralizados en `SELECTORS` porque Google no publica un contrato del DOM; falta validarlos con Classroom real.

### 6.2 Service worker: lista blanca de rutas y llamada a la API

![Figura 19](capturas/F02_ruta_permitida.png)

*Figura 19. Lista blanca `RUTA_PERMITIDA`, función `pedir` y función `llamarRuta`. Fuente: elaboración propia, `02-extension-frontend/src/services/rutaApi.ts`, líneas 12 a 65.*

El content script no puede llamar al backend directamente porque sus peticiones usan el origen de la página de Classroom. Por eso las peticiones pasan por el service worker, que tiene permiso de host sobre el backend. Para que el service worker no se convierta en un proxy abierto, solo acepta rutas que cumplan la expresión de la línea 12 (`/api/v1/ruta/...` o `/api/v1/silabos/...`) y rechaza cualquier otra (línea 58). Las peticiones no envían cookies (`credentials: 'omit'`, línea 25), tienen un tiempo límite con `AbortController` (línea 19) y nunca lanzan excepciones: devuelven un resultado explícito con el mensaje de error que verá el estudiante.

### 6.3 Service worker: validación del origen y de cada mensaje

![Figura 20](capturas/F03_validacion_mensajes.png)

*Figura 20. Función `isExtensionRequest` y registro del listener de mensajes. Fuente: elaboración propia, `02-extension-frontend/src/background/serviceWorker.ts`, líneas 341 a 387.*

Cada mensaje que llega al service worker se valida antes de ejecutarse:

- `isExtensionRequest` comprueba la forma de cada tipo de mensaje. En `RUTA_API` (línea 361) exige un método GET o POST y una ruta de la lista blanca; en `SUBIR_SILABO` (línea 363) limita el tamaño del PDF codificado y la longitud del código y del periodo.
- El listener (líneas 377 y 378) solo acepta mensajes de la propia extensión y desde Classroom o desde la maqueta local del demo (`http://localhost:8000`).
- La respuesta es asíncrona (línea 387): el listener devuelve `true` para mantener abierto el canal mientras llega la respuesta del backend.

### 6.4 Panel: identidad del estudiante y primera vista

![Figura 21](capturas/F04_panel_identidad.png)

*Figura 21. Efectos de identidad y de primera vista, y navegación del componente `PanelRuta`. Fuente: elaboración propia, `02-extension-frontend/src/components/ruta/PanelRuta.tsx`, líneas 65 a 95.*

- **Identidad** (líneas 65 a 71): cuando se abre el panel, el correo que se leyó de la cuenta de Classroom se envía al backend, que devuelve el seudónimo. A partir de ese momento el panel trabaja solo con el `id_hash`.
- **Primera vista** (líneas 73 a 82): si la página actual es un curso ya registrado, el panel abre directamente su ruta (línea 78); si no, abre Mis cursos.
- **Navegación** (líneas 84 a 95): las pantallas se manejan como una pila. `ir` agrega una pantalla, `reemplazar` cambia la actual (por ejemplo, del quiz al cierre), `volverA` regresa hasta una pantalla anterior y `atras` corresponde a la flecha de la cabecera.

### 6.5 Comprobar: respuesta, retroalimentación y cierre

![Figura 22](capturas/F05_quiz_responder.png)

*Figura 22. Funciones `responder`, `terminar` y `reportar` del componente `PantallaQuiz`. Fuente: elaboración propia, `02-extension-frontend/src/components/ruta/PantallaQuiz.tsx`, líneas 67 a 101.*

El mismo componente sirve para Comprobar, Practicar, la prueba de suficiencia, la nivelación y el reto de unidad.

- `responder` (línea 67) ignora un segundo clic mientras se espera la corrección (línea 68), envía la opción con las pistas usadas y el tiempo desde que se mostró la pregunta (línea 73), y muestra la explicación que devuelve el servidor.
- `terminar` (línea 83) cierra el quiz. En Practicar solo vuelve a la ruta, porque la práctica no califica (línea 84). En los demás casos pide el cierre al backend (línea 89) y reemplaza el quiz por la pantalla de cierre (línea 90).
- `reportar` (línea 96) implementa la etapa 7: el estudiante marca una pregunta dudosa y el backend la retira cuando acumula tres reportes.

### 6.6 Cierre de tema: el repaso como recomendación

![Figura 23](capturas/F06_cierre.png)

*Figura 23. Lógica y presentación del componente `PantallaCierre`. Fuente: elaboración propia, `02-extension-frontend/src/components/ruta/PantallaCierre.tsx`, líneas 22 a 66.*

La pantalla de cierre muestra el nivel esperado y el alcanzado sobre una escalera de seis niveles, con un recuadro en el nivel que exige el sílabo. Los conceptos se dividen en «Dominas» y «Por reforzar». La decisión del backend solo cambia el orden y el estilo de los botones (línea 66): si el repaso es la recomendación principal, «Repasar» aparece primero y destacado; si es secundaria, primero aparece «Continuar». El estudiante siempre puede elegir cualquiera de los dos, y el enlace «¿Por qué me sugieren repasar?» explica qué preguntas falló y si el siguiente tema depende del actual.

### 6.7 Encapsulamiento del panel en Shadow DOM

![Figura 24](capturas/F07_shadow.png)

*Figura 24. Función `withShadowContainer`. Fuente: elaboración propia, `02-extension-frontend/src/components/ShadowContainer.tsx`, líneas 68 a 115.*

El panel se inyecta en una página que no se controla, así que se aísla en un Shadow DOM abierto (línea 80). La hoja de estilos del panel se aplica solo dentro del shadow root (línea 81), de modo que los estilos de Classroom no deforman el panel y los del panel no deforman Classroom. Antes de crear el host se elimina cualquier host huérfano con el mismo id (línea 74), para que el panel no se duplique si la extensión se recarga, y `ensureAttached` lo vuelve a adjuntar si la navegación interna de Classroom lo elimina. Este componente es del Módulo 1 y su aislamiento se verificó en la prueba CP-NF-02; el panel nuevo lo reutiliza sin cambios.

---

## 7. Demo ejecutable

![Figura 25](capturas/D01_iniciar_demo.png)

*Figura 25. Script de inicio del demo. Fuente: elaboración propia, `01-backend/demo/iniciar_demo.ps1`, líneas 21 a 53.*

El demo usa el sistema real y se inicia con un solo comando. El script:

1. Crea, solo la primera vez, un servidor PostgreSQL propio del demo en `demo/pgdata` (línea 23), en el puerto 5433 y escuchando solo en localhost. Así no usa ni modifica la base de datos del autor ni pide credenciales.
2. Arranca PostgreSQL en una consola propia y oculta (línea 29). Esta decisión corrige un fallo real: cuando PostgreSQL heredaba la consola del script y esta se cerraba, sus procesos hijos fallaban al iniciar con el código `0xC0000142`.
3. Crea la base `ruta_demo` si no existe (línea 35) y genera una sal propia del seudonimizador (líneas 38 a 42), que no sale de la carpeta del demo.
4. Carga el contenido generado en `demo/semilla` (línea 48) y arranca el backend en `http://localhost:8000` (línea 53).

El backend sirve además una maqueta local de Classroom en `http://localhost:8000/demo-classroom/` con cuatro cursos ficticios y una cuenta ficticia. La extensión se inyecta en la maqueta igual que en `classroom.google.com`, lo que permite presentar el sistema sin iniciar sesión en Google. La guía para la presentación está en `01-backend/demo/DEMO.md`.

---

## 8. Interfaz resultante

Las siguientes capturas provienen del recorrido automático (`02-extension-frontend/tests/e2e/demo-recorrido.mjs`), que abre Chromium con la extensión compilada y recorre el flujo sobre la maqueta local de Classroom con el backend del demo. Ninguna pantalla es una maqueta estática: cada una muestra datos devueltos por la API.

![Figura 26](capturas/interfaz/01-mis-cursos.png)

*Figura 26. Mis cursos. El panel leyó las cuatro tarjetas de Classroom: Arquitectura de Software tiene sílabo en caché («Listo»), Cálculo I y Programación Web I están en la malla pero sin sílabo cargado, y Club de ajedrez no está en la malla.*

![Figura 27](capturas/interfaz/02-nivelacion.png)

*Figura 27. Nivelación opcional por curso prerrequisito y competencia previa: «Lo tengo claro», «Quiero repasar» o «Comprobarlo».*

![Figura 28](capturas/interfaz/03-mi-ruta.png)

*Figura 28. Mi ruta: siguiente paso, avance, leyenda de estados y temas de cada unidad con su estado (los que tienen prerrequisitos pendientes aparecen bloqueados).*

![Figura 29](capturas/interfaz/04-tema.png)

*Figura 29. Tema: pasos Aprender, Comprobar, Practicar y Demostrar; explicación breve con el resto plegado y cita literal del sílabo.*

![Figura 30](capturas/interfaz/05-comprobar-retroalimentacion.png)

*Figura 30. Comprobar: retroalimentación de la opción elegida, método de verificación de la pregunta y botón para reportarla.*

![Figura 31](capturas/interfaz/06-cierre-de-tema.png)

*Figura 31. Cierre de tema: nivel alcanzado frente al esperado, conceptos por reforzar y repaso como recomendación principal, sin etiqueta de riesgo.*

![Figura 32](capturas/interfaz/07-practicar-con-pista.png)

*Figura 32. Practicar: ejercicio con la primera de tres pistas graduadas.*

![Figura 33](capturas/interfaz/08-ruta-desde-el-curso.png)

*Figura 33. Al entrar a la página de un curso registrado, el panel abre directamente su ruta.*

---

## 9. Contenido generado y métricas de la autocorrección

El contenido del demo se genera con `01-backend/scripts/generar_contenido_demo.py`, que se puede reanudar (lo ya guardado no se vuelve a generar) y registra cada elemento en `demo/semilla/progreso.log`. Las métricas se calculan con `herramientas/estadisticas_contenido.py`, que lee los archivos generados y guarda el detalle en `estadisticas_contenido.json`.

La generación terminó el 4 de diciembre de 2026 y cubre todos los elementos de las dos rutas:

| Medida | Arquitectura de Software (conceptual) | Cálculo I (procedimental) | Total |
|---|---|---|---|
| Temas con contenido | 19 de 19 | 21 de 21 | 40 de 40 |
| Temas de nivelación | 3 (1 curso prerrequisito y 2 competencias previas) | 4 (1 curso prerrequisito y 3 competencias previas) | 7 |
| Retos de unidad (Demostrar) | 4 de 4 | 4 de 4 | 8 |
| Elementos con contenido limitado | 0 de 26 | 0 de 29 | 0 de 55 |
| Preguntas generadas | 160 | 189 | 349 |
| Preguntas aceptadas | 160 (100 %) | 179 (94,7 %) | 339 (97,1 %) |
| Aceptadas en la primera ronda | 160 de 160 (100 %) | 170 de 189 (89,9 %) | 330 |
| Rechazadas en la etapa 3 (verificación) | 0 | 8 | 8 |
| Rechazadas en la etapa 4 (crítica) | 0 | 2 | 2 |
| Rondas de reposición usadas | 0 | 7 | 7 |
| Verificadas con SymPy | 0 | 151 | 151 |
| Verificadas por resolución a ciegas y rúbrica | 160 | 28 | 188 |
| Tiempo de generación | 2 776 s (46 min) | 3 227 s (54 min) | 6 003 s (100 min) |
| Llamadas de generación por modelo | gemini-3.6-flash 14, gemini-3.8-flash 12 | gemini-3.6-flash 20, gemini-3.8-flash 16 | |

Motivos reales de las 10 preguntas rechazadas en Cálculo I:

| Elemento | Etapa | Motivo registrado | Qué evitó el filtro |
|---|---|---|---|
| Nivelación n2 | 3 | SymPy: un distractor también es correcto | Una pregunta con dos respuestas correctas |
| Nivelación n4 | 3 | SymPy: el conjunto solución no es finito | Una ecuación mal planteada para opción múltiple |
| Tema t12 | 3 | SymPy: expresión con caracteres no permitidos (`'1 text: 1 alternative'`) | Una opción con texto basura generado por el modelo |
| Tema t12 | 4 | La crítica detectó texto extra en una opción | Otra opción con texto basura, que SymPy no veía porque la pregunta era conceptual |
| Tema t17 | 3 | SymPy: la respuesta no coincide | Una clave incorrecta |
| Tema t19 | 3 | SymPy: nombres no permitidos (`liquidation`, `point`) | Dos opciones con palabras sueltas en lugar de expresiones |
| Tema t21 | 3 | SymPy: la respuesta no coincide (2 preguntas) | Dos claves incorrectas |
| Tema t9 | 4 | La crítica detectó errores de formato en las opciones (`'6 me'`) | Una opción corrupta |

Todas las preguntas rechazadas se repusieron en las rondas de reposición, por eso ningún elemento quedó con contenido limitado.

Lectura de los resultados:

- En el curso procedimental la autocorrección sí actuó: SymPy encontró 3 claves incorrectas y un distractor que también era correcto, y la lista blanca de `analizar` y la crítica bloquearon opciones con texto corrupto que el modelo generó. Sin estos filtros, 10 de 189 preguntas (5,3 %) habrían llegado al estudiante con errores.
- En el curso conceptual el 100 % pasó en la primera ronda. Esto no demuestra que todas las preguntas sean correctas: la resolución a ciegas y la crítica las hace otro modelo, que puede compartir sesgos con el generador, y no existe un verificador exacto como SymPy. Es la principal razón para validar una muestra de 50 preguntas con revisión del autor, que ya aprobó ambos cursos (sección 5.1 de la especificación).
- La verificación exacta cubrió el 84 % de las preguntas de Cálculo I (151 de 179). El resto, como paridad o inyectividad de funciones, se verificó a ciegas.
- En la ejecución del 15 de noviembre el pipeline también rechazó contenido: una cita no literal en la estructura de Arquitectura, el primer lote completo de Cálculo por omitir la expresión que SymPy necesita y una pregunta por un error del verificador. Esos fallos llevaron a las reglas y ajustes descritos en las secciones 4.4 a 4.10.

Incidencias de la generación: hubo cortes de red (`WinError 10054` y fallas de resolución de nombres) que dejaron sin generar el reto II de Arquitectura y 9 temas de Cálculo. El cliente solo reintentaba cuando se agotaba el tiempo de espera, así que se corrigió `gemini.py` para que reintente y pase al modelo de respaldo ante cualquier error de transporte. Como el script es reanudable, una segunda pasada generó solo lo que faltaba.

---

## 10. Pruebas realizadas

### 10.1 Pruebas automatizadas del rediseño

| Conjunto | Herramienta | Pruebas | Resultado | Qué verifica |
|---|---|---|---|---|
| `tests/test_silabo_pipeline_determinista.py` | PyTest | 53 | 53 aprobadas | Etapa 0 con los sílabos reales, malla, Bloom, validadores y SymPy (casos CP-UNIT-02 a CP-IA-04 del Capítulo IV) |
| `tests/test_ruta_logica.py` | PyTest | 18 | 18 aprobadas | Desbloqueo, siguiente tema, nivel alcanzado, conceptos, decisión del repaso, semana del semestre y que la pregunta pública no revele la clave |
| Pruebas unitarias de la extensión | Jest | 12 | 12 aprobadas | Telemetría del cliente y aislamiento en Shadow DOM (se mantienen tras el cambio de panel) |

Comando: `.venv/Scripts/python -m pytest tests/test_silabo_pipeline_determinista.py tests/test_ruta_logica.py -q` desde `01-backend` (71 pruebas, sin base de datos ni internet).

### 10.2 Prueba de la API contra PostgreSQL

Con el backend del demo encendido, una prueba de humo recorrió la API completa con un estudiante ficticio: sesión, emparejamiento, registro, ruta, contenido sin claves, respuestas, cierre de tema, prueba de suficiencia, reporte y desbloqueo de temas. La prueba encontró dos fallos reales, ya corregidos:

1. Se podía cerrar un tema sin haber respondido ninguna pregunta, y quedaba como completado con 0 de 0. Ahora el cierre exige al menos una respuesta (figura 15, línea 265).
2. Con un sílabo de 2024, la semana del semestre se calculaba como 142. Ahora, si la fecha queda fuera del semestre, no se muestra ninguna semana.

Además, se corrigió que la prueba de suficiencia aceptara reintentos: ahora cuenta solo el primer intento de cada pregunta.

### 10.3 Recorrido con la extensión real en Chromium

`tests/e2e/demo-recorrido.mjs` carga la extensión compilada en Chromium y recorre Mis cursos, Nivelación, Mi ruta, Tema, Comprobar (cinco preguntas), Cierre de tema, Practicar con pista y la apertura directa de la ruta desde un curso. El recorrido terminó sin errores de página y produjo las capturas de la sección 8. Por ahora el recorrido guarda capturas pero no comprueba resultados: convertirlo en pruebas Playwright con aserciones es trabajo pendiente.

### 10.4 Relación con las pruebas del Capítulo IV

Las pruebas del Módulo 1 (CP-UNIT-01 a CP-UAT-01) se ejecutaron el 10 de noviembre sobre el panel anterior. El archivo `tests/e2e/classroom.spec.ts` prueba ese panel y ya no corresponde al que monta la extensión; se conserva como evidencia del Capítulo IV. Los resultados de esas pruebas, incluido el criterio no cumplido del clasificador (CP-IA-02), están documentados en `03-pruebas-capitulo-IV/`.

---

## 11. Decisiones técnicas y su justificación

| Decisión | Alternativa descartada | Justificación |
|---|---|---|
| Caché por identidad del sílabo | Generar por estudiante | El costo de Gemini escala con los sílabos distintos; el contenido es igual para todos los estudiantes de un mismo sílabo |
| Validación determinista antes y después de la IA | Confiar en la salida del modelo | La validación con código es reproducible y se puede probar; detectó temas inventados y citas ajenas en la ejecución real |
| SymPy para cursos procedimentales | Pedir a la IA que resuelva | La respuesta se comprueba de forma exacta, incluidos los distractores que también son correctos |
| Resolución a ciegas con otro modelo | Un solo modelo que genera y revisa | Un revisor distinto reduce la probabilidad de repetir los errores del generador |
| Reenviar solo lo que falló | Reenviar todo el borrador | Reenviar todo agotó el tiempo de espera en la primera prueba real y gastaba cuota |
| Corrección en el servidor | Enviar la clave al navegador | La clave no se puede leer en el navegador y cada respuesta queda registrada |
| Contenido en JSONB por elemento | Una fila por pregunta | Lo que aceptó la autocorrección se conserva junto y se sirve en una consulta |
| Lectura de las tarjetas de Classroom | API de Classroom | La API exige OAuth y la verificación de la aplicación por Google |
| Reglas de la ruta como funciones puras | Reglas dentro de las consultas | Se prueban sin base de datos (18 pruebas) |
| PostgreSQL propio del demo | Usar la base del autor | El demo no pide credenciales ni modifica datos existentes |
| Sin etiqueta de riesgo | Mostrar la probabilidad del clasificador | La etiqueta contradecía el objetivo de intervenir sin estigmatizar; el clasificador no cumplió su criterio con datos sintéticos (CP-IA-02) |

---

## 12. Limitaciones y trabajo pendiente

1. **Piloto pendiente.** No hay todavía datos de estudiantes. La usabilidad (SUS) y el efecto sobre el aprendizaje se medirán en el piloto, previsto para 2027-I.
2. **Umbrales provisionales.** Los umbrales del nivel alcanzado (80 % y 50 %), el mínimo de 3 preguntas por tema y los 3 reportes para retirar una pregunta deben fijarse con el piloto.
3. **Random Forest con datos sintéticos.** El clasificador sigue entrenado con 200 perfiles sintéticos y rasgos del Módulo 1. Debe reentrenarse con los rasgos del rediseño (intentos fallidos, pistas, nota del quiz) y las etiquetas reales del piloto.
4. **Validación humana de la autocorrección.** Falta revisar la muestra de 50 preguntas y 2 o 3 grafos de temas para estimar la precisión real de la autocorrección.
5. **Selectores de Classroom.** La lectura de las tarjetas de cursos funciona en la maqueta; falta validarla con Classroom real.
6. **Dependencia del nivel gratuito de Gemini.** El modelo principal se satura con frecuencia y las cuotas pueden cambiar. La caché y la cadena de respaldo mitigan el riesgo, pero no lo eliminan.
7. **Formato del sílabo.** La detección de metadatos está hecha para el formato de La Salle; con otro formato, el estudiante tendría que confirmar el código y el periodo.
8. **Pruebas E2E del panel nuevo.** El recorrido automático debe convertirse en pruebas con aserciones y documentarse en el Capítulo IV.

---

## 13. Cómo reproducir

Desde `01-backend`:

```powershell
# Pruebas sin base de datos (requieren SECRET_SALT en el entorno)
.venv\Scripts\python -m pytest tests\test_silabo_pipeline_determinista.py tests\test_ruta_logica.py -q

# Generar o completar el contenido con Gemini (reanudable; requiere GEMINI_API_KEY en .env)
.venv\Scripts\python -m scripts.generar_contenido_demo

# Iniciar el demo (PostgreSQL propio en :5433, semilla y backend en :8000)
powershell -ExecutionPolicy Bypass -File demo\iniciar_demo.ps1
```

Desde `02-extension-frontend`:

```powershell
npm run build      # genera dist/, que se carga en chrome://extensions con "Cargar descomprimida"
npm test           # pruebas unitarias (Jest)
node tests\e2e\demo-recorrido.mjs <carpeta para capturas>   # recorrido con el backend del demo encendido
```

Desde la raíz, para regenerar las capturas de este documento:

```powershell
01-backend\.venv\Scripts\python 04-documentacion-implementacion\herramientas\generar_capturas_codigo.py <carpeta html>
node 03-pruebas-capitulo-IV\herramientas\capturar_html.mjs <carpeta html> 04-documentacion-implementacion\capturas
01-backend\.venv\Scripts\python 04-documentacion-implementacion\herramientas\estadisticas_contenido.py
```

---

## 14. Índice de archivos y figuras

### Archivos creados o modificados en el rediseño

| Archivo | Contenido |
|---|---|
| `00-especificaciones/04-rediseno-ruta-por-temas.md` | Especificación del rediseño (versión 4) |
| `00-especificaciones/Malla/malla-ingenieria-software-plan21.json` | Malla curricular transcrita |
| `00-especificaciones/prototipo-ruta-por-temas/` | Prototipo navegable del panel |
| `01-backend/app/services/silabo/preparacion.py`, `bloom.py`, `malla.py`, `validacion.py`, `verificacion_sympy.py` | Partes deterministas del pipeline |
| `01-backend/app/services/silabo/gemini.py`, `generacion.py`, `contenido.py` | Partes con IA del pipeline y contenido de los pasos |
| `01-backend/app/models/ruta.py` | Modelo de datos de la ruta |
| `01-backend/app/services/ruta_logica.py`, `ruta_service.py`, `silabo_service.py` | Reglas, servicio de la ruta y alta de sílabos |
| `01-backend/app/api/v1/endpoints/ruta.py`, `silabos.py`; `app/schemas/ruta.py` | API y esquemas |
| `01-backend/app/main.py` | Registro de la maqueta local de Classroom |
| `01-backend/scripts/generar_contenido_demo.py`, `cargar_semilla_demo.py` | Generación y carga del contenido del demo |
| `01-backend/demo/` | `DEMO.md`, `iniciar_demo.ps1`, `detener_demo.ps1`, `classroom/index.html`, `semilla/` |
| `01-backend/tests/test_ruta_logica.py` | Pruebas de las reglas de la ruta |
| `02-extension-frontend/src/components/ruta/` | Panel nuevo y sus pantallas |
| `02-extension-frontend/src/services/rutaApi.ts`, `src/types/ruta.ts`, `src/styles/ruta.css` | Cliente de la API, tipos y estilos del panel |
| `02-extension-frontend/src/background/serviceWorker.ts`, `src/content/domObserver.ts`, `src/content/index.ts`, `manifest.json` | Mensajes nuevos, lectura de cursos, montaje del panel y maqueta local |
| `02-extension-frontend/tests/e2e/demo-recorrido.mjs` | Recorrido automático del panel nuevo |

### Figuras

| Figura | Archivo de captura | Código |
|---|---|---|
| 1 | `capturas/B01_redaccion_docente.png` | `preparacion.py:123-162` |
| 2 | `capturas/B02_identidad_silabo.png` | `preparacion.py:235-252` |
| 3 | `capturas/B03_bloom_verbos.png` | `bloom.py:53-69` |
| 4 | `capturas/B04_cita_literal_ciclos.png` | `validacion.py:28-58` |
| 5 | `capturas/B05_validar_estructura.png` | `validacion.py:61-111` |
| 6 | `capturas/B06_autocorreccion.png` | `generacion.py:126-173` |
| 7 | `capturas/B07_sympy.png` | `verificacion_sympy.py:125-165` |
| 8 | `capturas/B08_verificar_preguntas.png` | `generacion.py:276-336` |
| 9 | `capturas/B09_contenido_tema.png` | `contenido.py:19-61` |
| 10 | `capturas/B10_gemini_respaldo.png` | `gemini.py:42-61` |
| 11 | `capturas/B11_modelos_ruta.png` | `models/ruta.py:25-80` |
| 12 | `capturas/B12_reglas_ruta.png` | `ruta_logica.py:25-57` |
| 13 | `capturas/B13_nivel_repaso.png` | `ruta_logica.py:76-127` |
| 14 | `capturas/B14_responder.png` | `ruta_service.py:228-244` |
| 15 | `capturas/B15_cerrar_tema.png` | `ruta_service.py:246-311` |
| 16 | `capturas/B16_silabo_nuevo.png` | `silabo_service.py:59-117` |
| 17 | `capturas/B17_endpoints.png` | `endpoints/ruta.py:33-64` |
| 18 | `capturas/F01_leer_cursos.png` | `domObserver.ts:115-130` |
| 19 | `capturas/F02_ruta_permitida.png` | `rutaApi.ts:12-65` |
| 20 | `capturas/F03_validacion_mensajes.png` | `serviceWorker.ts:341-387` |
| 21 | `capturas/F04_panel_identidad.png` | `PanelRuta.tsx:65-95` |
| 22 | `capturas/F05_quiz_responder.png` | `PantallaQuiz.tsx:67-101` |
| 23 | `capturas/F06_cierre.png` | `PantallaCierre.tsx:22-66` |
| 24 | `capturas/F07_shadow.png` | `ShadowContainer.tsx:68-115` |
| 25 | `capturas/D01_iniciar_demo.png` | `iniciar_demo.ps1:21-53` |
| 26 a 33 | `capturas/interfaz/01-mis-cursos.png` a `08-ruta-desde-el-curso.png` | Recorrido en Chromium |
