"""Etapa 2 del pipeline: validación determinista de lo que genera Gemini (sin IA).

Formato esperado del borrador de la etapa 1:

    {"unidades": [{"numero": "I", "nombre": "...",
                   "temas": [{"id": "t1", "nombre": "...", "cita": "texto literal del sílabo",
                              "prerrequisitos": ["t0"], "nivel_esperado": "Aplicar"}]}]}

Cada problema se devuelve con el id del ítem para que la etapa 5 repare solo lo que falló.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.silabo.bloom import NIVELES
from app.services.silabo.preparacion import normalizar_para_comparar

LARGO_MINIMO_CITA = 12


@dataclass(frozen=True)
class Problema:
    item: str
    regla: str
    detalle: str


def cita_literal(cita: str, texto_silabo: str) -> bool:
    """La cita aparece tal cual en el sílabo (ignorando tildes, mayúsculas y saltos de línea)."""
    c = normalizar_para_comparar(cita)
    return len(c) >= LARGO_MINIMO_CITA and c in normalizar_para_comparar(texto_silabo)


def _ciclo(grafo: dict[str, list[str]]) -> list[str] | None:
    """Devuelve un ciclo si existe (búsqueda en profundidad con colores)."""
    color = {n: 0 for n in grafo}
    pila: list[str] = []

    def visitar(n: str) -> list[str] | None:
        color[n] = 1
        pila.append(n)
        for m in grafo.get(n, []):
            if color.get(m) == 1:
                return pila[pila.index(m):] + [m]
            if color.get(m) == 0:
                encontrado = visitar(m)
                if encontrado:
                    return encontrado
        pila.pop()
        color[n] = 2
        return None

    for n in grafo:
        if color[n] == 0:
            encontrado = visitar(n)
            if encontrado:
                return encontrado
    return None


def validar_estructura(borrador: dict, texto_silabo: str, unidades_silabo: list[str]) -> list[Problema]:
    problemas: list[Problema] = []
    temas: dict[str, dict] = {}
    unidades_borrador = []

    for unidad in borrador.get("unidades", []):
        numero = str(unidad.get("numero", "")).strip().upper()
        unidades_borrador.append(numero)
        if numero not in unidades_silabo:
            problemas.append(Problema(f"unidad:{numero}", "unidad_inexistente",
                                      f"La unidad {numero!r} no existe en el sílabo ({', '.join(unidades_silabo)})."))
        for tema in unidad.get("temas", []):
            tid = str(tema.get("id", "")).strip()
            if not tid:
                problemas.append(Problema(f"unidad:{numero}", "tema_sin_id", "Hay un tema sin id."))
                continue
            if tid in temas:
                problemas.append(Problema(tid, "id_duplicado", "El id del tema se repite."))
            temas[tid] = tema
            if not cita_literal(tema.get("cita", ""), texto_silabo):
                problemas.append(Problema(tid, "cita_no_literal",
                                          "La cita no aparece literalmente en el sílabo o es demasiado corta."))
            # El borrador trae "nivel_propuesto"; "nivel_esperado" se fija después con la tabla de verbos.
            nivel = tema.get("nivel_esperado", tema.get("nivel_propuesto"))
            if nivel not in NIVELES:
                problemas.append(Problema(tid, "nivel_invalido", f"Nivel de Bloom inválido: {nivel!r}."))

    # Una cita literal pero ajena al tema también es un error: dos temas no pueden anclarse en el mismo fragmento.
    por_cita: dict[str, list[str]] = {}
    for tid, tema in temas.items():
        por_cita.setdefault(normalizar_para_comparar(tema.get("cita", "")), []).append(tid)
    for ids in por_cita.values():
        for tid in ids[1:]:
            problemas.append(Problema(tid, "cita_repetida", f"La cita es la misma que la del tema {ids[0]}; debe nombrar este tema."))

    for numero in unidades_silabo:
        if numero not in unidades_borrador:
            problemas.append(Problema(f"unidad:{numero}", "unidad_sin_temas", f"La unidad {numero} del sílabo no tiene temas."))

    grafo = {tid: [str(p) for p in t.get("prerrequisitos", [])] for tid, t in temas.items()}
    for tid, previos in grafo.items():
        for p in previos:
            if p not in temas:
                problemas.append(Problema(tid, "prerrequisito_inexistente", f"El prerrequisito {p!r} no es un tema."))
            elif p == tid:
                problemas.append(Problema(tid, "prerrequisito_propio", "El tema es prerrequisito de sí mismo."))
    grafo_valido = {t: [p for p in ps if p in temas and p != t] for t, ps in grafo.items()}
    ciclo = _ciclo(grafo_valido)
    if ciclo:
        problemas.append(Problema(ciclo[0], "ciclo", "Los prerrequisitos forman un ciclo: " + " → ".join(ciclo)))
    return problemas


def validar_pregunta(pregunta: dict, temas_validos: set[str]) -> list[Problema]:
    """Pregunta de opción múltiple:

    {"id": "q1", "tema": "t1", "concepto": "...", "nivel_bloom": "Comprender", "enunciado": "...",
     "opciones": ["a", "b", "c", "d"], "correcta": 2, "explicaciones": ["...", "...", "...", "..."]}
    """
    qid = str(pregunta.get("id", "?"))
    problemas: list[Problema] = []
    opciones = pregunta.get("opciones", [])
    normalizadas = [normalizar_para_comparar(str(o)) for o in opciones]
    if len(opciones) != 4:
        problemas.append(Problema(qid, "opciones_cantidad", f"Debe tener 4 opciones y tiene {len(opciones)}."))
    if len(set(normalizadas)) != len(normalizadas) or any(not o for o in normalizadas):
        problemas.append(Problema(qid, "opciones_repetidas", "Hay opciones vacías o repetidas."))
    correcta = pregunta.get("correcta")
    if not isinstance(correcta, int) or isinstance(correcta, bool) or not 0 <= correcta < len(opciones):
        problemas.append(Problema(qid, "correcta_invalida", "El índice de la opción correcta no es válido."))
    if len(pregunta.get("explicaciones", [])) != len(opciones):
        problemas.append(Problema(qid, "explicaciones", "Debe haber una explicación por opción."))
    if pregunta.get("tema") not in temas_validos:
        problemas.append(Problema(qid, "tema_inexistente", f"El tema {pregunta.get('tema')!r} no existe."))
    if not str(pregunta.get("concepto", "")).strip():
        problemas.append(Problema(qid, "sin_concepto", "La pregunta no indica el concepto que evalúa."))
    if pregunta.get("nivel_bloom") not in NIVELES:
        problemas.append(Problema(qid, "nivel_invalido", "Nivel de Bloom inválido."))
    if not str(pregunta.get("enunciado", "")).strip():
        problemas.append(Problema(qid, "sin_enunciado", "La pregunta no tiene enunciado."))
    return problemas
