/**
 * CP-SYS-01 · Flujo completo de inferencia y actualización de recomendaciones (RF-01, RF-03, RF-04, RF-05, RNF-03)
 * CP-NF-01 (cliente) · Latencia desde GET /api/v1/recommendations hasta el renderizado en el Shadow DOM.
 *
 * Precondiciones:
 *   1. PostgreSQL con la BD de pruebas disponible (E2E_DATABASE_URL).
 *   2. `npm run build` ejecutado (genera dist/ con la extensión).
 *   3. `npx playwright install chromium`.
 * Playwright arranca el backend real (playwright.config.ts) y carga la extensión en Chromium headless.
 *
 * Google Classroom real exige inicio de sesión y bloquea la automatización, por lo que la URL
 * https://classroom.google.com/* se sirve con una maqueta local del DOM (fixtures/classroom-course.html)
 * interceptada con context.route: el content script se inyecta exactamente igual que en producción.
 * Las capturas de cada paso se guardan en tests/reports/evidencias/.
 */
import { chromium, expect, test, type BrowserContext, type Page } from '@playwright/test';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));
const API = process.env.HCAI_API_URL ?? 'http://localhost:8000';
const EXTENSION_PATH = path.resolve(here, '../../dist');
const EVIDENCE_DIR = path.resolve(here, '../reports/evidencias');
const REPORTS_DIR = path.resolve(here, '../reports');
const COURSE_ID = 'Mjc4OTU2NzQ5MDEy';
const COURSE_URL = `https://classroom.google.com/u/0/c/${COURSE_ID}`;
const FIXTURE = fs.readFileSync(path.join(here, 'fixtures', 'classroom-course.html'), 'utf8');
const EMAIL = `e2e.${Date.now()}@lasalle.edu.pe`;
const HOST = '#hcai-host-root';
const BLOOM = ['REMEMBER', 'UNDERSTAND', 'APPLY', 'ANALYZE', 'EVALUATE', 'CREATE'];
const BLOOM_ES: Record<string, string> = {
  REMEMBER: 'Recordar', UNDERSTAND: 'Comprender', APPLY: 'Aplicar', ANALYZE: 'Analizar', EVALUATE: 'Evaluar', CREATE: 'Crear',
};
const UI_LATENCY_LIMIT_MS = 200;
const UI_LATENCY_SAMPLES = 20;

interface UserEvents {
  id_hash: string;
  counts: Record<string, number>;
  dwell_time_ms: number[];
  dwell_resources: string[];
  recommendation_clicks: number;
  cold_start_completed: boolean | null;
}

interface Recommendations {
  bloom: { current_level: string };
  route: { route_id: string; name: string; items: { id: string; title: string }[] };
  risk: { at_risk: boolean; probability: number; model: string; model_label: string };
  activity: { engaged_resources: number };
}

let context: BrowserContext;
let page: Page;

async function backendEvents(): Promise<UserEvents> {
  const response = await context.request.get(`${API}/__test__/events`, { params: { raw_user_id: EMAIL } });
  expect(response.ok()).toBe(true);
  return (await response.json()) as UserEvents;
}

async function backendRecommendations(idHash: string): Promise<Recommendations> {
  const response = await context.request.get(`${API}/api/v1/recommendations/${idHash}`, { params: { course_id: COURSE_ID } });
  expect(response.ok()).toBe(true);
  return (await response.json()) as Recommendations;
}

/** Captura de pantalla de evidencia (Capítulo IV). */
async function evidence(name: string): Promise<void> {
  await page.screenshot({ path: path.join(EVIDENCE_DIR, `${name}.png`) });
}

async function closePanelIfOpen(): Promise<void> {
  const minimize = page.getByRole('button', { name: 'Minimizar panel' });
  if (await minimize.isVisible()) await minimize.click();
  await expect(page.getByRole('button', { name: 'Abrir asistente HCAI' })).toBeVisible();
}

async function dwellOn(selector: string, ms: number): Promise<void> {
  await page.locator(selector).click();
  await page.waitForTimeout(ms);
}

