/**
 * Panel de la ruta por temas (rediseño). Sustituye al panel de Bloom global y tarjetas sueltas.
 *
 * Pantallas: Mis cursos → Nivelación (opcional) → Mi ruta → Tema → Comprobar / Practicar / Suficiencia → Cierre,
 * más el reto de cada unidad (Demostrar). El estudiante siempre decide: nada se impone ni se bloquea por la IA.
 */
import { useCallback, useEffect, useState } from 'react';
import type { ClassroomContext } from '../../content/domObserver';
import type { TrackFn } from '../../types/telemetry';
import type { Cierre, CierreRepaso, CursoRegistrado, PreguntaRepaso, TipoQuiz } from '../../types/ruta';
import { ErrorApi, get, mensajeError, post } from './api';
import { CONSENTIMIENTO_KEY, PantallaConsentimiento, VERSION_CONSENTIMIENTO } from './PantallaConsentimiento';
import { PantallaSUS } from './PantallaSUS';
import { PantallaCierre } from './PantallaCierre';
import { PantallaCursos } from './PantallaCursos';
import { PantallaNivelacion } from './PantallaNivelacion';
import { PantallaQuiz } from './PantallaQuiz';
import { PantallaRepaso } from './PantallaRepaso';
import { PantallaRuta } from './PantallaRuta';
import { PantallaTema } from './PantallaTema';

export interface PanelRutaProps {
  context: ClassroomContext | null;
  track: TrackFn;
}

export type Vista =
  | { p: 'cursos' }
  | { p: 'nivelacion'; silaboId: number }
  | { p: 'ruta'; silaboId: number }
  | { p: 'tema'; silaboId: number; clave: string }
  | { p: 'quiz'; silaboId: number; clave: string; tipo: TipoQuiz; titulo: string; repaso?: { temaId: string; preguntas: PreguntaRepaso[] } }
  | { p: 'repaso'; silaboId: number; temaId: string; resultado?: CierreRepaso }
  | { p: 'cierre'; silaboId: number; clave: string; tipo: TipoQuiz; titulo: string; cierre: Cierre }
  | { p: 'sus' };

export interface Navegacion {
  idHash: string;
  ir: (vista: Vista) => void;
  reemplazar: (vista: Vista) => void;
  volverA: (p: Vista['p']) => void;
  cabecera: (titulo: string, sub?: string) => void;
  context: ClassroomContext | null;
  /** Tras el retiro del estudio: se olvida la sesión y se vuelve a pedir el consentimiento. */
  alRetirarse: () => void;
}

const ABIERTO_KEY = 'ruta.panelAbierto';

