"""Malla curricular: carga, validación y emparejamiento de cursos de Classroom (sección 4.4)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.services.silabo.preparacion import normalizar_para_comparar

_CODIGO = re.compile(r"(?<![\d.])\d\.\d{1,2}\.\d{1,2}\.\d{2}(?![\d.])")
_ARABIGO_A_ROMANO = {"1": "i", "2": "ii", "3": "iii", "4": "iv", "5": "v"}
# Texto que Classroom suele agregar al nombre del curso y que no ayuda a emparejar.
_RUIDO = re.compile(r"\b20\d{2}\s*-\s*(?:ii|i|1|2)\b|\bsecci[oó]n\b|\bgrupo\b|\bturno\b")
_VACIAS = {"del", "las", "los", "para", "con", "por", "una", "iii"}
COBERTURA_MINIMA = 0.6


def _forma_nombre(nombre: str) -> str:
    texto = normalizar_para_comparar(nombre)
    texto = _RUIDO.sub(" ", texto)
    texto = re.sub(r"[^a-zñ0-9 ]", " ", texto)
    tokens = [_ARABIGO_A_ROMANO.get(t, t) for t in texto.split()]
    return " ".join(tokens)


@dataclass(frozen=True)
class Emparejamiento:
    codigo: str
    nombre: str
    similitud: float
    por_codigo: bool


class Malla:
    def __init__(self, datos: dict):
        self.datos = datos
        self.cursos = {c["codigo"]: c for c in datos["cursos"]}
        self._codigos = list(self.cursos)
        # Palabras completas: los nombres son cortos y las n-gramas de caracteres confunden
        # "Cálculo I" con "Cálculo II".
        self._vectorizador = TfidfVectorizer(token_pattern=r"[a-zñ0-9]+")
        self._matriz = self._vectorizador.fit_transform([_forma_nombre(self.cursos[c]["nombre"]) for c in self._codigos])
        self._vocabulario = set(self._vectorizador.vocabulary_)

    @classmethod
    def cargar(cls, ruta: str | Path) -> "Malla":
        return cls(json.loads(Path(ruta).read_text(encoding="utf-8")))

    def validar(self) -> list[str]:
        """Errores estructurales: prerrequisitos inexistentes o que no apuntan a un semestre anterior."""
        errores = []
        for c in self.cursos.values():
            for p in c.get("prerrequisitos", []):
                previo = self.cursos.get(p["codigo"])
                if previo is None:
                    errores.append(f"{c['codigo']}: prerrequisito inexistente {p['codigo']}")
                elif previo["semestre"] >= c["semestre"]:
                    errores.append(f"{c['codigo']}: prerrequisito {p['codigo']} no es de un semestre anterior")
        return errores

    def prerrequisitos(self, codigo: str, transitivos: bool = False) -> list[str]:
        directos = [p["codigo"] for p in self.cursos[codigo].get("prerrequisitos", [])]
        if not transitivos:
            return directos
        vistos: list[str] = []
        pendientes = list(directos)
        while pendientes:
            actual = pendientes.pop(0)
            if actual not in vistos:
                vistos.append(actual)
                pendientes.extend(p["codigo"] for p in self.cursos[actual].get("prerrequisitos", []))
        return vistos

    def emparejar(self, nombre_classroom: str, minimo: float = 0.5) -> Emparejamiento | None:
        """Busca un curso de Classroom en la malla: primero por código y luego por nombre."""
        codigo = _CODIGO.search(nombre_classroom)
        if codigo and codigo.group(0) in self.cursos:
            c = self.cursos[codigo.group(0)]
            return Emparejamiento(c["codigo"], c["nombre"], 1.0, True)
        consulta = self._vectorizador.transform([_forma_nombre(nombre_classroom)])
        similitudes = cosine_similarity(consulta, self._matriz)[0]
        mejor = int(similitudes.argmax())
        if similitudes[mejor] < minimo:
            return None
        c = self.cursos[self._codigos[mejor]]
        # Cobertura: las palabras distintivas del nombre de Classroom deben estar en el curso de la malla.
        # Evita, por ejemplo, que "Programación Web I" se tome por "Lenguaje de Programación I" (similitud 0,58).
        # Solo cuentan las palabras que existen en algún curso de la malla: los añadidos de Classroom como
        # "ING-X" (carrera y semestre) no son distintivos y harían fallar a los cursos de una sola palabra.
        palabras = [
            p for p in _forma_nombre(nombre_classroom).split()
            if len(p) >= 3 and p not in _VACIAS and p in self._vocabulario
        ]
        en_malla = set(_forma_nombre(c["nombre"]).split())
        if palabras and sum(p in en_malla for p in palabras) / len(palabras) < COBERTURA_MINIMA:
            return None
        return Emparejamiento(c["codigo"], c["nombre"], round(float(similitudes[mejor]), 3), False)
