# Ejecución local de las pruebas del Capítulo IV — 2026-11-10

**Módulo Extensible e-Learning Inteligente para Google Classroom**

Todas las cifras de este informe salen de la ejecución realizada el 2026-11-10 en el equipo descrito en [entorno.txt](entorno.txt). Las capturas de código muestran el archivo y las líneas exactas de donde se tomaron, y las capturas de consola se generaron a partir de los logs reales ([pytest-output.log](pytest-output.log), [jest-output.log](jest-output.log), [playwright-output.log](playwright-output.log)).

## 1. Resumen de resultados

| Caso | Requisito | Herramienta | Pasadas / total | Omitidas | Estado |
|---|---|---|---|---|---|
| CP-UNIT-01 Anonymizer Service | RF-09 | PyTest | 12 / 12 | 0 | **Aprobado** |
| CP-IA-01 Precisión y tasa de ruido del recomendador | RF-03, RF-06 | PyTest + NumPy/SciPy/scikit-learn | 12 / 12 | 0 | **Aprobado** |
| CP-IA-02 Clasificador de riesgo (RF vs. 4 modelos) | Métricas de IA | PyTest + scikit-learn | 6 / 7 | 0 | **Fallido** (criterio Recall/F1 no alcanzado) |
| CP-INT-01 Ingesta de telemetría por lotes | RF-01, RF-08 | PyTest-Asyncio + HTTPX + Jest | 9 / 9 (6 servidor + 3 cliente) | 0 | **Aprobado** |
| CP-INT-02 Cold-Start | RF-04 | PyTest-Asyncio + HTTPX | 8 / 8 | 0 | **Aprobado** |
| CP-SYS-01 Flujo E2E de inferencia y actualización | RF-01, RF-03, RF-04, RF-05 | Playwright | 7 / 7 | 0 | **Aprobado** |
| CP-NF-01 Latencia < 200 ms | RNF-01 | PyTest (`perf_counter`) + Playwright (`performance.now`) | 4 / 4 (3 servidor + 1 cliente) | 0 | **Aprobado** |
| CP-NF-02 Encapsulamiento visual | RNF-03 | Jest + DOM Testing Library + Playwright | 10 / 10 (9 Jest + 1 navegador) | 0 | **Aprobado** |
| CP-UAT-01 Escala SUS | UAT | PyTest | 11 / 12 | 1 | **No ejecutado** (faltan respuestas reales) |

Totales de esta ejecución: PyTest **58 aprobadas, 1 fallida, 1 omitida** (60); Jest **12/12**; Playwright **9/9**.

Archivos de esta ejecución: [pytest-junit.xml](pytest-junit.xml), [jest-results.json](jest-results.json), [e2e-junit.xml](e2e-junit.xml), [reporte HTML de Playwright](playwright-html/index.html), [latency_results.json](latency_results.json), [nf01_ui_latency.json](nf01_ui_latency.json), [ia_recommender_metrics.json](ia_recommender_metrics.json), [ia_model_comparison.json](ia_model_comparison.json).

---

## 2. CP-UNIT-01 — Verificación de Anonymizer Service (RF-09)

**Qué hace la prueba.** Ejecuta los cuatro pasos del plan sobre `hashUserId("estudiante@unmsm.edu.pe")`:
1. Calcula el hash.
2. Comprueba que tiene 64 caracteres hexadecimales.
3. Lo repite 1 000 veces para confirmar que el resultado es determinista.
4. Intenta reconstruirlo sin la clave, con SHA-256 plano y con otra sal.

Además verifica que no hay colisiones entre 100 000 identificadores distintos, que un ataque de diccionario sin la sal no recupera el correo, que se produce el efecto avalancha (cambiar un carácter altera cerca del 50 % de los bits) y que se rechazan las entradas vacías.

**Por qué es importante.** Es la base de la privacidad por diseño del sistema. Si un correo institucional llegara en claro a PostgreSQL, toda la telemetría quedaría vinculada a una persona identificable y se incumpliría la protección de datos educativos. Esta prueba garantiza que lo único que se persiste es un seudónimo que no se puede revertir sin la clave del servidor.

