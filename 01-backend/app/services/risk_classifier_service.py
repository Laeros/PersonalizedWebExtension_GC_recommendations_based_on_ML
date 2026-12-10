"""Clasificador supervisado de riesgo académico (Random Forest y modelos de comparación).

- ``FEATURES``: rasgos conductuales (telemetría) + perfil diagnóstico (Cold-Start).
- ``generate_synthetic_students``: dataset SINTÉTICO y reproducible (200 estudiantes por defecto).
  AVISO: las métricas obtenidas con este dataset describen el comportamiento de los modelos sobre
  el generador, no sobre estudiantes reales. Debe repetirse con datos reales anonimizados.
- ``RecallTargetThreshold``: ajuste del umbral de decisión priorizando el Recall. El umbral se
  elige SOLO con predicciones fuera de pliegue de una validación cruzada interna sobre los datos de
  entrenamiento; dentro de ``compare_models`` esto constituye una validación cruzada ANIDADA (los
  pliegues de prueba externos nunca intervienen en la elección del umbral).
- ``compare_models``: validación cruzada estratificada repetida, mismos pliegues para todos los modelos.
- ``RiskClassifierService``: modelo que usa GET /api/v1/recommendations (Random Forest por diseño
  del sistema, con umbral ajustado).
"""
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, recall_score
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedKFold, cross_val_predict, cross_validate
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

FEATURES: Tuple[str, ...] = (
    "clicks",               # eventos CLICK en el curso
    "material_views",       # eventos MATERIAL_VIEW
    "distinct_resources",   # recursos distintos con actividad
    "mean_dwell_s",         # permanencia media por recurso (s)
    "submission_retries",   # eventos SUBMISSION_RETRY
    "experiencia",          # 0 ninguna .. 3 avanzada
    "confianza",            # 0 muy_baja .. 3 alta
    "horas_semana",         # 0 "0-2" .. 3 "10+"
)

# Criterios de aceptación del plan (Capítulo IV).
RECALL_MIN = 0.88
F1_MACRO_MIN = 0.85
DEFAULT_SEED = 2026

_ORDINALS: Dict[str, Dict[str, int]] = {
    "experiencia": {"ninguna": 0, "basica": 1, "intermedia": 2, "avanzada": 3},
    "confianza": {"muy_baja": 0, "baja": 1, "media": 2, "alta": 3},
    "horas_semana": {"0-2": 0, "3-5": 1, "6-10": 2, "10+": 3},
}
_PROFILE_KEYS = {"experiencia": "experiencia_previa", "confianza": "confianza_tema", "horas_semana": "horas_semana"}


# --------------------------------------------------------------------------- #
# Dataset sintético
# --------------------------------------------------------------------------- #
def generate_synthetic_students(n: int = 200, seed: int = DEFAULT_SEED) -> Tuple[np.ndarray, np.ndarray]:
    """Genera ``n`` estudiantes con un compromiso latente que explica actividad y riesgo.

    El riesgo depende del compromiso latente (no observable) y de los reintentos de entrega,
    más ruido; los modelos solo ven rasgos ruidosos derivados de ese compromiso.
    Proporción de riesgo ~35 %.
    """
    if n < 20:
        raise ValueError("Se requieren al menos 20 estudiantes.")
    rng = np.random.default_rng(seed)
    experiencia = rng.integers(0, 4, n)
    confianza = np.clip(experiencia + rng.integers(-1, 2, n), 0, 3)
    horas = rng.integers(0, 4, n)
    engagement = 0.45 * experiencia + 0.35 * confianza + 0.55 * horas + rng.normal(0, 0.8, n)

    clicks = rng.poisson(np.exp(2.2 + 0.30 * engagement))
    views = rng.poisson(np.exp(1.2 + 0.28 * engagement))
    distinct = np.minimum(views, rng.poisson(np.exp(0.9 + 0.25 * engagement)))
    mean_dwell = np.exp(rng.normal(3.0 + 0.30 * engagement, 0.45))
    retries = rng.poisson(np.exp(0.4 - 0.35 * engagement))

    latent_risk = -engagement + 0.35 * retries + rng.normal(0, 0.45, n)
    y = (latent_risk > np.quantile(latent_risk, 0.65)).astype(int)
    X = np.column_stack([clicks, views, distinct, mean_dwell, retries, experiencia, confianza, horas]).astype(float)
    return X, y


# --------------------------------------------------------------------------- #
# Modelos
# --------------------------------------------------------------------------- #
MODEL_LABELS: Dict[str, str] = {
    "random_forest": "Random Forest",
    "logistic_regression": "Regresión Logística",
    "svm_rbf": "SVM (kernel RBF)",
    "gradient_boosting": "Gradient Boosting",
    "knn": "K-Nearest Neighbors",
}


