/**
 * CP-NF-02 · Encapsulamiento visual e inmunidad de estilos CSS (RNF-03).
 *
 * Componentes: ShadowContainer (withShadowContainer) + HCAIOverlay + ColdStartModal.
 * Entorno: jsdom + DOM Testing Library. jsdom no implementa la cascada entre árboles de sombra, por eso
 * aquí se verifica el AISLAMIENTO ESTRUCTURAL (shadowRoot open, ámbito de selectores y de hojas de
 * estilo, no alteración del DOM nativo). La inmunidad visual con CSS hostil real se verifica en el
 * navegador con CP-SYS-01 (Playwright).
 */
import { waitFor, within } from '@testing-library/dom';
import autoprefixer from 'autoprefixer';
import postcss from 'postcss';
import tailwindcss from 'tailwindcss';
import { HCAIOverlay, type HCAIOverlayProps } from '../../src/components/HCAIOverlay';
import { withShadowContainer, type ShadowAppHandle } from '../../src/components/ShadowContainer';
import type { ClassroomContext } from '../../src/content/domObserver';

const HOST_ID = 'hcai-host-root';
const PAGE_HTML = `
  <style id="page-style">.bg-indigo-600{background:red !important}.w-12{width:1px !important}button{color:red !important}</style>
  <header id="native-header"><a href="/c/abc">Curso</a></header>
  <main id="native-main"><button id="native-button" class="bg-indigo-600 w-12">Entregar</button></main>`;

const context: ClassroomContext = {
  url: 'https://classroom.google.com/u/0/c/Mjc4OTU2NzQ',
  courseId: 'Mjc4OTU2NzQ',
  assignmentId: null,
  view: 'stream',
  userEmail: 'ana.perez@lasalle.edu.pe',
  hasResources: false,
};

let compiledCss = '';
let handle: ShadowAppHandle<HCAIOverlayProps> | null = null;
let sendMessage: jest.Mock;
const track = jest.fn();

function mount(identity: { idHash: string; coldStartRequired: boolean } | null = null): ShadowAppHandle<HCAIOverlayProps> {
  sendMessage.mockImplementation(async (message: { type: string }) => (message.type === 'GET_IDENTITY' ? identity : null));
  const factory = withShadowContainer<HCAIOverlayProps>(HCAIOverlay, { hostId: HOST_ID, cssText: compiledCss, zIndex: 999999 });
  handle = factory({ context, track });
  return handle;
}

function widgetRoot(app: ShadowAppHandle<HCAIOverlayProps>): HTMLElement {
  const root = app.shadowRoot.querySelector<HTMLElement>('[data-hcai-root]');
  if (!root) throw new Error('No se montó la raíz de React dentro del shadowRoot');
  return root;
}

beforeAll(async () => {
  // Se compila la hoja REAL del widget (Tailwind v3) para comprobar el CSS que se inyecta.
  const source = '@tailwind base; @tailwind components; @tailwind utilities;';
  const result = await postcss([
    tailwindcss({ content: ['./src/**/*.{ts,tsx}'], theme: { extend: {} } }),
    autoprefixer(),
  ]).process(source, { from: undefined });
  compiledCss = `:host{all:initial}${result.css}`;
});

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = false;
  document.documentElement.innerHTML = `<head></head><body>${PAGE_HTML}</body>`;
  sendMessage = jest.fn();
  (globalThis as unknown as { chrome: unknown }).chrome = {
    runtime: { id: 'test-extension', sendMessage, onMessage: { addListener: jest.fn(), removeListener: jest.fn() } },
    storage: { local: { get: jest.fn(async () => ({})), set: jest.fn(async () => undefined) } },
  };
  track.mockClear();
});

afterEach(() => {
  handle?.unmount();
  handle = null;
});

test('test_shadow_root_is_open_and_hosted_in_a_single_fixed_element', () => {
  // Precondición: página nativa sin widget. Ejecución: montaje con ShadowContainer.
  expect(document.getElementById(HOST_ID)).toBeNull();
  const app = mount();

  // Assertions: host único, shadowRoot en modo 'open', posición fija y z-index acordados.
  const hosts = document.querySelectorAll(`#${HOST_ID}`);
  expect(hosts).toHaveLength(1);
  expect(app.host.shadowRoot).not.toBeNull();
  expect(app.host.shadowRoot?.mode).toBe('open');
  expect(app.host.parentElement).toBe(document.documentElement);
  expect(app.host.style.getPropertyValue('position')).toBe('fixed');
  expect(app.host.style.getPropertyPriority('position')).toBe('important');
  expect(app.host.style.getPropertyValue('z-index')).toBe('999999');
  expect(app.host.style.getPropertyValue('pointer-events')).toBe('none');
});

test('test_widget_nodes_are_not_reachable_from_document_queries', async () => {
  const app = mount();
  const ui = within(widgetRoot(app));
  const toggle = await waitFor(() => ui.getByRole('button', { name: 'Abrir asistente HCAI' }));

  // Assertions: el widget existe dentro del shadowRoot pero es invisible para el documento principal.
  expect(toggle).toBeTruthy();
  expect(document.querySelector('[aria-label="Abrir asistente HCAI"]')).toBeNull();
  expect(document.querySelector('[data-hcai-root]')).toBeNull();
  expect(document.body.innerHTML).not.toContain('Asistente HCAI');
  expect(app.shadowRoot.querySelector('[aria-label="Abrir asistente HCAI"]')).toBe(toggle);
});