**Evidencias.**

![Código del anonimizador](capturas-codigo/CP-UNIT-01_01_codigo_anonymizer.png)
![Prueba con el ejemplo del plan](capturas-codigo/CP-UNIT-01_02_prueba_ejemplo_plan.png)
![Irreversibilidad y colisiones](capturas-codigo/CP-UNIT-01_03_prueba_colisiones_irreversibilidad.png)
![Ejecución](capturas-codigo/CP-UNIT-01_04_ejecucion.png)

**Resultado:** 12/12 aprobadas. 0 colisiones en 100 000 identificadores.

**Nota técnica.** La implementación usa HMAC-SHA256 con `SECRET_SALT` como clave. Es la forma criptográficamente correcta de combinar SHA-256 con un secreto, y la prueba la compara con un HMAC calculado de forma independiente.

---

## 3. CP-IA-01 — Precisión y tasa de ruido en las recomendaciones (RF-03, RF-06)

**Qué hace la prueba.**
- **Parte 1, corrección matemática.** Comprueba el cálculo del coseno con valores conocidos (vectores idénticos = 1, ortogonales = 0, a 45° = √2/2, vector nulo sin NaN) y contra un cálculo por fuerza bruta. También verifica que el filtro por umbral es inclusivo, que el Top-N se ordena de mayor a menor y que los empates se resuelven siempre igual.
- **Parte 2, métricas del plan.** Usa el vector del plan, `gapVector = [0.1, 0.9, 0.2]` sobre las competencias (variables, bucles, funciones), ejecuta el recomendador con `minScoreThreshold = 0.50` y calcula Precision@3, MRR y Noise Rate. Después repite la evaluación con 200 estudiantes sintéticos, cada uno con un vacío principal y dos secundarios.
- **Comprobación sobre la API real.** Verifica que `GET /api/v1/recommendations` nunca entrega a la interfaz un material con relevancia inferior al 50 %.

**Por qué es importante.** Un recomendador que muestra contenido irrelevante hace perder confianza en el panel y puede desviar al estudiante de lo que de verdad necesita. Precision@3 mide si las tres tarjetas atacan el vacío principal, MRR mide si el recurso más útil aparece primero, y la tasa de ruido garantiza que nada por debajo del umbral llega al estudiante.

**Evidencias.**

![Filtro por umbral y Top-N](capturas-codigo/CP-IA-01_01_codigo_recomendador.png)
![Definición de las métricas](capturas-codigo/CP-IA-01_02_metricas.png)
![Vector del plan](capturas-codigo/CP-IA-01_03_prueba_vector_plan.png)
![200 estudiantes](capturas-codigo/CP-IA-01_04_prueba_200_estudiantes.png)
![Ejecución](capturas-codigo/CP-IA-01_05_ejecucion.png)
![Resultados](capturas-codigo/CP-IA-01_06_resultados.png)

**Resultado:** 12/12 aprobadas. Precision@3 = 1,00, MRR = 1,00 y Noise Rate = 0 %, con 3 tarjetas por estudiante.

**Limitaciones que deben declararse.**
- El catálogo (54 materiales, 3 por competencia) y los 200 estudiantes son **sintéticos**. Cada material tiene una competencia principal declarada, y esa es la etiqueta de relevancia. Que las métricas den 1,00 se explica porque los materiales del catálogo están bien separados por competencia. Con un catálogo real, donde los materiales mezclan temas, los valores serán menores. La evaluación debe repetirse con los materiales reales del curso.
- El criterio del plan dice «al menos 2 de las 3 recomendaciones (Precision@3 ≥ 0,80)». Para una sola consulta, 2 de 3 equivale a 0,67, por debajo de 0,80. Aquí se usa ≥ 0,80 como **media sobre los 200 estudiantes**. Conviene corregir esa redacción en el capítulo.

---

## 4. CP-IA-02 — Clasificador supervisado de riesgo: Random Forest frente a otros 4 modelos

