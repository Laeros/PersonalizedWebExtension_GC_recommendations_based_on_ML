"""CP-IA-01 · Precisión y Tasa de Ruido del recomendador TF-IDF + coseno (RF-03, RF-06).

Componentes: app/services/recommender_service.py (cálculo) y app/services/catalog.py (catálogo
sintético de 54 materiales, 3 por competencia; el concepto principal de cada material es su
etiqueta de relevancia).
Métricas del plan:
  * Precision@3 >= 0.80   (proporción de las 3 tarjetas que atacan el vacío cognitivo principal)
  * MRR         >= 0.75   (el recurso más valioso aparece en las primeras posiciones)
  * Noise Rate  =  0 %    (ningún material con score < 0.50 llega a la interfaz)
Parte 1: corrección matemática del cálculo (antes CP-UNIT-02).
Parte 2: métricas sobre la consulta del plan y sobre 200 estudiantes sintéticos.
"""
import json
import math
from pathlib import Path
from typing import Dict, List, Sequence

import httpx
import numpy as np
import pytest

from app.services.catalog import CATALOG, CONCEPTS, MATERIAL_TOPIC
from app.services.recommender_service import CosineSimilarityRecommender, Material, Recommendation, cosine_similarities
from tests.support.catalog import CATALOG as FREE_TEXT_CATALOG

MIN_SCORE_THRESHOLD = 0.50
PRECISION_AT_3_MIN = 0.80
MRR_MIN = 0.75
STUDENTS = 200
REPORT_PATH = Path(__file__).parent / "reports" / "ia_recommender_metrics.json"


@pytest.fixture(scope="module")
def engine() -> CosineSimilarityRecommender:
    """Motor de producción: espacio de competencias fijo, umbral 0.50 y Top-3."""
    return CosineSimilarityRecommender(MIN_SCORE_THRESHOLD, top_n=3, vocabulary=CONCEPTS).fit(CATALOG)


@pytest.fixture
def recommender() -> CosineSimilarityRecommender:
    return CosineSimilarityRecommender(min_score_threshold=MIN_SCORE_THRESHOLD, top_n=3).fit(FREE_TEXT_CATALOG)


# --------------------------------------------------------------------------- #
# Métricas
# --------------------------------------------------------------------------- #
def precision_at_k(result: Sequence[Recommendation], relevant: set, k: int = 3) -> float:
    return sum(1 for r in result[:k] if r.material_id in relevant) / k


def reciprocal_rank(result: Sequence[Recommendation], relevant: set) -> float:
    for position, r in enumerate(result, start=1):
        if r.material_id in relevant:
            return 1.0 / position
    return 0.0


def noise_rate(result: Sequence[Recommendation], true_scores: Dict[str, float]) -> float:
    if not result:
        return 0.0
    return sum(1 for r in result if true_scores[r.material_id] < MIN_SCORE_THRESHOLD) / len(result)


def synthetic_gap_vectors(n: int = STUDENTS, seed: int = 2026) -> List[Dict[str, float]]:
    """Vacío principal fuerte (0.7-1.0) + dos vacíos secundarios débiles (0.05-0.35)."""
    rng = np.random.default_rng(seed)
    students = []
    for _ in range(n):
        main, *secondary = rng.choice(len(CONCEPTS), size=3, replace=False)
        gaps = {CONCEPTS[main]: float(rng.uniform(0.7, 1.0))}
        gaps.update({CONCEPTS[s]: float(rng.uniform(0.05, 0.35)) for s in secondary})
        students.append(gaps)
    return students


# --------------------------------------------------------------------------- #
# Parte 1 · Corrección del cálculo de similitud
# --------------------------------------------------------------------------- #
def test_cosine_similarity_known_values() -> None:
    matrix = np.array([[1.0, 0.0], [0.0, 1.0], [1.0, 1.0], [5.0, 0.0], [0.0, 0.0]])
    scores = cosine_similarities(np.array([1.0, 0.0]), matrix)

    assert scores[0] == pytest.approx(1.0)                 # idénticos
    assert scores[1] == pytest.approx(0.0)                 # ortogonales
    assert scores[2] == pytest.approx(math.sqrt(2) / 2)    # 45°
    assert scores[3] == pytest.approx(1.0)                 # invariante a la magnitud
    assert scores[4] == 0.0 and not np.isnan(scores[4])    # vector nulo: sin NaN


