/**
 * Clave propia de Gemini (opcional). Se usa solo si la cuota gratuita del proyecto se agota.
 * Se guarda únicamente en este navegador (chrome.storage.local); el service worker la envía al backend solo al
 * subir un sílabo o reanudar su generación, y el backend no la guarda.
 */
import { useEffect, useState } from 'react';

const CLAVE_KEY = 'ruta.claveGemini';
// Formato clásico ("AIza...") y nuevo de Google AI Studio ("AQ." seguido de la clave).
const FORMATO = /^[A-Za-z0-9._-]{20,200}$/;

export function ClaveGemini({ alGuardar }: { alGuardar?: () => void }): JSX.Element {
  const [guardada, setGuardada] = useState<string | null>(null);
  const [valor, setValor] = useState('');
  const [aviso, setAviso] = useState<string | null>(null);

  useEffect(() => {
    chrome.storage.local.get(CLAVE_KEY)
      .then((r) => setGuardada(typeof r[CLAVE_KEY] === 'string' ? (r[CLAVE_KEY] as string) : null))
      .catch(() => setGuardada(null));
  }, []);

  const guardar = async (): Promise<void> => {
    const clave = valor.trim();
    if (!FORMATO.test(clave)) {
      setAviso('La clave no tiene el formato de una clave de Google AI Studio.');
      return;
    }
    await chrome.storage.local.set({ [CLAVE_KEY]: clave });
    setGuardada(clave);
    setValor('');
    setAviso(null);
    alGuardar?.();
  };

  const quitar = async (): Promise<void> => {
    await chrome.storage.local.remove(CLAVE_KEY);
    setGuardada(null);
  };

  return (
    <div className="r-box">
      <div className="r-label">Tu clave de Gemini (opcional)</div>
      <div className="r-small r-muted">
        Si se agota la cuota gratuita del proyecto, puedes seguir con tu propia clave gratuita de Google AI Studio
        (aistudio.google.com/apikey). Se guarda solo en este navegador y se usa solo para generar sílabos.
      </div>
      {guardada ? (
        <div className="r-row r-small">
          <span className="r-grow">Clave guardada (termina en …{guardada.slice(-4)})</span>
          <button type="button" className="r-btn link" onClick={() => void quitar()}>Quitar</button>
        </div>
      ) : (
        <>
          <input type="password" className="r-input" placeholder="Pega aquí tu clave" autoComplete="off"
            aria-label="Clave de Gemini" value={valor} onChange={(e) => setValor(e.target.value)} />
          <button type="button" className="r-btn ghost" disabled={!valor.trim()} onClick={() => void guardar()}>
            Guardar clave
          </button>
        </>
      )}
      {aviso && <div className="r-small" style={{ color: 'var(--warn)' }}>{aviso}</div>}
    </div>
  );
}
