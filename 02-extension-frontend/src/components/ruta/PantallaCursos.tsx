/** Mis cursos: registrados y por agregar desde las tarjetas de Classroom (sección 4.1). */
import { useEffect, useRef, useState } from 'react';
import { leerCursosClassroom, type CursoClassroom } from '../../content/domObserver';
import type { CursoRegistrado, Emparejamiento, EstadoSilabo } from '../../types/ruta';
import { get, mensajeError, post, subirPdf } from './api';
import { ClaveGemini } from './ClaveGemini';
import type { Navegacion } from './PanelRuta';

const CACHE_KEY = 'ruta.cursosClassroom';
// La generación tarda más de 10 min: consultar más seguido solo gasta transferencia de la base de datos.
const INTERVALO_MS = 15_000;

async function cursosClassroom(enInicio: boolean): Promise<CursoClassroom[]> {
  let guardados: CursoClassroom[] = [];
  try {
    const r = await chrome.storage.local.get(CACHE_KEY);
    guardados = Array.isArray(r[CACHE_KEY]) ? (r[CACHE_KEY] as CursoClassroom[]) : [];
  } catch {
    /* sin almacenamiento: se usan solo los de la página */
  }
  if (!enInicio) return guardados;
  const leidos = leerCursosClassroom(document);
  if (leidos.length) {
    try {
      await chrome.storage.local.set({ [CACHE_KEY]: leidos });
    } catch {
      /* se ignora */
    }
    return leidos;
  }
  return guardados;
}

interface Fila extends Emparejamiento {
  classroomId: string;
}

/** Estado de la generación de un sílabo subido desde una tarjeta. */
interface Generacion {
  silaboId: number;
  estado: 'subiendo' | 'generando' | 'sin_cuota' | 'error';
  motivo?: EstadoSilabo['motivo'];
  texto: string;
}

const PAUSA: Record<string, string> = {
  cuota: 'Se agotó la cuota gratuita de la IA del proyecto. Lo ya generado se conserva: puedes continuar más tarde o ahora con tu propia clave.',
  clave_invalida: 'Google rechazó la clave de Gemini. Revísala o usa otra para continuar.',
  error: 'La generación se interrumpió. Lo ya generado se conserva.',
};