**Qué hace la prueba.**
1. Genera un dataset sintético reproducible de 200 estudiantes (semilla 2026). Tiene 8 rasgos: clics, vistas de material, recursos distintos, permanencia media, reintentos de entrega y tres respuestas del diagnóstico. El 35 % de los estudiantes está etiquetado en riesgo.
2. Compara, con exactamente los mismos 25 pliegues (validación cruzada estratificada repetida 5×5), cinco modelos: **Random Forest** (el modelo del sistema), **Regresión Logística**, **SVM con kernel RBF**, **Gradient Boosting** y **K-Nearest Neighbors**. Todos son *pipelines*, así que el escalado se ajusta solo con el pliegue de entrenamiento y no hay fuga de datos.
3. Evalúa dos variantes:
   - **A, umbral fijo 0,5.**
   - **B, umbral ajustado priorizando el Recall.** En cada pliegue externo, el umbral se elige con una validación cruzada interna sobre los datos de entrenamiento (validación cruzada **anidada**): entre los umbrales con Recall ≥ 0,88 se toma el de mayor F1 macro. El pliegue de prueba nunca participa en la elección.
4. Comprueba el criterio del plan sobre Random Forest (Recall ≥ 0,88 y F1 macro ≥ 0,85) y aplica la regla de selección del mejor modelo: primero los que cumplen, luego mayor Recall y luego mayor F1.

**Por qué es importante.** En educación, un falso negativo (un estudiante en riesgo que el sistema no detecta) es más costoso que un falso positivo, por eso el Recall es la métrica prioritaria. Comparar varios modelos con los mismos pliegues permite justificar con datos qué algoritmo conviene usar, en lugar de asumir que Random Forest es el mejor.

**Evidencias.**

![Dataset sintético](capturas-codigo/CP-IA-02_01_dataset_sintetico.png)
![Modelos comparados](capturas-codigo/CP-IA-02_02_modelos.png)
![Ajuste del umbral](capturas-codigo/CP-IA-02_03_umbral_cv_anidada.png)
![Validación cruzada](capturas-codigo/CP-IA-02_04_comparacion.png)
![Prueba del criterio](capturas-codigo/CP-IA-02_05_prueba_criterio_rf.png)
![Ejecución con el fallo](capturas-codigo/CP-IA-02_06_ejecucion.png)
![Tabla comparativa](capturas-codigo/CP-IA-02_07_tabla_comparativa.png)

**Resultado: FALLIDO, 6/7.** Ningún modelo alcanza a la vez Recall ≥ 0,88 y F1 macro ≥ 0,85.

| Modelo | Recall (A, umbral 0,5) | F1 macro (A) | Recall (B, umbral ajustado) | F1 macro (B) | AUC |
|---|---|---|---|---|---|
| Random Forest | 0,800 | 0,790 | 0,877 | 0,767 | 0,897 |
| Regresión Logística | 0,831 | 0,797 | **0,889** | 0,785 | **0,914** |
| SVM (RBF) | 0,740 | **0,805** | 0,886 | 0,789 | 0,903 |
| Gradient Boosting | 0,686 | 0,766 | 0,880 | 0,713 | 0,866 |
| KNN | 0,774 | 0,787 | 0,860 | 0,767 | 0,896 |

**Interpretación.**
- **Bajar el umbral sube el Recall pero baja el F1 macro.** Random Forest pasa de un Recall de 0,800 a 0,877, pero su precisión cae a 0,63. Con este dataset, Recall ≥ 0,88 y F1 macro ≥ 0,85 no se pueden cumplir a la vez.
- **El techo lo pone el dataset.** El generador sintético incluye ruido en la relación entre conducta y riesgo. El AUC máximo (0,91) indica que ningún umbral separa las clases tan bien como exigen ambos criterios juntos.
- **Mejor modelo con la regla definida: Regresión Logística.** Es la única que supera Recall 0,88 con umbral ajustado, aunque tampoco alcanza el F1. Random Forest queda por detrás de Regresión Logística y SVM.
- **Los resultados no se alteraron para que la prueba pasara.** El generador y el umbral se fijaron antes de ver las cifras.

