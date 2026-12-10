"""GET /api/v1/recommendations/{id_hash}: riesgo + nivel de Bloom + ruta adaptativa."""
import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.services.adaptive_service import AdaptiveService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("/{id_hash}")
async def get_recommendations(
    id_hash: str = Path(..., pattern=r"^[0-9a-f]{64}$", description="Hash SHA-256 (64 hex)."),
    course_id: str = Query(..., min_length=1, max_length=100),
    session: AsyncSession = Depends(get_db_session),
) -> Dict[str, Any]:
    try:
        return await AdaptiveService(session).recommendations_for(id_hash, course_id.strip())
    except SQLAlchemyError as exc:
        logger.error("Fallo al consultar actividad para recomendaciones (%s).", type(exc).__name__)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error interno del servidor.") from exc
