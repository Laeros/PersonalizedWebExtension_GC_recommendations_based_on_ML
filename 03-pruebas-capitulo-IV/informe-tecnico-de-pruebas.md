# Informe técnico de pruebas — Capítulo IV

**Módulo Extensible e-Learning Inteligente para Google Classroom**

Este informe documenta el plan de pruebas ejecutable del Módulo 1 (backend FastAPI + PostgreSQL) y del módulo cliente (extensión Chromium Manifest V3). El código completo de cada prueba está en los archivos indicados en cada caso; aquí se justifica cada prueba, se muestran sus verificaciones clave y se reportan los resultados **realmente obtenidos**.

## 1. Resumen de resultados

| Caso | Requisito | Herramienta | Archivo | Resultado |
|---|---|---|---|---|
| CP-UNIT-01 Anonymizer | RF-09 | PyTest | `01-backend/tests/test_cp_unit_01_anonymizer.py` | 11/11 aprobadas |
| CP-UNIT-02 Similitud de coseno | RF-06 | PyTest + NumPy/SciPy | `tests/test_cp_unit_02_cosine_recommender.py` | 9/9 aprobadas |
| CP-INT-01 Ingesta por lotes | RF-01, RF-08 | PyTest-Asyncio + HTTPX + SQLAlchemy | `tests/test_cp_int_01_telemetry_ingest.py` | 4/4 aprobadas |
| CP-INT-02 Cold-Start | RF-04 | PyTest-Asyncio + HTTPX | `tests/test_cp_int_02_cold_start.py` | 7/7 aprobadas |
| CP-SYS-01 E2E | RF-01, RF-03, RF-04, RF-05 | Playwright (TypeScript) | `02-extension-frontend/tests/e2e/classroom.spec.ts` | **Escrita y compilada; NO ejecutada** (ver §10) |
| CP-NF-01 Latencia | RNF-01 | PyTest + `time.perf_counter()` | `tests/test_cp_nf_01_latency.py` | 3/3 aprobadas |
| CP-NF-02 Encapsulamiento CSS | RNF-03 | Jest + DOM Testing Library | `tests/unit/shadow-isolation.test.tsx` | 9/9 aprobadas |
| CP-UAT-01 Escala SUS | UAT | Python | `uat/sus_scoring.py` + `tests/test_cp_uat_01_sus.py` | Cálculo 11/11 aprobadas; **criterio > 80 pendiente de datos reales** |

Totales verificados en el entorno de generación: **45 pruebas PyTest aprobadas, 1 omitida a propósito** (la que evalúa las respuestas SUS reales) y **9 pruebas Jest aprobadas**, con 0 fallos.

Para comprobar que las pruebas pueden fallar se aplicaron tres mutaciones al código (umbral `>=` cambiado a `>`, anonimizador sin `lower()`, payload sin enmascarar correos) y dos a la extensión (shadowRoot `closed`, modal sin `stopPropagation`). Cada una fue detectada por las pruebas correspondientes.

## 2. Entorno de ejecución

- Entorno de generación: Linux x86_64, 1 núcleo, Python 3.12, Node 22, PostgreSQL 16 (el proyecto apunta a la v15; no se usan funciones exclusivas de la 16).
- El hardware objetivo del RNF-04 (i5 / 8 GB) **no** es el del entorno de generación: las latencias de la §8 deben repetirse en la máquina del equipo y registrarse en el capítulo.
- Los reportes de esta ejecución están en `reportes-ejecucion/` (`pytest-junit.xml`, `latency_results.json`, `jest-results.json`).

## 3. Cómo ejecutar las pruebas

Carpetas de esta entrega: `01-backend/` y `02-extension-frontend/` (hermanas; el E2E localiza el backend en `../01-backend`; si están en otra ruta, define `HCAI_BACKEND_DIR`).

**Requisitos:** Python 3.11+, Node 20+, PostgreSQL con una base de datos de pruebas **dedicada y vacía**. `pytest` ejecuta `drop_all/create_all` sobre ella: nunca la apuntes a tu base de desarrollo.

