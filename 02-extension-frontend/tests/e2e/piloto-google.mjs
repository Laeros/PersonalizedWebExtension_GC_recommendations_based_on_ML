/**
 * Verificación de la compilación del piloto (backend en Render + inicio de sesión con Google), sin iniciar sesión.
 *
 * Sirve la maqueta de Classroom en https://classroom.google.com (interceptada) y comprueba que:
 *  1. el panel pide el consentimiento y luego «Continuar con Google» (el backend respondió login_requerido);
 *  2. al pulsarlo, Google abre su pantalla de inicio de sesión y no un error de configuración del cliente OAuth.
 * Uso: node tests/e2e/piloto-google.mjs <carpeta para capturas>
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const salida = process.argv[2] ?? path.join(os.tmpdir(), 'piloto-google');
fs.mkdirSync(salida, { recursive: true });
const maqueta = fs.readFileSync(path.join(raiz, '..', '01-backend', 'demo', 'classroom', 'index.html'), 'utf8')
  .replaceAll('estudiante.demo@ejemplo.edu.pe', 'participante.prueba@ulasalle.edu.pe');
const perfil = fs.mkdtempSync(path.join(os.tmpdir(), 'ruta-piloto-'));
const dist = path.join(raiz, 'dist');
const contexto = await chromium.launchPersistentContext(perfil, {
  channel: 'chromium', headless: true, viewport: { width: 1280, height: 860 },
  args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`],
});
await contexto.route('https://classroom.google.com/**', (r) => r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: maqueta }));
const page = contexto.pages()[0] ?? (await contexto.newPage());
const panel = () => page.getByRole('region', { name: 'Ruta de aprendizaje' });
try {
  await page.goto('https://classroom.google.com/u/0/h');
  await page.getByRole('button', { name: 'Abrir ruta de aprendizaje' }).click({ timeout: 20_000 });
  await panel().getByText('Participación en el piloto').waitFor({ timeout: 20_000 });
  await panel().getByRole('checkbox').check();
  await panel().getByRole('button', { name: 'Aceptar y continuar' }).click();
  await panel().getByRole('button', { name: 'Continuar con Google' }).waitFor({ timeout: 90_000 });
  await page.screenshot({ path: path.join(salida, '01-continuar-con-google.png') });
  console.log('1. El backend en Render respondió y el panel pide iniciar sesión con Google.');

  const ventana = contexto.waitForEvent('page', { timeout: 30_000 });
  await panel().getByRole('button', { name: 'Continuar con Google' }).click();
  const google = await ventana;
  await google.waitForLoadState('domcontentloaded');
  await google.waitForTimeout(2500);
  const url = new URL(google.url());
  const texto = (await google.locator('body').innerText()).slice(0, 400).replace(/\s+/g, ' ');
  await google.screenshot({ path: path.join(salida, '02-ventana-de-google.png') });
  const error = /redirect_uri_mismatch|invalid_client|invalid_request|Error 400|Error 401|deleted_client/i.test(texto + url.href);
  console.log(`2. Ventana de Google: ${url.host}${url.pathname}`);
  console.log(error ? `   ERROR DE CONFIGURACIÓN: ${texto}` : '   Google muestra su pantalla de inicio de sesión (sin errores de configuración).');
} catch (e) {
  await page.screenshot({ path: path.join(salida, 'error.png') });
  console.error('FALLO:', e.message);
  process.exitCode = 1;
} finally {
  await contexto.close();
  fs.rmSync(perfil, { recursive: true, force: true });
}
