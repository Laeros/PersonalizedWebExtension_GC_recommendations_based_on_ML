"""Endpoints de telemetría, Cold-Start y estado de usuario."""
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import AnonymizerService, InvalidUserIdentifierError, get_anonymizer_service
from app.schemas.telemetry import (
    ColdStartEvaluationRequest,
    TelemetryEventRequest,
    TelemetryResponse,
    UserStatusResponse,
)
from app.services.telemetry_service import PersistenceError, TelemetryService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/telemetry", tags=["telemetry"])
users_router = APIRouter(prefix="/users", tags=["users"])
diagnostic_router = APIRouter(tags=["diagnostic"])
profile_router = APIRouter(prefix="/profile", tags=["profile"])


def get_telemetry_service(
    session: AsyncSession = Depends(get_db_session),
    anonymizer: AnonymizerService = Depends(get_anonymizer_service),
) -> TelemetryService:
    return TelemetryService(session=session, anonymizer=anonymizer)


def _to_http_exception(exc: Exception) -> HTTPException:
    if isinstance(exc, InvalidUserIdentifierError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, PersistenceError):
        return HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al procesar la solicitud.",
        )
    logger.exception("Error no controlado en endpoint de telemetría.")
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Error interno del servidor.",
    )


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)


@router.post("/event", response_model=TelemetryResponse, status_code=status.HTTP_200_OK)
@router.post("/ingest", response_model=TelemetryResponse, status_code=status.HTTP_200_OK, include_in_schema=False)
async def ingest_telemetry(
    request: TelemetryEventRequest,
    service: TelemetryService = Depends(get_telemetry_service),
) -> TelemetryResponse:
    """Ingesta un evento de telemetría anonimizado y devuelve la bandera de Cold-Start."""
    started = time.perf_counter()
    try:
        id_hash, cold_start_required = await service.ingest_event(request)
    except HTTPException:
        raise
    except Exception as exc:
        raise _to_http_exception(exc) from exc
    return TelemetryResponse(
        status="success",
        id_hash=id_hash,
        cold_start_required=cold_start_required,
        latency_ms=_elapsed_ms(started),
    )


@diagnostic_router.post("/diagnostic", response_model=TelemetryResponse, status_code=status.HTTP_201_CREATED)
async def submit_diagnostic(
    request: ColdStartEvaluationRequest,
    service: TelemetryService = Depends(get_telemetry_service),
) -> TelemetryResponse:
    """Ruta del plan (CP-INT-02): registra el diagnóstico inicial y devuelve 201 Created."""
    return await submit_cold_start(request, service)


@router.post("/cold-start", response_model=TelemetryResponse, status_code=status.HTTP_200_OK, include_in_schema=False)
async def submit_cold_start(
    request: ColdStartEvaluationRequest,
    service: TelemetryService = Depends(get_telemetry_service),
) -> TelemetryResponse:
    """Alias histórico de /diagnostic (responde 200)."""
    started = time.perf_counter()
    try:
        id_hash = await service.complete_cold_start(request)
    except HTTPException:
        raise
    except Exception as exc:
        raise _to_http_exception(exc) from exc
    return TelemetryResponse(
        status="success",
        id_hash=id_hash,
        cold_start_required=False,
        latency_ms=_elapsed_ms(started),
    )


@profile_router.get("/status", response_model=UserStatusResponse)
async def get_profile_status(
    id_hash: str = Query(..., pattern=r"^[0-9a-f]{64}$", description="Hash SHA-256 (64 hex)."),
    service: TelemetryService = Depends(get_telemetry_service),
) -> UserStatusResponse:
    """Ruta del plan: estado de Cold-Start (``cold_start_required``) del perfil anonimizado."""
    return await get_user_status(id_hash, service)


@users_router.get("/{id_hash}/status", response_model=UserStatusResponse, include_in_schema=False)
async def get_user_status(
    id_hash: str = Path(..., pattern=r"^[0-9a-f]{64}$", description="Hash SHA-256 (64 hex)."),
    service: TelemetryService = Depends(get_telemetry_service),
) -> UserStatusResponse:
    """Alias histórico de /profile/status (un usuario desconocido requiere Cold-Start)."""
    try:
        return await service.get_user_status(id_hash)
    except HTTPException:
        raise
    except Exception as exc:
        raise _to_http_exception(exc) from exc
