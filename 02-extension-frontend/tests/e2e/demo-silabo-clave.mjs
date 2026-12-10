/**
 * Recorrido: agregar un sílabo desde el panel, pausa por falta de cuota y reanudación con la clave del estudiante.
 *
 * Preparación (la hace quien ejecuta la prueba):
 *  - Backend del demo encendido con una clave de proyecto que no sirve, para simular que el proyecto ya no puede
 *    generar (por ejemplo, GEMINI_API_KEY=AIzaFALSA... antes de demo/iniciar_demo.ps1).
 *  - El sílabo de Cálculo I quitado de la base del demo, para que haya que subirlo.
 * La clave del estudiante se lee de 01-backend/.env (GEMINI_API_KEY) y nunca se imprime.
 *
 * Uso: node tests/e2e/demo-silabo-clave.mjs <carpeta para capturas>
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const proyecto = path.resolve(raiz, '..');
const salida = process.argv[2] ?? path.join(os.tmpdir(), 'demo-silabo-clave');
fs.mkdirSync(salida, { recursive: true });
const env = fs.readFileSync(path.join(proyecto, '01-backend', '.env'), 'utf8');
const claveEstudiante = /^\s*GEMINI_API_KEY\s*=\s*(.+)$/m.exec(env)?.[1].trim().replace(/^["']|["']$/g, '');
if (!claveEstudiante) throw new Error('No hay GEMINI_API_KEY en 01-backend/.env');
const silabos = path.join(proyecto, '00-especificaciones', 'Silabos');

const perfil = fs.mkdtempSync(path.join(os.tmpdir(), 'ruta-clave-'));
const contexto = await chromium.launchPersistentContext(perfil, {
  channel: 'chromium',
  headless: true,
  viewport: { width: 1280, height: 900 },
  args: [`--disable-extensions-except=${path.join(raiz, 'dist')}`, `--load-extension=${path.join(raiz, 'dist')}`],
});
const page = contexto.pages()[0] ?? (await contexto.newPage());
const errores = [];
page.on('pageerror', (e) => errores.push(e.message));
const panel = () => page.getByRole('region', { name: 'Ruta de aprendizaje' });
let n = 0;
const foto = async (nombre) => {
  n += 1;
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(salida, `${String(n).padStart(2, '0')}-${nombre}.png`) });
  console.log('captura', nombre);
};

try {
  await page.goto('http://localhost:8000/demo-classroom/');
  await page.getByRole('button', { name: 'Abrir ruta de aprendizaje' }).click({ timeout: 15_000 });
  await panel().getByText('Agregar desde Classroom').waitFor({ timeout: 15_000 });
  await panel().getByLabel('Sílabo de Cálculo I').waitFor({ timeout: 15_000 });
  await foto('sin-silabo');

  // 1. Un sílabo de otro curso se rechaza.
  await panel().getByLabel('Sílabo de Cálculo I').setInputFiles(path.join(silabos, 'Silabo-241-ARQUITECTURA.pdf'));
  const rechazo = panel().getByRole('alert').filter({ hasText: 'no de Cálculo I' });
  await rechazo.waitFor({ timeout: 30_000 });
  console.log('rechazo:', await rechazo.innerText());
  await foto('silabo-de-otro-curso');

  // 2. Subir el sílabo correcto: la clave del proyecto no sirve, así que la generación queda en pausa.
  await panel().getByLabel('Sílabo de Cálculo I').setInputFiles(path.join(silabos, '1-SILABO DE ING- CALCULO I-2022-II.pdf'));
  await panel().getByText('En pausa').waitFor({ timeout: 120_000 });
  await foto('en-pausa');

  // 3. Guardar la clave propia y reanudar.
  await panel().getByLabel('Clave de Gemini').fill(claveEstudiante);
  await panel().getByRole('button', { name: 'Guardar clave' }).click();
  await panel().getByText(/Clave guardada/).waitFor();
  await panel().getByRole('button', { name: 'Continuar la generación' }).click();
  await panel().getByText(/Reanudando|Leyendo el sílabo|Generando contenido/).first().waitFor({ timeout: 30_000 });
  await foto('reanudando');

  // 4. La estructura se genera con la clave del estudiante y empieza el contenido de los temas.
  await panel().getByText(/Generando contenido: [1-9]\d* de \d+/).waitFor({ timeout: 20 * 60_000 });
  console.log('avance:', await panel().getByText(/Generando contenido:/).innerText());
  await foto('generando-con-clave-propia');
  console.log('errores de página:', errores.length ? errores : 'ninguno');
} catch (e) {
  await foto('error');
  console.error('FALLO:', e.message);
  process.exitCode = 1;
} finally {
  await contexto.close();
  fs.rmSync(perfil, { recursive: true, force: true }); // el perfil temporal guardaba la clave
}
