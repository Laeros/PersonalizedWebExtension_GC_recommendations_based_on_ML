"""CP-IA-02 · Clasificador supervisado de riesgo académico: Random Forest vs. otros 4 modelos.

Componente: app/services/risk_classifier_service.py.
Dataset: 200 estudiantes SINTÉTICOS (semilla 2026), 8 rasgos de telemetría + diagnóstico, ~35 % en riesgo.
Protocolo: validación cruzada estratificada repetida 5x5 (25 pliegues externos idénticos para todos).
  * Variante A (referencia): umbral de decisión fijo 0.5.
  * Variante B (sistema): umbral ajustado priorizando el Recall, elegido en cada pliegue externo con
    una CV interna sobre el entrenamiento (validación cruzada ANIDADA, sin ver el pliegue de prueba).
Criterios del plan: Recall (clase "en riesgo") >= 0.88 y F1-Score macro >= 0.85.
Modelos: Random Forest (modelo del sistema), Regresión Logística, SVM RBF, Gradient Boosting y KNN.
Resultados en tests/reports/ia_model_comparison.json.
"""
import json
from pathlib import Path
from typing import List

import numpy as np
import pytest
from sklearn.metrics import confusion_matrix, f1_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from app.services.risk_classifier_service import (
    F1_MACRO_MIN,
    FEATURES,
    MODEL_LABELS,
    RECALL_MIN,
    ModelResult,
    RecallTargetThreshold,
    RiskClassifierService,
    build_models,
    choose_threshold,
    compare_models,
    features_from_activity,
    generate_synthetic_students,
    select_best,
)

REPORT_PATH = Path(__file__).parent / "reports" / "ia_model_comparison.json"


@pytest.fixture(scope="module")
def dataset():
    return generate_synthetic_students(n=200)


@pytest.fixture(scope="module")
def baseline(dataset) -> List[ModelResult]:
    X, y = dataset
    return compare_models(X, y, tuned_threshold=False)


@pytest.fixture(scope="module")
def tuned(dataset) -> List[ModelResult]:
    X, y = dataset
    return compare_models(X, y, tuned_threshold=True)


def _table(results: List[ModelResult]) -> str:
    return "\n".join(
        f"  {r.label:<22} umbral={r.threshold_mean:.3f}  recall={r.recall:.4f}±{r.recall_std:.3f}  "
        f"f1_macro={r.f1_macro:.4f}±{r.f1_macro_std:.3f}  auc={r.roc_auc:.4f}  cumple={r.meets_criteria}"
        for r in results)


def test_synthetic_dataset_is_reproducible_and_has_both_classes(dataset) -> None:
    X, y = dataset
    assert X.shape == (200, len(FEATURES))
    assert set(np.unique(y)) == {0, 1}
    assert 0.30 <= y.mean() <= 0.40, "proporción de estudiantes en riesgo esperada ~35 %"
    X2, y2 = generate_synthetic_students(n=200)
    assert np.array_equal(X, X2) and np.array_equal(y, y2), "misma semilla = mismo dataset"
    assert not np.array_equal(X, generate_synthetic_students(n=200, seed=7)[0])


def test_models_are_pipelines_without_data_leakage() -> None:
    # El escalado vive dentro del Pipeline: se ajusta solo con el pliegue de entrenamiento.
    models = build_models()
    assert set(models) == set(MODEL_LABELS) and len(models) == 5
    for name in ("logistic_regression", "svm_rbf", "knn"):
        assert isinstance(models[name].steps[0][1], StandardScaler), name


def test_threshold_is_chosen_only_from_training_data() -> None:
    # Regla: entre los umbrales con Recall >= 0.88, el de mayor F1 macro.
    y = np.array([0, 0, 0, 0, 1, 1, 1, 1, 1, 1])
    scores = np.array([0.1, 0.2, 0.3, 0.6, 0.35, 0.4, 0.7, 0.8, 0.9, 0.95])
    threshold = choose_threshold(y, scores)
    assert recall_score(y, (scores >= threshold).astype(int)) >= RECALL_MIN
    assert threshold == pytest.approx(0.35)

    # El envoltorio solo ve los datos que recibe en fit (en la CV anidada: el pliegue de entrenamiento).
    X, y = generate_synthetic_students(n=200)
    model = RecallTargetThreshold(build_models()["logistic_regression"]).fit(X[:140], y[:140])
    assert 0.0 < model.threshold_ < 1.0
    assert set(np.unique(model.predict(X[140:]))) <= {0, 1}


def test_random_forest_meets_recall_and_f1_macro_criteria(baseline: List[ModelResult], tuned: List[ModelResult]) -> None:
    rf_base = next(r for r in baseline if r.name == "random_forest")
    rf = next(r for r in tuned if r.name == "random_forest")
    print(f"\nRandom Forest umbral 0.5      : recall={rf_base.recall:.4f}  f1_macro={rf_base.f1_macro:.4f}")
    print(f"Random Forest umbral ajustado : recall={rf.recall:.4f}±{rf.recall_std:.4f}  "
          f"f1_macro={rf.f1_macro:.4f}±{rf.f1_macro_std:.4f}  umbral medio={rf.threshold_mean:.3f}")
    # Assertions: criterios de aceptación del plan sobre el modelo del sistema (umbral ajustado).
    assert rf.recall >= RECALL_MIN
    assert rf.f1_macro >= F1_MACRO_MIN