**Backend (PowerShell en Windows):**

```powershell
cd 01-backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-test.txt
psql -U postgres -c "CREATE DATABASE elearning_telemetry_test;"
$env:TEST_DATABASE_URL = "postgresql+asyncpg://postgres:TU_CLAVE@localhost:5432/elearning_telemetry_test"
$env:SECRET_SALT = "salt-de-pruebas-0123456789-0123456789-abcdef"
python -m pytest -v --junitxml=tests/reports/pytest-junit.xml
```

En Linux/macOS: `source .venv/bin/activate` y `export` en lugar de `$env:`.

**Extensión (Jest y Playwright):**

```powershell
cd ..\02-extension-frontend
npm install
npm run build                 # genera dist/ (necesario para el E2E)
npm run test:unit             # Jest: CP-NF-02
npx playwright install chromium
$env:E2E_DATABASE_URL = "postgresql+asyncpg://postgres:TU_CLAVE@localhost:5432/elearning_telemetry_test"
npm run test:e2e              # Playwright: CP-SYS-01 (levanta el backend solo)
```

El E2E arranca `python -m uvicorn`, por lo que debes ejecutarlo en la misma terminal donde activaste el entorno virtual del backend.

**SUS:** copia `uat/sus_respuestas_plantilla.csv` a `uat/sus_respuestas.csv`, llénalo con las respuestas reales y ejecuta `python -m uat.sus_scoring uat/sus_respuestas.csv`.

## 4. CP-UNIT-01 — Verificación de AnonymizerService (RF-09)

**Explicación técnica.** Componente: `app/core/security.py::AnonymizerService`. Justificación: la privacidad por diseño (FERPA/GDPR) depende de que ningún identificador institucional llegue en bruto a la base de datos. Precondición: servicio construido con una sal conocida. Resultado esperado: hash hexadecimal de 64 caracteres, determinista, dependiente de la sal, no invertible en la práctica y sin colisiones.

**Observación de diseño.** El plan habla de «SHA-256 + Salt». La implementación usa **HMAC-SHA256** con `SECRET_SALT` como clave, que es la forma criptográficamente correcta de mezclar un secreto con SHA-256. La prueba compara contra `hmac.new(...)` calculado de forma independiente.

**Verificaciones clave:**

```python
expected = hmac.new(SALT.encode(), b"ana.perez@lasalle.edu.pe", hashlib.sha256).hexdigest()
assert digest == expected and len(digest) == 64
assert service.hash_user_id(raw) != hashlib.sha256(raw.encode()).hexdigest()   # la sal interviene
assert len({service.hash_user_id(f"u{i:06d}@lasalle.edu.pe") for i in range(100_000)}) == 100_000
```

- Normalización: `lowercase + strip` produce siempre el mismo hash.
- Irreversibilidad práctica: un ataque de diccionario con SHA-256 plano o con sal incorrecta no recupera el identificador.
- Efecto avalancha: cambiar un carácter altera en promedio entre 45 % y 55 % de los bits.
- Entradas vacías, en blanco o no textuales lanzan `InvalidUserIdentifierError`.

**Resultado:** 11/11 aprobadas. La «irreversibilidad» se verifica de forma práctica; la propiedad teórica la aporta HMAC-SHA256 y no se demuestra con una prueba.

## 5. CP-UNIT-02 — Similitud de coseno para rutas adaptativas (RF-06)

**Explicación técnica.** Componente: `app/services/recommender_service.py` (TF-IDF con scikit-learn, coseno con SciPy, umbral `minScoreThreshold = 0.5`, Top-N). Precondición: catálogo sintético de 12 materiales (`tests/support/catalog.py`) y un vector de vacíos cognitivos expresado como `{término: severidad}`. Resultado esperado: solo se devuelven materiales con puntaje ≥ 0.5, ordenados de mayor a menor y limitados a N.