test.describe.configure({ mode: 'serial' });

test.beforeAll(async () => {
  expect(fs.existsSync(path.join(EXTENSION_PATH, 'manifest.json')), 'Falta dist/: ejecuta `npm run build` antes').toBe(true);
  fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hcai-e2e-'));
  context = await chromium.launchPersistentContext(userDataDir, {
    channel: 'chromium', // "nuevo headless": soporta extensiones
    headless: true,
    viewport: { width: 1280, height: 800 },
    args: [`--disable-extensions-except=${EXTENSION_PATH}`, `--load-extension=${EXTENSION_PATH}`],
  });
  await context.route('https://classroom.google.com/**', (route) =>
    route.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: FIXTURE.replaceAll('{{USER_EMAIL}}', EMAIL) }),
  );
  await context.route('https://example.org/**', (route) =>
    route.fulfill({ status: 200, contentType: 'text/html', body: '<h1>Material externo</h1>' }),
  );
  page = await context.newPage();
  await page.goto(COURSE_URL);
});

test.afterAll(async () => {
  await context?.close();
});

test('test_extension_injects_single_open_shadow_host_without_touching_native_dom', async () => {
  // Ejecución: la página de curso ya está cargada con la extensión activa.
  await expect(page.locator(HOST)).toHaveCount(1);

  // Assertions: shadowRoot abierto, host fijo con z-index y DOM nativo intacto.
  const info = await page.evaluate((selector) => {
    const host = document.querySelector<HTMLElement>(selector)!;
    const style = getComputedStyle(host);
    return {
      mode: host.shadowRoot?.mode,
      position: style.position,
      zIndex: style.zIndex,
      parent: host.parentElement?.tagName,
      bodyChildren: document.body.children.length,
      expectedChildren: Number(document.body.dataset.expectedChildren),
    };
  }, HOST);
  expect(info).toMatchObject({ mode: 'open', position: 'fixed', zIndex: '999999', parent: 'HTML' });
  expect(info.bodyChildren).toBe(info.expectedChildren);
  await expect(page.getByRole('button', { name: 'Abrir asistente HCAI' })).toBeVisible();
  await evidence('sys01-01-host-shadow-inyectado');
});

test('test_navigation_telemetry_reaches_backend_and_opens_cold_start_modal', async () => {
  // Assertions: el evento de navegación llega al backend (extensión -> service worker -> FastAPI -> PostgreSQL).
  await expect
    .poll(async () => (await backendEvents()).counts.CLICK ?? 0, { timeout: 20_000 })
    .toBeGreaterThanOrEqual(1);

  // Usuario nuevo => el backend devolvió cold_start_required: true => modal automático.
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible({ timeout: 20_000 });
  await expect(dialog.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '1');
  await evidence('sys01-02-modal-cold-start');
});

test('test_cold_start_five_questions_unlock_panel_and_render_adaptive_cards', async () => {
  const dialog = page.getByRole('dialog');
  for (let step = 1; step <= 5; step += 1) {
    await expect(dialog.getByRole('progressbar')).toHaveAttribute('aria-valuenow', String(step));
    await dialog.getByRole('radio').first().check();
    await dialog.getByRole('button', { name: step < 5 ? 'Siguiente' : 'Finalizar' }).click();
  }
  const submittedAt = Date.now();
  await expect(dialog).toBeHidden({ timeout: 10_000 });
  await expect.poll(async () => (await backendEvents()).cold_start_completed, { timeout: 15_000 }).toBe(true);
  await evidence('sys01-03a-panel-colapsado-tras-diagnostico');

  // Panel adaptativo: se expande y muestra Bloom, riesgo y tarjetas devueltas por el backend.
  await page.getByRole('button', { name: 'Abrir asistente HCAI' }).click();
  const panel = page.getByRole('region', { name: 'Asistente adaptativo HCAI' });
  await expect(panel).toBeVisible();
  await expect(panel.getByText('Taxonomía de Bloom')).toBeVisible({ timeout: 15_000 });
  const cards = panel.getByRole('button', { name: 'Ir al recurso' });
  await expect(cards.first()).toBeVisible({ timeout: 15_000 });
  expect(await cards.count()).toBeGreaterThanOrEqual(1);
  console.log(`Cold-start enviado -> tarjetas visibles en ${Date.now() - submittedAt} ms (incluye acciones de Playwright)`);
  await evidence('sys01-03b-panel-con-bloom-y-tarjetas');
});

