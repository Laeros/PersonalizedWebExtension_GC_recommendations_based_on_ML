/** Un tema: Aprender, Comprobar, Practicar y (al cerrar la unidad) Demostrar. También sirve para la nivelación. */
import { useEffect, useState } from 'react';
import type { Contenido } from '../../types/ruta';
import { get, mensajeError, post } from './api';
import type { Navegacion } from './PanelRuta';

function oraciones(texto: string): string[] {
  return texto.split(/(?<=[.!?])\s+/).filter(Boolean);
}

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

  const partes = oraciones(c.explicacion ?? '');
  const resto = partes.slice(2).join(' ');
  const pasoActual = c.paso;
  const limitado = c.estado === 'contenido_limitado' || !(c.comprobar?.length);
  const hecho = (p: string): boolean => ['aprender', 'comprobar', 'practicar'].indexOf(pasoActual) > ['aprender', 'comprobar', 'practicar'].indexOf(p);

  return (
    <>
      <div className="r-steps">
        <div className={`r-step ${pasoActual === 'aprender' ? 'cur' : ''}`}>
          <span className={`r-ico ${hecho('aprender') ? 'completado' : 'en_curso'}`}>{hecho('aprender') ? '✓' : '1'}</span>
          <div style={{ fontWeight: 600 }}>Aprender</div>
        </div>
        <button type="button" className={`r-step ${pasoActual === 'comprobar' ? 'cur' : ''}`} disabled={limitado}
          onClick={() => void irA('comprobar')}>
          <span className={`r-ico ${hecho('comprobar') ? 'completado' : 'disponible'}`}>{hecho('comprobar') ? '✓' : '2'}</span>
          <div>
            <div style={{ fontWeight: 600 }}>Comprobar</div>
            {!limitado && <div className="r-small r-muted">{c.comprobar!.length} preguntas, una a la vez</div>}
          </div>
        </button>
        {(c.practicar?.length ?? 0) > 0 && (
          <button type="button" className={`r-step ${pasoActual === 'practicar' ? 'cur' : ''}`} onClick={() => void irA('practicar')}>
            <span className="r-ico disponible">3</span>
            <div><div style={{ fontWeight: 600 }}>Practicar</div><div className="r-small r-muted">Con pistas graduadas</div></div>
          </button>
        )}
        {esTema && (
          <div className="r-step">
            <span className="r-ico bloqueado">★</span>
            <div style={{ fontWeight: 600, color: 'var(--faint)' }}>Demostrar · al cerrar la unidad {c.unidad}</div>
          </div>
        )}
      </div>

      {limitado ? (
        <div className="r-box">
          <div className="r-label">Contenido limitado</div>
          <div className="r-small">Ninguna pregunta de este tema pasó todavía la verificación, así que por ahora solo se muestra el material.</div>
        </div>
      ) : (
        <button type="button" className="r-btn" onClick={() => void irA('comprobar')}>Comprobar lo aprendido</button>
      )}

      <div className="r-label">Paso 1 · Aprender</div>
      <div>{partes.slice(0, 2).join(' ')}</div>
      {resto && (
        <details className="r-more"><summary>Seguir leyendo</summary><div>{resto}</div></details>
      )}
      {c.ejemplo && (
        <details className="r-more"><summary>Ver un ejemplo</summary><div className="r-box">{c.ejemplo}</div></details>
      )}
      {c.cita && (
        <div className="r-quote">
          Del sílabo: «{c.cita}»
          {c.lectura && <div className="r-small" style={{ marginTop: 4 }}>Lectura: {c.lectura}</div>}
        </div>
      )}
      {esTema && !limitado && c.progreso !== 'completado' && (
        <button type="button" className="r-btn link" onClick={() => setYaLoSe(true)}>Ya lo sé: saltar este tema</button>
      )}
    </>
  );
}