**Advertencia importante.** Este servicio **no existía** en el Módulo 1; se añadió como implementación mínima para poder ejecutar el caso. Si tu `CosineSimilarityRecommender` final difiere, adapta las importaciones; las aserciones siguen siendo válidas.

```python
reference = np.array([np.dot(v, row) / (np.linalg.norm(v) * np.linalg.norm(row)) for row in dense])
assert np.allclose(cosine_similarities(v, recommender.matrix), reference, atol=1e-12)
assert all(r.score >= MIN_SCORE_THRESHOLD for r in result)
assert [r.score for r in result] == sorted((r.score for r in result), reverse=True)
```

- Valores conocidos: idénticos = 1, ortogonales = 0, 45° = √2/2, invariante a la magnitud, vector nulo = 0 sin NaN.
- El filtrado es inclusivo en el umbral (score == umbral se conserva).
- Desempates deterministas por `material_id`.
- Términos desconocidos se ignoran y un resultado vacío es válido.

**Resultado:** 9/9 aprobadas.

## 6. CP-INT-01 — Ingesta asíncrona de telemetría por lotes (RF-01, RF-08)

**Explicación técnica.** Componentes: `POST /api/v1/telemetry/ingest`, `TelemetryService` y la tabla `telemetria_logs` (JSONB con índice GIN). Precondición: usuario inexistente. Ejecución: lote de 20 eventos (10 `CLICK`, 6 `DWELL_TIME`, 4 `MATERIAL_VIEW`) enviados de forma concurrente con `asyncio.gather`. Resultado esperado: 20 respuestas HTTP 200, un único usuario creado pese a la concurrencia y 20 filas con el payload íntegro.

```python
responses = await asyncio.gather(*(client.post(ingest_path, json=e) for e in batch))
assert all(r.status_code == 200 for r in responses)
assert len(rows) == 20 and len(users) == 1
assert [d["ms"] for d in dwell] == [2500, 3500, 4500, 5500, 6500, 7500]
assert contained[0]["n"] == 6          # payload_json @> '{"material_type": "ASSIGNMENT"}'
```

- El índice `ix_telemetria_logs_payload_gin` existe con `jsonb_path_ops` y el planificador lo usa en consultas de contención (se desactiva `seqscan` para demostrarlo con pocas filas).
- El correo en bruto no aparece en ninguna tabla y los correos incrustados en el payload se enmascaran como `[REDACTED_EMAIL]`.
- Eventos inválidos (payload vacío, campo obligatorio ausente, tipo desconocido, correo mal formado) devuelven 422 sin persistir nada y sin reflejar el identificador; un identificador en blanco devuelve 400.

**Resultado:** 4/4 aprobadas. Ver desviaciones 1 y 3 en la §12: el backend recibe un evento por petición; el «lote» es un envío concurrente.

## 7. CP-INT-02 — Flujo de evaluación diagnóstica Cold-Start (RF-04)

**Explicación técnica.** Componentes: `POST /api/v1/telemetry/cold-start` y la tabla `usuarios_anonimizados` (`perfil_coldstart` JSONB, `is_coldstart_completed`). Flujo: ingesta del usuario nuevo (`cold_start_required: true`) → envío de las 5 respuestas → perfil actualizado → la bandera pasa a `false`.

```python
assert first.json()["cold_start_required"] is True
assert response.status_code == 200 and body["cold_start_required"] is False
assert row["is_coldstart_completed"] is True and row["perfil_coldstart"] == ANSWERS
assert (await client.post(ingest_path, json=event)).json()["cold_start_required"] is False
```

- Un usuario no registrado que envía el diagnóstico queda creado con su perfil (upsert atómico).
- Se exigen exactamente 5 respuestas: 4, 6 o ninguna devuelven 422 sin crear usuario.
- Reenviar el diagnóstico sobrescribe el perfil; los correos dentro de las respuestas se enmascaran.
- `GET /api/v1/users/{id_hash}/status` de un hash desconocido devuelve `registered: false` y `cold_start_required: true`; un hash con formato inválido devuelve 422.

**Resultado:** 7/7 aprobadas. El código de estado real es **200**, no 201 (ver desviación 2).

