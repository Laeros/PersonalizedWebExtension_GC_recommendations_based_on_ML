/** Cuestionario SUS (System Usability Scale) del piloto: 10 afirmaciones de 1 a 5 (prueba CP-UAT-01). */
import { useEffect, useState } from 'react';
import { mensajeError, post } from './api';
import type { Navegacion } from './PanelRuta';

const ITEMS = [
  'Creo que me gustaría usar esta extensión con frecuencia.',
  'Encontré la extensión innecesariamente compleja.',
  'Pensé que la extensión era fácil de usar.',
  'Creo que necesitaría el apoyo de una persona experta para poder usar esta extensión.',
  'Encontré que las funciones de la extensión estaban bien integradas.',
  'Pensé que había demasiada inconsistencia en la extensión.',
  'Imagino que la mayoría de las personas aprendería a usar esta extensión muy rápidamente.',
  'Encontré la extensión muy complicada de usar.',
  'Me sentí muy seguro o segura usando la extensión.',
  'Necesité aprender muchas cosas antes de poder usar la extensión.',
];

export function PantallaSUS({ nav }: { nav: Navegacion }): JSX.Element {
  const [respuestas, setRespuestas] = useState<(number | null)[]>(Array(10).fill(null));
  const [enviada, setEnviada] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    nav.cabecera('Encuesta de usabilidad', '10 afirmaciones · unos 2 minutos');
  }, [nav]);

  const enviar = async (): Promise<void> => {
    try {
      await post('/ruta/sus', { id_hash: nav.idHash, respuestas });
      setEnviada(true);
    } catch (e) {
      setError(mensajeError(e));
    }
  };

  if (enviada) {
    return (
      <div className="r-box hero">
        <div style={{ fontWeight: 700 }}>Gracias por responder.</div>
        <button type="button" className="r-btn" onClick={() => nav.volverA('cursos')}>Volver a mis cursos</button>
      </div>
    );
  }
  return (
    <>
      <div className="r-small r-muted">1 = Totalmente en desacuerdo · 5 = Totalmente de acuerdo</div>
      {ITEMS.map((texto, i) => (
        <div key={texto} className="r-box" role="group" aria-label={`Afirmación ${i + 1}`}>
          <div className="r-small">{i + 1}. {texto}</div>
          <div className="r-seg">
            {[1, 2, 3, 4, 5].map((v) => (
              <button key={v} type="button" aria-pressed={respuestas[i] === v}
                onClick={() => setRespuestas((r) => r.map((x, k) => (k === i ? v : x)))}>{v}</button>
            ))}
          </div>
        </div>
      ))}
      {error && <div className="r-error" role="alert">{error}</div>}
      <button type="button" className="r-btn" disabled={respuestas.some((r) => r === null)} onClick={() => void enviar()}>
        Enviar encuesta
      </button>
    </>
  );
}
