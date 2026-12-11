"""Contenido de la ruta: pasos de cada tema, temas de nivelación y reto de cada unidad (etapas 1 a 6).

Todo pasa por `verificar_preguntas` (validación, SymPy o resolución a ciegas, y crítica con rúbrica).
Si faltan preguntas, se piden solo las que faltan, como máximo RONDAS_REPARACION veces (etapa 5).
Si un tema queda con menos de MINIMO_COMPROBAR preguntas válidas, se marca "contenido_limitado" (etapa 6).
"""
from __future__ import annotations

from app.services.silabo import gemini
from app.services.silabo.generacion import RONDAS_REPARACION, generar_preguntas, verificar_preguntas
from app.services.silabo.preparacion import SilaboPreparado

OBJETIVO_COMPROBAR = 5
OBJETIVO_PRACTICAR = 2
MINIMO_COMPROBAR = 3
OBJETIVO_RETO = 3


def _con_reparacion(prep: SilaboPreparado, tema: dict, objetivo: int, encargo: str | None = None) -> dict:
    """Genera `objetivo` preguntas verificadas; repone las rechazadas en rondas acotadas."""
    lote = generar_preguntas(prep, tema, cantidad=objetivo, encargo=encargo)
    modelos = [gemini.ultimo_modelo_usado]
    for i, q in enumerate(lote["preguntas"], 1):
        q["id"] = f"{tema['id']}-q{i}"
    generadas = len(lote["preguntas"])
    aceptadas, rechazadas = verificar_preguntas(prep, tema, lote)
    primera = len(aceptadas)
    rondas = 0
    while len(aceptadas) < objetivo and rondas < RONDAS_REPARACION:
        rondas += 1
        faltan = objetivo - len(aceptadas)
        extra = generar_preguntas(prep, tema, cantidad=faltan, evitar=[q["enunciado"] for q in aceptadas])
        modelos.append(gemini.ultimo_modelo_usado)
        for i, q in enumerate(extra["preguntas"], 1):
            q["id"] = f"{tema['id']}-r{rondas}q{i}"
        generadas += len(extra["preguntas"])
        a, r = verificar_preguntas(prep, tema, extra)
        aceptadas += a
        rechazadas += r
    return {
        "explicacion": lote.get("explicacion", ""), "ejemplo": lote.get("ejemplo", ""),
        "aceptadas": aceptadas[:objetivo], "rechazadas": rechazadas,
        "registro": {"generadas": generadas, "aceptadas_primera_ronda": primera, "aceptadas": len(aceptadas),
                     "rechazadas": len(rechazadas), "rondas_reparacion": rondas, "modelos": modelos},
    }


def contenido_tema(prep: SilaboPreparado, tema: dict) -> dict:
    """Aprender (explicación y ejemplo), Comprobar (5 preguntas) y Practicar (2 ejercicios con pistas)."""
    r = _con_reparacion(prep, tema, OBJETIVO_COMPROBAR + OBJETIVO_PRACTICAR)
    preguntas = r["aceptadas"]
    # Practicar usa las que traen las 3 pistas; Comprobar, el resto.
    con_pistas = [q for q in preguntas if len(q.get("pistas") or []) >= 3]
    practicar = con_pistas[-OBJETIVO_PRACTICAR:] if len(preguntas) > MINIMO_COMPROBAR else []
    comprobar = [q for q in preguntas if q not in practicar][:OBJETIVO_COMPROBAR]
    return {
        "tema": tema["id"], "explicacion": r["explicacion"], "ejemplo": r["ejemplo"],
        "comprobar": comprobar, "practicar": practicar, "rechazadas": r["rechazadas"],
        "estado": "completo" if len(comprobar) >= MINIMO_COMPROBAR else "contenido_limitado",
        "registro": r["registro"],
    }


def contenido_nivelacion(prep: SilaboPreparado, nid: str, titulo: str, origen: str) -> dict:
    """Tema de nivelación para una competencia previa o un curso prerrequisito (nunca bloquea la ruta)."""
    tema = {"id": nid, "nombre": titulo, "cita": titulo, "conceptos": ["conocimientos previos del curso"],
            "nivel_esperado": "Aplicar"}
    r = _con_reparacion(prep, tema, OBJETIVO_COMPROBAR)
    return {
        "id": nid, "titulo": titulo, "origen": origen, "explicacion": r["explicacion"], "ejemplo": r["ejemplo"],
        "comprobar": r["aceptadas"], "rechazadas": r["rechazadas"],
        "estado": "completo" if len(r["aceptadas"]) >= MINIMO_COMPROBAR else "contenido_limitado",
        "registro": r["registro"],
    }


