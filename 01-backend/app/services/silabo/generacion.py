"""Etapas con IA del pipeline (1, 3, 4 y 5), encadenadas con la validación determinista (2).

Todo lo que no pasa los filtros tras 2 rondas de reparación se descarta (sección 5).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from app.services.silabo import gemini
from app.services.silabo.bloom import NIVELES, nivel_por_verbo
from app.services.silabo.preparacion import SilaboPreparado
from app.services.silabo.validacion import Problema, validar_estructura, validar_pregunta
from app.services.silabo.verificacion_sympy import verificar_ejercicio

RONDAS_REPARACION = 2

_S = {"type": "STRING"}
_LISTA_S = {"type": "ARRAY", "items": _S}

ESQUEMA_ESTRUCTURA = {
    "type": "OBJECT",
    "properties": {"unidades": {"type": "ARRAY", "items": {
        "type": "OBJECT",
        "properties": {
            "numero": _S, "nombre": _S, "semanas": _S, "desempenos": _LISTA_S,
            "temas": {"type": "ARRAY", "items": {
                "type": "OBJECT",
                "properties": {
                    "id": _S, "nombre": _S, "cita": _S, "desempeno": _S, "semana": _S,
                    "prerrequisitos": _LISTA_S, "conceptos": _LISTA_S,
                    "nivel_propuesto": {"type": "STRING", "enum": NIVELES},
                },
                "required": ["id", "nombre", "cita", "desempeno", "semana", "prerrequisitos", "conceptos", "nivel_propuesto"],
            }},
        },
        "required": ["numero", "nombre", "semanas", "desempenos", "temas"],
    }}},
    "required": ["unidades"],
}

SISTEMA_GENERADOR = (
    "Eres un diseñador instruccional universitario. Trabajas solo con el sílabo que recibes: no agregas temas "
    "que el sílabo no menciona. Respondes en español."
)

_INSTRUCCIONES_ESTRUCTURA = """Convierte el sílabo en una ruta de aprendizaje por temas.

Reglas:
1. Usa solo las unidades que aparecen en la sección de unidades de aprendizaje, con su número romano (I, II, ...).
   No crees unidades a partir de la sección de evaluación.
2. Cada tema es un contenido específico del sílabo. Si una semana o un párrafo lista varios contenidos
   separados por puntos, divídelos en temas distintos cuando cada uno merezca estudio propio
   (agrupa solo contenidos muy pequeños y relacionados). Omite frases de metodología como
   "Retroalimentación mediante resolución de actividades de aprendizaje" o "Examen final".
3. "cita": copia EXACTAMENTE un fragmento del sílabo (de 3 a 15 palabras) que nombra el tema. Debe poder
   encontrarse literalmente en el texto. No lo parafrasees ni corrijas su ortografía.
4. "desempeno": copia literalmente el desempeño o competencia de la unidad que corresponde al tema, o "" si no hay.
5. "prerrequisitos": ids de temas anteriores necesarios para entender este tema. Solo dependencias reales.
6. "nivel_propuesto": nivel de Bloom esperado según el desempeño de la unidad.
7. "conceptos": de 2 a 5 conceptos concretos que el estudiante debe dominar en el tema.
8. "id": t1, t2, t3... en orden. "semana": la semana o rango de semanas del sílabo.

