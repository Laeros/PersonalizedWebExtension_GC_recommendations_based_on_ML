/**
 * Recorrido del repaso adaptativo con la extensión real en Chromium, sobre la maqueta local de Classroom.
 * Requiere el backend del demo encendido (01-backend/demo/iniciar_demo.ps1), con GEMINI_API_KEY en 01-backend/.env
 * para que se genere el material alternativo, y la extensión del demo compilada en dist-demo.
 *
 * Flujo: Cálculo I → tema → Comprobar (respuestas al azar) → Cierre → Repasar → plan del repaso (espera la
 * explicación alternativa de Gemini) → Comprobar el repaso con pistas → resultado → «Para repasar» en la ruta → retiro.
 *
 * Uso: node tests/e2e/demo-repaso.mjs <carpeta para capturas>
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const salida = process.argv[2] ?? path.join(os.tmpdir(), 'demo-repaso');
fs.mkdirSync(salida, { recursive: true });
const dist = path.join(raiz, process.env.HCAI_OUT_DIR ?? 'dist-demo');
const contexto = await chromium.launchPersistentContext(fs.mkdtempSync(path.join(os.tmpdir(), 'ruta-repaso-')), {
  channel: 'chromium', headless: true, viewport: { width: 1280, height: 900 },
  args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`],
});
const errores = [];
const page = contexto.pages()[0] ?? (await contexto.newPage());
page.on('pageerror', (e) => errores.push(e.message));
const panel = () => page.getByRole('region', { name: 'Ruta de aprendizaje' });
let n = 0;
/** Captura del panel completo: recorre su cuerpo con desplazamiento para que se vea todo el contenido. */
const foto = async (nombre) => {
  n += 1;
  await page.waitForTimeout(400);
  const caja = await page.evaluate(() => document.getElementById('hcai-host-root').shadowRoot.querySelector('.r-panel').getBoundingClientRect().toJSON());
  const alto = await page.evaluate(() => {
    const b = document.getElementById('hcai-host-root').shadowRoot.querySelector('.r-body');
    return { total: b.scrollHeight, visible: b.clientHeight };
  });
  const partes = Math.min(4, Math.ceil(alto.total / alto.visible));
  for (let k = 0; k < partes; k += 1) {
    await page.evaluate((y) => { document.getElementById('hcai-host-root').shadowRoot.querySelector('.r-body').scrollTop = y; }, k * (alto.visible - 40));
    await page.waitForTimeout(150);
    await page.screenshot({ path: path.join(salida, `${String(n).padStart(2, '0')}-${nombre}${partes > 1 ? `-${k + 1}` : ''}.png`), clip: caja });
  }
  await page.evaluate(() => { document.getElementById('hcai-host-root').shadowRoot.querySelector('.r-body').scrollTop = 0; });
  console.log('captura', nombre);
};
const responderTodo = async (eleccion) => {
  for (let i = 0; i < 12; i += 1) {
    const opciones = panel().locator('.r-opt');
    await opciones.first().waitFor({ timeout: 15_000 });
    await opciones.nth(eleccion(i)).click();
    await panel().locator('.r-expl').waitFor({ timeout: 15_000 });
    const boton = panel().getByRole('button', { name: /Siguiente|Ver resultado/ });
    const fin = (await boton.textContent()).includes('Ver resultado');
    await boton.click();
    if (fin) return;
  }
};

try {
  await page.goto('http://localhost:8000/demo-classroom/');
  await page.getByRole('button', { name: 'Abrir ruta de aprendizaje' }).click({ timeout: 15_000 });
  const aceptar = async () => {
    await panel().getByRole('checkbox').check();
    await panel().getByRole('button', { name: 'Aceptar y continuar' }).click();
    await panel().getByText('Piloto de la tesis').waitFor({ timeout: 80_000 });
  };
  await aceptar();
  // Si quedaron datos de un recorrido anterior, se parte de cero con el retiro del estudio.
  if (await panel().getByText('Tus cursos').count()) {
    await panel().getByRole('button', { name: 'Retirarme del estudio y borrar mis datos' }).click();
    await panel().getByRole('button', { name: 'Sí, borrar mis datos' }).click();
    await panel().getByText('Participación en el piloto').waitFor({ timeout: 15_000 });
    await aceptar();
  }
  await panel().locator('.r-box', { hasText: 'Cálculo I' }).getByRole('checkbox').check({ timeout: 30_000 });
  await panel().getByRole('button', { name: /Agregar 1 curso/ }).click();
  await panel().getByRole('button', { name: 'Ver mi ruta' }).click({ timeout: 15_000 });
  await panel().getByRole('button', { name: 'Continuar' }).click({ timeout: 15_000 });
  await panel().getByRole('button', { name: 'Comprobar lo aprendido' }).click({ timeout: 15_000 });
  await responderTodo((i) => (i + 1) % 4); // respuestas al azar: casi seguro falla algún concepto
  await panel().getByText('Nivel alcanzado').waitFor({ timeout: 15_000 });
  await foto('cierre-con-conceptos-por-reforzar');

  await panel().getByRole('button', { name: /^Repasar/ }).click();
  await panel().getByText(/Lo esencial|Otra forma de verlo/).first().waitFor({ timeout: 30_000 });
  await foto('repaso-mientras-se-genera');
  // El panel vuelve a consultar el plan cada 20 s; Gemini tarda de 1 a 3 minutos por concepto.
  await panel().getByText('Otra forma de verlo').first().waitFor({ timeout: 420_000 });
  await page.waitForTimeout(25_000); // da tiempo a que lleguen los demás conceptos
  await foto('repaso-escalon-1-explicacion-alternativa');

  await panel().getByRole('button', { name: 'Comprobar lo repasado' }).click();
  await panel().getByRole('button', { name: 'Pedir una pista' }).click({ timeout: 15_000 });
  await foto('repaso-pregunta-con-pista');
  await responderTodo(() => 0);
  await panel().getByText(/Recuperaste|Avanzaste/).waitFor({ timeout: 15_000 });
  await foto('resultado-del-repaso');

  const otraVez = panel().getByRole('button', { name: 'Repasar otra vez' });
  if (await otraVez.count()) {
    await otraVez.click();
    await panel().getByText(/Lo esencial|Otra forma de verlo/).first().waitFor({ timeout: 30_000 });
    await foto('repaso-escalon-2-practica-guiada');
  }
  await panel().getByRole('button', { name: 'Seguir con mi ruta' }).last().click();
  await panel().getByText('Siguiente paso').waitFor({ timeout: 15_000 });
  await foto('ruta-con-para-repasar');

  // Retiro del estudio: deja la base del demo como estaba.
  await page.goto('http://localhost:8000/demo-classroom/');
  await panel().getByRole('button', { name: 'Retirarme del estudio y borrar mis datos' }).click({ timeout: 30_000 });
  await panel().getByRole('button', { name: 'Sí, borrar mis datos' }).click();
  await panel().getByText('Participación en el piloto').waitFor({ timeout: 15_000 });
  console.log('errores de página:', errores.length ? errores : 'ninguno');
} catch (e) {
  await foto('error').catch(() => undefined);
  console.error('FALLO:', e.message);
  console.log('errores de página:', errores);
  process.exitCode = 1;
} finally {
  await contexto.close();
}
