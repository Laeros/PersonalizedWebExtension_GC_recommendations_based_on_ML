"""Catálogo de demostración de materiales y mapa de competencias por nivel de Bloom.

AVISO: es un catálogo SINTÉTICO construido para la tesis (no proviene de un curso real de
Classroom). Cada material tiene un concepto principal (``topic``) que actúa como etiqueta de
relevancia en la evaluación del recomendador (CP-IA-01). En producción debe sustituirse por el
catálogo del curso real, conservando el contrato ``Material``.
"""
from typing import Dict, List, Tuple

from app.services.recommender_service import Material

BLOOM_LEVELS: Tuple[str, ...] = ("REMEMBER", "UNDERSTAND", "APPLY", "ANALYZE", "EVALUATE", "CREATE")

# Competencias (vocabulario del espacio de vacíos cognitivos) agrupadas por nivel de Bloom.
CONCEPTS_BY_LEVEL: Tuple[Tuple[str, ...], ...] = (
    ("variables", "tipos", "operadores"),          # 0 REMEMBER
    ("condicionales", "bucles", "cadenas"),        # 1 UNDERSTAND
    ("funciones", "listas", "diccionarios"),       # 2 APPLY
    ("depuracion", "excepciones", "pruebas"),      # 3 ANALYZE
    ("complejidad", "ordenamiento", "busqueda"),   # 4 EVALUATE
    ("clases", "recursion", "archivos"),           # 5 CREATE
)
CONCEPTS: Tuple[str, ...] = tuple(c for level in CONCEPTS_BY_LEVEL for c in level)
CONCEPT_LEVEL: Dict[str, int] = {c: i for i, level in enumerate(CONCEPTS_BY_LEVEL) for c in level}

_LABELS: Dict[str, str] = {
    "variables": "Variables", "tipos": "Tipos de datos", "operadores": "Operadores",
    "condicionales": "Condicionales", "bucles": "Bucles for y while", "cadenas": "Cadenas de texto",
    "funciones": "Funciones", "listas": "Listas", "diccionarios": "Diccionarios",
    "depuracion": "Depuración", "excepciones": "Excepciones", "pruebas": "Pruebas unitarias",
    "complejidad": "Complejidad algorítmica", "ordenamiento": "Ordenamiento", "busqueda": "Búsqueda",
    "clases": "Clases y objetos", "recursion": "Recursión", "archivos": "Archivos",
}
_TYPES: Tuple[str, ...] = ("BASE_READING", "VIDEO", "PRACTICE_QUIZ", "DEBUGGING_EXERCISE", "PROJECT")
_FILLER = "introduccion ejemplos guia practica resumen"


def _build_catalog() -> Tuple[List[Material], Dict[str, str], Dict[str, str]]:
    """3 materiales por concepto: (a) puro, (b) + concepto del mismo nivel, (c) + concepto de otro nivel."""
    materials: List[Material] = []
    topics: Dict[str, str] = {}
    types: Dict[str, str] = {}
    counter = 1
    for level, concepts in enumerate(CONCEPTS_BY_LEVEL):
        for index, concept in enumerate(concepts):
            same_level = concepts[(index + 1) % len(concepts)]
            other_level = CONCEPTS_BY_LEVEL[level - 1 if level > 0 else 1][index]
            variants = (
                (f"{_LABELS[concept]}: lectura base", f"{concept} {concept} {_FILLER}"),
                (f"{_LABELS[concept]} y {_LABELS[same_level].lower()}", f"{concept} {concept} {same_level} {_FILLER}"),
                (f"{_LABELS[concept]} aplicado a {_LABELS[other_level].lower()}", f"{concept} {concept} {other_level} {_FILLER}"),
            )
            for variant, (title, text) in enumerate(variants):
                material_id = f"M{counter:02d}"
                materials.append(Material(material_id, title, text))
                topics[material_id] = concept
                types[material_id] = _TYPES[(level + variant) % len(_TYPES)]
                counter += 1
    return materials, topics, types


CATALOG, MATERIAL_TOPIC, MATERIAL_TYPE = _build_catalog()
MATERIAL_TITLE: Dict[str, str] = {m.material_id: m.title for m in CATALOG}