def build_models(seed: int = DEFAULT_SEED) -> Dict[str, Pipeline]:
    """Todos los modelos como Pipeline: el escalado se ajusta dentro de cada pliegue (sin fuga de datos)."""
    factories: Dict[str, Callable[[], ClassifierMixin]] = {
        "random_forest": lambda: RandomForestClassifier(
            n_estimators=200, min_samples_leaf=2, class_weight="balanced", random_state=seed, n_jobs=1),
        "logistic_regression": lambda: LogisticRegression(class_weight="balanced", max_iter=2000),
        # Probabilidades calibradas (reemplazo recomendado de SVC(probability=True) en scikit-learn 1.9).
        "svm_rbf": lambda: CalibratedClassifierCV(
            SVC(kernel="rbf", C=1.0, gamma="scale", class_weight="balanced", random_state=seed), ensemble=False),
        "gradient_boosting": lambda: GradientBoostingClassifier(random_state=seed),
        "knn": lambda: KNeighborsClassifier(n_neighbors=7, weights="distance"),
    }
    needs_scaling = {"logistic_regression", "svm_rbf", "knn"}
    return {
        name: (make_pipeline(StandardScaler(), factory()) if name in needs_scaling else make_pipeline(factory()))
        for name, factory in factories.items()
    }


def choose_threshold(y_true: np.ndarray, scores: np.ndarray, recall_target: float = RECALL_MIN) -> float:
    """Entre los umbrales con Recall >= objetivo, el de mayor F1 macro (a igualdad, el más alto).

    Si ningún umbral alcanza el objetivo, el de mayor Recall (a igualdad, mayor F1 macro).
    """
    best_key: Optional[Tuple[float, ...]] = None
    best_threshold = 0.5
    for threshold in np.unique(scores):
        predicted = (scores >= threshold).astype(int)
        recall = recall_score(y_true, predicted, zero_division=0)
        f1 = f1_score(y_true, predicted, average="macro", zero_division=0)
        key = (1.0, f1, threshold) if recall >= recall_target else (0.0, recall, f1, threshold)
        if best_key is None or key > best_key:
            best_key, best_threshold = key, float(threshold)
    return best_threshold


class RecallTargetThreshold(ClassifierMixin, BaseEstimator):  # scikit-learn >= 1.6: el mixin va primero
    """Envuelve un clasificador probabilístico y ajusta su umbral con CV interna (sin ver datos de prueba)."""

    def __init__(self, estimator: Any = None, recall_target: float = RECALL_MIN, inner_splits: int = 5,
                 random_state: int = DEFAULT_SEED) -> None:
        self.estimator = estimator
        self.recall_target = recall_target
        self.inner_splits = inner_splits
        self.random_state = random_state

    def fit(self, X: np.ndarray, y: np.ndarray) -> "RecallTargetThreshold":
        inner = StratifiedKFold(n_splits=self.inner_splits, shuffle=True, random_state=self.random_state)
        oof = cross_val_predict(clone(self.estimator), X, y, cv=inner, method="predict_proba")[:, 1]
        self.threshold_ = choose_threshold(np.asarray(y), oof, self.recall_target)
        self.estimator_ = clone(self.estimator).fit(X, y)
        self.classes_ = self.estimator_.classes_
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return self.estimator_.predict_proba(X)

    def predict(self, X: np.ndarray) -> np.ndarray:
        return (self.predict_proba(X)[:, 1] >= self.threshold_).astype(int)


# --------------------------------------------------------------------------- #
# Comparación
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ModelResult:
    name: str
    label: str
    tuned_threshold: bool
    threshold_mean: float
    recall: float
    recall_std: float
    f1_macro: float
    f1_macro_std: float
    precision: float
    accuracy: float
    balanced_accuracy: float
    roc_auc: float
    fit_time_ms: float

    @property
    def meets_criteria(self) -> bool:
        return self.recall >= RECALL_MIN and self.f1_macro >= F1_MACRO_MIN

    def as_dict(self) -> Dict[str, Any]:
        data = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.__dict__.items()}
        data["meets_criteria"] = self.meets_criteria
        return data


