# CLAUDE.md — Tesis HCAI e-Learning (extensión para Google Classroom)

Tesis de Ingeniería de Software (Universidad La Salle).  Es una extensión Chromium que se superpone a Google Classroom y guía al estudiante con una **ruta de aprendizaje por temas** generada a partir del sílabo de cada curso.

Toda la comunicación, el código (nombres, comentarios, docstrings) y los documentos van **en español**.

## Estructura

```
00-especificaciones/
  01..03-*.txt                       Especificaciones originales (backend Módulo 1, extensión, pruebas Cap. IV)
  04-rediseno-ruta-por-temas.md      Especificación vigente del rediseño (v4, 2026-11-15). Leer primero.
  Silabos/                           Sílabos reales: Cálculo I 2022-II (procedimental), Arquitectura de Software 2024-I (conceptual)
  Malla/malla-ingenieria-software-plan21.json   Malla transcrita: 73 cursos, 41 prerrequisitos confirmados, 3 electivos
  prototipo-ruta-por-temas/          Prototipo HTML del panel, construido con temas y preguntas reales de Gemini
01-backend/                          FastAPI + PostgreSQL (SQLAlchemy 2.0 async)
  app/services/silabo/               Pipeline del sílabo (contenido.py: pasos de cada tema, nivelación y retos)
  app/services/ruta_logica.py        Reglas de la ruta sin BD (estados, desbloqueo, nivel alcanzado, repaso) — umbrales provisionales
  app/services/ruta_service.py       Ruta por estudiante; app/services/silabo_service.py: semilla y PDF nuevo en segundo plano
  app/models/ruta.py                 silabos, contenido_ruta (JSONB por elemento), cursos_estudiante, progreso_tema, resultados_quiz, reportes_pregunta
  app/api/v1/endpoints/ruta.py, silabos.py   API /api/v1/ruta/* y /api/v1/silabos
  app/services/                      Módulo 1: telemetría, anonimización, recomendador TF-IDF, clasificador de riesgo (Random Forest)
  demo/                              Demo ejecutable: DEMO.md, iniciar_demo.ps1, semilla/ (contenido generado), classroom/ (maqueta)
  scripts/                           generar_contenido_demo.py (Gemini, reanudable) y cargar_semilla_demo.py
  tests/                             PyTest (CP-UNIT, CP-INT, CP-NF, CP-IA, CP-UAT, test_silabo_pipeline_determinista.py, test_ruta_logica.py)
02-extension-frontend/               Extensión MV3: React 18 + TS + Shadow DOM + Vite
  src/components/ruta/               Panel NUEVO (PanelRuta y sus pantallas); es el que monta content/index.ts
  src/components/HCAIOverlay.tsx...  Panel ANTERIOR: solo lo usan las pruebas ya ejecutadas del Capítulo IV
  tests/e2e/demo-recorrido.mjs       Recorrido del panel nuevo en Chromium (tests/e2e/classroom.spec.ts prueba el panel anterior)
03-pruebas-capitulo-IV/              Informe técnico de pruebas y reportes de ejecución
```

## Comandos

Desde `01-backend/` (Windows, venv en `01-backend/.venv`):

```bash
.venv/Scripts/python -m pytest tests/test_silabo_pipeline_determinista.py tests/test_ruta_logica.py tests/test_gemini_claves.py tests/test_google_auth.py tests/test_generacion_reanudable.py tests/test_repaso_adaptativo.py -q   # sin BD ni internet (SECRET_SALT de 32+ caracteres en el entorno)
powershell -ExecutionPolicy Bypass -File demo/iniciar_demo.ps1   # demo: PostgreSQL propio en :5433 + semilla + backend en :8000 (ver demo/DEMO.md)
.venv/Scripts/python -m pytest -q        # suite completa: necesita PostgreSQL (.env.test); sin BD se queda colgada
uvicorn app.main:app --reload            # necesita SECRET_SALT y DATABASE_URL (ver .env.example)
```

Prototipo (desde `01-backend/`, no llama a Gemini si existen los JSON en `datos/`):

