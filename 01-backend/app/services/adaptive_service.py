"""Motor adaptativo: telemetría reciente + perfil Cold-Start -> riesgo, nivel de Bloom y ruta.

Reglas (documentadas en el Capítulo IV):
- Nivel base de Bloom según la experiencia declarada en el diagnóstico (0..3).
- Progreso por actividad: +1 nivel por cada ``RESOURCES_PER_LEVEL`` recursos distintos con
  permanencia >= 2 s (Dwell Time), con tope en CREATE.
- Inferencia de riesgo (Random Forest) sobre los rasgos de actividad y perfil:
    * en riesgo  -> ruta de REFUERZO sobre las competencias del nivel actual;
    * sin riesgo -> ruta de AVANCE sobre las competencias del nivel siguiente.
- Las tarjetas salen del recomendador TF-IDF + coseno con umbral 0.50 (Noise Rate = 0 %).
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.telemetry import TelemetriaLog
from app.models.user import UsuarioAnonimizado
from app.services.catalog import (
    BLOOM_LEVELS,
    CATALOG,
    CONCEPT_LEVEL,
    CONCEPTS,
    CONCEPTS_BY_LEVEL,
    MATERIAL_TITLE,
    MATERIAL_TOPIC,
    MATERIAL_TYPE,
)
from app.services.recommender_service import CosineSimilarityRecommender
from app.services.risk_classifier_service import (
    MODEL_LABELS,
    RiskClassifierService,
    features_from_activity,
    get_risk_classifier,
)

MIN_SCORE_THRESHOLD = 0.50
TOP_N = 3
RESOURCES_PER_LEVEL = 3
MIN_DWELL_MS = 2000
RECENT_EVENTS_LIMIT = 500

_BASE_LEVEL = {"ninguna": 0, "basica": 1, "intermedia": 2, "avanzada": 3}
_recommender = CosineSimilarityRecommender(MIN_SCORE_THRESHOLD, TOP_N, vocabulary=CONCEPTS).fit(CATALOG)


def engaged_resources(events: Sequence[Tuple[str, Mapping[str, Any]]]) -> int:
    return len({
        str(p.get("material_id"))
        for kind, p in events
        if kind == "DWELL_TIME" and p.get("material_id") and float(p.get("dwell_time_ms", 0)) >= MIN_DWELL_MS
    })


def bloom_level_index(profile: Optional[Mapping[str, Any]], engaged: int) -> int:
    base = _BASE_LEVEL.get(str((profile or {}).get("experiencia_previa", "")), 0)
    return min(len(BLOOM_LEVELS) - 1, base + engaged // RESOURCES_PER_LEVEL)


def build_recommendations(
    id_hash: str,
    course_id: str,
    profile: Optional[Mapping[str, Any]],
    events: Sequence[Tuple[str, Mapping[str, Any]]],
    classifier: RiskClassifierService,
) -> Dict[str, Any]:
    features = features_from_activity(profile, events)
    risk = classifier.predict(features)
    engaged = engaged_resources(events)
    level = bloom_level_index(profile, engaged)

    if risk.at_risk:
        target = level
        route_id, route_name = f"refuerzo-{BLOOM_LEVELS[level].lower()}", "Ruta de refuerzo"
    else:
        target = min(len(BLOOM_LEVELS) - 1, level + 1)
        route_id, route_name = f"avance-{BLOOM_LEVELS[target].lower()}", "Ruta de avance"
    gaps = {concept: 1.0 for concept in CONCEPTS_BY_LEVEL[target]}
    ranked = _recommender.recommend(_recommender.gap_vector(gaps))

    items: List[Dict[str, Any]] = [
        {
            "id": r.material_id,
            "title": MATERIAL_TITLE[r.material_id],
            "description": f"{'Refuerza' if risk.at_risk else 'Avanza en'}: {MATERIAL_TOPIC[r.material_id]}.",
            "resource_type": MATERIAL_TYPE[r.material_id],
            "bloom_level": BLOOM_LEVELS[CONCEPT_LEVEL[MATERIAL_TOPIC[r.material_id]]],
            "url": f"https://example.org/materiales/{r.material_id}",
            "estimated_minutes": 10 + 5 * (int(r.material_id[1:]) % 4),
            "relevance_pct": round(r.score * 100, 1),
        }
        for r in ranked
    ]
    return {
        "id_hash": id_hash,
        "course_id": course_id,
        "bloom": {"current_level": BLOOM_LEVELS[level], "affinity_pct": round(ranked[0].score * 100, 1) if ranked else 0.0},
        "route": {"route_id": route_id, "name": route_name, "target_level": BLOOM_LEVELS[target], "items": items},
        "risk": {"at_risk": risk.at_risk, "probability": risk.probability, "threshold": risk.threshold,
                 "model": risk.model, "model_label": MODEL_LABELS[risk.model]},
        "activity": {"events": len(events), "engaged_resources": engaged, "features": features},
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


class AdaptiveService:
    def __init__(self, session: AsyncSession, classifier: Optional[RiskClassifierService] = None) -> None:
        self._session = session
        self._classifier = classifier or get_risk_classifier()

    async def recommendations_for(self, id_hash: str, course_id: str) -> Dict[str, Any]:
        profile = (
            await self._session.execute(
                select(UsuarioAnonimizado.perfil_coldstart).where(UsuarioAnonimizado.id_hash == id_hash)
            )
        ).scalar_one_or_none()
        rows = (
            await self._session.execute(
                select(TelemetriaLog.tipo_evento, TelemetriaLog.payload_json)
                .where(TelemetriaLog.id_hash == id_hash, TelemetriaLog.curso_id == course_id)
                .order_by(TelemetriaLog.timestamp.desc())
                .limit(RECENT_EVENTS_LIMIT)
            )
        ).all()
        events = [(kind, payload) for kind, payload in rows]
        return build_recommendations(id_hash, course_id, profile, events, self._classifier)