def test_model_comparison_evaluates_five_models_and_selects_best(
    dataset, baseline: List[ModelResult], tuned: List[ModelResult]
) -> None:
    X, y = dataset
    for results in (baseline, tuned):
        assert [r.name for r in results] == list(MODEL_LABELS)
        for r in results:
            for value in (r.recall, r.f1_macro, r.precision, r.accuracy, r.balanced_accuracy, r.roc_auc):
                assert 0.0 <= value <= 1.0

    best = select_best(tuned)
    ranked = sorted(tuned, key=lambda r: (r.meets_criteria, round(r.recall, 4), round(r.f1_macro, 4)), reverse=True)
    assert best == ranked[0]

    # Evidencia complementaria: hold-out estratificado 70/30 con matriz de confusión (umbral ajustado).
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.3, stratify=y, random_state=2026)
    holdout = {}
    for name, model in build_models().items():
        fitted = RecallTargetThreshold(model).fit(X_train, y_train)
        predicted = fitted.predict(X_test)
        tn, fp, fn, tp = confusion_matrix(y_test, predicted).ravel()
        holdout[name] = {"umbral": round(float(fitted.threshold_), 4),
                         "recall": round(float(recall_score(y_test, predicted)), 4),
                         "f1_macro": round(float(f1_score(y_test, predicted, average="macro")), 4),
                         "matriz_confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)}}

    report = {
        "dataset": {"tipo": "sintetico", "estudiantes": int(len(y)), "en_riesgo": int(y.sum()), "rasgos": list(FEATURES), "semilla": 2026},
        "protocolo": "RepeatedStratifiedKFold 5x5 (25 pliegues externos, mismos para todos los modelos)",
        "criterios": {"recall": f">= {RECALL_MIN}", "f1_macro": f">= {F1_MACRO_MIN}"},
        "variante_A_umbral_0_5": [r.as_dict() for r in baseline],
        "variante_B_umbral_ajustado_cv_anidada": [r.as_dict() for r in tuned],
        "holdout_70_30_umbral_ajustado": holdout,
        "mejor_modelo": best.name,
        "regla_seleccion": "cumple ambos criterios > mayor recall > mayor F1 macro (variante B)",
    }
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nVariante A (umbral 0.5):\n{_table(baseline)}\nVariante B (umbral ajustado, CV anidada):\n{_table(tuned)}"
          f"\nMejor modelo (variante B): {MODEL_LABELS[best.name]}")


def test_features_are_built_from_telemetry_and_cold_start_profile() -> None:
    profile = {"experiencia_previa": "intermedia", "confianza_tema": "alta", "horas_semana": "6-10"}
    events = [
        ("CLICK", {"element_id": "nav:stream"}),
        ("CLICK", {"element_id": "material:MAT-001"}),
        ("MATERIAL_VIEW", {"material_id": "MAT-001"}),
        ("DWELL_TIME", {"dwell_time_ms": 3500, "material_id": "MAT-001"}),
        ("DWELL_TIME", {"dwell_time_ms": 6500, "material_id": "MAT-002"}),
        ("SUBMISSION_RETRY", {"assignment_id": "A1", "attempt_number": 2}),
    ]
    features = features_from_activity(profile, events)
    assert features == {"clicks": 2.0, "material_views": 1.0, "distinct_resources": 2.0, "mean_dwell_s": 5.0,
                        "submission_retries": 1.0, "experiencia": 2.0, "confianza": 3.0, "horas_semana": 2.0}
    assert list(features) == list(FEATURES)


def test_risk_service_returns_probability_and_ranks_disengaged_student_higher(dataset) -> None:
    X, y = dataset
    service = RiskClassifierService("random_forest").fit(X, y)
    engaged = {"clicks": 40, "material_views": 12, "distinct_resources": 8, "mean_dwell_s": 90, "submission_retries": 0,
               "experiencia": 3, "confianza": 3, "horas_semana": 3}
    disengaged = {"clicks": 2, "material_views": 1, "distinct_resources": 1, "mean_dwell_s": 3, "submission_retries": 3,
                  "experiencia": 0, "confianza": 0, "horas_semana": 0}
    low, high = service.predict(engaged), service.predict(disengaged)
    assert 0.0 <= low.probability <= 1.0 and 0.0 <= high.probability <= 1.0
    assert high.probability > low.probability
    assert high.at_risk is True and low.at_risk is False
    assert high.model == "random_forest" and high.threshold == pytest.approx(service.threshold, abs=1e-4)
    with pytest.raises(RuntimeError):
        RiskClassifierService().predict(engaged)