export function PantallaCursos({ nav }: { nav: Navegacion }): JSX.Element {
  const [registrados, setRegistrados] = useState<CursoRegistrado[] | null>(null);
  const [filas, setFilas] = useState<Fila[]>([]);
  const [marcados, setMarcados] = useState<Record<string, boolean>>({});
  const [inicio, setInicio] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [gen, setGen] = useState<Record<string, Generacion>>({});
  const [avisoFila, setAvisoFila] = useState<Record<string, string>>({});
  const [guardando, setGuardando] = useState(false);
  const temporizadores = useRef<Record<string, number>>({});
  const enInicio = nav.context?.view === 'home';

  useEffect(() => {
    nav.cabecera('Mis cursos', 'Elige los de tu semestre actual');
  }, [nav]);

  const actualizarGen = (id: string, g: Generacion | null): void =>
    setGen((x) => {
      const y = { ...x };
      if (g) y[id] = g;
      else delete y[id];
      return y;
    });

  const detener = (id: string): void => {
    clearInterval(temporizadores.current[id]);
    delete temporizadores.current[id];
  };

  const seguir = (id: string, silaboId: number): void => {
    if (temporizadores.current[id]) return;
    temporizadores.current[id] = window.setInterval(async () => {
      try {
        const e = await get<EstadoSilabo>(`/silabos/${silaboId}`);
        if (e.estado === 'listo') {
          detener(id);
          actualizarGen(id, null);
          void cargar();
        } else if (e.estado === 'sin_cuota' || e.estado === 'error') {
          detener(id);
          actualizarGen(id, { silaboId, estado: e.estado, motivo: e.motivo, texto: PAUSA[e.motivo ?? 'error'] ?? PAUSA.error });
        } else {
          const a = e.avance;
          actualizarGen(id, {
            silaboId, estado: 'generando',
            texto: a && a.total ? `Generando contenido: ${a.listos} de ${a.total}` : 'Leyendo el sílabo y armando los temas…',
          });
        }
      } catch {
        /* se reintenta en el siguiente ciclo */
      }
    }, INTERVALO_MS);
  };

  const cargar = async (): Promise<void> => {
    try {
      const mios = await get<CursoRegistrado[]>(`/ruta/cursos/${nav.idHash}`);
      setRegistrados(mios);
      const ya = new Set(mios.map((c) => c.curso_classroom));
      const deClassroom = (await cursosClassroom(enInicio)).filter((c) => !ya.has(c.id));
      if (!deClassroom.length) {
        setFilas([]);
        return;
      }
      const emp = await post<Emparejamiento[]>('/ruta/cursos/emparejar', { nombres: deClassroom.map((c) => c.nombre) });
      const nuevas = emp.map((e, i) => ({ ...e, classroomId: deClassroom[i].id }));
      setFilas(nuevas);
      // Generaciones ya en marcha o en pausa (por ejemplo, tras recargar la página).
      for (const f of nuevas) {
        const s = f.silabo;
        if (!s || s.estado === 'listo') continue;
        if (s.estado === 'generando') {
          actualizarGen(f.classroomId, { silaboId: s.id, estado: 'generando', texto: 'Generando contenido…' });
          seguir(f.classroomId, s.id);
        } else {
          const e = await get<EstadoSilabo>(`/silabos/${s.id}`);
          actualizarGen(f.classroomId, { silaboId: s.id, estado: e.estado === 'sin_cuota' ? 'sin_cuota' : 'error',
            motivo: e.motivo, texto: PAUSA[e.motivo ?? 'error'] ?? PAUSA.error });
        }
      }
    } catch (e) {
      setError(mensajeError(e));
    }
  };

  useEffect(() => {
    void cargar();
    const timers = temporizadores.current;
    return () => Object.values(timers).forEach((t) => clearInterval(t));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nav.idHash, enInicio]);

  const subir = async (fila: Fila, archivo: File | undefined): Promise<void> => {
    if (!archivo) return;
    setAvisoFila((a) => ({ ...a, [fila.classroomId]: '' }));
    actualizarGen(fila.classroomId, { silaboId: 0, estado: 'subiendo', texto: 'Subiendo y leyendo el sílabo…' });
    try {
      const r = await subirPdf<{ silabo_id: number; estado: string; en_cache: boolean }>(archivo, fila.codigo ?? undefined);
      if (r.estado === 'listo') {
        actualizarGen(fila.classroomId, null);
        void cargar();
      } else {
        actualizarGen(fila.classroomId, { silaboId: r.silabo_id, estado: 'generando', texto: 'Leyendo el sílabo y armando los temas…' });
        seguir(fila.classroomId, r.silabo_id);
      }
    } catch (e) {
      actualizarGen(fila.classroomId, null);
      setAvisoFila((a) => ({ ...a, [fila.classroomId]: mensajeError(e) }));
    }
  };

  const reanudar = async (id: string, g: Generacion): Promise<void> => {
    try {
      await post(`/silabos/${g.silaboId}/reanudar`, {});
      actualizarGen(id, { ...g, estado: 'generando', texto: 'Reanudando la generación…' });
      seguir(id, g.silaboId);
    } catch (e) {
      setAvisoFila((a) => ({ ...a, [id]: mensajeError(e) }));
    }
  };

  const agregar = async (): Promise<void> => {
    const elegidos = filas.filter((f) => marcados[f.classroomId] && f.silabo?.estado === 'listo');
    if (!elegidos.length) return;
    setGuardando(true);
    try {
      for (const f of elegidos) {
        await post('/ruta/cursos', {
          id_hash: nav.idHash, silabo_id: f.silabo!.id, curso_classroom: f.classroomId, fecha_inicio: inicio || null,
        });
      }
      nav.ir({ p: 'nivelacion', silaboId: elegidos[0].silabo!.id });
    } catch (e) {
      setError(mensajeError(e));
    } finally {
      setGuardando(false);
    }
  };

  if (error) return <div className="r-error" role="alert">{error}</div>;
  if (!registrados) return <div className="r-muted">Cargando tus cursos…</div>;
  const seleccionables = filas.filter((f) => marcados[f.classroomId] && f.silabo?.estado === 'listo').length;
  const hayPausaPorClave = Object.values(gen).some((g) => g.estado === 'sin_cuota');

  return (
    <>
      {registrados.length > 0 && (
        <>
          <div className="r-label">Tus cursos</div>
          {registrados.map((c) => (
            <button key={c.silabo_id} type="button" className="r-box" style={{ textAlign: 'left', background: 'var(--surface)' }}
              onClick={() => nav.ir({ p: 'ruta', silaboId: c.silabo_id })}>
              <div className="r-row">
                <div className="r-grow">
                  <div style={{ fontWeight: 600 }}>{c.nombre}</div>
                  <div className="r-small r-muted">{c.codigo} · {c.periodo} · {c.hechos} de {c.temas} temas</div>
                </div>
                <span aria-hidden="true">›</span>
              </div>
              <div className="r-bar"><i style={{ width: `${Math.round((100 * c.hechos) / Math.max(1, c.temas))}%` }} /></div>
            </button>
          ))}
        </>
      )}

      <div className="r-label">Agregar desde Classroom</div>
      {filas.length === 0 && (
        <div className="r-small r-muted">
          {enInicio ? 'No hay cursos nuevos en esta página.' : 'Abre la página principal de Classroom para ver tus cursos.'}
        </div>
      )}
      {filas.map((f) => {
        const listo = f.silabo?.estado === 'listo';
        const g = gen[f.classroomId];
        const aviso = avisoFila[f.classroomId];
        return (
          <div key={f.classroomId} className="r-box">
            <label className="r-row" style={{ cursor: listo ? 'pointer' : 'default' }}>
              <input type="checkbox" className="r-check" disabled={!listo} checked={!!marcados[f.classroomId]}
                onChange={(e) => setMarcados((m) => ({ ...m, [f.classroomId]: e.target.checked }))} />
              <div className="r-grow">
                <div style={{ fontWeight: 600, color: f.codigo ? undefined : 'var(--faint)' }}>{f.nombre_classroom}</div>
                <div className="r-small r-muted">
                  {f.codigo ? `${f.codigo}${f.silabo ? ` · ${f.silabo.periodo}${f.silabo.temas ? ` · ${f.silabo.temas} temas` : ''}` : ''}` : 'No está en la malla curricular'}
                </div>
              </div>
              {listo && <span className="r-status ok">Listo</span>}
              {f.codigo && !listo && !g && <span className="r-status wait">Sin sílabo</span>}
              {g && (g.estado === 'generando' || g.estado === 'subiendo') && <span className="r-status warn">Generando</span>}
              {g && (g.estado === 'sin_cuota' || g.estado === 'error') && <span className="r-status warn">En pausa</span>}
            </label>
            {f.codigo && !listo && (
              <div className="r-small" style={{ display: 'grid', gap: 6 }}>
                {g ? <span className="r-muted">{g.texto}</span> : (
                  <label className="r-muted">
                    Sube el sílabo de este curso en PDF: la primera vez tarda unos minutos y luego queda listo para todos.{' '}
                    <input type="file" accept="application/pdf" aria-label={`Sílabo de ${f.nombre_classroom}`}
                      onChange={(e) => void subir(f, e.target.files?.[0])} />
                  </label>
                )}
                {g && (g.estado === 'sin_cuota' || g.estado === 'error') && (
                  <button type="button" className="r-btn ghost" onClick={() => void reanudar(f.classroomId, g)}>
                    Continuar la generación
                  </button>
                )}
                {aviso && <span style={{ color: 'var(--warn)' }} role="alert">{aviso}</span>}
              </div>
            )}
          </div>
        );
      })}
      {hayPausaPorClave && <ClaveGemini />}
      {filas.some((f) => f.silabo?.estado === 'listo') && (
        <>
          <label className="r-small r-muted">
            Inicio de clases (opcional, para marcar lo ya visto)
            <input type="date" className="r-input" value={inicio} onChange={(e) => setInicio(e.target.value)} />
          </label>
          <button type="button" className="r-btn" disabled={!seleccionables || guardando} onClick={() => void agregar()}>
            {guardando ? 'Agregando…' : `Agregar ${seleccionables || ''} curso${seleccionables === 1 ? '' : 's'}`}
          </button>
        </>
      )}
      {!hayPausaPorClave && (
        <details className="r-more"><summary>Usar mi propia clave de Gemini</summary><ClaveGemini /></details>
      )}
      <Piloto nav={nav} />
    </>
  );
}

