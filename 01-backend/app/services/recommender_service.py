"""Recomendador por similitud de coseno (RF-06): vector de vacíos cognitivos vs. matriz TF-IDF.

Lo usa GET /api/v1/recommendations (app/services/adaptive_service.py) y lo evalúan CP-IA-01 y CP-NF-01.
"""
from dataclasses import dataclass
from typing import List, Mapping, Optional, Sequence

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer


@dataclass(frozen=True)
class Material:
    material_id: str
    title: str
    text: str


@dataclass(frozen=True)
class Recommendation:
    material_id: str
    score: float


def cosine_similarities(vector: np.ndarray, matrix: "np.ndarray | sparse.spmatrix") -> np.ndarray:
    """Similitud de coseno entre ``vector`` (d,) y cada fila de ``matrix`` (n, d).

    Un vector nulo (norma 0) produce similitud 0 y no NaN.
    """
    vec = np.asarray(vector, dtype=float).ravel()
    mat = sparse.csr_matrix(matrix)
    dots = np.asarray(mat.dot(vec)).ravel()
    row_norms = np.sqrt(np.asarray(mat.multiply(mat).sum(axis=1)).ravel())
    denominator = row_norms * np.linalg.norm(vec)
    scores = np.zeros_like(dots, dtype=float)
    valid = denominator > 0
    scores[valid] = dots[valid] / denominator[valid]
    return np.clip(scores, 0.0, 1.0)


class CosineSimilarityRecommender:
    def __init__(
        self,
        min_score_threshold: float = 0.5,
        top_n: int = 5,
        vocabulary: Optional[Sequence[str]] = None,
    ) -> None:
        """``vocabulary`` fija el espacio de competencias (p. ej. los conceptos del curso).

        Sin vocabulario, el espacio es el de todos los términos del catálogo.
        """
        if not 0.0 <= min_score_threshold <= 1.0:
            raise ValueError("min_score_threshold debe estar entre 0 y 1.")
        if top_n < 1:
            raise ValueError("top_n debe ser >= 1.")
        self.min_score_threshold = min_score_threshold
        self.top_n = top_n
        self._fixed_vocabulary: Optional[List[str]] = list(vocabulary) if vocabulary is not None else None
        self._vectorizer: Optional[TfidfVectorizer] = None
        self._matrix: Optional[sparse.csr_matrix] = None
        self._ids: List[str] = []

    @property
    def vocabulary(self) -> Mapping[str, int]:
        if self._vectorizer is None:
            raise RuntimeError("El recomendador no ha sido entrenado (fit).")
        return self._vectorizer.vocabulary_

    @property
    def matrix(self) -> sparse.csr_matrix:
        if self._matrix is None:
            raise RuntimeError("El recomendador no ha sido entrenado (fit).")
        return self._matrix

    def fit(self, materials: Sequence[Material]) -> "CosineSimilarityRecommender":
        if not materials:
            raise ValueError("Se requiere al menos un material.")
        self._vectorizer = TfidfVectorizer(lowercase=True, norm="l2", vocabulary=self._fixed_vocabulary)
        self._matrix = sparse.csr_matrix(self._vectorizer.fit_transform([m.text for m in materials]))
        self._ids = [m.material_id for m in materials]
        return self

    def gap_vector(self, gaps: Mapping[str, float]) -> np.ndarray:
        """Convierte {término: severidad del vacío} en un vector sobre el vocabulario TF-IDF."""
        vector = np.zeros(len(self.vocabulary), dtype=float)
        for term, weight in gaps.items():
            index = self.vocabulary.get(term.lower())
            if index is not None:
                vector[index] = float(weight)
        return vector

    def recommend(self, gap_vector: np.ndarray) -> List[Recommendation]:
        """Filtra por umbral (score >= min_score_threshold) y devuelve el Top-N descendente.

        Desempate determinista por ``material_id`` ascendente.
        """
        scores = cosine_similarities(gap_vector, self.matrix)
        candidates = [
            Recommendation(material_id=self._ids[i], score=float(scores[i]))
            for i in range(len(self._ids))
            if scores[i] >= self.min_score_threshold
        ]
        candidates.sort(key=lambda r: (-r.score, r.material_id))
        return candidates[: self.top_n]
