import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { defineConfig } from '@playwright/test';

const here = fileURLToPath(new URL('.', import.meta.url));
// Carpeta del backend (Módulo 1). Por defecto, hermana de esta carpeta.
const backendDir = process.env.HCAI_BACKEND_DIR ?? path.resolve(here, '../01-backend');
const databaseUrl =
  process.env.E2E_DATABASE_URL ?? 'postgresql+asyncpg://postgres:postgres@localhost:5432/elearning_telemetry_test';

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 120_000,
  retries: 0,
  workers: 1, // una sola instancia de Chromium con la extensión cargada
  reporter: [
    ['list'],
    ['junit', { outputFile: 'tests/reports/e2e-junit.xml' }],
    ['html', { outputFolder: 'tests/reports/playwright-html', open: 'never' }],
  ],
  use: { trace: 'retain-on-failure' },
  webServer: {
    // Módulo 1 real + endpoint de recomendaciones de prueba (tests/support/recommendation_app.py)
    command: 'python -m uvicorn tests.support.recommendation_app:app --port 8000',
    cwd: backendDir,
    url: 'http://localhost:8000/health',
    reuseExistingServer: true,
    timeout: 120_000, // el arranque entrena el clasificador de riesgo (scikit-learn)
    env: {
      DATABASE_URL: databaseUrl,
      SECRET_SALT: process.env.SECRET_SALT ?? 'salt-de-pruebas-0123456789-0123456789-abcdef',
      AUTO_CREATE_TABLES: 'true',
    },
  },
});