test('test_clickstream_and_dwell_time_over_2s_are_recorded', async () => {
  const before = await backendEvents();

  // Ejecución: abre una tarea (navegación SPA), permanece > 2 s y sale a "Trabajo de clase".
  await page.locator('#assignment-1').click();
  await page.waitForTimeout(2_600);
  await page.locator('#nav-classwork').click();

  // Assertions: CLICK + MATERIAL_VIEW + DWELL_TIME (duración exacta, mayor a 2000 ms).
  await expect
    .poll(async () => (await backendEvents()).dwell_time_ms.length, { timeout: 20_000 })
    .toBeGreaterThan(before.dwell_time_ms.length);
  const after = await backendEvents();
  const newDwell = after.dwell_time_ms.slice(before.dwell_time_ms.length);
  expect(newDwell.every((ms) => ms >= 2_000 && ms < 30_000)).toBe(true);
  expect(after.counts.MATERIAL_VIEW ?? 0).toBeGreaterThan(before.counts.MATERIAL_VIEW ?? 0);
  expect(after.counts.CLICK ?? 0).toBeGreaterThan(before.counts.CLICK ?? 0);
});

test('test_three_resources_trigger_risk_inference_and_update_bloom_and_cards', async () => {
  // Precondición: estudiante con perfil activo (diagnóstico completado) y el panel colapsado.
  const { id_hash: idHash } = await backendEvents();
  const before = await backendRecommendations(idHash);
  await closePanelIfOpen();

  // Ejecución 1: navega por tres recursos educativos con permanencia > 2 s en cada uno.
  await dwellOn('#assignment-1', 2_600);
  await dwellOn('#assignment-2', 2_600);
  await dwellOn('#assignment-3', 2_600);
  await page.locator('#nav-classwork').click();
  await evidence('sys01-05a-navegacion-tres-recursos');

  // Ejecución 2: espera la transmisión del lote (cola del service worker -> PostgreSQL).
  await expect
    .poll(async () => (await backendEvents()).dwell_resources.length, { timeout: 30_000 })
    .toBeGreaterThanOrEqual(3);

  // Ejecución 3: abre el panel HCAIOverlay (pide recomendaciones frescas).
  await page.getByRole('button', { name: 'Abrir asistente HCAI' }).click();
  const panel = page.getByRole('region', { name: 'Asistente adaptativo HCAI' });
  const after = await backendRecommendations(idHash);

  // Assertions (backend): inferencia de riesgo con Random Forest y nivel de Bloom actualizado por la actividad.
  expect(after.risk.model).toBe('random_forest');
  expect(after.risk.probability).toBeGreaterThanOrEqual(0);
  expect(after.risk.probability).toBeLessThanOrEqual(1);
  expect(after.activity.engaged_resources).toBeGreaterThanOrEqual(3);
  expect(BLOOM.indexOf(after.bloom.current_level)).toBe(BLOOM.indexOf(before.bloom.current_level) + 1);
  expect(after.route.items.map((i) => i.id)).not.toEqual(before.route.items.map((i) => i.id));

  // Assertions (UI): el widget muestra el nuevo nivel, el riesgo inferido y las nuevas tarjetas.
  await expect(panel.getByRole('list', { name: new RegExp(`Nivel actual de Bloom: ${BLOOM_ES[after.bloom.current_level]}`) }))
    .toBeVisible({ timeout: 15_000 });
  await expect(panel.getByTestId('hcai-risk')).toContainText('Random Forest');
  for (const item of after.route.items) {
    await expect(panel.getByRole('heading', { name: item.title })).toBeVisible();
  }
  console.log(
    `Bloom ${before.bloom.current_level} -> ${after.bloom.current_level} | riesgo=${after.risk.at_risk} ` +
      `(p=${after.risk.probability}) | ruta ${before.route.route_id} -> ${after.route.route_id}`,
  );
  await page.mouse.move(0, 0);
  await evidence('sys01-05b-panel-actualizado-bloom-riesgo-tarjetas');
});

