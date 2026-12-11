/**
 * Presentación del paso Aprender a partir del texto plano que genera Gemini (explicación y ejemplo).
 * El contenido ya generado no trae estructura: aquí se divide en piezas cortas para leerlas en el panel
 * (idea central, párrafos de dos oraciones, pasos numerados del ejemplo y conceptos clave). Funciones puras.
 */

/** Divide en oraciones sin cortar decimales ("0.5") ni abreviaturas comunes ("p. ej."). */
export function oraciones(texto: string): string[] {
  const protegido = texto.replace(/\b(p\. ej|e\. g|etc|vs|aprox)\./gi, (m) => m.replace(/\./g, '․'));
  return protegido
    .split(/(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡"«(0-9])/)
    .map((o) => o.replace(/․/g, '.').trim())
    .filter(Boolean);
}

/** Agrupa oraciones en párrafos cortos (por defecto, de dos en dos). */
export function parrafos(lista: string[], tam = 2): string[] {
  const salida: string[] = [];
  for (let i = 0; i < lista.length; i += tam) salida.push(lista.slice(i, i + tam).join(' '));
  return salida;
}

export interface Explicacion {
  /** Primera oración: la idea del tema en una frase. */
  idea: string;
  /** El resto, en párrafos cortos. */
  detalle: string[];
}

export function dividirExplicacion(texto: string): Explicacion {
  const lista = oraciones(texto);
  return { idea: lista[0] ?? '', detalle: parrafos(lista.slice(1)) };
}

export interface Ejemplo {
  /** Enunciado o situación del ejemplo. */
  planteamiento: string;
  /** Pasos numerados ("1. Calculamos…", "Paso 2: …"); vacío si el ejemplo es narrativo. */
  pasos: string[];
  /** Párrafos del resto cuando no hay pasos. */
  desarrollo: string[];
}

// Un paso: número de 1 o 2 cifras seguido de ".", ")" o ":" y de una mayúscula ("1. Calculamos", "Paso 2: Se…").
// No confunde decimales ("0.5") porque exige un espacio después del signo.
const PASO = /(?:^|\s)(?:Paso\s+)?(\d{1,2})[.):]\s+(?=[A-ZÁÉÍÓÚÑ¿¡])/g;

export function dividirEjemplo(texto: string): Ejemplo {
  const marcas = [...texto.matchAll(PASO)];
  // Solo cuenta como lista si los números son consecutivos desde 1 y hay al menos dos pasos.
  const consecutivos = marcas.length >= 2 && marcas.every((m, i) => Number(m[1]) === i + 1);
  if (consecutivos) {
    const planteamiento = texto.slice(0, marcas[0].index).trim().replace(/[:\s]+$/, '');
    const pasos = marcas.map((m, i) => {
      const inicio = (m.index ?? 0) + m[0].length;
      const fin = i + 1 < marcas.length ? marcas[i + 1].index : texto.length;
      return texto.slice(inicio, fin).trim();
    });
    return { planteamiento, pasos, desarrollo: [] };
  }
  const lista = oraciones(texto);
  return { planteamiento: lista[0] ?? '', pasos: [], desarrollo: parrafos(lista.slice(1)) };
}

/** Conceptos distintos que evalúan las preguntas del tema, en orden de aparición. */
export function conceptosClave(preguntas: { concepto?: string }[], maximo = 5): string[] {
  const vistos = new Map<string, string>();
  for (const p of preguntas) {
    const c = (p.concepto ?? '').trim();
    if (c && !vistos.has(c.toLowerCase())) vistos.set(c.toLowerCase(), c);
  }
  return [...vistos.values()].slice(0, maximo);
}

/** Minutos de lectura estimados (unas 180 palabras por minuto en pantalla), mínimo 1. */
export function minutosLectura(...textos: (string | undefined)[]): number {
  const palabras = textos.join(' ').split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.round(palabras / 180));
}

const VOCALES: Record<string, string> = { a: '[aá]', e: '[eé]', i: '[ií]', o: '[oó]', u: '[uúü]', n: '[nñ]' };

/** Expresión que encuentra un concepto sin importar mayúsculas ni tildes. */
function patronConcepto(concepto: string): string {
  return concepto
    .normalize('NFD').replace(/[̀-ͯ]/g, '')
    .replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    .replace(/[aeioun]/gi, (l) => VOCALES[l.toLowerCase()] ?? l);
}

export interface Fragmento {
  texto: string;
  resaltado: boolean;
}

/** Parte un texto en fragmentos marcando dónde aparece literalmente alguno de los conceptos clave. */
export function resaltar(texto: string, conceptos: string[]): Fragmento[] {
  const utiles = conceptos.filter((c) => c.length >= 4).sort((a, b) => b.length - a.length);
  if (!utiles.length) return [{ texto, resaltado: false }];
  const re = new RegExp(`(${utiles.map(patronConcepto).join('|')})`, 'i');
  // Con un grupo de captura, split deja el texto normal en las posiciones pares y las coincidencias en las impares.
  return texto
    .split(re)
    .map((t, i) => ({ texto: t, resaltado: i % 2 === 1 }))
    .filter((f) => f.texto !== '');
}
