/**
 * Cliente de la API de la ruta por temas. Se ejecuta en el service worker (host_permissions evita CORS).
 *
 * - Solo acepta rutas de /api/v1/ruta y /api/v1/silabos: el content script no puede usar el worker como proxy.
 * - Sesión del piloto: el backend entrega un token al vincular la instalación (primer uso, con consentimiento).
 *   El worker lo guarda en chrome.storage.local junto al id_hash y lo agrega como X-Ruta-Token a cada petición;
 *   el token nunca pasa por la página.
 * - Clave propia de Gemini: si el estudiante la guardó, se agrega como X-Gemini-Key solo al subir o reanudar un sílabo.
 * - La primera conexión espera hasta 75 s: el alojamiento gratuito duerme el servidor tras un rato sin uso.
 * Ninguna función lanza excepciones.
 */
import type { RutaApiResult } from '../types/ruta';
import { API_BASE_URL } from './apiService';

export const RUTA_TIMEOUT_MS = 15_000;
const SESION_TIMEOUT_MS = 75_000;
const UPLOAD_TIMEOUT_MS = 90_000;
const RUTA_PERMITIDA = /^\/api\/v1\/(ruta|silabos)(\/[A-Za-z0-9_:%.-]+)*$/;
const RUTA_REANUDAR = /^\/api\/v1\/silabos\/\d+\/reanudar$/;
const RUTA_SILABOS = /^\/api\/v1\/silabos(\/|$)/;
const ID_HASH = /\b[0-9a-f]{64}\b/;
export const CLAVE_GEMINI_KEY = 'ruta.claveGemini';
const GOOGLE_CLIENT_ID: string = import.meta.env.VITE_GOOGLE_CLIENT_ID ?? '';
const SESIONES_KEY = 'ruta.sesiones'; // { [huella del correo]: { idHash, token } }
const ACTUAL_KEY = 'ruta.sesionActual'; // { idHash, token }

interface Sesion {
  idHash: string;
  token: string;
}

export function rutaPermitida(ruta: string): boolean {
  return RUTA_PERMITIDA.test(ruta) && !ruta.includes('..');
}

async function leer<T>(clave: string): Promise<T | null> {
  try {
    const r = await chrome.storage.local.get(clave);
    return (r[clave] as T | undefined) ?? null;
  } catch {
    return null;
  }
}

/** Huella del correo para encontrar la sesión guardada sin escribir el correo en disco. */
async function huella(correo: string): Promise<string> {
  const datos = new TextEncoder().encode(correo.trim().toLowerCase());
  const digest = await crypto.subtle.digest('SHA-256', datos);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

async function tokenPara(idHash: string | null): Promise<string | null> {
  const actual = await leer<Sesion>(ACTUAL_KEY);
  if (actual && (!idHash || actual.idHash === idHash)) return actual.token;
  const sesiones = (await leer<Record<string, Sesion>>(SESIONES_KEY)) ?? {};
  return Object.values(sesiones).find((s) => s.idHash === idHash)?.token ?? null;
}

async function pedir(ruta: string, init: RequestInit, timeoutMs: number): Promise<RutaApiResult> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE_URL}${ruta}`, {
      ...init,
      signal: controller.signal,
      credentials: 'omit',
      cache: 'no-store',
    });
    let data: unknown = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    if (!response.ok) {
      const detalle = typeof data === 'object' && data !== null && 'detail' in data ? (data as { detail: unknown }).detail : null;
      return {
        ok: false,
        status: response.status,
        data: null,
        error: typeof detalle === 'string' ? detalle : `El servidor respondió ${response.status}.`,
      };
    }
    return { ok: true, status: response.status, data, error: null };
  } catch {
    return {
      ok: false,
      status: null,
      data: null,
      error: controller.signal.aborted ? 'El servidor tardó demasiado en responder.' : 'No fue posible contactar al servidor.',
    };
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Inicio de sesión con Google (OpenID Connect, alcances "openid email"). Devuelve el id_token que el backend verifica.
 * Sin `interactivo`, intenta en silencio (funciona si el estudiante ya inició sesión antes en este navegador).
 */
async function idTokenDeGoogle(correo: string, interactivo: boolean): Promise<{ id_token: string; nonce: string } | null> {
  const nonce = crypto.randomUUID();
  const parametros = new URLSearchParams({
    client_id: GOOGLE_CLIENT_ID,
    response_type: 'id_token',
    redirect_uri: chrome.identity.getRedirectURL(),
    scope: 'openid email',
    nonce,
    prompt: interactivo ? 'select_account' : 'none',
  });
  if (correo) parametros.set('login_hint', correo);
  try {
    const respuesta = await chrome.identity.launchWebAuthFlow({
      url: `https://accounts.google.com/o/oauth2/v2/auth?${parametros.toString()}`,
      interactive: interactivo,
    });
    const idToken = respuesta ? new URLSearchParams(new URL(respuesta).hash.slice(1)).get('id_token') : null;
    return idToken ? { id_token: idToken, nonce } : null;
  } catch {
    return null; // el estudiante cerró la ventana o no hay sesión de Google previa
  }
}