```bash
PYTHONPATH=. .venv/Scripts/python ../00-especificaciones/prototipo-ruta-por-temas/construir.py
PYTHONPATH=. .venv/Scripts/python ../00-especificaciones/prototipo-ruta-por-temas/generar.py <pdf> <nombre>   # ~12 min por sílabo
```

Extensión (desde `02-extension-frontend/`): `npm run build`, `npm run typecheck`, `npm test`.

## Decisiones del rediseño (tomadas por el autor; no reabrir)

- **Uso autónomo.** No hay docente revisor: la IA se autocorrige (sección 5 de la especificación).
- **Cursos desde Classroom.** La extensión lee las tarjetas de cursos del DOM (sin API de Classroom ni Drive, para evitar OAuth y la verificación de Google). El estudiante marca los de su semestre actual.
- **Prerrequisitos aprobados.** Estar matriculado implica haber aprobado los prerrequisitos. No hay diagnóstico obligatorio; la **nivelación es opcional** y nunca bloquea los temas del curso.
- **El código de la malla** (p. ej. `3.2.4.21` Cálculo I, `3.5.1.21` Arquitectura) une Classroom, la malla y el sílabo.
- **Caché por sílabo**: clave `(institución, código, periodo)` + hash SHA-256 del texto normalizado. El costo escala con los sílabos distintos, no con los estudiantes.
- **Gemini, nivel gratuito**, con la clave del proyecto en `01-backend/.env` (`GEMINI_API_KEY`). Si se agota la cuota, el estudiante podrá usar su propia clave.
- **No hay un curso piloto único.** Cada participante registra sus cursos. El piloto será probablemente en 2027-I. Los participantes son **mayores de 18 años** (condición del nivel gratuito).
- **Sin etiqueta de riesgo visible.** Al cerrar un tema se muestra el nivel alcanzado frente al esperado. El Random Forest solo decide si el repaso aparece como recomendación principal.

## Pipeline del sílabo (`01-backend/app/services/silabo/`)

| Etapa | Módulo | Con IA |
|---|---|---|
| 0. Preparación: texto del PDF, retiro de nombre, correo y teléfono del docente, metadatos, hash, tipo procedimental/conceptual | `preparacion.py` | No |
| Emparejar nombre de Classroom con la malla (TF-IDF) | `malla.py` | No |
| Nivel de Bloom esperado por verbos del sílabo (si no hay verbo claro, lo propone Gemini) | `bloom.py` | No |
| 1. Borrador del grafo de temas (cada tema con cita literal del sílabo) | `generacion.py` | Sí |
| 2. Validación: citas literales, citas repetidas, unidades inventadas o sin temas, ciclos, formato de preguntas | `validacion.py` | No |
| 3. Verificación: SymPy (procedimental) o resolución a ciegas (conceptual) | `verificacion_sympy.py`, `generacion.py` | Parcial |
| 4–5. Crítica con rúbrica y reparación (máx. 2 rondas; solo se reenvían los ítems que fallaron; lo que sigue fallando se descarta) | `generacion.py` | Sí |
| Cliente Gemini con salida JSON estructurada y cadena de respaldo | `gemini.py` | — |

Modelos: generador `gemini-3.8-flash`, revisor `gemini-3.5-flash-lite`, respaldo `gemini-3.1-flash-lite`. La cadena del generador incluye `gemini-3.6-flash`, que es el que generó todo el 2026-11-15 porque 3.8 daba HTTP 503.

## Reglas que no se deben romper

- **Privacidad:** solo `texto_redactado` (sin datos del docente) sale hacia Gemini. **Nunca** se envían datos de estudiantes. No poner nombres de docentes en pruebas ni en documentos.
- **No mostrar ni pedir la clave de Gemini en el chat.** Se lee de `.env`, que está en `.gitignore`.
- Lo que no pasa la autocorrección **se descarta**: no relajar los validadores para que pase contenido.
- Las respuestas de los cursos procedimentales se verifican con SymPy, no se le pide a la IA que las resuelva. `analizar()` rechaza expresiones peligrosas porque vienen de la IA.

