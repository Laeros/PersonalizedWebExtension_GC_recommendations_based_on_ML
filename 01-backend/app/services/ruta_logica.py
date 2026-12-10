"""Reglas de la ruta por temas (secciones 6 y 7 de la especificación), sin base de datos.

Los umbrales están marcados como provisionales: la especificación (sección 13) los deja pendientes del piloto.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Iterable, Mapping, Optional

NIVELES = ["Recordar", "Comprender", "Aplicar", "Analizar", "Evaluar", "Crear"]

# Umbrales provisionales (sección 13).
UMBRAL_NIVEL_ESPERADO = 0.8   # fracción de aciertos para alcanzar el nivel esperado
UMBRAL_UN_NIVEL_MENOS = 0.5   # por debajo de esto, dos niveles menos
REPORTES_PARA_RETIRAR = 3     # etapa 7

HECHO = {"completado", "saltado_por_suficiencia"}


def temas_en_orden(unidades: Iterable[Mapping[str, Any]]) -> list[dict]:
    return [dict(t, unidad=u["numero"]) for u in unidades for t in u["temas"]]


def estados_temas(unidades: Iterable[Mapping[str, Any]], progreso: Mapping[str, str]) -> dict[str, str]:
    """Estado visible de cada tema: completado, saltado, en_curso, disponible o bloqueado.

    Un tema se desbloquea cuando todos sus prerrequisitos están completados o saltados por suficiencia.
    """
    temas = temas_en_orden(unidades)
    estados: dict[str, str] = {}
    for t in temas:
        p = progreso.get(f"tema:{t['id']}")
        if p == "completado":
            estados[t["id"]] = "completado"
        elif p == "saltado_por_suficiencia":
            estados[t["id"]] = "saltado"
        elif all(progreso.get(f"tema:{x}") in HECHO for x in t.get("prerrequisitos", [])):
            estados[t["id"]] = "en_curso" if p == "en_curso" else "disponible"
        else:
            estados[t["id"]] = "bloqueado"
    return estados


def siguiente_tema(unidades: Iterable[Mapping[str, Any]], estados: Mapping[str, str],
                   prioridad: Optional[set[str]] = None) -> Optional[dict]:
    """El tema en curso; si no hay, el primer disponible (antes los de la próxima evaluación, si se indican)."""
    temas = temas_en_orden(unidades)
    for t in temas:
        if estados.get(t["id"]) == "en_curso":
            return t
    disponibles = [t for t in temas if estados.get(t["id"]) == "disponible"]
    if prioridad:
        preferidos = [t for t in disponibles if t["id"] in prioridad]
        if preferidos:
            return preferidos[0]
    return disponibles[0] if disponibles else None


def primera_semana(texto: str) -> Optional[int]:
    m = re.search(r"\d+", texto or "")
    return int(m.group()) if m else None


SEMANAS_SEMESTRE = 18


def semana_actual(fecha_inicio: Optional[date], hoy: date) -> Optional[int]:
    """Semana del semestre; None antes del inicio o después del fin (sílabo de un periodo pasado)."""
    if not fecha_inicio or hoy < fecha_inicio:
        return None
    semana = (hoy - fecha_inicio).days // 7 + 1
    return semana if semana <= SEMANAS_SEMESTRE else None


def nivel_alcanzado(aciertos: int, total: int, esperado: str) -> str:
    """Nivel alcanzado frente al esperado (umbrales provisionales)."""
    i = NIVELES.index(esperado) if esperado in NIVELES else 2
    if total <= 0:
        return NIVELES[max(0, i - 2)]
    f = aciertos / total
    if f >= UMBRAL_NIVEL_ESPERADO:
        return NIVELES[i]
    if f >= UMBRAL_UN_NIVEL_MENOS:
        return NIVELES[max(0, i - 1)]
    return NIVELES[max(0, i - 2)]


def alcanza(nivel: str, esperado: str) -> bool:
    return NIVELES.index(nivel) >= NIVELES.index(esperado)


def conceptos(preguntas: Iterable[Mapping[str, Any]], aciertos: Mapping[str, bool]) -> tuple[list[str], list[str]]:
    """(domina, por reforzar): un concepto se refuerza si alguna de sus preguntas se falló."""
    domina, reforzar = [], []
    for q in preguntas:
        if q["id"] not in aciertos:
            continue
        destino = domina if aciertos[q["id"]] else reforzar
        if q["concepto"] not in destino:
            destino.append(q["concepto"])
    domina = [c for c in domina if c not in reforzar]
    return domina, reforzar


def decidir_repaso(fraccion: float, pistas_usadas: int, intentos_fallidos: int, riesgo_rf: Optional[bool]) -> Optional[str]:
    """Si el repaso se ofrece como recomendación principal o secundaria (nunca se muestra como «riesgo»).

    Sin conceptos fallados no hay repaso. El Random Forest inclina la balanza en los casos intermedios.
    """
    if fraccion >= 1.0:
        return None
    if fraccion < UMBRAL_UN_NIVEL_MENOS:
        return "principal"
    if fraccion < UMBRAL_NIVEL_ESPERADO and (riesgo_rf or pistas_usadas >= 3 or intentos_fallidos >= 3):
        return "principal"
    return "secundaria"


def pregunta_publica(q: Mapping[str, Any], con_pistas: bool = False) -> dict:
    """La pregunta sin la clave ni las explicaciones: el backend corrige y devuelve la retroalimentación."""
    verificacion = (q.get("verificacion") or {}).get("metodo", "")
    datos = {"id": q["id"], "concepto": q["concepto"], "enunciado": q["enunciado"], "opciones": q["opciones"],
             "verificacion": verificacion}
    if con_pistas:
        datos["pistas"] = list(q.get("pistas") or [])[:3]
    return datos


def preguntas_de(contenido: Mapping[str, Any], tipo: str) -> list[dict]:
    """Preguntas de un contenido según el uso: comprobar, practicar, suficiencia, nivelacion o reto."""
    if tipo in ("comprobar", "suficiencia", "nivelacion"):
        return list(contenido.get("comprobar", []))
    if tipo == "practicar":
        return list(contenido.get("practicar", []))
    if tipo == "reto":
        return list(contenido.get("preguntas", []))
    raise ValueError(f"tipo desconocido: {tipo}")
