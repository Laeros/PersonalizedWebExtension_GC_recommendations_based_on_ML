/**
 * Repaso adaptativo de un tema (escalera de apoyo). Nunca bloquea la ruta: el estudiante puede seguir cuando quiera.
 *
 * Escalón 1: otra explicación de cada concepto fallado, ejemplo por pasos y preguntas que no ha visto.
 * Escalón 2: además, práctica guiada (preguntas con pistas) y el ejemplo del tema.
 * Escalón 3: además, ir a la causa: temas prerrequisito, nivelación, lectura del sílabo y consulta a una persona.
 * El material alternativo lo genera Gemini la primera vez que alguien falla el concepto; mientras tanto (o si no hay
 * cuota) se usa lo que el propio tema dice de ese concepto y las explicaciones de las preguntas falladas.
 */
import { useCallback, useEffect, useState } from 'react';
import { NIVELES, type CierreRepaso, type ConceptoRepaso, type PlanRepaso } from '../../types/ruta';
import { get, mensajeError } from './api';
import type { Navegacion } from './PanelRuta';
import { dividirEjemplo, oraciones, parrafos, resaltar } from './presentacion';

const ESCALONES = ['Otra explicación', 'Práctica guiada', 'Ir a la causa'];
const INTRO: Record<number, string> = {
  1: 'Lo vemos de otra manera, concepto por concepto. Después, unas preguntas que todavía no has visto.',
  2: 'Esta vez con práctica guiada: cada pregunta trae pistas graduadas. Pedirlas también es aprender.',
  3: 'Cuando un concepto cuesta varias veces, a menudo la dificultad está antes. Te sugerimos revisar la base y otras fuentes.',
};
const SONDEO_MS = 20_000;

interface Props {
  nav: Navegacion;
  silaboId: number;
  temaId: string;
  resultado?: CierreRepaso;
}

/** Lo que el propio tema dice del concepto: las oraciones que lo mencionan (o las dos primeras). */
function loEsencial(explicacion: string, concepto: string): string[] {
  const lista = oraciones(explicacion);
  const propias = lista.filter((o) => resaltar(o, [concepto]).some((f) => f.resaltado));
  return parrafos(propias.length ? propias.slice(0, 4) : lista.slice(0, 2));
}

function Ejemplo({ texto, titulo }: { texto: string; titulo: string }): JSX.Element {
  const ej = dividirEjemplo(texto);
  return (
    <section className="r-example">
      <div className="r-example-head">{titulo}{ej.pasos.length > 0 ? ` · ${ej.pasos.length} pasos` : ''}</div>
      {ej.planteamiento && <p className="r-plant">{ej.planteamiento}</p>}
      {ej.pasos.length > 0
        ? <ol className="r-pasos">{ej.pasos.map((p, i) => <li key={i}>{p}</li>)}</ol>
        : ej.desarrollo.map((p, i) => <p key={i}>{p}</p>)}
    </section>
  );
}