_ENCARGO_RETO = (
    "Este es el paso Demostrar, al cerrar la unidad. Escribe en \"explicacion\" un caso integrador de 80 a 130 "
    "palabras, realista y propio de la carrera de Ingeniería de Software, que obligue a usar varios temas de la "
    "unidad a la vez. Deja \"ejemplo\" vacío. Las preguntas deben responderse a partir del caso.\n\n"
)


def reto_unidad(prep: SilaboPreparado, unidad: dict) -> dict:
    """Paso Demostrar: un caso integrador con 3 preguntas verificadas."""
    temas = unidad["temas"]
    tema = {"id": f"u{unidad['numero']}", "nombre": f"Unidad {unidad['numero']}: {unidad['nombre']}",
            "cita": unidad["nombre"], "conceptos": sorted({c for t in temas for c in t.get("conceptos", [])})[:12],
            "nivel_esperado": max((t["nivel_esperado"] for t in temas),
                                  key=["Recordar", "Comprender", "Aplicar", "Analizar", "Evaluar", "Crear"].index)}
    r = _con_reparacion(prep, tema, OBJETIVO_RETO, encargo=_ENCARGO_RETO)
    return {
        "unidad": unidad["numero"], "caso": r["explicacion"], "preguntas": r["aceptadas"], "rechazadas": r["rechazadas"],
        "estado": "completo" if len(r["aceptadas"]) >= 2 else "contenido_limitado", "registro": r["registro"],
    }


# --------------------------------------------------------------------------- repaso adaptativo

OBJETIVO_REPASO = 4  # dos rondas de repaso con preguntas nuevas
MINIMO_REPASO = 2
_NIVELES = ["Recordar", "Comprender", "Aplicar", "Analizar", "Evaluar", "Crear"]

_ENCARGO_REPASO = (
    "Este material es un REPASO para un estudiante que falló preguntas sobre el concepto «{concepto}» del tema. "
    "Ya leyó la explicación general del tema y no le bastó, así que no la repitas:\n"
    "- \"explicacion\": explica SOLO ese concepto de otra manera, en 90 a 140 palabras: más simple, con una analogía "
    "cotidiana o propia de la Ingeniería de Software, y nombrando el error más frecuente al aplicarlo.\n"
    "- \"ejemplo\": un ejemplo resuelto en pasos numerados (\"1. ...\", \"2. ...\", \"3. ...\"), cada paso en una "
    "oración.\nTodas las preguntas deben evaluar ese concepto, empezando por comprenderlo antes de aplicarlo.\n\n"
)


def repaso_concepto(prep: SilaboPreparado, tema: dict, concepto: str, huella: str) -> dict:
    """Material de repaso de un concepto fallado: explicación alternativa, ejemplo por pasos y preguntas nuevas.

    Se genera la primera vez que algún estudiante falla el concepto y queda en caché para todos los del sílabo.
    Las preguntas apuntan un nivel de Bloom por debajo del esperado del tema (escalón de apoyo) y pasan por la misma
    verificación y crítica que el resto; lo que no la supera se descarta.
    """
    esperado = tema.get("nivel_esperado", "Aplicar")
    nivel = _NIVELES[max(1, _NIVELES.index(esperado) - 1)] if esperado in _NIVELES else "Comprender"
    base = {"id": f"{tema['id']}-rp{huella}", "nombre": f"{tema['nombre']}: {concepto}", "cita": tema["cita"],
            "conceptos": [concepto], "nivel_esperado": nivel}
    r = _con_reparacion(prep, base, OBJETIVO_REPASO, encargo=_ENCARGO_REPASO.format(concepto=concepto))
    return {
        "tema": tema["id"], "concepto": concepto, "nivel": nivel, "explicacion": r["explicacion"],
        "ejemplo": r["ejemplo"], "preguntas": r["aceptadas"], "rechazadas": r["rechazadas"],
        "estado": "completo" if len(r["aceptadas"]) >= MINIMO_REPASO else "contenido_limitado",
        "registro": r["registro"],
    }
