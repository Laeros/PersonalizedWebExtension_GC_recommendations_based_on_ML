/**
 * CP-INT-01 (lado cliente) · TelemetryTracker: Clickstream + Dwell Time hacia el búfer local.
 *
 * Pasos del plan cubiertos aquí:
 *   1. Simular un clic en un recurso y una permanencia de 3,5 s.
 *   2. Verificar la adición de eventos al búfer local en memoria (lo que recibe `send`, que en la
 *      extensión encola en el service worker).
 * Precondición: pestaña visible (visibilityState = visible).
 * El vaciado del búfer hacia POST /api/v1/telemetry/event y la persistencia en telemetria_logs se
 * verifican en el backend (tests/test_cp_int_01_telemetry_ingest.py) y extremo a extremo en CP-SYS-01.
 */
import type { ClassroomContext } from '../../src/content/domObserver';
import { TelemetryTracker } from '../../src/content/telemetryTracker';
import type { TelemetryPayload } from '../../src/types/telemetry';

const COURSE_ID = 'Mjc4OTU2NzQ5MDEy';
const EMAIL = 'estudiante@unmsm.edu.pe';
const HOST_ID = 'hcai-host-root';

let clock = 0;
let visibility: DocumentVisibilityState = 'visible';
let buffer: TelemetryPayload[];
let context: ClassroomContext;
let tracker: TelemetryTracker;

function ctx(overrides: Partial<ClassroomContext> = {}): ClassroomContext {
  return {
    url: `https://classroom.google.com/u/0/c/${COURSE_ID}`,
    courseId: COURSE_ID,
    assignmentId: null,
    view: 'stream',
    userEmail: EMAIL,
    hasResources: true,
    ...overrides,
  };
}

beforeEach(() => {
  clock = 1_000;
  visibility = 'visible';
  buffer = [];
  jest.spyOn(performance, 'now').mockImplementation(() => clock);
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility });
  document.body.innerHTML = `
    <ul role="list">
      <li role="listitem"><a id="res-1" data-material-id="MAT-001" href="/u/0/c/${COURSE_ID}/a/ASSIGN0001/details">Tarea 1</a></li>
    </ul>
    <div id="${HOST_ID}"><button id="inside-widget">Widget</button></div>`;
  context = ctx();
  tracker = new TelemetryTracker({ getContext: () => context, send: (event) => buffer.push(event), ignoredHostId: HOST_ID });
});

afterEach(() => {
  tracker.stop();
  jest.restoreAllMocks();
});

test('test_click_and_3_5s_dwell_are_added_to_local_buffer_in_order', () => {
  // Precondición: extensión activa y pestaña visible.
  tracker.start();
  expect(document.visibilityState).toBe('visible');

  // Ejecución 1: clic en un recurso del curso.
  document.getElementById('res-1')!.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 120, clientY: 340 }));

  // Ejecución 2: permanencia de 3,5 s y salida del recurso (navegación SPA a "Trabajo de clase").
  clock += 3_500;
  const previous = context;
  context = ctx({ url: `https://classroom.google.com/u/0/w/${COURSE_ID}/t/all`, view: 'classwork' });
  tracker.handleContextChange(context, previous);

  // Assertions: el búfer contiene CLICK -> MATERIAL_VIEW -> DWELL_TIME (3500 ms) con el contrato del backend.
  const types = buffer.map((event) => event.event_type);
  expect(types.slice(0, 3)).toEqual(['CLICK', 'MATERIAL_VIEW', 'DWELL_TIME']);
  const [click, view, dwell] = buffer;
  expect(click.payload).toMatchObject({ element_id: 'material:MAT-001', element_tag: 'A', x: 120, y: 340 });
  expect(view.payload).toMatchObject({ material_id: 'MAT-001', material_type: 'MATERIAL' });
  expect(dwell.payload).toMatchObject({ dwell_time_ms: 3500, material_id: 'MAT-001', end_reason: 'navigation' });
  for (const event of buffer) {
    expect(event).toMatchObject({ raw_user_id: EMAIL, course_id: COURSE_ID });
    expect(new Date(event.timestamp).toISOString()).toBe(event.timestamp);
  }
});

test('test_dwell_time_excludes_hidden_tab_and_ignores_stays_under_2s', () => {
  tracker.start();
  document.getElementById('res-1')!.dispatchEvent(new MouseEvent('click', { bubbles: true }));

  // 1 s visible + 10 s oculta + 2,5 s visible = 3,5 s efectivos (la pestaña oculta no cuenta).
  clock += 1_000;
  visibility = 'hidden';
  document.dispatchEvent(new Event('visibilitychange'));
  clock += 10_000;
  visibility = 'visible';
  document.dispatchEvent(new Event('visibilitychange'));
  clock += 2_500;
  window.dispatchEvent(new Event('pagehide'));

  const dwell = buffer.filter((event) => event.event_type === 'DWELL_TIME');
  expect(dwell).toHaveLength(1);
  expect(dwell[0].payload).toMatchObject({ dwell_time_ms: 3500, end_reason: 'pagehide' });

  // Una permanencia de 1,5 s no se registra (umbral de 2 s).
  buffer.length = 0;
  document.getElementById('res-1')!.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  clock += 1_500;
  window.dispatchEvent(new Event('pagehide'));
  expect(buffer.some((event) => event.event_type === 'DWELL_TIME')).toBe(false);
});

test('test_tracker_does_not_block_main_thread_nor_track_widget_clicks', () => {
  // Listener pasivo en fase de captura: no puede bloquear el scroll ni el clic de Classroom.
  const addListener = jest.spyOn(document, 'addEventListener');
  tracker.start();
  expect(addListener).toHaveBeenCalledWith('click', expect.any(Function), { capture: true, passive: true });

  // Los clics dentro del widget HCAI no se registran como clickstream de Classroom.
  document.getElementById('inside-widget')!.dispatchEvent(new MouseEvent('click', { bubbles: true, composed: true }));
  expect(buffer).toHaveLength(0);

  // Registrar 1 000 eventos en el búfer es una operación síncrona y barata (< 50 ms en total).
  jest.restoreAllMocks();
  const started = Date.now();
  for (let i = 0; i < 1_000; i += 1) tracker.track('CLICK', { element_id: `nav:${i}` });
  expect(Date.now() - started).toBeLessThan(50);
  expect(buffer).toHaveLength(1_000);
});
