/** Un tema: Aprender, Comprobar, Practicar y (al cerrar la unidad) Demostrar. También sirve para la nivelación. */
import { useEffect, useState } from 'react';
import type { Contenido } from '../../types/ruta';
import { get, mensajeError, post } from './api';
import type { Navegacion } from './PanelRuta';
import { conceptosClave, dividirEjemplo, dividirExplicacion, minutosLectura, resaltar } from './presentacion';


export function PantallaTema({ nav, silaboId, clave }: { nav: Navegacion; silaboId: number; clave: string }): JSX.Element {
  const [c, setC] = useState<Contenido | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [yaLoSe, setYaLoSe] = useState(false);
  const esTema = clave.startsWith('tema:');

  useEffect(() => {
    get<Contenido>(`/ruta/${nav.idHash}/${silaboId}/contenido/${clave}`)
      .then((datos) => {
        setC(datos);
        nav.cabecera(datos.nombre ?? 'Tema', esTema ? `Unidad ${datos.unidad} · nivel esperado: ${datos.nivel_esperado}` : 'Nivelación');
        if (!datos.progreso) {
          void post('/ruta/avanzar', { id_hash: nav.idHash, silabo_id: silaboId, clave, paso: 'aprender' }).catch(() => undefined);
        }
      })
      .catch((e: unknown) => setError(mensajeError(e)));
  }, [nav, silaboId, clave, esTema]);

  if (error) return <div className="r-error" role="alert">{error}</div>;
  if (!c) return <div className="r-muted">Cargando el tema…</div>;

  const titulo = c.nombre ?? '';
  const tipoComprobar = esTema ? 'comprobar' : 'nivelacion';
  const irA = async (paso: 'comprobar' | 'practicar'): Promise<void> => {
    await post('/ruta/avanzar', { id_hash: nav.idHash, silabo_id: silaboId, clave, paso }).catch(() => undefined);
    nav.ir({ p: 'quiz', silaboId, clave, tipo: paso === 'comprobar' ? tipoComprobar : 'practicar', titulo });
  };

  if (yaLoSe) {
    return (
      <div className="r-box hero">
        <div className="r-label">Prueba de suficiencia</div>
        <div>
          {c.comprobar?.length ?? 0} preguntas del nivel esperado ({c.nivel_esperado}). Si alcanzas ese nivel, el tema queda
          como «ya lo sabías» y se desbloquean los que dependen de él.
        </div>
        <button type="button" className="r-btn" onClick={() => nav.ir({ p: 'quiz', silaboId, clave, tipo: 'suficiencia', titulo })}>
          Empezar prueba
        </button>
        <button type="button" className="r-btn ghost" onClick={() => setYaLoSe(false)}>Mejor estudio el tema</button>
      </div>
    );
  }

  const pasoActual = c.paso;
  const limitado = c.estado === 'contenido_limitado' || !(c.comprobar?.length);
  const orden = ['aprender', 'comprobar', 'practicar'];
  const hecho = (p: string): boolean => orden.indexOf(pasoActual) > orden.indexOf(p);
  const nPracticar = c.practicar?.length ?? 0;

  const conceptos = conceptosClave([...(c.comprobar ?? []), ...(c.practicar ?? [])]);
  const { idea, detalle } = dividirExplicacion(c.explicacion ?? '');
  const ejemplo = c.ejemplo ? dividirEjemplo(c.ejemplo) : null;
  const minutos = minutosLectura(c.explicacion, c.ejemplo);
  const conResaltado = (t: string): JSX.Element[] =>
    resaltar(t, conceptos).map((f, i) => (f.resaltado ? <strong key={i} className="r-key">{f.texto}</strong> : <span key={i}>{f.texto}</span>));

  const pasos: { id: 'aprender' | 'comprobar' | 'practicar'; texto: string; deshabilitado?: boolean }[] = [
    { id: 'aprender', texto: 'Aprender' },
    { id: 'comprobar', texto: 'Comprobar', deshabilitado: limitado },
    ...(nPracticar > 0 ? [{ id: 'practicar' as const, texto: 'Practicar' }] : []),
  ];

  return (
    <>
      <nav className="r-stepper" aria-label="Pasos del tema">
        {pasos.map((p, i) => {
          const clase = `r-pill ${p.id === pasoActual ? 'cur' : ''} ${hecho(p.id) ? 'done' : ''}`;
          const contenido = (<><span className="r-pill-n">{hecho(p.id) ? '✓' : i + 1}</span>{p.texto}</>);
          return p.id === 'aprender' ? (
            <span key={p.id} className={clase} aria-current={pasoActual === 'aprender' ? 'step' : undefined}>{contenido}</span>
          ) : (
            <button key={p.id} type="button" className={clase} disabled={p.deshabilitado}
              aria-current={pasoActual === p.id ? 'step' : undefined}
              onClick={() => void irA(p.id as 'comprobar' | 'practicar')}>{contenido}</button>
          );
        })}
      </nav>

      {(c.apoyo_previo?.length ?? 0) > 0 && (
        <section className="r-box r-warn-box">
          <div className="r-small">
            Este tema se apoya en <b>{c.apoyo_previo!.map((a) => a.concepto).join(', ')}</b>, que te quedó por reforzar en
            «{c.apoyo_previo![0].nombre}». Repasarlo primero te puede ayudar; no es obligatorio.
          </div>
          <button type="button" className="r-btn ghost" onClick={() => nav.ir({ p: 'repaso', silaboId, temaId: c.apoyo_previo![0].tema_id })}>
            Repasar primero
          </button>
        </section>
      )}

      <div className="r-meta r-small r-muted">
        <span>Lectura de {minutos} min</span>
        {conceptos.length > 0 && <span>{conceptos.length} conceptos clave</span>}
      </div>

      {idea && (
        <section className="r-idea">
          <div className="r-label">La idea en una frase</div>
          <p>{conResaltado(idea)}</p>
        </section>
      )}

      {conceptos.length > 0 && (
        <section className="r-sec">
          <div className="r-label">Conceptos clave</div>
          <div className="r-chips">{conceptos.map((k) => <span key={k} className="r-chip">{k}</span>)}</div>
        </section>
      )}

      {detalle.length > 0 && (
        <section className="r-sec r-read">
          <div className="r-label">Explicación</div>
          {detalle.map((p, i) => <p key={i}>{conResaltado(p)}</p>)}
        </section>
      )}

      {ejemplo && (
        <section className="r-example">
          <div className="r-example-head">
            Ejemplo{ejemplo.pasos.length > 0 ? ` resuelto · ${ejemplo.pasos.length} pasos` : ''}
          </div>
          {ejemplo.planteamiento && <p className="r-plant">{ejemplo.planteamiento}</p>}
          {ejemplo.pasos.length > 0 ? (
            <ol className="r-pasos">{ejemplo.pasos.map((p, i) => <li key={i}>{p}</li>)}</ol>
          ) : (
            ejemplo.desarrollo.map((p, i) => <p key={i}>{p}</p>)
          )}
        </section>
      )}

      {limitado ? (
        <div className="r-box">
          <div className="r-label">Contenido limitado</div>
          <div className="r-small">Ninguna pregunta de este tema pasó todavía la verificación, así que por ahora solo se muestra el material.</div>
        </div>
      ) : (
        <section className="r-cta">
          <div>
            <div style={{ fontWeight: 700 }}>¿Listo para comprobar?</div>
            <div className="r-small r-muted">{c.comprobar!.length} preguntas, una a la vez. Puedes volver a leer cuando quieras.</div>
          </div>
          <button type="button" className="r-btn" onClick={() => void irA('comprobar')}>Comprobar lo aprendido</button>
          {nPracticar > 0 && (
            <button type="button" className="r-btn ghost" onClick={() => void irA('practicar')}>Practicar con pistas</button>
          )}
          {esTema && c.progreso !== 'completado' && (
            <button type="button" className="r-btn link r-small" onClick={() => setYaLoSe(true)}>Ya lo sé: saltar este tema</button>
          )}
        </section>
      )}

      {c.cita && (
        <div className="r-source">
          <div className="r-label">Fuente en el sílabo</div>
          «{c.cita}»
          {c.lectura && <div style={{ marginTop: 4 }}>Lectura: {c.lectura}</div>}
        </div>
      )}
      {esTema && (
        <div className="r-small r-muted">★ El reto Demostrar se habilita al terminar los temas de la unidad {c.unidad}.</div>
      )}
    </>
  );
}