## Lecciones de la ejecución real (2026-11-15)

- Gemini es lento y se satura: cada sílabo tardó entre 11 y 12 minutos. Conviene ejecutar la generación en segundo plano.
- El PDF parte palabras con guion al final de línea ("Modelo-Vista-\nControlador"). `normalizar_para_comparar` ya las une.
- Al reparar, Gemini puede tomar una cita literal de **otro** tema; por eso existe la regla `cita_repetida`.
- Gemini omite campos opcionales: los campos que la verificación necesita deben ser obligatorios en el esquema. La posición de la respuesta correcta se mezcla con código.
- Normalizar la salida del modelo antes de verificar (p. ej. el lado del límite `"- "` con espacio).
- Los sílabos también traen errores: la Evidencia 4 de Cálculo I evalúa "Funciones de varias variables", una unidad que no existe.

## Estado actual

**Hecho**
- Módulo 1 (backend de telemetría y anonimización) y extensión actual, probados (ver `README.md` y `03-pruebas-capitulo-IV/`).
- Especificación del rediseño v4.
- Malla transcrita y validada (sin ciclos; todos los prerrequisitos apuntan a semestres anteriores).
- Pipeline del sílabo completo de punta a punta y probado con los dos sílabos reales: Arquitectura con 19 temas en 4 unidades y Cálculo I con 21 temas en 4 unidades. Las 5 preguntas de ejemplo de cada curso fueron aceptadas.
- Prototipo navegable del panel (`00-especificaciones/prototipo-ruta-por-temas/ruta-por-temas.html`) con las pantallas Mis cursos, Nivelación, Mi ruta, Tema, Comprobar y Cierre de tema.
- **Demo ejecutable (2026-12-01):** backend con persistencia y API de la ruta, panel nuevo en la extensión (Mis cursos desde las tarjetas de Classroom, Nivelación, Mi ruta, Tema, Comprobar, Practicar con pistas, Ya lo sé, Cierre, Demostrar, reportar pregunta) y maqueta local de Classroom. Contenido de los 40 temas, nivelación y retos generado con Gemini en `01-backend/demo/semilla/`. Probado con la extensión real en Chromium (`tests/e2e/demo-recorrido.mjs`).
- En Cálculo, las preguntas que no admiten operación exacta usan `operacion: "conceptual"` y se verifican a ciegas; las demás, con SymPy.
- **Cuota de Gemini (2026-12-09):** `gemini.py` rota las claves del proyecto (`GEMINI_API_KEY` + `GEMINI_API_KEYS` separadas por comas), distingue cuota agotada (`CuotaAgotada`) de clave rechazada (`ClaveInvalida`) y acepta la clave propia del estudiante con `con_clave`. Un sílabo sin cuota queda en estado `sin_cuota` con lo generado guardado (`datos.preparacion` guarda el texto ya redactado) y se reanuda con `POST /api/v1/silabos/{id}/reanudar` (cabecera `X-Gemini-Key` opcional, nunca se guarda). El panel ofrece la clave propia (`ClaveGemini.tsx`, guardada solo en `chrome.storage.local`) y rechaza un PDF de otro curso (`codigo_esperado`).

