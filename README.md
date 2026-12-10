# Tesis — Módulo Extensible e-Learning Inteligente para Google Classroom

Carpeta con todo lo desarrollado en esta conversación. Contiene el Módulo 1 (backend), la extensión Chromium (frontend), las pruebas del Capítulo IV y las especificaciones que dieron origen a cada entrega.

```
tesis-hcai-elearning/
├── 00-especificaciones/            Prompts/especificaciones originales (backend, frontend, pruebas)
├── 01-backend/                     Módulo 1: FastAPI + PostgreSQL (SQLAlchemy 2.0 async, JSONB + GIN)
│   ├── app/                        Código fuente (core, models, schemas, services, api)
│   ├── tests/                      PyTest: CP-UNIT-01/02, CP-INT-01/02, CP-NF-01, CP-UAT-01
│   ├── uat/                        Cálculo de la escala SUS + plantilla CSV
│   └── requirements*.txt, .env.example, .env.test.example
├── 02-extension-frontend/          Extensión MV3: React 18 + TS + Shadow DOM + Tailwind v3 + Vite
│   ├── src/                        Content script, service worker, componentes, servicios
│   ├── tests/                      Jest (CP-NF-02) y Playwright (CP-SYS-01)
│   └── dist/                       Build ya compilado (cargable en chrome://extensions)
└── 03-pruebas-capitulo-IV/
    ├── informe-tecnico-de-pruebas.md   Informe del Capítulo IV con resultados reales
    └── reportes-ejecucion/             pytest-junit.xml, latency_results.json, jest-results.json
```

## Ejecución rápida

**Backend** (Python 3.11+, PostgreSQL):
```bash
cd 01-backend
pip install -r requirements.txt
cp .env.example .env            # completar SECRET_SALT (>= 32 caracteres) y DATABASE_URL
uvicorn app.main:app --reload
```

**Extensión** (Node 20+):
```bash
cd 02-extension-frontend
npm install
npm run build                   # genera dist/; cargarla en chrome://extensions (modo desarrollador)
```

**Pruebas:** ver la sección 3 de `03-pruebas-capitulo-IV/informe-tecnico-de-pruebas.md`. Usa una base de datos de pruebas dedicada y vacía: las pruebas borran y recrean las tablas.

## Estado (resumen honesto)

| Elemento | Estado |
|---|---|
| Backend Módulo 1 | Implementado y probado contra PostgreSQL real |
| Extensión | Compila, build correcto, probada en jsdom y service worker contra el backend real; **no probada en Chrome real ni sobre Classroom real** |
| PyTest (45) y Jest (9) | Aprobadas en el entorno de generación |
| CP-SYS-01 (Playwright) | Escrita y compilada, **sin ejecutar** (no hubo Chromium) |
| CP-UAT-01 (SUS) | Cálculo verificado; **criterio > 80 pendiente de respuestas reales** |
| Latencias | Medidas en un entorno de 1 núcleo con catálogo de 12 materiales; repetir en el hardware del RNF-04 |

## Pendientes que debes decidir

1. **Rutas y códigos de estado**: el SAD y el plan de pruebas usan `/api/v1/telemetry/event` (202) y `/api/v1/diagnostic` (201); el código usa `/api/v1/telemetry/ingest` y `/api/v1/telemetry/cold-start` (ambos 200). Hay que alinear código o documentos.
2. **Recomendaciones**: el Módulo 1 no tiene `GET /api/v1/recommendations/{id_hash}`. `app/services/recommender_service.py` y `tests/support/recommendation_app.py` son implementaciones mínimas de prueba; reemplázalas por tu recomendador real (TF-IDF + coseno).
3. **Selectores de Google Classroom**: están centralizados en `02-extension-frontend/src/content/domObserver.ts` (`SELECTORS`, `parseClassroomUrl`); validarlos con Classroom real.
4. **Producción**: si cambia la URL del backend, actualizar `VITE_API_BASE_URL` y `host_permissions` en `manifest.json`.
5. **SUS**: aplicar el cuestionario a estudiantes reales y llenar `01-backend/uat/sus_respuestas.csv`.
6. Confirmar la numeración RF/RNF contra tu matriz oficial.

## Nota sobre los diagramas y documentos previos

Esta carpeta solo incluye lo producido en esta conversación. Los diagramas (C4, ER, secuencia, clases, estados, actividades), el SAD y los casos de uso se trabajaron en otras conversaciones y no están aquí.