test('test_cp_nf_01_client_latency_from_recommendations_request_to_shadow_dom_render_under_200ms', async () => {
  // Mide en la página, con performance.now(): clic en "Abrir" -> mensaje al service worker ->
  // GET /api/v1/recommendations -> respuesta -> renderizado de las tarjetas nuevas en el Shadow DOM.
  // El intervalo medido CONTIENE al del plan (solicitud GET -> renderizado), por lo que es conservador.
  const samples: number[] = [];
  for (let i = 0; i < UI_LATENCY_SAMPLES + 3; i += 1) {
    const panel = page.getByRole('region', { name: 'Asistente adaptativo HCAI' });
    if (!(await panel.isVisible())) await page.getByRole('button', { name: 'Abrir asistente HCAI' }).click();
    await expect(panel.getByRole('button', { name: 'Ir al recurso' }).first()).toBeVisible();
    const previous = await panel.getAttribute('data-generated-at');
    await page.getByRole('button', { name: 'Minimizar panel' }).click();

    const elapsed = await page.evaluate(
      ({ selector, previousGeneratedAt }) =>
        new Promise<number>((resolve) => {
          const root = document.querySelector(selector)!.shadowRoot!;
          const open = root.querySelector<HTMLButtonElement>('[aria-label="Abrir asistente HCAI"]')!;
          const done = (value: number): void => {
            observer.disconnect();
            clearTimeout(guard);
            resolve(value);
          };
          const check = (startedAt: number): void => {
            const section = root.querySelector<HTMLElement>('section[aria-label="Asistente adaptativo HCAI"]');
            const fresh = section?.dataset.generatedAt && section.dataset.generatedAt !== previousGeneratedAt;
            const degraded = section?.textContent?.includes('no disponible') || section?.textContent?.includes('datos guardados');
            const cards = section?.querySelectorAll('li h3').length ?? 0;
            if (fresh && degraded) done(Number.POSITIVE_INFINITY); // fallback: cuenta como incumplimiento
            else if (fresh && cards > 0) requestAnimationFrame(() => done(performance.now() - startedAt));
          };
          const observer = new MutationObserver(() => check(started));
          observer.observe(root, { subtree: true, childList: true, attributes: true });
          const guard = setTimeout(() => done(Number.POSITIVE_INFINITY), 5_000);
          const started = performance.now();
          open.click();
        }),
      { selector: HOST, previousGeneratedAt: previous },
    );
    if (i >= 3) samples.push(elapsed); // 3 iteraciones de calentamiento
  }

  const ordered = [...samples].sort((a, b) => a - b);
  const percentile = (p: number): number => ordered[Math.min(ordered.length - 1, Math.ceil((p / 100) * ordered.length) - 1)];
  const round = (value: number): number => Math.round(value * 100) / 100;
  const stats = {
    n: ordered.length,
    mean_ms: round(ordered.reduce((a, b) => a + b, 0) / ordered.length),
    p50_ms: round(percentile(50)),
    p95_ms: round(percentile(95)),
    max_ms: round(ordered[ordered.length - 1]),
    limite_ms: UI_LATENCY_LIMIT_MS,
    medicion: 'performance.now() en la pagina: clic Abrir -> GET /api/v1/recommendations -> renderizado en Shadow DOM (+1 frame)',
  };
  fs.writeFileSync(path.join(REPORTS_DIR, 'nf01_ui_latency.json'), JSON.stringify(stats, null, 2));
  console.log(`CP-NF-01 cliente: ${JSON.stringify(stats)}`);
  await page.mouse.move(0, 0);
  await evidence('nf01-panel-renderizado');

  // Assertions: criterio del plan, estrictamente menor a 200 ms (p95 y máximo).
  expect(stats.p95_ms).toBeLessThan(UI_LATENCY_LIMIT_MS);
  expect(stats.max_ms).toBeLessThan(UI_LATENCY_LIMIT_MS);
});

