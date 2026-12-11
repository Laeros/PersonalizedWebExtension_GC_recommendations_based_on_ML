/** Cierre de tema: nivel alcanzado frente al esperado. Reemplaza a la etiqueta de riesgo (sección 6). */
import { useEffect, useState } from 'react';
import { NIVELES, type Cierre, type TipoQuiz } from '../../types/ruta';
import type { Navegacion } from './PanelRuta';

interface Props {
  nav: Navegacion;
  silaboId: number;
  clave: string;
  tipo: TipoQuiz;
  titulo: string;
  cierre: Cierre;
}

export function PantallaCierre({ nav, silaboId, clave, tipo, titulo, cierre }: Props): JSX.Element {
  const [porQue, setPorQue] = useState(false);
  useEffect(() => {
    nav.cabecera(tipo === 'suficiencia' ? 'Prueba de suficiencia' : `Terminaste: ${titulo}`,
      `${cierre.aciertos} de ${cierre.total} respuestas correctas`);
  }, [nav, tipo, titulo, cierre]);

  const esperado = NIVELES.indexOf(cierre.nivel_esperado);
  const alcanzado = NIVELES.indexOf(cierre.nivel_alcanzado);
  const continuar = (): void => {
    nav.volverA('ruta');
    if (cierre.siguiente) nav.ir({ p: 'tema', silaboId, clave: `tema:${cierre.siguiente.id}` });
  };
  // En un tema, el repaso es adaptativo (otra explicación de lo fallado y preguntas nuevas); en lo demás, se relee.
  const repasar = (): void => (clave.startsWith('tema:')
    ? nav.reemplazar({ p: 'repaso', silaboId, temaId: clave.split(':')[1] })
    : nav.reemplazar({ p: 'tema', silaboId, clave }));

  const botonRepaso = cierre.repaso && cierre.reforzar.length > 0 && (
    <button type="button" className={`r-btn ${cierre.repaso === 'principal' ? '' : 'ghost'}`} onClick={repasar}>
      {cierre.reforzar.length === 1 ? `Repasar ${cierre.reforzar[0]}` : `Repasar ${cierre.reforzar.length} conceptos`}
    </button>
  );
  const botonSeguir = (
    <button type="button" className={`r-btn ${cierre.repaso === 'principal' ? 'ghost' : ''}`} onClick={continuar}>
      {cierre.siguiente ? `Continuar a ${cierre.siguiente.nombre}` : 'Volver a mi ruta'}
    </button>
  );

  return (
    <>
      {tipo === 'suficiencia' && (
        <div className="r-box hero">
          {cierre.estado === 'saltado_por_suficiencia'
            ? 'Alcanzaste el nivel esperado: el tema queda como «ya lo sabías».'
            : 'Todavía no alcanzas el nivel esperado. Te conviene estudiar el tema; tu ruta no se bloquea.'}
        </div>
      )}
      <div className="r-box">
        <div className="r-levels">
          <span className="r-small r-muted">Nivel esperado</span><b>{cierre.nivel_esperado}</b>
          <span className="r-small r-muted">Nivel alcanzado</span><b>{cierre.nivel_alcanzado}</b>
        </div>
        <div className="r-ladder" aria-hidden="true">
          {NIVELES.map((n, k) => <i key={n} className={`${k <= alcanzado ? 'on' : ''} ${k === esperado ? 'exp' : ''}`} />)}
        </div>
        <div className="r-small r-muted">El recuadro marca el nivel que pide el sílabo.</div>
      </div>
      {cierre.domina.length > 0 && (
        <div><div className="r-label">Dominas</div><div className="r-tags">{cierre.domina.map((c) => <span key={c} className="r-tag">{c}</span>)}</div></div>
      )}
      {cierre.reforzar.length > 0 && (
        <div><div className="r-label">Por reforzar</div><div className="r-tags">{cierre.reforzar.map((c) => <span key={c} className="r-tag w">{c}</span>)}</div></div>
      )}
      {cierre.repaso === 'principal' ? <>{botonRepaso}{botonSeguir}</> : <>{botonSeguir}{botonRepaso}</>}
      {cierre.repaso && (
        <>
          <button type="button" className="r-btn link r-small" onClick={() => setPorQue((v) => !v)}>¿Por qué me sugieren repasar?</button>
          {porQue && (
            <div className="r-expl">
              Fallaste preguntas sobre {cierre.reforzar.join(', ')}.
              {cierre.siguiente_depende && cierre.siguiente ? ` El siguiente tema, ${cierre.siguiente.nombre}, se apoya en lo que viste aquí.` : ''}
              {' '}El repaso te explica esos conceptos de otra manera y te pregunta lo que todavía no has visto.
              {' '}Puedes seguir sin repasar: tu ruta no se bloquea y el repaso queda en «Para repasar».
            </div>
          )}
        </>
      )}
    </>
  );
}
