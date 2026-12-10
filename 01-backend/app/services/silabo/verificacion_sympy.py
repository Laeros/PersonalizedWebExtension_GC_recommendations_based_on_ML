"""Etapa 3 para cursos procedimentales: verificación exacta de respuestas con SymPy.

Gemini genera cada ejercicio con una especificación que la máquina puede comprobar:

    {"operacion": "derivada", "expresion": "x**2*sin(x)", "variable": "x",
     "respuesta": "2*x*sin(x) + x**2*cos(x)", "distractores": ["2*x*cos(x)", ...]}

Operaciones: derivada, limite (con "punto" y opcional "lado": "+" o "-"), integral_indefinida,
evaluar (con "punto"), resolver (soluciones reales de expresion = 0; la respuesta es una lista).

Las expresiones vienen de un modelo de IA, así que se tratan como no confiables: solo se aceptan
caracteres y nombres de una lista blanca antes de pasarlas al analizador de SymPy.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

_PERMITIDOS = {
    "x": sp.Symbol("x", real=True), "y": sp.Symbol("y", real=True), "t": sp.Symbol("t", real=True),
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "cot": sp.cot, "sec": sp.sec, "csc": sp.csc,
    "asin": sp.asin, "acos": sp.acos, "atan": sp.atan, "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh,
    "exp": sp.exp, "log": sp.log, "ln": sp.log, "sqrt": sp.sqrt, "Abs": sp.Abs, "abs": sp.Abs,
    "pi": sp.pi, "E": sp.E, "e": sp.E, "oo": sp.oo, "C": sp.Symbol("C"),
}
_CARACTERES = re.compile(r"^[0-9a-zA-Z_+\-*/^().,\s]*$")
_TRANSFORMACIONES = standard_transformations + (implicit_multiplication_application, convert_xor)


class ExpresionNoPermitida(ValueError):
    pass


def analizar(expresion: str) -> sp.Expr:
    texto = str(expresion).strip()
    if not texto or len(texto) > 200 or not _CARACTERES.match(texto) or "__" in texto:
        raise ExpresionNoPermitida(f"Expresión con caracteres no permitidos: {texto!r}")
    for nombre in re.findall(r"[A-Za-z_]+", texto):
        if nombre not in _PERMITIDOS:
            raise ExpresionNoPermitida(f"Nombre no permitido: {nombre!r}")
    return parse_expr(texto, local_dict=dict(_PERMITIDOS), global_dict={"Integer": sp.Integer, "Float": sp.Float,
                                                                        "Rational": sp.Rational, "Symbol": sp.Symbol},
                      transformations=_TRANSFORMACIONES, evaluate=True)


def equivalentes(a: sp.Expr, b: sp.Expr, variable: sp.Symbol | None = None, constante: bool = False) -> bool:
    """Igualdad simbólica, con respaldo numérico en puntos aleatorios.

    Con constante=True (integrales) basta con que la diferencia no dependa de la variable.
    """
    especiales = (sp.oo, -sp.oo, sp.zoo, sp.nan)
    if a in especiales or b in especiales:  # oo - oo es indeterminado: se comparan tal cual
        return a == b
    diferencia = sp.simplify(a - b)
    if constante and variable is not None:
        return sp.simplify(sp.diff(diferencia, variable)) == 0
    if diferencia == 0:
        return True
    libres = sorted(diferencia.free_symbols, key=str)
    if not libres:
        return abs(complex(sp.N(diferencia))) < 1e-9
    rng = random.Random(0)
    evaluados = 0
    for _ in range(30):
        punto = {s: rng.uniform(0.3, 2.7) for s in libres}
        try:
            valor = complex(sp.N(diferencia.subs(punto)))
        except (TypeError, ValueError, ZeroDivisionError):
            continue
        if valor != valor:  # NaN
            continue
        evaluados += 1
        if abs(valor) > 1e-7:
            return False
        if evaluados >= 8:
            return True
    return False


NO_EXISTE = "no_existe"


def _es_no_existe(valor: object) -> bool:
    return str(valor).strip().lower().replace(" ", "_") in {NO_EXISTE, "no_existe.", "noexiste"}


def _resolver(spec: dict) -> object:
    x = _PERMITIDOS[spec.get("variable", "x")]
    f = analizar(spec["expresion"])
    operacion = spec["operacion"]
    if operacion == "derivada":
        return sp.diff(f, x, int(spec.get("orden", 1)))
    if operacion == "limite":
        punto = analizar(str(spec["punto"]))
        lado = str(spec.get("lado") or "+-").strip() or "+-"  # el modelo a veces agrega espacios ("- ")
        if lado in ("+", "-"):
            return sp.limit(f, x, punto, dir=lado)
        derecha, izquierda = sp.limit(f, x, punto, dir="+"), sp.limit(f, x, punto, dir="-")
        return derecha if derecha == izquierda else NO_EXISTE
    if operacion == "integral_indefinida":
        return sp.integrate(f, x)
    if operacion == "evaluar":
        return sp.simplify(f.subs(x, analizar(str(spec["punto"]))))
    if operacion == "resolver":
        return sp.solveset(f, x, domain=sp.S.Reals)
    raise ExpresionNoPermitida(f"Operación desconocida: {operacion!r}")


@dataclass(frozen=True)
class ResultadoVerificacion:
    valida: bool
    motivo: str
    esperado: str | None = None


def verificar_ejercicio(spec: dict) -> ResultadoVerificacion:
    """Comprueba la respuesta y que ningún distractor sea también correcto."""
    try:
        x = _PERMITIDOS[spec.get("variable", "x")]
        esperado = _resolver(spec)
        operacion = spec["operacion"]
        if operacion == "resolver":
            if not isinstance(esperado, sp.FiniteSet):
                return ResultadoVerificacion(False, "el conjunto solución no es finito", str(esperado))
            respuesta = sp.FiniteSet(*[analizar(str(r)) for r in spec["respuesta"]])
            correcta = sp.simplify(respuesta.symmetric_difference(esperado)) == sp.S.EmptySet or \
                (len(respuesta) == len(esperado) and all(any(equivalentes(r, e) for e in esperado) for r in respuesta))
            if not correcta:
                return ResultadoVerificacion(False, "la respuesta no coincide", str(esperado))
            for d in spec.get("distractores", []):
                conjunto = sp.FiniteSet(*[analizar(str(r)) for r in (d if isinstance(d, list) else [d])])
                if conjunto == esperado:
                    return ResultadoVerificacion(False, f"el distractor {d!r} también es correcto", str(esperado))
            return ResultadoVerificacion(True, "ok", str(esperado))

        if esperado == NO_EXISTE or _es_no_existe(spec["respuesta"]):
            # Límite bilateral que no existe: la clave debe decir "no existe" y ningún distractor puede decirlo.
            if not (esperado == NO_EXISTE and _es_no_existe(spec["respuesta"])):
                return ResultadoVerificacion(False, "la respuesta no coincide", str(esperado))
            if any(_es_no_existe(d) for d in spec.get("distractores", [])):
                return ResultadoVerificacion(False, "un distractor también dice que no existe", NO_EXISTE)
            return ResultadoVerificacion(True, "ok", NO_EXISTE)
        integral = operacion == "integral_indefinida"
        respuesta = analizar(spec["respuesta"])
        if not equivalentes(respuesta, esperado, x, constante=integral):
            return ResultadoVerificacion(False, "la respuesta no coincide", str(esperado))
        for d in spec.get("distractores", []):
            if _es_no_existe(d):
                continue  # el límite sí existe, así que "no existe" es un distractor válido
            if equivalentes(analizar(d), esperado, x, constante=integral):
                return ResultadoVerificacion(False, f"el distractor {d!r} también es correcto", str(esperado))
        return ResultadoVerificacion(True, "ok", str(esperado))
    except ExpresionNoPermitida as e:
        return ResultadoVerificacion(False, str(e))
    except (KeyError, TypeError, ValueError, sp.SympifyError, NotImplementedError) as e:
        return ResultadoVerificacion(False, f"no se pudo verificar: {e}")