def test_cosine_matches_bruteforce_reference(recommender: CosineSimilarityRecommender) -> None:
    vector = recommender.gap_vector({"depuracion": 1.0, "excepciones": 0.9, "errores": 0.7})
    dense = recommender.matrix.toarray()
    reference = np.array([np.dot(vector, row) / (np.linalg.norm(vector) * np.linalg.norm(row)) for row in dense])
    assert np.allclose(cosine_similarities(vector, recommender.matrix), reference, atol=1e-12)


def test_threshold_filters_materials_below_min_score(recommender: CosineSimilarityRecommender) -> None:
    vector = recommender.gap_vector({"depuracion": 1.0, "excepciones": 0.9, "errores": 0.7})
    all_scores = dict(zip([m.material_id for m in FREE_TEXT_CATALOG], cosine_similarities(vector, recommender.matrix)))
    full = CosineSimilarityRecommender(min_score_threshold=MIN_SCORE_THRESHOLD, top_n=len(FREE_TEXT_CATALOG)).fit(FREE_TEXT_CATALOG)
    result = full.recommend(vector)

    assert result, "el escenario debe producir al menos una recomendación"
    assert all(r.score >= MIN_SCORE_THRESHOLD for r in result)
    returned = {r.material_id for r in result}
    assert all(all_scores[m] < MIN_SCORE_THRESHOLD for m in set(all_scores) - returned)
    assert returned == {m for m, s in all_scores.items() if s >= MIN_SCORE_THRESHOLD}


def test_threshold_boundary_is_inclusive() -> None:
    materials = [Material("A", "a", "alfa beta"), Material("B", "b", "alfa gamma")]
    probe = CosineSimilarityRecommender(min_score_threshold=0.0, top_n=2).fit(materials)
    vector = probe.gap_vector({"alfa": 1.0})
    boundary = float(cosine_similarities(vector, probe.matrix)[0])

    exact = CosineSimilarityRecommender(min_score_threshold=boundary, top_n=2).fit(materials)
    assert "A" in {r.material_id for r in exact.recommend(vector)}, "score == umbral debe incluirse"


def test_top_n_limits_and_orders_descending(recommender: CosineSimilarityRecommender) -> None:
    result = recommender.recommend(recommender.gap_vector({"depuracion": 1.0, "excepciones": 0.9, "errores": 0.7, "pruebas": 0.2}))
    assert 1 <= len(result) <= 3
    assert [r.score for r in result] == sorted((r.score for r in result), reverse=True)
    assert result[0].material_id == "M02"  # contiene excepciones + depuracion + errores


def test_ties_are_broken_deterministically_by_material_id() -> None:
    materials = [Material("B", "b", "python bucles"), Material("A", "a", "python bucles"), Material("C", "c", "otro tema")]
    engine = CosineSimilarityRecommender(min_score_threshold=0.5, top_n=5).fit(materials)
    result = engine.recommend(engine.gap_vector({"python": 1.0, "bucles": 1.0}))
    assert [r.material_id for r in result] == ["A", "B"]
    assert result[0].score == pytest.approx(result[1].score)


def test_unknown_terms_are_ignored_and_empty_result_is_valid(recommender: CosineSimilarityRecommender) -> None:
    vector = recommender.gap_vector({"termino_inexistente": 1.0})
    assert not vector.any()
    assert recommender.recommend(vector) == []


def test_scores_are_bounded_between_zero_and_one(recommender: CosineSimilarityRecommender) -> None:
    scores = cosine_similarities(recommender.gap_vector({"funciones": 1.0, "recursion": 0.5, "listas": 0.3}), recommender.matrix)
    assert np.all(scores >= 0.0) and np.all(scores <= 1.0)


def test_invalid_configuration_is_rejected() -> None:
    with pytest.raises(ValueError):
        CosineSimilarityRecommender(min_score_threshold=1.5)
    with pytest.raises(ValueError):
        CosineSimilarityRecommender(top_n=0)
    with pytest.raises(RuntimeError):
        CosineSimilarityRecommender().recommend(np.zeros(3))