async function sesion(cuerpo: Record<string, unknown>): Promise<RutaApiResult> {
  const correo = typeof cuerpo.raw_user_id === 'string' ? cuerpo.raw_user_id : '';
  const interactivo = cuerpo.interactivo === true;
  const clave = await huella(correo);
  const sesiones = (await leer<Record<string, Sesion>>(SESIONES_KEY)) ?? {};
  const previa = sesiones[clave];
  const base = { raw_user_id: correo, consentimiento: cuerpo.consentimiento ?? null };
  const enviar = (extra: Record<string, unknown>): Promise<RutaApiResult> => pedir('/api/v1/ruta/sesion', {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...base, ...extra }),
  }, SESION_TIMEOUT_MS);

  // 1. Sesión guardada en este navegador (o modo demo, que identifica por el correo de Classroom).
  let r = await enviar({ token: previa?.token ?? null });
  // 2. Si el servidor pide iniciar sesión, se usa la cuenta de Google (en silencio si ya se hizo antes).
  if (!r.ok && r.status === 401 && r.error === 'login_requerido' && GOOGLE_CLIENT_ID) {
    const google = await idTokenDeGoogle(correo, interactivo);
    if (!google) return { ok: false, status: 401, data: null, error: 'login_requerido' };
    r = await enviar(google);
  }
  if (r.ok) {
    const datos = r.data as { id_hash: string; token: string };
    const nueva = { idHash: datos.id_hash, token: datos.token };
    await chrome.storage.local.set({ [SESIONES_KEY]: { ...sesiones, [clave]: nueva }, [ACTUAL_KEY]: nueva });
    return { ...r, data: { id_hash: datos.id_hash } }; // el token no vuelve a la página
  }
  return r;
}

async function olvidarSesion(idHash: string): Promise<void> {
  const sesiones = (await leer<Record<string, Sesion>>(SESIONES_KEY)) ?? {};
  const restantes = Object.fromEntries(Object.entries(sesiones).filter(([, s]) => s.idHash !== idHash));
  await chrome.storage.local.set({ [SESIONES_KEY]: restantes });
  await chrome.storage.local.remove([ACTUAL_KEY, 'ruta.consentimiento']);
}

export async function llamarRuta(metodo: 'GET' | 'POST', ruta: string, cuerpo?: unknown): Promise<RutaApiResult> {
  if (!rutaPermitida(ruta)) {
    return { ok: false, status: null, data: null, error: 'Ruta no permitida.' };
  }
  const datos = (typeof cuerpo === 'object' && cuerpo !== null ? cuerpo : {}) as Record<string, unknown>;
  if (metodo === 'POST' && ruta === '/api/v1/ruta/sesion') return sesion(datos);

  const idHash = ID_HASH.exec(ruta)?.[0] ?? (typeof datos.id_hash === 'string' ? datos.id_hash : null);
  const headers: Record<string, string> = { Accept: 'application/json' };
  const token = await tokenPara(idHash);
  if (token) headers['X-Ruta-Token'] = token;
  if (RUTA_SILABOS.test(ruta)) {
    const actual = await leer<Sesion>(ACTUAL_KEY);
    if (actual) {
      headers['X-Ruta-Id'] = actual.idHash;
      headers['X-Ruta-Token'] = actual.token;
    }
  }
  const init: RequestInit = { method: metodo, headers };
  if (metodo === 'POST') {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(datos);
    if (RUTA_REANUDAR.test(ruta)) {
      const clave = await leer<string>(CLAVE_GEMINI_KEY);
      if (clave) headers['X-Gemini-Key'] = clave;
    }
  }
  const r = await pedir(ruta, init, RUTA_TIMEOUT_MS);
  if (r.ok && ruta === '/api/v1/ruta/retiro' && idHash) await olvidarSesion(idHash);
  return r;
}

/** Sube el PDF. `codigoEsperado` es el código del curso de Classroom donde se subió: el backend rechaza otro curso. */
export async function subirSilabo(pdfBase64: string, codigoEsperado?: string, periodo?: string): Promise<RutaApiResult> {
  const binario = atob(pdfBase64);
  const bytes = new Uint8Array(binario.length);
  for (let i = 0; i < binario.length; i += 1) bytes[i] = binario.charCodeAt(i);
  const form = new FormData();
  form.append('archivo', new Blob([bytes], { type: 'application/pdf' }), 'silabo.pdf');
  if (codigoEsperado) form.append('codigo_esperado', codigoEsperado);
  if (periodo) form.append('periodo', periodo);
  const headers: Record<string, string> = { Accept: 'application/json' };
  const actual = await leer<Sesion>(ACTUAL_KEY);
  if (actual) {
    headers['X-Ruta-Id'] = actual.idHash;
    headers['X-Ruta-Token'] = actual.token;
  }
  const clave = await leer<string>(CLAVE_GEMINI_KEY);
  if (clave) headers['X-Gemini-Key'] = clave;
  return pedir('/api/v1/silabos', { method: 'POST', body: form, headers }, UPLOAD_TIMEOUT_MS);
}