test('test_widget_does_not_alter_native_dom_or_document_styles', async () => {
  const bodyBefore = document.body.innerHTML;
  const headStylesBefore = document.head.querySelectorAll('style, link[rel="stylesheet"]').length;
  const sheetsBefore = document.styleSheets.length;

  const app = mount();
  await waitFor(() => within(widgetRoot(app)).getByRole('button', { name: 'Abrir asistente HCAI' }));

  // Assertions: el cuerpo nativo, <head> y las hojas del documento permanecen idénticos.
  expect(document.body.innerHTML).toBe(bodyBefore);
  expect(document.head.querySelectorAll('style, link[rel="stylesheet"]').length).toBe(headStylesBefore);
  expect(document.styleSheets.length).toBe(sheetsBefore);
  const documentCss = Array.from(document.styleSheets).flatMap((s) => Array.from(s.cssRules).map((r) => r.cssText)).join('\n');
  expect(documentCss).not.toContain('tailwindcss');
  expect(documentCss).not.toContain('--tw-');
});

test('test_widget_stylesheet_lives_only_inside_shadow_root', () => {
  const app = mount();

  // La hoja compilada contiene las utilidades del widget (p. ej. .bg-indigo-600) y se aplica solo al shadowRoot.
  expect(compiledCss).toContain('.bg-indigo-600');
  const adopted = (app.shadowRoot as ShadowRoot & { adoptedStyleSheets?: unknown[] }).adoptedStyleSheets ?? [];
  const inlineStyles = app.shadowRoot.querySelectorAll('style');
  expect(adopted.length + inlineStyles.length).toBeGreaterThanOrEqual(1);
  const documentCss = Array.from(document.styleSheets).flatMap((s) => Array.from(s.cssRules).map((r) => r.cssText)).join('\n');
  expect(documentCss).toContain('background: red');      // la hoja de la página sigue siendo la original
  expect(documentCss).not.toContain('--tw-');            // ...y no recibió estilos del widget
});

test('test_same_class_names_do_not_collide_with_the_host_page', async () => {
  // Precondición: la página nativa usa las MISMAS clases utilitarias que el widget (.bg-indigo-600, .w-12).
  const nativeButton = document.getElementById('native-button') as HTMLElement;
  expect(nativeButton.classList.contains('bg-indigo-600')).toBe(true);

  const app = mount();
  const toggle = await waitFor(() => within(widgetRoot(app)).getByRole('button', { name: 'Abrir asistente HCAI' }));

  // Assertions: el widget usa esas clases, pero el documento principal solo "ve" su propio elemento.
  expect(toggle.classList.contains('bg-indigo-600')).toBe(true);
  expect(document.querySelectorAll('.bg-indigo-600')).toHaveLength(1);
  expect(document.querySelectorAll('.bg-indigo-600')[0]).toBe(nativeButton);
  expect(app.shadowRoot.querySelectorAll('.bg-indigo-600')).toHaveLength(1);
  expect(app.shadowRoot.querySelector('.bg-indigo-600')).toBe(toggle);
  expect(nativeButton.closest(`#${HOST_ID}`)).toBeNull();
});

test('test_double_mount_never_duplicates_the_host', () => {
  const first = mount();
  const factory = withShadowContainer<HCAIOverlayProps>(HCAIOverlay, { hostId: HOST_ID, cssText: compiledCss });
  const second = factory({ context, track });

  expect(document.querySelectorAll(`#${HOST_ID}`)).toHaveLength(1);
  expect(document.getElementById(HOST_ID)).toBe(second.host);
  expect(first.host.isConnected).toBe(false);
  second.unmount();
});

test('test_host_is_reattached_when_the_spa_removes_it_and_cleaned_on_unmount', () => {
  const app = mount();
  app.host.remove();
  expect(document.getElementById(HOST_ID)).toBeNull();

  app.ensureAttached();
  expect(document.querySelectorAll(`#${HOST_ID}`)).toHaveLength(1);
  expect(app.host.shadowRoot?.querySelector('[data-hcai-root]')).not.toBeNull(); // el contenido sobrevivió

  app.unmount();
  expect(document.getElementById(HOST_ID)).toBeNull();
  handle = null;
});

test('test_modal_keyboard_events_do_not_reach_the_host_page', async () => {
  // Precondición: el backend indica cold_start_required = true -> el modal se abre sobre la interfaz.
  const pageKeyListener = jest.fn();
  document.addEventListener('keydown', pageKeyListener);
  const app = mount({ idHash: 'a'.repeat(64), coldStartRequired: true });
  const dialog = await waitFor(() => within(widgetRoot(app)).getByRole('dialog'));
  expect(dialog.getAttribute('aria-modal')).toBe('true');

  // Ejecución: el usuario pulsa teclas dentro del modal (composed: true cruza la frontera del shadow DOM).
  const radio = within(dialog).getAllByRole('radio')[0];
  radio.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, composed: true }));
  radio.dispatchEvent(new KeyboardEvent('keydown', { key: 'j', bubbles: true, composed: true }));

  // Assertions: los atajos de Classroom no reciben esas teclas.
  expect(pageKeyListener).not.toHaveBeenCalled();
  document.removeEventListener('keydown', pageKeyListener);
});

test('test_widget_is_hidden_outside_a_course_without_touching_the_page', async () => {
  const app = mount();
  app.render({ context: { ...context, courseId: null, view: 'home', url: 'https://classroom.google.com/u/0/h' }, track });

  await waitFor(() => expect(within(widgetRoot(app)).queryByRole('button', { name: 'Abrir asistente HCAI' })).toBeNull());
  expect(document.getElementById(HOST_ID)).toBe(app.host);
});
