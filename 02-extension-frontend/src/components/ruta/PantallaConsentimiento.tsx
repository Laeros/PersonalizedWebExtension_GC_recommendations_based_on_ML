/**
 * Consentimiento informado del piloto (versión "piloto-v1"). Se muestra antes de cualquier envío de datos:
 * hasta que el estudiante acepta, el panel no crea su sesión y el content script no envía telemetría.
 * Si cambia el texto, hay que subir la versión aquí y en CONSENTIMIENTOS_VALIDOS (01-backend/app/services/ruta_service.py).
 */
import { useState } from 'react';

export const VERSION_CONSENTIMIENTO = 'piloto-v1';
export const CONSENTIMIENTO_KEY = 'ruta.consentimiento';
const CONTACTO: string = import.meta.env.VITE_CONTACTO_INVESTIGADOR ?? '';

export function PantallaConsentimiento({ alAceptar, alRechazar }: { alAceptar: () => void; alRechazar: () => void }): JSX.Element {
  const [acepta, setAcepta] = useState(false);

  const aceptar = async (): Promise<void> => {
    await chrome.storage.local.set({ [CONSENTIMIENTO_KEY]: { version: VERSION_CONSENTIMIENTO, fecha: new Date().toISOString() } });
    alAceptar();
  };

  return (
    <>
      <div className="r-label">Participación en el piloto</div>
      <div>
        Esta extensión forma parte de una tesis de Ingeniería de Software de la Universidad La Salle. Te propone una
        ruta de temas a partir del sílabo de tus cursos, con explicaciones, preguntas y prácticas.
      </div>
      <div className="r-box r-small" style={{ gap: 6 }}>
        <div><b>Qué se guarda:</b> un seudónimo irreversible en lugar de tu correo, los cursos que registres, tus respuestas,
          pistas y tiempos, tu avance, tu actividad en Classroom (clics y tiempo en materiales) y, si la respondes, una
          encuesta de usabilidad. No se guardan tu correo ni tu nombre.</div>
        <div><b>Para qué:</b> solo para la investigación de la tesis. Los resultados se publican de forma agregada, sin
          identificar a nadie. Tus datos no se envían a servicios de inteligencia artificial.</div>
        <div><b>Es voluntario:</b> puedes dejar de usar la extensión cuando quieras y, desde el panel, retirarte del
          estudio para que se borren todos tus datos.</div>
        <div><b>Requisito:</b> tener 18 años o más.</div>
        {CONTACTO && <div><b>Contacto del investigador:</b> {CONTACTO}</div>}
      </div>
      <label className="r-row r-small" style={{ cursor: 'pointer' }}>
        <input type="checkbox" className="r-check" checked={acepta} onChange={(e) => setAcepta(e.target.checked)} />
        <span>Tengo 18 años o más y acepto participar en el piloto.</span>
      </label>
      <button type="button" className="r-btn" disabled={!acepta} onClick={() => void aceptar()}>Aceptar y continuar</button>
      <button type="button" className="r-btn ghost" onClick={alRechazar}>No participar</button>
    </>
  );
}