def compare_models(
    X: np.ndarray, y: np.ndarray, seed: int = DEFAULT_SEED, n_splits: int = 5, n_repeats: int = 5,
    tuned_threshold: bool = True,
) -> List[ModelResult]:
    """CV estratificada repetida (5x5 = 25 pliegues externos), idéntica para todos los modelos.

    Con ``tuned_threshold`` cada modelo elige su umbral dentro de cada pliegue externo (CV anidada).
    """
    cv = RepeatedStratifiedKFold(n_splits=n_splits, n_repeats=n_repeats, random_state=seed)
    scoring = ["recall", "f1_macro", "precision", "accuracy", "balanced_accuracy", "roc_auc"]
    results: List[ModelResult] = []
    for name, model in build_models(seed).items():
        estimator = RecallTargetThreshold(model, random_state=seed) if tuned_threshold else model
        scores = cross_validate(estimator, X, y, cv=cv, scoring=scoring, n_jobs=1, return_estimator=tuned_threshold)
        thresholds = [e.threshold_ for e in scores["estimator"]] if tuned_threshold else [0.5]
        results.append(ModelResult(
            name=name,
            label=MODEL_LABELS[name],
            tuned_threshold=tuned_threshold,
            threshold_mean=float(np.mean(thresholds)),
            recall=float(np.mean(scores["test_recall"])),
            recall_std=float(np.std(scores["test_recall"])),
            f1_macro=float(np.mean(scores["test_f1_macro"])),
            f1_macro_std=float(np.std(scores["test_f1_macro"])),
            precision=float(np.mean(scores["test_precision"])),
            accuracy=float(np.mean(scores["test_accuracy"])),
            balanced_accuracy=float(np.mean(scores["test_balanced_accuracy"])),
            roc_auc=float(np.mean(scores["test_roc_auc"])),
            fit_time_ms=float(np.mean(scores["fit_time"]) * 1000),
        ))
    return results


def select_best(results: Sequence[ModelResult]) -> ModelResult:
    """Regla de selección: primero los que cumplen ambos criterios; luego mayor Recall (prioridad
    educativa: minimizar falsos negativos) y, a igualdad, mayor F1 macro."""
    return max(results, key=lambda r: (r.meets_criteria, round(r.recall, 4), round(r.f1_macro, 4)))


# --------------------------------------------------------------------------- #
# Servicio de inferencia
# --------------------------------------------------------------------------- #
def features_from_activity(profile: Optional[Mapping[str, Any]], events: Sequence[Tuple[str, Mapping[str, Any]]]) -> Dict[str, float]:
    """Construye el vector de rasgos a partir del perfil Cold-Start y los eventos (tipo, payload)."""
    profile = profile or {}
    clicks = sum(1 for kind, _ in events if kind == "CLICK")
    views = sum(1 for kind, _ in events if kind == "MATERIAL_VIEW")
    retries = sum(1 for kind, _ in events if kind == "SUBMISSION_RETRY")
    dwell = [float(p.get("dwell_time_ms", 0)) / 1000 for kind, p in events if kind == "DWELL_TIME"]
    resources = {str(p["material_id"]) for kind, p in events if kind in ("MATERIAL_VIEW", "DWELL_TIME") and p.get("material_id")}
    features: Dict[str, float] = {
        "clicks": float(clicks),
        "material_views": float(views),
        "distinct_resources": float(len(resources)),
        "mean_dwell_s": float(np.mean(dwell)) if dwell else 0.0,
        "submission_retries": float(retries),
    }
    for feature, key in _PROFILE_KEYS.items():
        features[feature] = float(_ORDINALS[feature].get(str(profile.get(key, "")), 0))
    return features


@dataclass(frozen=True)
class RiskPrediction:
    at_risk: bool
    probability: float
    threshold: float
    model: str


class RiskClassifierService:
    def __init__(self, model_name: str = "random_forest", seed: int = DEFAULT_SEED, tuned_threshold: bool = True) -> None:
        if model_name not in MODEL_LABELS:
            raise ValueError(f"Modelo desconocido: {model_name}")
        self.model_name = model_name
        self.tuned_threshold = tuned_threshold
        self._seed = seed
        self._model: Optional[Any] = None
        self._threshold = 0.5

    @property
    def threshold(self) -> float:
        return self._threshold

    def fit(self, X: np.ndarray, y: np.ndarray) -> "RiskClassifierService":
        base = build_models(self._seed)[self.model_name]
        if self.tuned_threshold:
            tuned = RecallTargetThreshold(base, random_state=self._seed).fit(X, y)
            self._model, self._threshold = tuned, tuned.threshold_
        else:
            self._model, self._threshold = base.fit(X, y), 0.5
        return self

    def predict(self, features: Mapping[str, float]) -> RiskPrediction:
        if self._model is None:
            raise RuntimeError("El clasificador no ha sido entrenado (fit).")
        row = np.array([[float(features[name]) for name in FEATURES]])
        probability = float(self._model.predict_proba(row)[0, 1])
        return RiskPrediction(at_risk=probability >= self._threshold, probability=round(probability, 4),
                              threshold=round(self._threshold, 4), model=self.model_name)


@lru_cache
def get_risk_classifier() -> RiskClassifierService:
    """Instancia única entrenada con el dataset sintético (se precarga al iniciar la aplicación)."""
    X, y = generate_synthetic_students()
    return RiskClassifierService().fit(X, y)
