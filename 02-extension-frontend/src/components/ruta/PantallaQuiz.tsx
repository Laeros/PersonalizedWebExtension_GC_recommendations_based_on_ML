/**
 * Una pregunta a la vez. El backend corrige y devuelve la explicación de la opción elegida.
 * Tipos: comprobar, practicar (con pistas), suficiencia («Ya lo sé»), nivelacion, reto (caso integrador) y repaso
 * (preguntas no vistas de los conceptos por reforzar, con pistas; cada una trae la clave del contenido de origen).
 */
import { useEffect, useRef, useState } from 'react';
import type { Cierre, CierreRepaso, Contenido, Correccion, PreguntaPublica, PreguntaRepaso, TipoQuiz } from '../../types/ruta';
import { get, mensajeError, post } from './api';
import type { Navegacion } from './PanelRuta';

interface Props {
  nav: Navegacion;
  silaboId: number;
  clave: string;
  tipo: TipoQuiz;
  titulo: string;
  repaso?: { temaId: string; preguntas: PreguntaRepaso[] };
}

const ENCABEZADO: Record<TipoQuiz, string> = {
  comprobar: 'Comprobar', practicar: 'Practicar', suficiencia: 'Prueba de suficiencia',
  nivelacion: 'Comprobar nivelación', reto: 'Demostrar', repaso: 'Comprobar el repaso',
};
// Tipos en los que se ofrecen las pistas graduadas de cada pregunta.
const CON_PISTAS: TipoQuiz[] = ['practicar', 'repaso'];