SÍLABO:
"""


@dataclass
class Registro:
    """Métricas de autocorrección (para la fase de Evaluación de CRISP-DM)."""
    rondas: int = 0
    problemas_por_ronda: list[int] = field(default_factory=list)
    descartados: list[str] = field(default_factory=list)
    detalle: list[dict] = field(default_factory=list)


def _problemas_a_texto(problemas: list[Problema]) -> str:
    return "\n".join(f"- {p.item}: [{p.regla}] {p.detalle}" for p in problemas)


def _descartar_temas(borrador: dict, ids: set[str]) -> dict:
    for unidad in borrador["unidades"]:
        unidad["temas"] = [t for t in unidad["temas"] if t["id"] not in ids]
        for t in unidad["temas"]:
            t["prerrequisitos"] = [p for p in t["prerrequisitos"] if p not in ids]
    return borrador


_ESQUEMA_TEMA = ESQUEMA_ESTRUCTURA["properties"]["unidades"]["items"]["properties"]["temas"]["items"]
ESQUEMA_REPARACION = {
    "type": "OBJECT",
    "properties": {"temas_corregidos": {"type": "ARRAY", "items": _ESQUEMA_TEMA},
                   "unidades_nuevas": ESQUEMA_ESTRUCTURA["properties"]["unidades"]},
    "required": ["temas_corregidos", "unidades_nuevas"],
}


def _correcciones_deterministas(borrador: dict, unidades: list[str], reg: Registro) -> None:
    """Lo que se puede arreglar sin IA: unidades inventadas fuera y ciclos rotos en su última arista."""
    for u in borrador["unidades"]:
        u["numero"] = str(u["numero"]).strip().upper()
    inventadas = [u["numero"] for u in borrador["unidades"] if u["numero"] not in unidades]
    if inventadas:
        reg.detalle.append({"correccion": "unidades_eliminadas", "unidades": inventadas})
        borrador["unidades"] = [u for u in borrador["unidades"] if u["numero"] in unidades]
    temas = {t["id"]: t for u in borrador["unidades"] for t in u["temas"]}
    for t in temas.values():
        t["prerrequisitos"] = [p for p in dict.fromkeys(t["prerrequisitos"]) if p in temas and p != t["id"]]
    while True:
        ciclo = next((p for p in validar_estructura(borrador, "", unidades) if p.regla == "ciclo"), None)
        if not ciclo:
            break
        nodos = ciclo.detalle.split(": ", 1)[1].split(" → ")
        origen, destino = nodos[-2], nodos[-1]
        temas[origen]["prerrequisitos"].remove(destino)
        reg.detalle.append({"correccion": "arista_de_ciclo_eliminada", "tema": origen, "prerrequisito": destino})


def generar_estructura(prep: SilaboPreparado) -> tuple[dict, Registro]:
    """Etapas 1 (borrador), 2 (validación) y 5 (reparación) para el grafo de temas."""
    borrador = gemini.generar_json(_INSTRUCCIONES_ESTRUCTURA + prep.texto_redactado, ESQUEMA_ESTRUCTURA,
                                   sistema=SISTEMA_GENERADOR)
    return autocorregir(borrador, prep, Registro())


def autocorregir(borrador: dict, prep: SilaboPreparado, reg: Registro) -> tuple[dict, Registro]:
    """Etapas 2 y 5 sobre un borrador: validar, corregir lo determinista, reparar con IA y descartar."""
    unidades = prep.metadatos.unidades
    for ronda in range(RONDAS_REPARACION + 1):
        problemas = validar_estructura(borrador, prep.texto_redactado, unidades)
        reg.problemas_por_ronda.append(len(problemas))
        reg.detalle.append({"ronda": ronda, "problemas": [p.__dict__ for p in problemas]})
        _correcciones_deterministas(borrador, unidades, reg)
        problemas = validar_estructura(borrador, prep.texto_redactado, unidades)
        if not problemas or ronda == RONDAS_REPARACION:
            break
        reg.rondas += 1
        # Etapa 5: se reenvían solo los temas que fallaron y las unidades que quedaron sin temas.
        temas = {t["id"]: t for u in borrador["unidades"] for t in u["temas"]}
        fallidos = [temas[i] for i in dict.fromkeys(p.item for p in problemas) if i in temas]
        sin_temas = [p.item.split(":", 1)[1] for p in problemas if p.regla == "unidad_sin_temas"]
        prompt = (
            "Un validador automático encontró estos problemas en una ruta de aprendizaje generada a partir del sílabo:\n"
            f"{_problemas_a_texto(problemas)}\n\n"
            "Devuelve en \"temas_corregidos\" solo los temas listados abajo, corregidos y con el mismo id. "
            "Cada \"cita\" debe ser un fragmento copiado EXACTAMENTE del sílabo (3 a 15 palabras), sin cambiar "
            "letras, tildes ni signos. Si un tema no tiene respaldo en el sílabo, no lo devuelvas.\n"
            + (f"En \"unidades_nuevas\" genera los temas de las unidades {', '.join(sin_temas)}, con ids que empiecen "
               f"en t{len(temas) + 1}. " if sin_temas else "Deja \"unidades_nuevas\" vacío. ")
            + f"\n\nTEMAS A CORREGIR:\n{json.dumps(fallidos, ensure_ascii=False)}\n\nSÍLABO:\n{prep.texto_redactado}"
        )
        reparacion = gemini.generar_json(prompt, ESQUEMA_REPARACION, sistema=SISTEMA_GENERADOR)
        corregidos = {t["id"]: t for t in reparacion.get("temas_corregidos", [])}
        for u in borrador["unidades"]:
            u["temas"] = [corregidos.get(t["id"], t) for t in u["temas"]]
        borrador["unidades"].extend(reparacion.get("unidades_nuevas", []))
        orden = {n: i for i, n in enumerate(unidades)}
        borrador["unidades"].sort(key=lambda u: orden.get(str(u["numero"]).strip().upper(), 99))

    # Lo que sigue fallando tras las rondas de reparación se descarta.
    _correcciones_deterministas(borrador, unidades, reg)
    problemas = validar_estructura(borrador, prep.texto_redactado, unidades)
    malos = {p.item for p in problemas if not p.item.startswith("unidad:")}
    reg.descartados = sorted(malos)
    borrador = _descartar_temas(borrador, malos)

    # Nivel esperado: por código si el desempeño tiene un verbo claro; si no, el que propuso Gemini.
    for unidad in borrador["unidades"]:
        for t in unidad["temas"]:
            detectado = nivel_por_verbo(t.get("desempeno", "")) if t.get("desempeno") else None
            t["nivel_esperado"] = detectado.nivel if detectado else t["nivel_propuesto"]
            t["fuente_nivel"] = "verbo" if detectado else "ia"
    return borrador, reg


# --------------------------------------------------------------------------- preguntas de un tema

ESQUEMA_PREGUNTAS = {
    "type": "OBJECT",
    "properties": {
        "explicacion": _S,
        "ejemplo": _S,
        "preguntas": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {
                "id": _S, "concepto": _S, "nivel_bloom": {"type": "STRING", "enum": NIVELES}, "enunciado": _S,
                "opciones": _LISTA_S, "correcta": {"type": "INTEGER"}, "explicaciones": _LISTA_S,
                "operacion": _S, "expresion": _S, "punto": _S, "lado": _S, "opciones_sympy": _LISTA_S,
                "pistas": _LISTA_S,
            },
            "required": ["id", "concepto", "nivel_bloom", "enunciado", "opciones", "correcta", "explicaciones", "pistas"],
        }},
    },
    "required": ["explicacion", "ejemplo", "preguntas"],
}

# Para cursos procedimentales la especificación verificable es obligatoria: sin ella SymPy no puede comprobar nada.
_ITEM = ESQUEMA_PREGUNTAS["properties"]["preguntas"]["items"]
ESQUEMA_PREGUNTAS_PROCEDIMENTAL = {
    **ESQUEMA_PREGUNTAS,
    "properties": {**ESQUEMA_PREGUNTAS["properties"], "preguntas": {"type": "ARRAY", "items": {
        **_ITEM, "required": _ITEM["required"] + ["operacion", "expresion", "punto", "lado", "opciones_sympy"]}}},
}

_EXTRA_PROCEDIMENTAL = """
Como el curso es procedimental, prefiere ejercicios con respuesta exacta. Cada pregunta debe incluir:
- "operacion": una de derivada, limite, integral_indefinida, evaluar, resolver. Si la pregunta no se puede
  expresar con esas operaciones (por ejemplo dominio, paridad, inyectividad o la interpretación de un teorema),
  usa "conceptual", deja vacíos "expresion", "punto" y "lado", y pon 4 cadenas vacías en "opciones_sympy";
  esas preguntas se verifican de otra forma. Usa "conceptual" solo cuando el tema no admita un ejercicio exacto.