**Recomendaciones.**
1. Repetir la evaluación con datos reales anonimizados de los cursos.
2. Revisar si ambos criterios deben exigirse a la vez, o si el F1 macro debe ser ≥ 0,80 cuando el Recall es la prioridad.
3. Si con datos reales también gana la Regresión Logística, valorar cambiar el modelo del sistema. Es una línea de configuración: `RiskClassifierService("logistic_regression")`.

---

## 5. CP-INT-01 — Ingesta asíncrona de telemetría por lotes (RF-01, RF-08)

**Qué hace la prueba.**
- **Cliente (Jest).** Con la pestaña visible, simula un clic en un recurso y una permanencia de 3,5 s, y comprueba que al búfer local llegan, en orden, `CLICK`, luego `MATERIAL_VIEW` y luego `DWELL_TIME` con 3 500 ms, con el contrato que espera el backend. También verifica que una pestaña oculta no suma tiempo, que las estancias de menos de 2 s no se registran y que el *listener* es pasivo (no bloquea el hilo principal).
- **Servidor (PyTest).** Vacía el búfer contra `POST /api/v1/telemetry/event`, espera HTTP 200 y consulta `telemetria_logs` para confirmar la estructura JSONB vinculada al `id_hash`. Además envía un lote concurrente de 20 eventos, comprueba que se crea un único usuario, que el índice GIN responde a consultas de contención, que el correo nunca se persiste y que los eventos inválidos se rechazan con 422.

**Por qué es importante.** La telemetría es la materia prima de todo el sistema adaptativo, porque sin ella no hay inferencia de riesgo ni recomendaciones. La prueba asegura que no se pierden ni duplican eventos, que la captura no ralentiza Classroom y que lo que se guarda sigue siendo anónimo.

**Evidencias.**

![Cliente: búfer local](capturas-codigo/CP-INT-01_01_codigo_tracker_jest.png)
![Servidor: escenario del plan](capturas-codigo/CP-INT-01_02_prueba_escenario_plan.png)
![Lote concurrente](capturas-codigo/CP-INT-01_03_prueba_lote_concurrente.png)
![Ejecución PyTest](capturas-codigo/CP-INT-01_04_ejecucion_pytest.png)
![Ejecución Jest](capturas-codigo/CP-INT-01_05_ejecucion_jest.png)

**Resultado:** 9/9 aprobadas: 6 en el servidor y 3 en el cliente.

**Nota.** En la extensión, el búfer es la cola persistente del *service worker*, y la función `flushQueue` cumple el papel de `flushBuffer`. El vaciado envía los eventos uno por uno y en orden. El paso completo extensión → backend → PostgreSQL se verifica también en el navegador real (CP-SYS-01).

---

## 6. CP-INT-02 — Flujo de evaluación diagnóstica Cold-Start (RF-04)

**Qué hace la prueba.**
1. Un usuario nuevo genera su primer evento.
2. `GET /api/v1/profile/status` responde `cold_start_required: true`.
3. Se envían las 5 respuestas a `POST /api/v1/diagnostic` y la respuesta es **201 Created**.
4. La prueba confirma en `usuarios_anonimizados` que el perfil JSONB guardó las 5 respuestas y que la bandera cambió.
5. Comprueba que ya no se vuelve a pedir el diagnóstico.

También verifica que se exigen exactamente 5 respuestas, que reenviar el diagnóstico sobrescribe el perfil, que los correos escritos dentro de las respuestas se enmascaran y que las rutas antiguas siguen funcionando como alias.

En el navegador, la inyección del modal dentro del Shadow DOM y el paso al panel colapsado se ven en las capturas de CP-SYS-01 (pasos 2 y 3).

**Por qué es importante.** Sin el diagnóstico inicial, el recomendador no tiene con qué personalizar la ruta de un estudiante nuevo (el problema del *cold start*). La prueba asegura que se exige el diagnóstico una sola vez y que el panel se habilita en cuanto se completa.

**Evidencias.**

