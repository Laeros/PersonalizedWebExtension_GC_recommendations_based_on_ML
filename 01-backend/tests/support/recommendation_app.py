"""Aplicación de pruebas = Módulo 1 real + un endpoint SOLO PARA PRUEBAS.

- GET /__test__/events: conteo de eventos persistidos por usuario (lo consulta el E2E para
  verificar que la telemetría llegó a PostgreSQL). No forma parte de la API de producción.
Las recomendaciones (GET /api/v1/recommendations/{id_hash}) las sirve el Módulo 1 real.
Ejecutar:  uvicorn tests.support.recommendation_app:app --port 8000
"""
from collections import Counter
from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import get_anonymizer_service
from app.main import app
from app.models.telemetry import TelemetriaLog
from app.models.user import UsuarioAnonimizado

router = APIRouter()


@router.get("/__test__/events")
async def events_for_user(raw_user_id: str, session: AsyncSession = Depends(get_db_session)) -> Dict[str, Any]:
    id_hash = get_anonymizer_service().hash_user_id(raw_user_id)
    rows = (
        await session.execute(select(TelemetriaLog.tipo_evento, TelemetriaLog.payload_json).where(TelemetriaLog.id_hash == id_hash))
    ).all()
    user = (
        await session.execute(select(UsuarioAnonimizado.is_coldstart_completed).where(UsuarioAnonimizado.id_hash == id_hash))
    ).scalar_one_or_none()
    dwell = [(payload.get("material_id"), payload["dwell_time_ms"]) for tipo, payload in rows if tipo == "DWELL_TIME"]
    return {
        "id_hash": id_hash,
        "counts": dict(Counter(tipo for tipo, _ in rows)),
        "dwell_time_ms": [ms for _, ms in dwell],
        "dwell_resources": sorted({m for m, ms in dwell if m and ms >= 2000}),
        "recommendation_clicks": sum(1 for tipo, payload in rows if tipo == "CLICK" and payload.get("element_tag") == "RECOMMENDATION"),
        "cold_start_completed": user,
    }


app.include_router(router)
