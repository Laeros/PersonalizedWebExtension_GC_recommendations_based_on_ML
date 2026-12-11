/** Presentación del paso Aprender: división del texto plano generado por Gemini (presentacion.ts). */
import {
  conceptosClave, dividirEjemplo, dividirExplicacion, minutosLectura, oraciones, resaltar,
} from '../../src/components/ruta/presentacion';

// Ejemplo real generado para «Fundamentos de redes neuronales» (Classroom real, 2026-12-10).
const EJEMPLO_PERCEPTRON =
  'Dado un perceptrón con entradas x1 = 0.5, x2 = 1.0, pesos w1 = 2.0, w2 = -1.0 y sesgo b = 0.5, con activación escalón '
  + 'h(z) = 1 si z >= 0 sino 0: 1. Calculamos la suma ponderada: z = (0.5 * 2.0) + (1.0 * -1.0) + 0.5 = 1.0 - 1.0 + 0.5 = 0.5. '
  + '2. Evaluamos la función de activación: como z = 0.5 >= 0, la salida es 1.';

describe('oraciones', () => {
  it('no corta decimales ni abreviaturas', () => {
    expect(oraciones('El peso vale 0.5 en la entrada. Por ejemplo, p. ej. un umbral. Fin.')).toEqual([
      'El peso vale 0.5 en la entrada.', 'Por ejemplo, p. ej. un umbral.', 'Fin.',
    ]);
  });
});

describe('dividirExplicacion', () => {
  it('separa la idea central y agrupa el resto en párrafos de dos oraciones', () => {
    const r = dividirExplicacion('Uno es la idea. Dos. Tres. Cuatro.');
    expect(r.idea).toBe('Uno es la idea.');
    expect(r.detalle).toEqual(['Dos. Tres.', 'Cuatro.']);
  });
});

describe('dividirEjemplo', () => {
  it('reconoce los pasos numerados del ejemplo resuelto sin romper los decimales', () => {
    const r = dividirEjemplo(EJEMPLO_PERCEPTRON);
    expect(r.planteamiento).toMatch(/^Dado un perceptrón.*sino 0$/);
    expect(r.pasos).toHaveLength(2);
    expect(r.pasos[0]).toMatch(/^Calculamos la suma ponderada: z = \(0\.5 \* 2\.0\).*= 0\.5\.$/);
    expect(r.pasos[1]).toMatch(/^Evaluamos la función de activación/);
  });

  it('acepta el formato «Paso 1:»', () => {
    const r = dividirEjemplo('Un caso. Paso 1: Se mide. Paso 2: Se compara.');
    expect(r.pasos).toEqual(['Se mide.', 'Se compara.']);
  });

  it('trata como narrativo un ejemplo sin pasos consecutivos', () => {
    const r = dividirEjemplo('Un equipo diseña un sistema bancario. Elige capas. Separa la interfaz. Gana mantenibilidad.');
    expect(r.pasos).toEqual([]);
    expect(r.planteamiento).toBe('Un equipo diseña un sistema bancario.');
    expect(r.desarrollo).toEqual(['Elige capas. Separa la interfaz.', 'Gana mantenibilidad.']);
  });
});

describe('conceptosClave y resaltar', () => {
  it('toma los conceptos distintos de las preguntas', () => {
    expect(conceptosClave([{ concepto: 'Perceptrón' }, { concepto: 'perceptrón' }, { concepto: 'Función de activación' }]))
      .toEqual(['Perceptrón', 'Función de activación']);
  });

  it('resalta los conceptos sin importar mayúsculas ni tildes', () => {
    const f = resaltar('El perceptron usa una funcion de activación escalón.', ['Perceptrón', 'Función de activación']);
    expect(f.filter((x) => x.resaltado).map((x) => x.texto)).toEqual(['perceptron', 'funcion de activación']);
    expect(f.map((x) => x.texto).join('')).toBe('El perceptron usa una funcion de activación escalón.');
  });
});

it('estima al menos un minuto de lectura', () => {
  expect(minutosLectura('pocas palabras')).toBe(1);
  expect(minutosLectura('palabra '.repeat(540))).toBe(3);
});