![Endpoints](capturas-codigo/CP-INT-02_01_codigo_endpoints.png)
![Flujo Cold-Start](capturas-codigo/CP-INT-02_02_prueba_flujo.png)
![Ejecución](capturas-codigo/CP-INT-02_03_ejecucion.png)
![Modal en el navegador](capturas-ui/sys01-02-modal-cold-start.png)
![Panel colapsado tras el diagnóstico](capturas-ui/sys01-03a-panel-colapsado-tras-diagnostico.png)

**Resultado:** 8/8 aprobadas.

---

## 7. CP-SYS-01 — Flujo completo de inferencia y actualización de recomendaciones

**Qué hace la prueba.** Playwright abre Chromium con la extensión real cargada y sirve una maqueta del DOM de Google Classroom en la URL `https://classroom.google.com/...`. Se usa una maqueta porque Classroom real exige inicio de sesión y bloquea la automatización; el *content script* se inyecta igual que en producción. Además, Playwright levanta el backend real. Las 7 pruebas del flujo, en serie:
1. Hay un único host con `shadowRoot` abierto, en posición fija, y el DOM nativo queda intacto.
2. La navegación llega a PostgreSQL y se abre el diagnóstico.
3. Se completan las 5 preguntas y el panel muestra Bloom y las tarjetas.
4. Se registran clics y permanencia de más de 2 s.
5. **Se navega por tres recursos. El lote llega a la base de datos y Random Forest infiere el riesgo. Al abrir el panel, el nivel de Bloom sube un nivel y las tarjetas cambian.**
6. «Ir al recurso» abre el material y registra el clic.
7. Tras reescribir el `<body>` y eliminar el host, el widget nunca se duplica ni se pierde.

**Por qué es importante.** Es la única prueba que recorre la cadena completa como la vive un estudiante: captura en el navegador, cola del *service worker*, FastAPI, PostgreSQL, inferencia, recomendador y renderizado. Demuestra que el panel se adapta solo a la actividad reciente, sin ninguna intervención manual.

**Evidencias.**

![Motor adaptativo](capturas-codigo/CP-SYS-01_01_codigo_motor_adaptativo.png)
![Prueba de los tres recursos](capturas-codigo/CP-SYS-01_02_prueba_tres_recursos.png)
![Prueba del diagnóstico en la UI](capturas-codigo/CP-SYS-01_03_prueba_cold_start_ui.png)
![Ejecución Playwright](capturas-codigo/CP-SYS-01_04_ejecucion.png)
![1. Host inyectado](capturas-ui/sys01-01-host-shadow-inyectado.png)
![3. Panel con Bloom y tarjetas](capturas-ui/sys01-03b-panel-con-bloom-y-tarjetas.png)
![5a. Navegación por tres recursos](capturas-ui/sys01-05a-navegacion-tres-recursos.png)
![5b. Panel actualizado](capturas-ui/sys01-05b-panel-actualizado-bloom-riesgo-tarjetas.png)
![7. Host reinyectado](capturas-ui/sys01-08-host-reinyectado-sin-duplicados.png)

**Resultado:** 7/7 aprobadas. Valores observados: Bloom pasó de **Recordar a Comprender**, el riesgo inferido fue **alto (p = 0,59)** y la ruta cambió de *refuerzo-remember* a *refuerzo-understand*. El rojo de la página en las capturas es el CSS hostil de la maqueta, puesto a propósito.

**Regla adaptativa probada.**
- El nivel base viene de la experiencia declarada en el diagnóstico.
- Se sube un nivel por cada 3 recursos distintos con permanencia de 2 s o más.
- Si el estudiante está en riesgo, recibe una ruta de refuerzo del nivel actual; si no, una ruta de avance al nivel siguiente.

---

## 8. CP-NF-01 — Latencia de entrega de recomendaciones (RNF-01)

