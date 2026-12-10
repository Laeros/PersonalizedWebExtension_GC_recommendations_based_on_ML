/** Llamadas del panel a la API de la ruta, siempre a través del service worker. */
import { sendRequest } from '../../services/messaging';
import type { RutaApiResult } from '../../types/ruta';

export class ErrorApi extends Error {
  readonly status: number | null;
  constructor(message: string, status: number | null) {
    super(message);
    this.name = 'ErrorApi';
    this.status = status;
  }
}

function resultado<T>(r: RutaApiResult | null | undefined): T {
  if (!r) throw new ErrorApi('La extensión no respondió. Recarga la página.', null);
  if (!r.ok) throw new ErrorApi(r.error ?? 'Error desconocido.', r.status);
  return r.data as T;
}

export async function get<T>(ruta: string): Promise<T> {
  return resultado<T>(await sendRequest({ type: 'RUTA_API', metodo: 'GET', ruta: `/api/v1${ruta}` }));
}

export async function post<T>(ruta: string, cuerpo: unknown): Promise<T> {
  return resultado<T>(await sendRequest({ type: 'RUTA_API', metodo: 'POST', ruta: `/api/v1${ruta}`, cuerpo }));
}

export async function subirPdf<T>(archivo: File, codigo?: string, periodo?: string): Promise<T> {
  const base64 = await new Promise<string>((resolve, reject) => {
    const lector = new FileReader();
    lector.onload = () => resolve(String(lector.result).split(',', 2)[1] ?? '');
    lector.onerror = () => reject(new ErrorApi('No se pudo leer el archivo.', null));
    lector.readAsDataURL(archivo);
  });
  return resultado<T>(await sendRequest({ type: 'SUBIR_SILABO', pdfBase64: base64, codigo, periodo }));
}

/** Convierte un error en un mensaje para el estudiante. */
export function mensajeError(error: unknown): string {
  if (error instanceof ErrorApi) {
    return error.status === null ? `${error.message} ¿Está encendido el servidor?` : error.message;
  }
  return 'Ocurrió un error inesperado.';
}