- **Preparación del piloto:** despliegue previsto en Render (backend, `render.yaml`) + Neon (PostgreSQL; `config.py` acepta su cadena tal cual). Identidad con **inicio de sesión con Google** (alcances `openid email`, no sensibles): la extensión obtiene un `id_token` con `chrome.identity.launchWebAuthFlow` y el backend lo verifica (`app/core/google_auth.py`: firma, `aud` = `GOOGLE_CLIENT_ID`, correo verificado, dominio en `DOMINIOS_PERMITIDOS`, nonce, y que coincida con la cuenta de Classroom). `POST /ruta/sesion` exige consentimiento (`piloto-v1`) en el primer uso y entrega un token por navegador (tabla `sesiones_extension`; consentimiento en `participantes`); el avance acompaña a la cuenta en cualquier computadora. Sin `GOOGLE_CLIENT_ID` y fuera de producción se acepta el correo de la maqueta (modo demo); en producción, nunca. Todos los endpoints con `id_hash` y los de sílabos exigen `X-Ruta-Token`. ID fijo de la extensión: `ebpakhpdbelkgefipjmfncijkgemngfe` (clave pública en `manifest.json`, privada en `05-piloto/secretos/`, fuera del repositorio). Consentimiento informado, encuesta SUS (`respuestas_sus`) y retiro con borrado en cascada están en el panel; sin consentimiento no se envía telemetría. Scripts: `generar_silabos.py`, `cargar_semilla.py`, `cerrar_sesiones.py`, `exportar_piloto.py`. Guías en `05-piloto/`. Sílabos 2025-II (VIII semestre) en `00-especificaciones/Silabos/2025-II/`, generados en `01-backend/piloto/semilla/`.
- **Prueba con Classroom real (2026-12-10):** inicio de sesión con Google y lectura de tarjetas funcionan. Classroom agrega «ING-X» al nombre: `malla.emparejar` solo cuenta palabras del vocabulario de la malla. Al arrancar, el backend retoma los sílabos que quedaron en `generando` (`reanudar_pendientes`) y, en Render, se pide `/vivo` a sí mismo cada 10 min mientras hay una generación (`mantener_despierto`), porque el plan gratuito se suspende a los 15 min sin tráfico y cortaba la generación.
- Gemini saturado (HTTP 503 en toda la cadena del revisor durante ~3 min) dejaba el sílabo en `error`: cada paso de la generación ahora espera 1, 3 y 10 min antes de rendirse (`_con_espera`); la cuota agotada no se reintenta.
- **Repaso adaptativo (2026-12-11, sección 7.1 de la especificación):** modelo del estudiante por concepto (`dominio_concepto`, actualizado en cada respuesta), material alternativo por concepto fallado generado en segundo plano con Gemini y en caché por sílabo (`contenido.repaso_concepto`, clave `repaso:<tema>:<huella>`, `silabo_service.asegurar_repasos`), preguntas no vistas, escalera de 3 escalones (otra explicación → práctica guiada → ir a la causa), repaso espaciado (1, 3, 7, 14 días), «Para repasar» en la ruta y «apoyo previo» en el tema. API: `GET /ruta/{id_hash}/{silabo_id}/repaso/{tema_id}`, `POST /ruta/repaso/cerrar`. Panel: `PantallaRepaso.tsx`. Generar el repaso necesita `datos.preparacion`: `scripts/completar_preparacion.py` la recupera de los PDF para los sílabos de semilla (ya aplicado en Neon) y `cargar_semilla` ya no la borra. Recorrido en Chromium: `tests/e2e/demo-repaso.mjs`.
- **Consumo (2026-12-13):** Neon avisó del 90 % de los 5 GB mensuales de transferencia de salida (la base pesa ~2 MB): el sondeo del estado cada 5 s descargaba el `datos` completo del sílabo (15-25 KB, sobre todo `preparacion`) y la ruta descargaba todo `contenido_ruta` del curso (~250 KB). Ahora `estado_silabo`, `emparejar`, `mis_cursos` y `_silabo` usan las expresiones `SQL_*` de `app/models/ruta.py` (conteos en PostgreSQL, `datos` sin `preparacion`), la ruta usa `_resumen_contenidos`, `_contenidos` carga solo las claves pedidas, `_actualizar` escribe con `||` sin leer, y el panel consulta cada 15 s. **No volver a cargar filas completas de `silabos` o `contenido_ruta` en endpoints frecuentes.** `gemini.Consumo`/`gemini.medir` registran los tokens de `usageMetadata`: cada elemento guarda `datos.consumo` y el sílabo `datos.consumo_estructura`; `exportar_piloto` los resume (`consumo_gemini*.csv`).
- Etapa 0 corregida con esos sílabos: apellidos compuestos «del X» y apellidos partidos en dos líneas se retiraban mal (el texto de Arquitectura que se envió a Gemini antes del 2026-12-09 incluía un fragmento del apellido del docente); «UNIDAD I II» por «III»; competencias previas mezcladas con la tabla de datos.