**Qué hace la prueba.**
- **Cliente (Playwright, `performance.now()`).** Mide dentro de la página el tiempo desde el clic en «Abrir» hasta que las tarjetas nuevas están renderizadas en el Shadow DOM, más un *frame*. En ese intervalo ocurren el mensaje al *service worker*, el `GET /api/v1/recommendations` y el renderizado. Hace 20 mediciones tras 3 de calentamiento. El intervalo medido **contiene** al del plan (de la solicitud GET al renderizado), así que es una medición conservadora. Si la respuesta llega en modo de respaldo, cuenta como incumplimiento.
- **Servidor (PyTest, `perf_counter()`).** Hace 100 peticiones reales sobre TCP. Cada petición incluye la consulta del perfil y la telemetría, la inferencia de Random Forest, TF-IDF + coseno y la serialización. Además mide la ingesta de eventos y un ranking sobre 1 000 materiales.

**Por qué es importante.** Si el panel tarda, el estudiante lo percibe como una interrupción de Classroom. 200 ms es el umbral a partir del cual la respuesta deja de sentirse inmediata, y la extensión aplica ese mismo límite a sus peticiones de interfaz.

**Evidencias.**

![Prueba en el cliente](capturas-codigo/CP-NF-01_01_prueba_cliente.png)
![Prueba en el servidor](capturas-codigo/CP-NF-01_02_prueba_servidor.png)
![Ejecución](capturas-codigo/CP-NF-01_03_ejecucion.png)
![Tabla de latencias](capturas-codigo/CP-NF-01_04_resultados.png)
![Panel renderizado](capturas-ui/nf01-panel-renderizado.png)

**Resultado:** 4/4 aprobadas.

| Medición | Media | p95 | Máx. | Límite |
|---|---|---|---|---|
| Cliente: solicitud → renderizado en Shadow DOM | 34,57 ms | 37,80 ms | 85,50 ms | < 200 ms |
| Servidor: `GET /api/v1/recommendations` | 16,41 ms | 21,61 ms | 25,38 ms | < 200 ms |
| Servidor: `POST /api/v1/telemetry/event` | 6,25 ms | 7,75 ms | 9,16 ms | < 50 ms |
| Ranking Top-N, 1 000 materiales | 1,29 ms | 1,85 ms | 2,32 ms | < 150 ms |

**Condiciones de la medición.**
- Se midió en un Intel Core i5-1135G7 con 5,04 GB de RAM visibles para Windows.
- Una primera ejecución con un videojuego abierto (CPU al 100 %) se descartó y no se usa en este informe.

---

## 9. CP-NF-02 — Encapsulamiento visual e inmunidad de estilos (RNF-03)

**Qué hace la prueba.**
- **Jest y DOM Testing Library.** Comprueba que el widget se monta en `#hcai-host-root` con `attachShadow({ mode: 'open' })`, que sus nodos no son alcanzables desde `document` y que su hoja de estilos vive solo dentro del Shadow DOM. Con las **mismas clases** en la página y en el widget (`.bg-indigo-600`, `.w-12`), cada lado solo ve las suyas. El `<body>` y el `<head>` nativos quedan idénticos.
- **Navegador real (Playwright).** La maqueta aplica CSS hostil con `!important` (fondo rojo, Comic Sans y `position: static` sobre las mismas clases de Tailwind). El botón del widget conserva su color, su fuente y su posición fija, y el preflight de Tailwind no altera el `<h1>` de la página.

**Por qué es importante.** La extensión se inyecta en una página que no controlamos. Si los estilos de Classroom deformaran el panel, o los del panel deformaran Classroom, la herramienta perjudicaría la experiencia que pretende mejorar.

**Evidencias.**

![shadowRoot abierto](capturas-codigo/CP-NF-02_01_prueba_shadow_open.png)
![Sin colisión de clases](capturas-codigo/CP-NF-02_02_prueba_colision_clases.png)
![CSS hostil en el navegador](capturas-codigo/CP-NF-02_03_prueba_css_hostil_navegador.png)
![Ejecución Jest](capturas-codigo/CP-NF-02_04_ejecucion.png)
![Widget intacto bajo CSS hostil](capturas-ui/sys01-07-css-hostil-widget-intacto.png)

**Resultado:** 10/10 aprobadas, con 0 colisiones de clases.