/** Encuesta de usabilidad y retiro voluntario del estudio. */
function Piloto({ nav }: { nav: Navegacion }): JSX.Element {
  const [respondida, setRespondida] = useState<boolean | null>(null);
  const [confirmar, setConfirmar] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    get<{ respondida: boolean }>(`/ruta/sus/${nav.idHash}`).then((r) => setRespondida(r.respondida)).catch(() => setRespondida(null));
  }, [nav.idHash]);

  const retirarse = async (): Promise<void> => {
    try {
      await post('/ruta/retiro', { id_hash: nav.idHash });
      nav.alRetirarse();
    } catch (e) {
      setError(mensajeError(e));
    }
  };

  return (
    <div className="r-box">
      <div className="r-label">Piloto de la tesis</div>
      {respondida ? (
        <div className="r-small r-muted">Ya respondiste la encuesta de usabilidad. Gracias.</div>
      ) : (
        <button type="button" className="r-btn ghost" onClick={() => nav.ir({ p: 'sus' })}>
          Responder la encuesta de usabilidad (2 min)
        </button>
      )}
      {!confirmar ? (
        <button type="button" className="r-btn link r-small" onClick={() => setConfirmar(true)}>
          Retirarme del estudio y borrar mis datos
        </button>
      ) : (
        <div className="r-small" style={{ display: 'grid', gap: 6 }}>
          <span>Se borrarán tu avance, tus respuestas y tu actividad registrada. No se puede deshacer.</span>
          <button type="button" className="r-btn ghost" onClick={() => void retirarse()}>Sí, borrar mis datos</button>
          <button type="button" className="r-btn link r-small" onClick={() => setConfirmar(false)}>Cancelar</button>
        </div>
      )}
      {error && <div className="r-error" role="alert">{error}</div>}
    </div>
  );
}