- "expresion": la función en sintaxis de Python/SymPy con la variable x (por ejemplo "(x**2-1)/(x-1)").
- "punto" (para limite y evaluar) y "lado" ("+", "-" o "+-") para límites.
- "opciones_sympy": las 4 opciones en sintaxis SymPy, en el mismo orden que "opciones" (para resolver, separa
  varias soluciones con coma, por ejemplo "2, 3"). Usa oo para infinito, Abs(...) para el valor absoluto, sqrt(...)
  para raíces y no_existe cuando un límite no existe. Para operaciones sin punto, escribe "0" en "punto" y "+-" en "lado".
En "opciones" y en el enunciado escribe la notación para estudiantes (por ejemplo x², √x, ∞).
"""


def generar_preguntas(prep: SilaboPreparado, tema: dict, nivel_estudiante: str = "básico", cantidad: int = 5,
                      evitar: list[str] | None = None, encargo: str | None = None) -> dict:
    """Explicación, ejemplo y preguntas de un tema. `evitar`: enunciados ya aceptados (rondas de reparación).

    `encargo` reemplaza el pedido de explicación y ejemplo (por ejemplo, el caso integrador de una unidad).
    """
    pedido = encargo or (
        "Escribe para el paso Aprender:\n- \"explicacion\": explicación clara del tema en 120 a 180 palabras, adaptada al nivel.\n"
        "- \"ejemplo\": un ejemplo resuelto breve.\n\n")
    prompt = (
        f"Tema: {tema['nombre']} (cita del sílabo: \"{tema['cita']}\").\nConceptos: {', '.join(tema['conceptos'])}.\n"
        f"Nivel de Bloom esperado del tema: {tema['nivel_esperado']}. Nivel del estudiante: {nivel_estudiante}.\n\n"
        + pedido +
        f"Luego escribe {cantidad} preguntas de opción múltiple, cada una asociada a uno de los "
        "conceptos. Exactamente 4 opciones distintas, una sola correcta (índice 0 a 3 en \"correcta\"), distractores "
        "plausibles basados en errores frecuentes, y una explicación por opción que diga por qué es correcta o incorrecta. "
        "En \"pistas\" escribe 3 pistas graduadas: la primera orienta sin dar datos, la segunda señala el paso clave "
        "y la tercera deja la respuesta a un paso, sin decir cuál opción es."
        + (_EXTRA_PROCEDIMENTAL if prep.tipo == "procedimental" else "")
        + ("\nNo repitas ni reformules estas preguntas ya aceptadas:\n- " + "\n- ".join(evitar) if evitar else "")
        + f"\n\nSÍLABO (contexto):\n{prep.texto_redactado[:6000]}"
    )
    esquema = ESQUEMA_PREGUNTAS_PROCEDIMENTAL if prep.tipo == "procedimental" else ESQUEMA_PREGUNTAS
    return gemini.generar_json(prompt, esquema, sistema=SISTEMA_GENERADOR, temperatura=0.4)


def _mezclar_opciones(q: dict) -> dict:
    """Los modelos tienden a poner la correcta en la misma posición; se reordena con una permutación fija por pregunta."""
    import random

    orden = list(range(len(q["opciones"])))
    random.Random(f"{q['tema']}:{q['id']}:{q['enunciado']}").shuffle(orden)
    for campo in ("opciones", "explicaciones", "opciones_sympy"):
        if isinstance(q.get(campo), list) and len(q[campo]) == len(orden):
            q[campo] = [q[campo][i] for i in orden]
    q["correcta"] = orden.index(q["correcta"])
    return q


ESQUEMA_RESOLUCION = {
    "type": "OBJECT",
    "properties": {"respuestas": {"type": "ARRAY", "items": {
        "type": "OBJECT", "properties": {"id": _S, "elegida": {"type": "INTEGER"}}, "required": ["id", "elegida"]}}},
    "required": ["respuestas"],
}

ESQUEMA_CRITICA = {
    "type": "OBJECT",
    "properties": {"revisiones": {"type": "ARRAY", "items": {
        "type": "OBJECT",
        "properties": {"id": _S, "aprobada": {"type": "BOOLEAN"}, "problemas": _LISTA_S},
        "required": ["id", "aprobada", "problemas"]}}},
    "required": ["revisiones"],
}


def verificar_preguntas(prep: SilaboPreparado, tema: dict, lote: dict) -> tuple[list[dict], list[dict]]:
    """Etapas 2, 3 y 4 sobre un lote de preguntas. Devuelve (aceptadas, rechazadas con motivo)."""
    aceptadas, rechazadas = [], []
    candidatas = []
    for q in lote["preguntas"]:
        q["tema"] = tema["id"]
        problemas = validar_pregunta(q, {tema["id"]})
        if problemas:
            rechazadas.append({"id": q["id"], "etapa": 2, "motivo": "; ".join(p.regla for p in problemas)})
            continue
        q.pop("verificacion", None)
        if prep.tipo == "procedimental" and str(q.get("operacion", "")).strip().lower() != "conceptual":
            sym = q.get("opciones_sympy") or []
            if len(sym) != 4 or not q.get("operacion"):
                rechazadas.append({"id": q["id"], "etapa": 3, "motivo": "sin especificación verificable"})
                continue
            opciones = [[s.strip() for s in o.split(",")] for o in sym] if q["operacion"] == "resolver" else sym
            spec = {"operacion": q["operacion"], "expresion": q.get("expresion", ""), "punto": q.get("punto") or "0",
                    "lado": q.get("lado") or "+-", "respuesta": opciones[q["correcta"]],
                    "distractores": [o for i, o in enumerate(opciones) if i != q["correcta"]]}
            r = verificar_ejercicio(spec)
            q["verificacion"] = {"metodo": "sympy", "resultado": r.motivo, "esperado": r.esperado}
            if not r.valida:
                rechazadas.append({"id": q["id"], "etapa": 3, "motivo": f"SymPy: {r.motivo}"})
                continue
        candidatas.append(q)

    # Etapa 3 para lo que SymPy no verificó (cursos conceptuales y preguntas "conceptual" de cursos procedimentales):
    # otro modelo responde sin ver la clave.
    a_ciegas = [q for q in candidatas if "verificacion" not in q]
    if a_ciegas:
        enunciados = [{"id": q["id"], "enunciado": q["enunciado"], "opciones": q["opciones"]} for q in a_ciegas]
        r = gemini.generar_json("Responde cada pregunta con el índice (0 a 3) de la opción correcta.\n"
                                + json.dumps(enunciados, ensure_ascii=False), ESQUEMA_RESOLUCION,
                                modelo=gemini.MODELO_REVISOR, temperatura=0)
        elegidas = {x["id"]: x["elegida"] for x in r["respuestas"]}
        siguen = [q for q in candidatas if "verificacion" in q]
        for q in a_ciegas:
            coincide = elegidas.get(q["id"]) == q["correcta"]
            q["verificacion"] = {"metodo": "resolucion_a_ciegas", "coincide": coincide}
            if coincide:
                siguen.append(q)
            else:
                rechazadas.append({"id": q["id"], "etapa": 3, "motivo": "la resolución a ciegas no coincide con la clave"})
        candidatas = siguen

    if candidatas:
        # Etapa 4: crítica con rúbrica (otro modelo).
        r = gemini.generar_json(
            "Revisa estas preguntas de opción múltiple para estudiantes universitarios. Rúbrica: fidelidad al tema "
            f"\"{tema['nombre']}\", una sola respuesta correcta, sin ambigüedad, distractores plausibles, explicaciones "
            "correctas y lenguaje claro. Marca aprobada=false solo si hay un problema real.\n"
            + json.dumps(candidatas, ensure_ascii=False), ESQUEMA_CRITICA, modelo=gemini.MODELO_REVISOR, temperatura=0)
        revision = {x["id"]: x for x in r["revisiones"]}
        for q in candidatas:
            rev = revision.get(q["id"], {"aprobada": True, "problemas": []})
            if rev["aprobada"]:
                aceptadas.append(_mezclar_opciones(q))
            else:
                rechazadas.append({"id": q["id"], "etapa": 4, "motivo": "; ".join(rev["problemas"])})
    return aceptadas, rechazadas