**Corrección realizada.** En la ejecución anterior, la prueba de CSS hostil falló (`rgb(67, 56, 202)` en lugar de `rgb(79, 70, 229)`). No era un fallo de aislamiento: la prueba previa dejó el cursor sobre el botón y este quedó en estado `:hover`, que en Tailwind es indigo-700. La prueba ahora aparta el cursor y espera a que termine la transición antes de medir. La aserción sigue siendo la misma.

---

## 10. CP-UAT-01 — Usabilidad e inteligibilidad del panel (escala SUS)

**Qué hace la prueba.** Verifica el cálculo del puntaje SUS con vectores de referencia (mejor caso 100, peor caso 0, neutro 50), el rechazo de respuestas inválidas, que el umbral sea estricto (> 80) y la lectura del CSV. La prueba que evalúa a los participantes reales **se omite** mientras no exista `uat/sus_respuestas.csv`.

**Por qué es importante.** El SUS es el criterio de aceptación desde el punto de vista del estudiante. Que el cálculo esté verificado garantiza que, cuando se apliquen los cuestionarios, el puntaje que se reporte será correcto.

![Cálculo SUS](capturas-codigo/CP-UAT-01_01_calculo_sus.png)
![Ejecución](capturas-codigo/CP-UAT-01_02_ejecucion.png)

**Resultado:** cálculo verificado (11/11). **El criterio SUS > 80 está pendiente** de las respuestas reales; no se usan datos simulados.

---

## 11. Decisiones y desviaciones que deben declararse

| N.º | Plan | Implementación / ejecución | Tratamiento |
|---|---|---|---|
| 1 | `POST /api/v1/telemetry/event`, `POST /api/v1/diagnostic` (201), `GET /api/v1/profile/status` | Implementadas tal cual. Las rutas anteriores (`/telemetry/ingest`, `/telemetry/cold-start`, `/users/{hash}/status`) siguen activas como alias | Alineado |
| 2 | Inferencia de riesgo con Random Forest | Implementada en `app/services/risk_classifier_service.py`, **entrenada con datos sintéticos** | Repetir con datos reales |
| 3 | Recall ≥ 0,88 y F1 macro ≥ 0,85 | No se alcanzan con el dataset sintético, ni con el umbral ajustado mediante CV anidada | CP-IA-02 **Fallido** (§4) |
| 4 | Precision@3 ≥ 0,80, «2 de 3» | 2/3 = 0,67; se usa la media sobre 200 estudiantes | Corregir la redacción |
| 5 | Catálogo y vacíos cognitivos reales | Catálogo sintético de 54 materiales y 18 competencias | Repetir con el catálogo del curso |
| 6 | Abrir Google Classroom real | Requiere sesión y bloquea la automatización | Maqueta local interceptada con `context.route` |
| 7 | Python 3.11 en Docker, PostgreSQL v15 | Python 3.14.6 y PostgreSQL 18.4 locales | Sin dependencias de versión detectadas |
| 8 | Lote de eventos en una petición | Un evento por petición; el búfer es la cola del *service worker* | Lote = envío en orden (y concurrente en la prueba) |
| 9 | Pruebas de carga con 50 estudiantes simultáneos (Locust/k6) | **No ejecutadas** en esta sesión | Pendiente |

## 12. Cómo reproducir esta ejecución

Desde la raíz del proyecto, con el `.venv` activado y las credenciales de PostgreSQL **solo como variables de sesión**:

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://USUARIO:CLAVE@localhost:5432/elearning_telemetry_test"
$env:E2E_DATABASE_URL  = $env:TEST_DATABASE_URL
$env:SECRET_SALT       = "<sal de pruebas de al menos 32 caracteres>"

cd 01-backend;  python -m pytest -v -rs --junitxml=tests/reports/pytest-junit.xml
cd ..\02-extension-frontend;  npm run build;  npm run test:unit;  npm run test:e2e
cd ..
python 03-pruebas-capitulo-IV\herramientas\generar_capturas.py <carpeta_reportes> <carpeta_html>
node   03-pruebas-capitulo-IV\herramientas\capturar_html.mjs   <carpeta_html> <carpeta_png>
```