# --------------------------------------------------------------------------- #
# Parte 2 · Métricas de IA del plan
# --------------------------------------------------------------------------- #
def test_plan_gap_vector_precision_at_3_and_zero_noise(engine: CosineSimilarityRecommender) -> None:
    # Precondición del plan: gapVector = [0.1, 0.9, 0.2] sobre (variables, bucles, funciones).
    gaps = {"variables": 0.1, "bucles": 0.9, "funciones": 0.2}
    vector = engine.gap_vector(gaps)
    assert [vector[engine.vocabulary[c]] for c in gaps] == [0.1, 0.9, 0.2]

    # Ejecución: calculateSimilarity -> filtro minScoreThreshold = 0.50 -> Top-3.
    true_scores = dict(zip((m.material_id for m in CATALOG), cosine_similarities(vector, engine.matrix)))
    result = engine.recommend(vector)
    relevant = {m for m, topic in MATERIAL_TOPIC.items() if topic == "bucles"}  # vacío principal: 0.9

    # Assertions: Precision@3 >= 0.80, Noise Rate = 0 % y recurso más valioso en primera posición.
    assert len(result) == 3
    assert precision_at_k(result, relevant) >= PRECISION_AT_3_MIN
    assert noise_rate(result, true_scores) == 0.0
    assert reciprocal_rank(result, relevant) == 1.0
    assert all(r.score >= MIN_SCORE_THRESHOLD for r in result)


def test_precision_mrr_and_noise_over_200_synthetic_students(engine: CosineSimilarityRecommender) -> None:
    # Precondición: 200 vectores de vacíos sintéticos (semilla fija) con un vacío principal cada uno.
    students = synthetic_gap_vectors()
    precisions, reciprocal_ranks, noise, sizes = [], [], [], []

    for gaps in students:
        vector = engine.gap_vector(gaps)
        true_scores = dict(zip((m.material_id for m in CATALOG), cosine_similarities(vector, engine.matrix)))
        main_gap = max(gaps, key=gaps.get)
        relevant = {m for m, topic in MATERIAL_TOPIC.items() if topic == main_gap}
        result = engine.recommend(vector)
        precisions.append(precision_at_k(result, relevant))
        reciprocal_ranks.append(reciprocal_rank(result, relevant))
        noise.append(noise_rate(result, true_scores))
        sizes.append(len(result))

    metrics = {
        "estudiantes": len(students),
        "precision_at_3": round(float(np.mean(precisions)), 4),
        "precision_at_3_min": round(float(np.min(precisions)), 4),
        "mrr": round(float(np.mean(reciprocal_ranks)), 4),
        "noise_rate": float(np.mean(noise)),
        "tarjetas_promedio": round(float(np.mean(sizes)), 2),
        "umbral": MIN_SCORE_THRESHOLD,
        "criterios": {"precision_at_3": f">= {PRECISION_AT_3_MIN}", "mrr": f">= {MRR_MIN}", "noise_rate": "= 0"},
    }
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nCP-IA-01 (200 estudiantes): {metrics}")

    # Assertions: criterios de aceptación del plan.
    assert metrics["precision_at_3"] >= PRECISION_AT_3_MIN
    assert metrics["mrr"] >= MRR_MIN
    assert metrics["noise_rate"] == 0.0


async def test_recommendations_endpoint_never_sends_items_below_threshold(
    client: httpx.AsyncClient, ingest_path: str, cold_start_path: str, unique_email: str
) -> None:
    # Noise Rate a nivel de API: lo que recibe la interfaz nunca baja de 50 % de relevancia.
    ingest = await client.post(ingest_path, json={"raw_user_id": unique_email, "event_type": "CLICK", "course_id": "c-ia",
                                                  "payload": {"element_id": "nav:stream"}})
    id_hash = ingest.json()["id_hash"]
    answers = {"experiencia_previa": "basica", "confianza_tema": "media", "formato_preferido": "video",
               "horas_semana": "3-5", "objetivo": "aprobar"}
    assert (await client.post(cold_start_path, json={"raw_user_id": unique_email, "quiz_answers": answers})).status_code == 201

    response = await client.get(f"/api/v1/recommendations/{id_hash}", params={"course_id": "c-ia"})

    assert response.status_code == 200
    items = response.json()["route"]["items"]
    assert 1 <= len(items) <= 3
    assert all(item["relevance_pct"] >= MIN_SCORE_THRESHOLD * 100 for item in items)