## 8. CP-NF-01 — Latencia de entrega de recomendaciones < 200 ms (RNF-01)

**Explicación técnica.** Se levanta un `uvicorn` real en un puerto libre y se miden 100 solicitudes secuenciales (tras 10 de calentamiento) con `time.perf_counter()` desde un cliente HTTPX sobre TCP en loopback. Cada medición incluye consulta del perfil en PostgreSQL, TF-IDF/coseno, serialización y red local. El criterio se evalúa sobre el **percentil 95**.

```python
started = time.perf_counter()
response = http.get(f"/api/v1/recommendations/{id_hash}", params={"course_id": "c1"})
samples.append((time.perf_counter() - started) * 1000)
assert stats["p95_ms"] < 200.0
```

**Resultados medidos (entorno de generación, 1 núcleo):**

| Medición | Media | p50 | p95 | p99 | Máx. | Límite |
|---|---|---|---|---|---|---|
| Recomendaciones HTTP E2E | 2,58 ms | 2,51 ms | 3,12 ms | 3,34 ms | 6,13 ms | p95 < 200 ms |
| Ingesta de telemetría HTTP | 4,08 ms | 4,03 ms | 4,66 ms | 5,08 ms | 5,60 ms | p95 < 50 ms |
| Ranking Top-N, 1 000 materiales | 1,19 ms | 1,18 ms | 1,37 ms | 1,46 ms | 1,57 ms | p95 < 150 ms |

**Limitaciones que debes declarar en la tesis:**

- El endpoint de recomendaciones usado es el de prueba (`tests/support/recommendation_app.py`), con un catálogo de 12 materiales: el Módulo 1 aún no lo implementa. Con tu catálogo real y tu modelo la cifra será distinta.
- Es latencia del API sobre loopback. No incluye el tiempo del service worker ni el renderizado de la tarjeta en el navegador; el E2E de Playwright imprime el tiempo extremo a extremo de la UI como dato informativo.
- Repite la medición en el hardware del RNF-04 (i5 / 8 GB).

**Resultado:** 3/3 aprobadas con amplio margen, sujeto a las limitaciones anteriores.

## 9. CP-NF-02 — Encapsulamiento visual e inmunidad de estilos (RNF-03)

**Explicación técnica.** Componentes: `ShadowContainer` (`withShadowContainer`), `HCAIOverlay` y `ColdStartModal`. Entorno: Jest + jsdom + DOM Testing Library; la hoja de estilos que se prueba es la **real** (Tailwind v3 compilado en la prueba). Precondición: página nativa con una hoja que reutiliza las mismas clases utilitarias del widget (`.bg-indigo-600`, `.w-12`).

```tsx
expect(app.host.shadowRoot?.mode).toBe('open');
expect(document.querySelector('[aria-label="Abrir asistente HCAI"]')).toBeNull();
expect(document.querySelectorAll('.bg-indigo-600')).toHaveLength(1);   // solo el botón nativo
expect(app.shadowRoot.querySelectorAll('.bg-indigo-600')).toHaveLength(1); // solo el del widget
expect(document.body.innerHTML).toBe(bodyBefore);
```

- `shadowRoot` en modo `open`, host único con `position: fixed !important` y `z-index: 999999`.
- Los nodos del widget no son alcanzables desde `document`; las hojas del documento no reciben estilos del widget (`--tw-`) y el `<body>` y `<head>` nativos quedan idénticos.
- Montar dos veces no duplica el host; si la SPA lo elimina, `ensureAttached()` lo restituye con su contenido.
- Las teclas pulsadas dentro del modal no llegan a los atajos de Classroom.
- Fuera de un curso el widget no se muestra.

**Limitación.** jsdom no implementa la cascada entre árboles de sombra, así que aquí se prueba el aislamiento **estructural**. La inmunidad visual frente a CSS hostil (colores, fuentes y clases con `!important`) se verifica en el navegador real con CP-SYS-01.

**Resultado:** 9/9 aprobadas.

