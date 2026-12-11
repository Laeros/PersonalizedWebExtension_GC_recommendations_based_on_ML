/**
 * Recorrido del demo con la extensión real cargada en Chromium, sobre la maqueta local de Classroom.
 * Requiere el backend del demo encendido (01-backend/demo/iniciar_demo.ps1) y la extensión compilada (npm run build).
 *
 * Uso: node tests/e2e/demo-recorrido.mjs <carpeta para capturas>
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const salida = process.argv[2] ?? path.join(os.tmpdir(), 'demo-recorrido');
fs.mkdirSync(salida, { recursive: true });
const perfil = fs.mkdtempSync(path.join(os.tmpdir(), 'ruta-demo-'));
const dist = path.join(raiz, process.env.HCAI_OUT_DIR ?? 'dist-demo');

const contexto = await chromium.launchPersistentContext(perfil, {
  channel: 'chromium', // "nuevo headless": soporta extensiones
  headless: true,
  viewport: { width: 1280, height: 860 },
  args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`],
});
const errores = [];
const page = contexto.pages()[0] ?? (await contexto.newPage());
page.on('pageerror', (e) => errores.push(e.message));
let n = 0;
const foto = async (nombre) => {
  n += 1;
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(salida, `${String(n).padStart(2, '0')}-${nombre}.png`) });
  console.log('captura', nombre);
};
const panel = () => page.getByRole('region', { name: 'Ruta de aprendizaje' });

try {
  await page.goto('http://localhost:8000/demo-classroom/');
  await page.getByRole('button', { name: 'Abrir ruta de aprendizaje' }).click({ timeout: 15_000 });
  // Consentimiento informado del piloto: sin él no se crea la sesión ni se envía telemetría.
  await panel().getByText('Participación en el piloto').waitFor({ timeout: 15_000 });
  await foto('consentimiento');
  await panel().getByRole('checkbox').check();
  await panel().getByRole('button', { name: 'Aceptar y continuar' }).click();
  await panel().getByText('Agregar desde Classroom').waitFor({ timeout: 80_000 });
  await panel().getByText('Arquitectura de Software').first().waitFor({ timeout: 15_000 });
  await foto('mis-cursos');

  await panel().getByRole('checkbox').first().check();
  await panel().getByRole('button', { name: /Agregar 1 curso/ }).click();
  await panel().getByRole('button', { name: 'Ver mi ruta' }).waitFor({ timeout: 15_000 });
  await foto('nivelacion');
  await panel().getByRole('button', { name: 'Ver mi ruta' }).click();
  await panel().getByText('Siguiente paso').waitFor({ timeout: 15_000 });
  await foto('mi-ruta');

  await panel().getByRole('button', { name: 'Continuar' }).click();
  await panel().getByText('La idea en una frase').waitFor({ timeout: 15_000 });
  await foto('tema');

  await panel().getByRole('button', { name: 'Comprobar lo aprendido' }).click();
  for (let i = 0; i < 5; i += 1) {
    const opciones = panel().locator('.r-opt');
    await opciones.first().waitFor({ timeout: 15_000 });
    await opciones.nth(i % 4).click();
    await panel().locator('.r-expl').waitFor({ timeout: 15_000 });
    if (i === 0) await foto('comprobar-retroalimentacion');
    const boton = panel().getByRole('button', { name: /Siguiente|Ver resultado/ });
    await boton.click();
  }
  await panel().getByText('Nivel alcanzado').waitFor({ timeout: 15_000 });
  await foto('cierre-de-tema');

  // Repasar: abre el repaso adaptativo (el recorrido completo está en demo-repaso.mjs). Luego, Practicar con pistas.
  const repasar = panel().getByRole('button', { name: /^Repasar/ });
  if (await repasar.count()) {
    await repasar.click();
    await panel().getByRole('button', { name: 'Seguir con mi ruta' }).last().waitFor({ timeout: 30_000 });
    await foto('repaso-adaptativo');
    await panel().getByRole('button', { name: 'Seguir con mi ruta' }).last().click();
    await panel().getByRole('button', { name: 'Continuar' }).click({ timeout: 15_000 });
    await panel().getByRole('button', { name: /Practicar/ }).first().click();
    await panel().getByRole('button', { name: 'Pedir una pista' }).click();
    await foto('practicar-con-pista');
  }

  // Volver a la ruta y entrar a un curso desde Classroom: el panel abre directamente su ruta.
  await page.goto('http://localhost:8000/demo-classroom/c/QVJRU1cyMDI0SQ');
  await panel().getByText('Siguiente paso').waitFor({ timeout: 15_000 });
  await foto('ruta-desde-el-curso');
  // Encuesta SUS y retiro del estudio (borra los datos y vuelve a pedir el consentimiento).
  await page.goto('http://localhost:8000/demo-classroom/');
  await panel().getByRole('button', { name: /encuesta de usabilidad/ }).click({ timeout: 30_000 });
  for (let i = 1; i <= 10; i += 1) {
    await panel().getByRole('group', { name: `Afirmación ${i}`, exact: true }).getByRole('button', { name: String(i % 2 ? 4 : 2) }).click();
  }
  await foto('encuesta-sus');
  await panel().getByRole('button', { name: 'Enviar encuesta' }).click();
  await panel().getByText('Gracias por responder.').waitFor({ timeout: 15_000 });
  await panel().getByRole('button', { name: 'Volver a mis cursos' }).click();
  await panel().getByText('Ya respondiste la encuesta de usabilidad. Gracias.').waitFor({ timeout: 15_000 });
  await panel().getByRole('button', { name: 'Retirarme del estudio y borrar mis datos' }).click();
  await panel().getByRole('button', { name: 'Sí, borrar mis datos' }).click();
  await panel().getByText('Participación en el piloto').waitFor({ timeout: 15_000 });
  await foto('tras-el-retiro');
  console.log('errores de página:', errores.length ? errores : 'ninguno');
} catch (e) {
  await foto('error');
  console.error('FALLO:', e.message);
  console.log('errores de página:', errores);
  process.exitCode = 1;
} finally {
  await contexto.close();
}
