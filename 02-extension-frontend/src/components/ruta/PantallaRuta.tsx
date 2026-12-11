/** Mi ruta: el siguiente paso arriba y los temas del sílabo con su estado debajo (sección 6). */
import { useEffect, useState } from 'react';
import type { Ruta, TemaRuta } from '../../types/ruta';
import { get, mensajeError } from './api';
import type { Navegacion } from './PanelRuta';

const ICONO: Record<TemaRuta['estado'], string> = {
  completado: '✓', saltado: '»', en_curso: '▸', disponible: '', bloqueado: '',
};
const PASO: Record<string, string> = { aprender: 'Aprender', comprobar: 'Comprobar', practicar: 'Practicar' };

export function PantallaRuta({ nav, silaboId }: { nav: Navegacion; silaboId: number }): JSX.Element {
  const [ruta, setRuta] = useState<Ruta | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    get<Ruta>(`/ruta/${nav.idHash}/${silaboId}`)
      .then((r) => {
        setRuta(r);
        nav.cabecera('Mi ruta', `${r.silabo.nombre}${r.semana_actual ? ` · semana ${r.semana_actual}` : ''}`);
      })
      .catch((e: unknown) => setError(mensajeError(e)));
  }, [nav, silaboId]);

  if (error) return <div className="r-error" role="alert">{error}</div>;
  if (!ruta) return <div className="r-muted">Cargando tu ruta…</div>;

  const abrir = (t: TemaRuta): void => nav.ir({ p: 'tema', silaboId, clave: `tema:${t.id}` });
  const repasar = ruta.nivelacion.filter((n) => n.eleccion !== 'claro');

  return (
    <>
      {ruta.siguiente ? (
        <div className="r-box hero">
          <div className="r-label">Siguiente paso</div>
          <div style={{ fontWeight: 700 }}>{ruta.siguiente.nombre}</div>
          <div className="r-small r-muted">{PASO[ruta.siguiente.paso] ?? 'Aprender'}</div>
          <button type="button" className="r-btn" onClick={() => nav.ir({ p: 'tema', silaboId, clave: `tema:${ruta.siguiente!.id}` })}>
            Continuar
          </button>
        </div>
      ) : (
        <div className="r-box hero"><div style={{ fontWeight: 700 }}>Terminaste todos los temas disponibles.</div></div>
      )}

      {(ruta.repasos?.length ?? 0) > 0 && (
        <section className="r-box">
          <div className="r-label">Para repasar</div>
          {ruta.repasos!.slice(0, 4).map((r) => (
            <button key={r.tema_id} type="button" className="r-topic" onClick={() => nav.ir({ p: 'repaso', silaboId, temaId: r.tema_id })}>
              <span className={`r-ico ${r.motivo === 'reforzar' ? 'nivel' : 'disponible'}`}>{r.motivo === 'reforzar' ? '!' : '↻'}</span>
              <span className="r-grow">
                <span style={{ display: 'block', fontWeight: 600 }}>{r.nombre}</span>
                <span className="r-small r-muted">
                  {r.motivo === 'reforzar' ? 'Por reforzar: ' : 'Para recordar: '}{r.conceptos.slice(0, 3).join(', ')}
                </span>
              </span>
            </button>
          ))}
        </section>
      )}

      <div className="r-row r-small">
        <div className="r-grow"><div className="r-bar"><i style={{ width: `${Math.round((100 * ruta.hechos) / Math.max(1, ruta.total))}%` }} /></div></div>
        <span className="r-muted">{ruta.hechos} de {ruta.total}</span>
      </div>
      <div className="r-legend r-small r-muted">
        <span><span className="r-ico completado">✓</span>hecho</span>
        <span><span className="r-ico saltado">»</span>ya lo sabías</span>
        <span><span className="r-ico disponible" />disponible</span>
        <span><span className="r-ico bloqueado" />bloqueado</span>
      </div>

      {repasar.length > 0 && (
        <div className="r-unit">
          <h3>Nivelación · opcional</h3>
          {repasar.map((n) => (
            <button key={n.id} type="button" className="r-topic"
              onClick={() => nav.ir({ p: 'tema', silaboId, clave: `nivelacion:${n.id}` })}>
              <span className="r-ico nivel">N</span>
              <span>{n.titulo}{n.estado === 'completado' ? ' · hecho' : ''}</span>
            </button>
          ))}
        </div>
      )}

      {ruta.unidades.map((u) => (
        <div key={u.numero} className="r-unit">
          <h3>Unidad {u.numero} · {u.nombre}</h3>
          {u.temas.map((t) => {
            const generando = t.contenido === 'en_generacion';
            return (
              <button key={t.id} type="button" className="r-topic" disabled={t.estado === 'bloqueado' || generando}
                onClick={() => abrir(t)} title={t.estado === 'bloqueado' ? 'Requiere temas anteriores' : undefined}>
                <span className={`r-ico ${t.estado}`}>{ICONO[t.estado]}</span>
                <span>
                  {t.nombre}
                  {t.estado === 'en_curso' && <span className="r-small" style={{ color: 'var(--accent-ink)', fontWeight: 600 }}> · en curso</span>}
                  {t.visto_en_clase && t.estado === 'disponible' && <span className="r-small r-muted"> · visto en clase</span>}
                  {generando && <span className="r-small r-muted"> · preparando contenido</span>}
                </span>
              </button>
            );
          })}
          {u.reto !== 'en_generacion' && (
            <button type="button" className="r-topic" disabled={!u.reto_disponible}
              onClick={() => nav.ir({ p: 'quiz', silaboId, clave: `reto:${u.numero}`, tipo: 'reto', titulo: `Reto de la unidad ${u.numero}` })}
              title={u.reto_disponible ? undefined : 'Se habilita al terminar los temas de la unidad'}>
              <span className={`r-ico ${u.reto_disponible ? 'disponible' : 'bloqueado'}`}>★</span>
              <span>Demostrar: reto de la unidad {u.numero}</span>
            </button>
          )}
        </div>
      ))}
    </>
  );
}