function TarjetaConcepto({ k, plan }: { k: ConceptoRepaso; plan: PlanRepaso }): JSX.Element {
  return (
    <section className="r-concept">
      <div className="r-row">
        <div className="r-grow" style={{ fontWeight: 700 }}>{k.concepto}</div>
        <span className={`r-status ${k.motivo === 'reforzar' ? 'warn' : 'ok'}`}>
          {k.motivo === 'reforzar' ? 'Por reforzar' : 'Para recordar'}
        </span>
      </div>
      {k.material ? (
        <>
          <div className="r-label">Otra forma de verlo</div>
          {parrafos(oraciones(k.material.explicacion)).map((p, i) => <p key={i} className="r-p">{p}</p>)}
          {k.material.ejemplo && <Ejemplo texto={k.material.ejemplo} titulo="Ejemplo resuelto" />}
        </>
      ) : (
        <>
          {k.generando && (
            <div className="r-small r-muted">
              Preparando una explicación distinta de este concepto (1 a 3 minutos). Mientras tanto, lo esencial del tema:
            </div>
          )}
          <div className="r-label">Lo esencial</div>
          {loEsencial(plan.tema.explicacion, k.concepto).map((p, i) => <p key={i} className="r-p">{p}</p>)}
        </>
      )}
      {k.falladas.length > 0 && (
        <details className="r-more">
          <summary>Lo que se te pasó ({k.falladas.length})</summary>
          <div style={{ display: 'grid', gap: 8 }}>
            {k.falladas.map((f, i) => (
              <div key={i} className="r-expl">
                <div className="r-small r-muted">{f.enunciado}</div>
                <div style={{ marginTop: 4 }}>{f.explicacion}</div>
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  );
}

function Resultado({ nav, silaboId, temaId, resultado, otraVez }: Props & { resultado: CierreRepaso; otraVez: () => void }): JSX.Element {
  const esperado = NIVELES.indexOf(resultado.nivel_esperado);
  const alcanzado = NIVELES.indexOf(resultado.nivel_alcanzado);
  const todo = resultado.pendientes.length === 0;
  const proximo = resultado.resultados.map((r) => r.proximo_repaso).filter(Boolean).sort()[0];
  const dias = proximo ? Math.max(1, Math.round((new Date(proximo).getTime() - Date.now()) / 86_400_000)) : null;
  return (
    <>
      <div className={`r-box ${todo ? 'hero' : ''}`}>
        <div style={{ fontWeight: 700 }}>
          {todo ? 'Recuperaste lo que te faltaba.'
            : resultado.resultados.some((r) => r.recuperado) ? 'Recuperaste una parte; aún hay algo por reforzar.'
              : 'Todavía cuesta, y es parte de aprender.'}
        </div>
        <div className="r-small">
          {todo
            ? `Para que no se olvide, te lo volveremos a preguntar${dias ? ` en ${dias} ${dias === 1 ? 'día' : 'días'}` : ' más adelante'}.`
            : 'El siguiente repaso sube un escalón de apoyo. Tu ruta no se bloquea: puedes seguir y volver después.'}
        </div>
      </div>
      <div style={{ display: 'grid', gap: 6 }}>
        {resultado.resultados.map((r) => (
          <div key={r.concepto} className="r-row r-small">
            <span className={`r-ico ${r.recuperado ? 'completado' : 'nivel'}`}>{r.recuperado ? '✓' : '!'}</span>
            <span className="r-grow">{r.concepto}</span>
            <span className="r-muted">{r.aciertos} de {r.total}</span>
          </div>
        ))}
      </div>
      <div className="r-box">
        <div className="r-levels">
          <span className="r-small r-muted">Nivel esperado</span><b>{resultado.nivel_esperado}</b>
          <span className="r-small r-muted">Nivel alcanzado</span>
          <b>{resultado.nivel_alcanzado}{resultado.nivel_anterior && resultado.nivel_anterior !== resultado.nivel_alcanzado
            ? <span className="r-small r-muted"> (antes: {resultado.nivel_anterior})</span> : null}</b>
        </div>
        <div className="r-ladder" aria-hidden="true">
          {NIVELES.map((n, k) => <i key={n} className={`${k <= alcanzado ? 'on' : ''} ${k === esperado ? 'exp' : ''}`} />)}
        </div>
      </div>
      {!todo && <button type="button" className="r-btn" onClick={otraVez}>Repasar otra vez</button>}
      <button type="button" className={`r-btn ${todo ? '' : 'ghost'}`} onClick={() => nav.volverA('ruta')}>Seguir con mi ruta</button>
      {todo && (
        <button type="button" className="r-btn link r-small" onClick={() => nav.reemplazar({ p: 'tema', silaboId, clave: `tema:${temaId}` })}>
          Volver al tema
        </button>
      )}
    </>
  );
}

export function PantallaRepaso({ nav, silaboId, temaId, resultado }: Props): JSX.Element {
  const [plan, setPlan] = useState<PlanRepaso | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [verResultado, setVerResultado] = useState(Boolean(resultado));

  const cargar = useCallback(() => {
    get<PlanRepaso>(`/ruta/${nav.idHash}/${silaboId}/repaso/${temaId}`)
      .then(setPlan)
      .catch((e: unknown) => setError(mensajeError(e)));
  }, [nav.idHash, silaboId, temaId]);

  useEffect(() => {
    if (!verResultado) cargar();
  }, [cargar, verResultado]);

  // Mientras Gemini prepara el material alternativo, se vuelve a consultar el plan cada cierto tiempo.
  const generando = plan?.conceptos.some((k) => k.generando) ?? false;
  useEffect(() => {
    if (!generando || verResultado) return undefined;
    const t = window.setInterval(cargar, SONDEO_MS);
    return () => clearInterval(t);
  }, [generando, verResultado, cargar]);

  useEffect(() => {
    if (verResultado && resultado) nav.cabecera('Resultado del repaso', resultado.tema.nombre);
    else if (plan) nav.cabecera('Repaso', `${plan.tema.nombre} · escalón ${plan.escalon}: ${ESCALONES[plan.escalon - 1]}`);
  }, [nav, plan, resultado, verResultado]);

  if (verResultado && resultado) {
    return <Resultado nav={nav} silaboId={silaboId} temaId={temaId} resultado={resultado}
      otraVez={() => { setPlan(null); setVerResultado(false); }} />;
  }
  if (error) return <div className="r-error" role="alert">{error}</div>;
  if (!plan) return <div className="r-muted">Preparando tu repaso…</div>;
  if (!plan.conceptos.length) {
    return (
      <>
        <div className="r-box hero">No tienes conceptos pendientes en este tema.</div>
        <button type="button" className="r-btn ghost" onClick={() => nav.volverA('ruta')}>Volver a mi ruta</button>
      </>
    );
  }

  const soloRecordar = plan.conceptos.every((k) => k.motivo === 'espaciado');
  const vistas = plan.preguntas.filter((q) => q.vista).length;
  const empezar = (): void => nav.ir({
    p: 'quiz', silaboId, clave: `tema:${temaId}`, tipo: 'repaso', titulo: plan.tema.nombre,
    repaso: { temaId, preguntas: plan.preguntas },
  });

  return (
    <>
      {!soloRecordar && (
        <nav className="r-stepper" aria-label="Escalones de apoyo">
          {ESCALONES.map((e, i) => (
            <span key={e} className={`r-pill ${i + 1 === plan.escalon ? 'cur' : ''} ${i + 1 < plan.escalon ? 'done' : ''}`}
              aria-current={i + 1 === plan.escalon ? 'step' : undefined}>
              <span className="r-pill-n">{i + 1}</span>{e}
            </span>
          ))}
        </nav>
      )}
      <div className="r-small r-muted">
        {soloRecordar
          ? 'Repaso para recordar: ya recuperaste estos conceptos. Unas preguntas rápidas ayudan a que no se olviden.'
          : INTRO[plan.escalon]}
      </div>

      {plan.conceptos.map((k) => <TarjetaConcepto key={k.concepto} k={k} plan={plan} />)}

      {plan.escalon >= 2 && plan.tema.ejemplo && <Ejemplo texto={plan.tema.ejemplo} titulo="Ejemplo del tema" />}

      {plan.escalon >= 3 && (
        <section className="r-box">
          <div className="r-label">Ir a la causa</div>
          {plan.apoyos.prerrequisitos.length > 0 && (
            <div style={{ display: 'grid', gap: 6 }}>
              <div className="r-small">Este tema se apoya en:</div>
              {plan.apoyos.prerrequisitos.map((p) => (
                <button key={p.id} type="button" className="r-btn ghost" onClick={() => nav.ir({ p: 'tema', silaboId, clave: `tema:${p.id}` })}>
                  Repasar {p.nombre}
                </button>
              ))}
            </div>
          )}
          {plan.apoyos.nivelacion.length > 0 && (
            <div style={{ display: 'grid', gap: 6 }}>
              <div className="r-small">Nivelación de conocimientos previos:</div>
              {plan.apoyos.nivelacion.slice(0, 3).map((n) => (
                <button key={n.id} type="button" className="r-btn ghost" onClick={() => nav.ir({ p: 'tema', silaboId, clave: `nivelacion:${n.id}` })}>
                  {n.titulo}
                </button>
              ))}
            </div>
          )}
          {plan.apoyos.lectura && <div className="r-small"><b>Lectura del sílabo:</b> {plan.apoyos.lectura}</div>}
          <div className="r-small">
            <b>Pregunta a una persona:</b> muéstrale a tu docente o a un compañero el concepto y la pregunta que fallaste.
            Explicarlo en voz alta también ayuda.
          </div>
        </section>
      )}

      <section className="r-cta">
        {plan.preguntas.length > 0 ? (
          <>
            <div className="r-small r-muted">
              {plan.preguntas.length} {plan.preguntas.length === 1 ? 'pregunta' : 'preguntas'} de los conceptos que repasaste.
              {vistas > 0 && ` ${vistas === 1 ? 'Una ya la viste' : `${vistas} ya las viste`}: no quedan nuevas de ese concepto.`}
            </div>
            <button type="button" className="r-btn" onClick={empezar}>Comprobar lo repasado</button>
          </>
        ) : (
          <div className="r-small r-muted">
            {generando ? 'Las preguntas nuevas llegan con la explicación alternativa.' : 'No hay preguntas disponibles para estos conceptos todavía.'}
          </div>
        )}
        <button type="button" className="r-btn ghost" onClick={() => nav.volverA('ruta')}>Seguir con mi ruta</button>
      </section>
    </>
  );
}
