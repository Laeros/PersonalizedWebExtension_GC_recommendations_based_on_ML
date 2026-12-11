"""Reglas de la ruta por temas (secciones 6 y 7 de la especificación), sin base de datos.

Los umbrales están marcados como provisionales: la especificación (sección 13) los deja pendientes del piloto.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta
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
    if tipo == "repaso":  # el repaso puede usar cualquier pregunta del tema o del material de repaso
        return list(contenido.get("comprobar", [])) + list(contenido.get("practicar", [])) + list(contenido.get("preguntas", []))
    raise ValueError(f"tipo desconocido: {tipo}")


# --------------------------------------------------------------------------- aprendizaje adaptativo
#
# Modelo del estudiante por concepto y escalera de repaso. Umbrales provisionales (sección 13).

RACHA_DOMINIO = 2                        # aciertos seguidos para recuperar un concepto que se falló
INTERVALOS_REPASO_DIAS = (1, 3, 7, 14)   # repaso espaciado de un concepto recuperado
PREGUNTAS_POR_CONCEPTO = 2               # preguntas de cada concepto en una ronda de repaso

# Escalera de apoyo: cada ronda de repaso que no recupera el concepto sube un escalón. Nunca bloquea la ruta.
ESCALONES = {
    1: "explicacion_alternativa",  # otra explicación del concepto, ejemplo por pasos y preguntas nuevas
    2: "practica_guiada",          # además, preguntas con pistas graduadas y el ejemplo del tema
    3: "ir_a_la_causa",            # además, temas prerrequisito, nivelación, lectura del sílabo y consulta humana
}

PENDIENTES = {"por_reforzar", "en_progreso"}


def clave_repaso(tema_id: str, concepto: str) -> str:
    """Clave del material de repaso de un concepto (cabe en contenido_ruta.clave, 40 caracteres)."""
    huella = hashlib.sha1(concepto.strip().lower().encode("utf-8")).hexdigest()[:8]
    return f"repaso:{tema_id}:{huella}"


def clave_de_dominio(clave: str) -> str:
    """Las respuestas del material de repaso cuentan para el tema al que pertenecen."""
    if clave.startswith("repaso:"):
        return "tema:" + clave.split(":")[1]
    return clave


def actualizar_dominio(previo: Optional[Mapping[str, Any]], correcta: bool, hoy: date) -> dict:
    """Actualiza un concepto con una respuesta.

    Un concepto que nunca se falló queda dominado con el primer acierto. Si se falló, hacen falta RACHA_DOMINIO
    aciertos seguidos para recuperarlo. Un fallo lo deja por reforzar y disponible para repasar desde hoy.
    """
    d = {"aciertos": 0, "fallos": 0, "racha": 0, "estado": "en_progreso", "repasos": 0, "proximo_repaso": None}
    d.update(previo or {})
    if correcta:
        d["aciertos"] += 1
        d["racha"] += 1
        if d["fallos"] == 0 or d["racha"] >= RACHA_DOMINIO or d["estado"] == "dominado":
            d["estado"] = "dominado"
        else:
            d["estado"] = "en_progreso"
    else:
        d["fallos"] += 1
        d["racha"] = 0
        d["estado"] = "por_reforzar"
        d["proximo_repaso"] = hoy
    return d


def cerrar_ronda(previo: Mapping[str, Any], hoy: date) -> dict:
    """Al cerrar una ronda de repaso: si el concepto se recuperó, se programa el siguiente repaso espaciado."""
    d = dict(previo)
    d["repasos"] = d.get("repasos", 0) + 1
    if d["estado"] == "dominado":
        i = d["repasos"] - 1
        d["proximo_repaso"] = hoy + timedelta(days=INTERVALOS_REPASO_DIAS[i]) if i < len(INTERVALOS_REPASO_DIAS) else None
    else:
        d["proximo_repaso"] = hoy
    return d


def motivo_repaso(d: Mapping[str, Any], hoy: date) -> Optional[str]:
    """'reforzar' si el concepto está pendiente; 'espaciado' si toca recordarlo; None si no hace falta."""
    if d["estado"] in PENDIENTES:
        return "reforzar"
    proximo = d.get("proximo_repaso")
    if d["estado"] == "dominado" and d.get("fallos", 0) > 0 and proximo and proximo <= hoy:
        return "espaciado"
    return None


def escalon(d: Mapping[str, Any]) -> int:
    """Escalón de apoyo de un concepto: 1 la primera vez; sube con cada ronda que no lo recupera (máximo 3)."""
    if d["estado"] == "dominado":
        return 1  # repaso espaciado: solo recordar
    return min(3, 1 + d.get("repasos", 0))


def elegir_preguntas(conceptos: list[str], banco: list[tuple[str, Mapping[str, Any], str]], respondidas: set[str],
                     por_concepto: int = PREGUNTAS_POR_CONCEPTO) -> list[dict]:
    """Preguntas de una ronda de repaso: primero las que el estudiante no ha visto, para medir aprendizaje y no memoria.

    `banco`: (clave de origen, pregunta, concepto) en orden de preferencia. Solo si no quedan preguntas nuevas de un
    concepto se repiten las ya vistas, marcadas como tales.
    """
    elegidas: list[dict] = []
    usadas: set[str] = set()
    for concepto in conceptos:
        propias = [(c, q) for c, q, k in banco if k.strip().lower() == concepto.strip().lower()]
        nuevas = [(c, q, False) for c, q in propias if q["id"] not in respondidas]
        vistas = [(c, q, True) for c, q in propias if q["id"] in respondidas]
        n = 0
        for c, q, vista in nuevas + vistas:
            if n >= por_concepto:
                break
            if q["id"] in usadas:
                continue
            usadas.add(q["id"])
            elegidas.append({**pregunta_publica(q, con_pistas=True), "clave": c, "concepto": concepto, "vista": vista})
            n += 1
    return elegidas
