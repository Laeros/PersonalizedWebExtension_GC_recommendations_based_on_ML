/** Nivelación opcional: por cada curso prerrequisito y competencia previa (sección 4.1). Nunca bloquea la ruta. */
import { useEffect, useState } from 'react';
import type { EleccionNivelacion, Ruta } from '../../types/ruta';
import { get, mensajeError, post } from './api';
import type { Navegacion } from './PanelRuta';

const OPCIONES: Array<[EleccionNivelacion, string]> = [
  ['claro', 'Lo tengo claro'], ['repasar', 'Quiero repasar'], ['comprobar', 'Comprobarlo'],
];

export function PantallaNivelacion({ nav, silaboId }: { nav: Navegacion; silaboId: number }): JSX.Element {
  const [ruta, setRuta] = useState<Ruta | null>(null);
  const [elecciones, setElecciones] = useState<Record<string, EleccionNivelacion>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    get<Ruta>(`/ruta/${nav.idHash}/${silaboId}`)
      .then((r) => {
        setRuta(r);
        setElecciones(Object.fromEntries(r.nivelacion.map((n) => [n.id, n.eleccion])));
        nav.cabecera('Antes de empezar', r.silabo.nombre);
      })
      .catch((e: unknown) => setError(mensajeError(e)));
  }, [nav, silaboId]);

  const guardar = async (): Promise<void> => {
    try {
      await post('/ruta/nivelacion', { id_hash: nav.idHash, silabo_id: silaboId, elecciones });
      const comprobar = ruta?.nivelacion.find((n) => elecciones[n.id] === 'comprobar');
      nav.reemplazar({ p: 'ruta', silaboId });
      if (comprobar) {
        nav.ir({ p: 'quiz', silaboId, clave: `nivelacion:${comprobar.id}`, tipo: 'nivelacion', titulo: comprobar.titulo });
      }
    } catch (e) {
      setError(mensajeError(e));
    }
  };

  if (error) return <div className="r-error" role="alert">{error}</div>;
  if (!ruta) return <div className="r-muted">Cargando…</div>;
  return (
    <>
      <div className="r-small r-muted">Opcional: marca lo que quieras repasar antes de empezar.</div>
      {ruta.nivelacion.length === 0 && <div className="r-small r-muted">Este curso no tiene temas de nivelación todavía.</div>}
      {ruta.nivelacion.map((n) => (
        <div key={n.id} className="r-box">
          <div className="r-label">{n.origen === 'curso_prerrequisito' ? 'Curso prerrequisito' : 'Competencia previa del sílabo'}</div>
          <div>{n.titulo.replace(/^Repaso de /, '')}</div>
          <div className="r-seg">
            {OPCIONES.map(([v, l]) => (
              <button key={v} type="button" aria-pressed={elecciones[n.id] === v}
                onClick={() => setElecciones((e) => ({ ...e, [n.id]: v }))}>{l}</button>
            ))}
          </div>
          {elecciones[n.id] === 'comprobar' && (
            <div className="r-small r-muted">5 preguntas cortas. Si fallas varias, te sugerimos el tema de nivelación.</div>
          )}
        </div>
      ))}
      <button type="button" className="r-btn" onClick={() => void guardar()}>Ver mi ruta</button>
    </>
  );
}