## 10. CP-SYS-01 — Flujo E2E de inyección, telemetría y tarjetas

**Explicación técnica.** Playwright abre Chromium con la extensión cargada (`--load-extension=dist`), sirve la URL `https://classroom.google.com/*` con una maqueta local interceptada con `context.route` y arranca el backend real. Google Classroom real exige inicio de sesión y bloquea la automatización, por eso se usa la maqueta (`fixtures/classroom-course.html`), que además contiene CSS hostil. El content script se inyecta igual que en producción.

Secuencia de pruebas, en serie:

1. Un único `#hcai-host-root`, `shadowRoot` abierto, `position: fixed`, `z-index: 999999` y DOM nativo sin hijos añadidos.
2. El evento de navegación llega a PostgreSQL y se abre el modal (usuario nuevo).
3. Se responden las 5 preguntas, el diagnóstico queda registrado y el panel muestra la barra de Bloom y las tarjetas.
4. Clic en una tarea y permanencia mayor a 2 s: se registran `CLICK`, `MATERIAL_VIEW` y `DWELL_TIME` con duración entre 2 000 y 30 000 ms.
5. «Ir al recurso» abre el material y registra un `CLICK` de recomendación.
6. CSS hostil: el botón del widget conserva `rgb(79, 70, 229)`, no hereda la fuente ni `position: static`; el `<h1>` nativo conserva `32px` (el preflight de Tailwind no se filtra a la página).
7. Reescritura del `<body>`, varias navegaciones y eliminación del host: nunca hay duplicados ni pérdida del widget.

```ts
await expect(page.locator('#hcai-host-root')).toHaveCount(1);
await expect(page.getByRole('dialog')).toBeVisible();
await expect.poll(async () => (await backendEvents()).dwell_time_ms.length).toBeGreaterThan(before.dwell_time_ms.length);
expect(widget.background).toBe('rgb(79, 70, 229)');
```

**Estado de ejecución: NO ejecutada en el entorno de generación.** No fue posible descargar Chromium de Playwright (red restringida). Lo que sí se comprobó:

- El archivo `.spec.ts` y `playwright.config.ts` compilan con `tsc` sin errores.
- La maqueta se ejecutó en jsdom con el bundle real de la extensión: detectó el correo, registró `CLICK`, `MATERIAL_VIEW`, `DWELL_TIME` (2 699 ms) y no duplicó el host. En esa verificación apareció un error de la propia maqueta (se esperaban 2 hijos en `<body>` y son 3 por el `<script>`), ya corregido.
- El service worker se probó contra el backend real (ingesta, identidad, cold-start, recuperación tras caída).

Hasta que se ejecute con `npm run test:e2e`, este caso debe figurar como **pendiente de ejecución**, no como aprobado.

## 11. CP-UAT-01 — Usabilidad HCAI con la escala SUS

**Metodología.** Aplicar el cuestionario SUS de 10 ítems a estudiantes reales que hayan usado el panel HCAI.

1. Participantes: idealmente 8 a 12 estudiantes de la población objetivo (mínimo 5), con consentimiento informado e identificadores anónimos (P01, P02…).
2. Tareas guiadas previas (sugeridas): abrir el panel, completar el diagnóstico inicial, interpretar el nivel de Bloom y abrir un recurso recomendado.
3. Aplicar el cuestionario justo después de las tareas, sin discutir las respuestas. Escala de 1 (totalmente en desacuerdo) a 5 (totalmente de acuerdo).

Ítems (versión en español):

1. Creo que me gustaría usar este sistema con frecuencia.
2. Encontré el sistema innecesariamente complejo.
3. Pensé que el sistema era fácil de usar.
4. Creo que necesitaría el apoyo de un técnico para poder usar este sistema.
5. Encontré que las diversas funciones del sistema estaban bien integradas.
6. Pensé que había demasiada inconsistencia en este sistema.
7. Imagino que la mayoría de las personas aprenderían a usar este sistema muy rápidamente.
8. Encontré el sistema muy incómodo de usar.
9. Me sentí muy seguro/a usando el sistema.
10. Necesité aprender muchas cosas antes de poder usar el sistema.