test('test_recommendation_card_click_opens_resource_and_registers_telemetry', async () => {
  const before = await backendEvents();
  const panel = page.getByRole('region', { name: 'Asistente adaptativo HCAI' });
  if (!(await panel.isVisible())) await page.getByRole('button', { name: 'Abrir asistente HCAI' }).click();

  const [popup] = await Promise.all([
    context.waitForEvent('page'),
    panel.getByRole('button', { name: 'Ir al recurso' }).first().click(),
  ]);

  expect(popup.url()).toMatch(/^https:\/\/example\.org\/materiales\/M\d{2}$/);
  await popup.close();
  await expect
    .poll(async () => (await backendEvents()).recommendation_clicks, { timeout: 15_000 })
    .toBe(before.recommendation_clicks + 1);
});

test('test_hostile_page_css_cannot_restyle_widget_and_widget_cannot_restyle_page', async () => {
  // La maqueta define CSS hostil: * { color/font-family !important }, button { background: red !important }
  // y las MISMAS clases utilitarias que Tailwind (.bg-indigo-600, .fixed...) con !important.
  const panel = page.getByRole('region', { name: 'Asistente adaptativo HCAI' });
  const cardButton = panel.getByRole('button', { name: 'Ir al recurso' }).first();
  await expect(cardButton).toBeVisible();

  // La prueba anterior hizo clic en este mismo botón y el cursor quedó encima (:hover -> indigo-700).
  // Se aparta el cursor y se espera a que termine la transición de Tailwind (150 ms) antes de medir.
  await page.mouse.move(0, 0);
  await expect
    .poll(() => cardButton.evaluate((el) => getComputedStyle(el).backgroundColor), { timeout: 2_000 })
    .toBe('rgb(79, 70, 229)');

  const widget = await cardButton.evaluate((el) => {
    const style = getComputedStyle(el);
    return { background: style.backgroundColor, font: style.fontFamily, position: getComputedStyle(el.closest('section')!.parentElement!).position };
  });
  expect(widget.background).toBe('rgb(79, 70, 229)');       // indigo-600 de Tailwind, no el rojo de la página
  expect(widget.font).not.toContain('Comic');                // la fuente hostil no entra al shadow DOM
  expect(widget.position).toBe('fixed');                     // .fixed de la página (position: static !important) no aplica

  // Dirección inversa: el preflight de Tailwind (resetea h1) no debe alterar la página nativa.
  const nativeTitle = await page.locator('#native-title').evaluate((el) => {
    const style = getComputedStyle(el);
    return { size: style.fontSize, weight: style.fontWeight, color: style.color };
  });
  expect(nativeTitle).toEqual({ size: '32px', weight: '700', color: 'rgb(255, 0, 0)' });
  await evidence('sys01-07-css-hostil-widget-intacto');
});

test('test_spa_rerenders_and_host_removal_never_duplicate_or_lose_the_widget', async () => {
  // Simula el re-render agresivo de Classroom: reescribe el body y navega varias veces.
  await page.evaluate(() => {
    document.body.innerHTML = document.body.innerHTML;
    history.pushState({}, '', '/u/0/c/Mjc4OTU2NzQ5MDEy');
    history.pushState({}, '', '/u/0/w/Mjc4OTU2NzQ5MDEy/t/all');
  });
  await page.waitForTimeout(1_500);
  await expect(page.locator(HOST)).toHaveCount(1);

  // Si la SPA elimina el host, la extensión lo re-adjunta sin duplicarlo.
  await page.evaluate((selector) => document.querySelector(selector)?.remove(), HOST);
  await expect(page.locator(HOST)).toHaveCount(1, { timeout: 5_000 });
  await expect(page.getByRole('button', { name: /asistente HCAI|Minimizar panel/ }).first()).toBeVisible();
  await evidence('sys01-08-host-reinyectado-sin-duplicados');
});
