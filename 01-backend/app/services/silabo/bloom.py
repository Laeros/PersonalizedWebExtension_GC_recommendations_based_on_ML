"""Nivel de Bloom esperado a partir de los verbos del sílabo (sin IA).

Gemini solo propone el nivel cuando aquí no se encuentra un verbo claro (sección 4.3).
Se usan formas exactas (infinitivo y tercera persona) y no raíces, para no confundir verbos
con sustantivos ("diseñar" frente a "diseño", "usar" frente a "uso").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.silabo.preparacion import normalizar_para_comparar

NIVELES = ["Recordar", "Comprender", "Aplicar", "Analizar", "Evaluar", "Crear"]

_VERBOS = {
    "Recordar": ["conocer", "conoce", "reconocer", "reconoce", "recordar", "recuerda", "definir", "define",
                 "enumerar", "enumera", "nombrar", "nombra", "listar", "lista", "memorizar", "memoriza"],
    "Comprender": ["entender", "entiende", "comprender", "comprende", "explicar", "explica", "interpretar",
                   "interpreta", "describir", "describe", "resumir", "resume", "ejemplificar", "ejemplifica",
                   "clasificar", "clasifica", "inferir", "infiere"],
    "Aplicar": ["aplicar", "aplica", "resolver", "resuelve", "calcular", "calcula", "utilizar", "utiliza",
                "usar", "usa", "emplear", "emplea", "implementar", "implementa", "ejecutar", "ejecuta",
                "hallar", "halla", "demostrar", "demuestra", "graficar", "grafica"],
    # La especificación ubica "identificar" en Analizar, como en el desempeño de Arquitectura
    # ("Identificar el uso de los principales patrones").
    "Analizar": ["analizar", "analiza", "distinguir", "distingue", "identificar", "identifica", "comparar",
                 "compara", "diferenciar", "diferencia", "examinar", "examina", "organizar", "organiza",
                 "relacionar", "relaciona"],
    "Evaluar": ["evaluar", "evalua", "valorar", "valora", "juzgar", "juzga", "justificar", "justifica",
                "criticar", "critica", "argumentar", "argumenta", "verificar", "verifica", "medir", "mide"],
    "Crear": ["crear", "crea", "elaborar", "elabora", "disenar", "disena", "construir", "construye",
              "proponer", "propone", "planificar", "planifica", "generar", "genera", "formular", "formula",
              "modelar", "modela", "desarrollar", "desarrolla"],
}
_VERBO_A_NIVEL = {v: nivel for nivel, verbos in _VERBOS.items() for v in verbos}

# Fórmulas que introducen el verbo real: "Desarrollar en el estudiante habilidades para aplicar…".
_PREFIJO_META = re.compile(r"^(?:desarrollar|desarrolla|fomentar|promover|lograr)\s+en\s+(?:el|los)\s+(?:estudiantes?|alumnos?),?\s*")
_INTRODUCTOR = re.compile(r"\b(?:habilidades?|capacidad(?:es)?|destrezas?|competencias?)\s+(?:para|de)\s+(\w+)")


@dataclass(frozen=True)
class NivelDetectado:
    nivel: str
    verbo: str

    @property
    def indice(self) -> int:
        return NIVELES.index(self.nivel)


def nivel_por_verbo(frase: str) -> NivelDetectado | None:
    """Nivel de una frase de desempeño o competencia; None si no hay un verbo claro."""
    texto = normalizar_para_comparar(frase)
    intro = _INTRODUCTOR.search(texto)
    if intro and intro.group(1) in _VERBO_A_NIVEL:
        return NivelDetectado(_VERBO_A_NIVEL[intro.group(1)], intro.group(1))
    texto = _PREFIJO_META.sub("", texto)
    for palabra in re.findall(r"[a-zñ]+", texto):
        if palabra in _VERBO_A_NIVEL:
            return NivelDetectado(_VERBO_A_NIVEL[palabra], palabra)
    return None


def nivel_maximo(frases: list[str]) -> NivelDetectado | None:
    """Nivel más alto entre varias frases (por ejemplo, los desempeños de una unidad)."""
    detectados = [d for d in (nivel_por_verbo(f) for f in frases) if d]
    return max(detectados, key=lambda d: d.indice) if detectados else None