**Cálculo.** Ítems impares: `respuesta − 1`. Ítems pares: `5 − respuesta`. Se suma y se multiplica por 2,5, con un rango de 0 a 100 por participante. El puntaje del sistema es la media de los participantes. Criterio de aceptación: **media > 80** (estricto: 80,0 exacto no aprueba). Como referencia, el promedio histórico de la escala es 68 y un valor alrededor de 80 corresponde a una valoración alta.

```python
odd = sum(r - 1 for r in responses[0::2])    # ítems 1,3,5,7,9
even = sum(5 - r for r in responses[1::2])   # ítems 2,4,6,8,10
return (odd + even) * 2.5
```

**Verificación.** El script (`python -m uat.sus_scoring uat/sus_respuestas.csv`) imprime el puntaje por participante, media, desviación estándar, intervalo de confianza al 95 % y el veredicto, con código de salida 0 o 1. Las pruebas comprueban vectores de referencia (mejor caso 100, peor caso 0, neutro 50, caso manual 90), el rechazo de respuestas inválidas, el umbral estricto, el IC y la lectura del CSV.

**Resultado:** el cálculo está verificado (11/11). **El criterio SUS > 80 no puede declararse cumplido ni incumplido** hasta contar con respuestas reales: la prueba `test_sus_real_participants_meet_acceptance_criterion` se omite mientras no exista `uat/sus_respuestas.csv`. No se incluyen datos simulados como resultado.

## 12. Desviaciones respecto al plan de pruebas

| N.º | Plan / documentos de diseño | Implementación actual | Tratamiento |
|---|---|---|---|
| 1 | `POST /api/v1/telemetry/event` (el SAD indica 202 Accepted) | `POST /api/v1/telemetry/ingest` devuelve 200 OK | Las pruebas usan la ruta real; se puede cambiar con `TELEMETRY_INGEST_PATH` |
| 2 | `POST /api/v1/diagnostic` devuelve 201 Created | `POST /api/v1/telemetry/cold-start` devuelve 200 | Se prueba la ruta real; se puede cambiar con `COLD_START_PATH` |
| 3 | Lote de eventos en una petición | Un evento por petición | El lote se simula con 20 peticiones concurrentes |
| 4 | `GET /api/v1/recommendations/{user_hash}` | No existe en el Módulo 1 | Endpoint y recomendador de prueba en `tests/support/` y `app/services/recommender_service.py` |
| 5 | SHA-256 + Salt | HMAC-SHA256 con `SECRET_SALT` | Se verifica contra HMAC independiente |
| 6 | Abrir Google Classroom real | Requiere sesión y bloquea automatización | Maqueta local interceptada con `context.route` |

Las desviaciones 1 y 2 conviene resolverlas **en un solo lugar**: o se ajusta el backend (alias de ruta y códigos de estado) o se ajustan el SAD y este capítulo. Hoy los documentos de diseño y el código no coinciden.

## 13. Trazabilidad requisito–prueba

| Requisito | Casos |
|---|---|
| RF-01 Captura de telemetría | CP-INT-01, CP-SYS-01 |
| RF-03 Inyección del panel | CP-SYS-01, CP-NF-02 |
| RF-04 Cold-Start | CP-INT-02, CP-SYS-01 |
| RF-05 Tarjetas adaptativas | CP-SYS-01 |
| RF-06 Rutas adaptativas | CP-UNIT-02 |
| RF-08 Persistencia heterogénea | CP-INT-01 |
| RF-09 Anonimización | CP-UNIT-01, CP-INT-01 |
| RNF-01 Latencia < 200 ms | CP-NF-01 |
| RNF-03 No interferencia / aislamiento CSS | CP-NF-02, CP-SYS-01 |
| Usabilidad HCAI | CP-UAT-01 |

La numeración RF/RNF sigue la de tus casos de uso; confírmala contra tu matriz oficial antes de entregar.