export function PantallaQuiz({ nav, silaboId, clave, tipo, titulo, repaso }: Props): JSX.Element {
  const [caso, setCaso] = useState<string | null>(null);
  const [preguntas, setPreguntas] = useState<PreguntaPublica[] | null>(null);
  const [i, setI] = useState(0);
  const [respuestas, setRespuestas] = useState<Record<string, { elegida: number; c: Correccion }>>({});
  const [pistas, setPistas] = useState(0);
  const [reportada, setReportada] = useState<Record<string, boolean>>({});
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const inicio = useRef(Date.now());

  useEffect(() => {
    if (repaso) {
      setPreguntas(repaso.preguntas);
      return;
    }
    get<Contenido>(`/ruta/${nav.idHash}/${silaboId}/contenido/${clave}`)
      .then((c) => {
        setCaso(c.caso ?? null);
        setPreguntas((tipo === 'practicar' ? c.practicar : tipo === 'reto' ? c.preguntas : c.comprobar) ?? []);
      })
      .catch((e: unknown) => setError(mensajeError(e)));
  }, [nav.idHash, silaboId, clave, tipo, repaso]);

  useEffect(() => {
    if (preguntas) nav.cabecera(ENCABEZADO[tipo], `${titulo} · pregunta ${Math.min(i + 1, preguntas.length)} de ${preguntas.length}`);
  }, [nav, preguntas, i, tipo, titulo]);

  useEffect(() => {
    inicio.current = Date.now();
    setPistas(0);
  }, [i]);

  if (error) return <div className="r-error" role="alert">{error}</div>;
  if (!preguntas) return <div className="r-muted">Cargando preguntas…</div>;
  if (!preguntas.length) {
    return (
      <div className="r-box">
        <div className="r-label">Contenido limitado</div>
        <div className="r-small">No hay preguntas verificadas para este paso todavía.</div>
        <button type="button" className="r-btn ghost" onClick={() => nav.volverA('ruta')}>Volver a la ruta</button>
      </div>
    );
  }

  const q = preguntas[i];
  const r = respuestas[q.id];
  // En el repaso cada pregunta puede venir del tema o del material de repaso: se responde con su propia clave.
  const claveDe = (p: PreguntaPublica): string => (p as Partial<PreguntaRepaso>).clave ?? clave;

  const responder = async (elegida: number): Promise<void> => {
    if (r || enviando) return;
    setEnviando(true);
    try {
      const c = await post<Correccion>('/ruta/respuestas', {
        id_hash: nav.idHash, silabo_id: silaboId, clave: claveDe(q), pregunta_id: q.id, tipo, elegida,
        pistas_usadas: pistas, tiempo_ms: Date.now() - inicio.current,
      });
      setRespuestas((x) => ({ ...x, [q.id]: { elegida, c } }));
    } catch (e) {
      setError(mensajeError(e));
    } finally {
      setEnviando(false);
    }
  };

  const terminar = async (): Promise<void> => {
    if (tipo === 'practicar') {
      nav.volverA('ruta');
      return;
    }
    if (repaso) {
      try {
        const resultado = await post<CierreRepaso>('/ruta/repaso/cerrar', {
          id_hash: nav.idHash, silabo_id: silaboId, tema_id: repaso.temaId, preguntas: Object.keys(respuestas),
        });
        nav.reemplazar({ p: 'repaso', silaboId, temaId: repaso.temaId, resultado });
      } catch (e) {
        setError(mensajeError(e));
      }
      return;
    }
    try {
      const cierre = await post<Cierre>('/ruta/cerrar', { id_hash: nav.idHash, silabo_id: silaboId, clave, tipo });
      nav.reemplazar({ p: 'cierre', silaboId, clave, tipo, titulo, cierre });
    } catch (e) {
      setError(mensajeError(e));
    }
  };

  const reportar = async (): Promise<void> => {
    setReportada((x) => ({ ...x, [q.id]: true }));
    await post('/ruta/reportes', { id_hash: nav.idHash, silabo_id: silaboId, clave: claveDe(q), pregunta_id: q.id, motivo: '' }).catch(() => undefined);
  };

  const verif = q.verificacion === 'sympy' ? 'Verificada con SymPy' : 'Verificada a ciegas';
  const verifLargo = q.verificacion === 'sympy'
    ? 'La respuesta se comprobó de forma exacta con SymPy'
    : 'Otro modelo la resolvió sin ver la clave y pasó una rúbrica';

  return (
    <>
      {caso && i === 0 && !r && <div className="r-box hero"><div className="r-label">Caso</div><div>{caso}</div></div>}
      {caso && (i > 0 || r) && (
        <details className="r-more"><summary>Releer el caso</summary><div className="r-box">{caso}</div></details>
      )}
      <div className="r-row">
        <div className="r-dots r-grow" aria-hidden="true">
          {preguntas.map((p, k) => {
            const x = respuestas[p.id];
            return <i key={p.id} className={x ? (x.c.correcta ? 'ok' : 'bad') : k === i ? 'cur' : ''} />;
          })}
        </div>
        <span className="r-verif" title={verifLargo}>✓ {verif}</span>
      </div>
      <div style={{ fontWeight: 600 }}>{q.enunciado}</div>
      <div style={{ display: 'grid', gap: 7 }}>
        {q.opciones.map((o, k) => {
          const clase = !r ? '' : k === r.c.indice_correcto ? 'right' : k === r.elegida ? 'wrong' : '';
          return (
            <button key={k} type="button" className={`r-opt ${clase}`} disabled={!!r || enviando} onClick={() => void responder(k)}>
              {o}
            </button>
          );
        })}
      </div>

      {!r && CON_PISTAS.includes(tipo) && (q.pistas?.length ?? 0) > 0 && (
        <>
          {q.pistas!.slice(0, pistas).map((p, k) => (
            <div key={k} className="r-hint"><b>Pista {k + 1}:</b> {p}</div>
          ))}
          {pistas < q.pistas!.length && (
            <button type="button" className="r-btn link" onClick={() => setPistas((n) => n + 1)}>
              {pistas === 0 ? 'Pedir una pista' : 'Otra pista'}
            </button>
          )}
        </>
      )}
      {!r && tipo !== 'practicar' && (
        <div className="r-small r-muted">
          Concepto: {q.concepto}{(q as Partial<PreguntaRepaso>).vista ? ' · ya la viste antes' : ''}
        </div>
      )}

      {r && (
        <>
          <div className="r-expl">
            <b>{r.c.correcta ? 'Correcto.' : 'No es correcta.'}</b> {r.c.explicacion_elegida}
            {!r.c.correcta && <div style={{ marginTop: 6 }}><b>La correcta:</b> {r.c.explicacion_correcta}</div>}
          </div>
          <div className="r-row">
            <button type="button" className="r-btn link r-small r-grow" disabled={reportada[q.id]} onClick={() => void reportar()}>
              {reportada[q.id] ? 'Gracias: la revisaremos con otros reportes' : 'Reportar pregunta'}
            </button>
            <button type="button" className="r-btn" style={{ width: 'auto' }}
              onClick={() => (i < preguntas.length - 1 ? setI(i + 1) : void terminar())}>
              {i < preguntas.length - 1 ? 'Siguiente' : tipo === 'practicar' ? 'Terminar' : 'Ver resultado'}
            </button>
          </div>
        </>
      )}
    </>
  );
}