export function PanelRuta({ context }: PanelRutaProps): JSX.Element | null {
  const [abierto, setAbierto] = useState<boolean>(() => {
    try {
      return sessionStorage.getItem(ABIERTO_KEY) === '1';
    } catch {
      return false;
    }
  });
  const [idHash, setIdHash] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pila, setPila] = useState<Vista[]>([]);
  const [titulo, setTitulo] = useState<[string, string]>(['Ruta de aprendizaje', '']);
  const [consentido, setConsentido] = useState<boolean | null>(null);
  const email = context?.userEmail ?? null;

  useEffect(() => {
    chrome.storage.local.get(CONSENTIMIENTO_KEY)
      .then((r) => setConsentido((r[CONSENTIMIENTO_KEY] as { version?: string } | undefined)?.version === VERSION_CONSENTIMIENTO))
      .catch(() => setConsentido(false));
  }, []);

  useEffect(() => {
    try {
      sessionStorage.setItem(ABIERTO_KEY, abierto ? '1' : '0');
    } catch {
      /* almacenamiento bloqueado: solo se pierde la preferencia */
    }
  }, [abierto]);

  // Identidad: el correo solo viaja al backend, que lo seudonimiza con HMAC-SHA256.
  const [loginPendiente, setLoginPendiente] = useState(false);

  const iniciarSesion = useCallback((interactivo: boolean) => {
    if (!email) return;
    setLoginPendiente(false);
    post<{ id_hash: string }>('/ruta/sesion', { raw_user_id: email, consentimiento: VERSION_CONSENTIMIENTO, interactivo })
      .then((r) => setIdHash(r.id_hash))
      .catch((e: unknown) => {
        if (e instanceof ErrorApi && e.status === 403) {
          // El servidor no tiene registrado el consentimiento (por ejemplo, tras un retiro): se vuelve a pedir.
          void chrome.storage.local.remove(CONSENTIMIENTO_KEY);
          setConsentido(false);
        } else if (e instanceof ErrorApi && e.status === 401 && e.message === 'login_requerido') {
          setLoginPendiente(true); // primera vez en este navegador: inicio de sesión con Google
        } else {
          setError(mensajeError(e));
        }
      });
  }, [email]);

  useEffect(() => {
    if (!email || !abierto || idHash || !consentido) return;
    iniciarSesion(false);
  }, [email, abierto, idHash, consentido, iniciarSesion]);

  const alRetirarse = useCallback(() => {
    setIdHash(null);
    setPila([]);
    setConsentido(false);
  }, []);

  // Primera vista: si la página es un curso ya registrado, se abre su ruta; si no, Mis cursos.
  useEffect(() => {
    if (!idHash || pila.length > 0) return;
    get<CursoRegistrado[]>(`/ruta/cursos/${idHash}`)
      .then((cursos) => {
        const actual = cursos.find((c) => c.curso_classroom && c.curso_classroom === context?.courseId);
        setPila(actual ? [{ p: 'cursos' }, { p: 'ruta', silaboId: actual.silabo_id }] : [{ p: 'cursos' }]);
      })
      .catch((e: unknown) => setError(mensajeError(e)));
  }, [idHash, pila.length, context?.courseId]);

  const ir = useCallback((vista: Vista) => setPila((p) => [...p, vista]), []);
  const reemplazar = useCallback((vista: Vista) => setPila((p) => [...p.slice(0, -1), vista]), []);
  const volverA = useCallback(
    (destino: Vista['p']) =>
      setPila((p) => {
        const i = p.map((v) => v.p).lastIndexOf(destino);
        return i >= 0 ? p.slice(0, i + 1) : p;
      }),
    [],
  );
  const cabecera = useCallback((t: string, sub = '') => setTitulo([t, sub]), []);
  const atras = (): void => setPila((p) => (p.length > 1 ? p.slice(0, -1) : p));

  if (!abierto) {
    return (
      <div className="r-root">
        <button type="button" className="r-launcher" onClick={() => setAbierto(true)} aria-label="Abrir ruta de aprendizaje">
          <span aria-hidden="true">▸</span> Mi ruta
        </button>
      </div>
    );
  }

  const vista = pila[pila.length - 1];
  const nav: Navegacion | null = idHash ? { idHash, ir, reemplazar, volverA, cabecera, context, alRetirarse } : null;

  let cuerpo: JSX.Element;
  if (!email) {
    cuerpo = <div className="r-box">Inicia sesión en Classroom para ver tu ruta.</div>;
  } else if (consentido === false) {
    cuerpo = <PantallaConsentimiento alAceptar={() => setConsentido(true)} alRechazar={() => setAbierto(false)} />;
  } else if (loginPendiente) {
    cuerpo = (
      <div className="r-box">
        <div className="r-label">Inicia sesión</div>
        <div className="r-small">
          Entra con la misma cuenta de Google que usas en Classroom ({email}). Solo sirve para identificarte: así tu
          avance te acompaña en cualquier computadora. La extensión no accede a tu correo ni a Classroom.
        </div>
        <button type="button" className="r-btn" onClick={() => iniciarSesion(true)}>Continuar con Google</button>
      </div>
    );
  } else if (!error && !idHash) {
    cuerpo = (
      <div className="r-muted">
        Conectando con el servidor… La primera vez del día puede tardar hasta un minuto mientras el servidor despierta.
      </div>
    );
  } else if (error) {
    cuerpo = (
      <div className="r-error" role="alert">
        {error}{' '}
        <button type="button" className="r-btn link" onClick={() => { setError(null); setIdHash(null); setPila([]); }}>
          Reintentar
        </button>
      </div>
    );
  } else if (!nav || !vista) {
    cuerpo = <div className="r-muted">Cargando…</div>;
  } else {
    switch (vista.p) {
      case 'cursos':
        cuerpo = <PantallaCursos nav={nav} />;
        break;
      case 'nivelacion':
        cuerpo = <PantallaNivelacion nav={nav} silaboId={vista.silaboId} />;
        break;
      case 'ruta':
        cuerpo = <PantallaRuta key={vista.silaboId} nav={nav} silaboId={vista.silaboId} />;
        break;
      case 'tema':
        cuerpo = <PantallaTema key={vista.clave} nav={nav} silaboId={vista.silaboId} clave={vista.clave} />;
        break;
      case 'quiz':
        cuerpo = <PantallaQuiz key={`${vista.clave}-${vista.tipo}`} nav={nav} {...vista} />;
        break;
      case 'cierre':
        cuerpo = <PantallaCierre nav={nav} {...vista} />;
        break;
      case 'repaso':
        cuerpo = <PantallaRepaso key={`${vista.temaId}-${vista.resultado ? 'r' : 'p'}`} nav={nav} {...vista} />;
        break;
      case 'sus':
        cuerpo = <PantallaSUS nav={nav} />;
        break;
    }
  }

  return (
    <div className="r-root">
      <section className="r-panel" role="region" aria-label="Ruta de aprendizaje">
        <div className="r-head">
          {pila.length > 1 && (
            <button type="button" className="r-icon" onClick={atras} aria-label="Volver">←</button>
          )}
          <div className="r-grow">
            <div className="r-t">{titulo[0]}</div>
            {titulo[1] && <div className="r-sub">{titulo[1]}</div>}
          </div>
          <button type="button" className="r-icon" onClick={() => setAbierto(false)} aria-label="Minimizar panel">—</button>
        </div>
        <div className="r-body" aria-live="polite">{cuerpo}</div>
      </section>
    </div>
  );
}
