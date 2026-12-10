"""Lógica de negocio: anonimización, ingesta de telemetría y Cold-Start."""
import logging
from typing import Any, Dict, Tuple

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AnonymizerService
from app.models.telemetry import TelemetriaLog
from app.models.user import UsuarioAnonimizado
from app.schemas.telemetry import (
    ColdStartEvaluationRequest,
    TelemetryEventRequest,
    UserStatusResponse,
)

logger = logging.getLogger(__name__)


class PersistenceError(Exception):
    """Fallo de persistencia (se traduce a HTTP 500 sin exponer detalles internos)."""


class TelemetryService:
    def __init__(self, session: AsyncSession, anonymizer: AnonymizerService) -> None:
        self._session: AsyncSession = session
        self._anonymizer: AnonymizerService = anonymizer

    async def ingest_event(self, request: TelemetryEventRequest) -> Tuple[str, bool]:
        """Anonimiza, asegura el usuario y persiste el evento.

        Returns:
            ``(id_hash, cold_start_required)``.

        Raises:
            InvalidUserIdentifierError: ID vacío tras la normalización.
            PersistenceError: error de base de datos.
        """
        id_hash: str = self._anonymizer.hash_user_id(request.raw_user_id)
        try:
            cold_start_required: bool = await self._ensure_user(id_hash)

            log_kwargs: Dict[str, Any] = {
                "id_hash": id_hash,
                "tipo_evento": request.event_type.value,
                "curso_id": request.course_id,
                "payload_json": request.payload,
            }
            if request.timestamp is not None:
                log_kwargs["timestamp"] = request.timestamp
            self._session.add(TelemetriaLog(**log_kwargs))

            await self._session.commit()
        except SQLAlchemyError as exc:
            await self._session.rollback()
            logger.error("Fallo al persistir telemetría (%s).", type(exc).__name__)
            raise PersistenceError("No fue posible persistir el evento de telemetría.") from exc
        return id_hash, cold_start_required

    async def complete_cold_start(self, request: ColdStartEvaluationRequest) -> str:
        """Guarda las respuestas diagnósticas y marca el Cold-Start como completado (upsert atómico)."""
        id_hash: str = self._anonymizer.hash_user_id(request.raw_user_id)
        try:
            stmt = pg_insert(UsuarioAnonimizado).values(
                id_hash=id_hash,
                perfil_coldstart=request.quiz_answers,
                is_coldstart_completed=True,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["id_hash"],
                set_={
                    "perfil_coldstart": stmt.excluded.perfil_coldstart,
                    "is_coldstart_completed": True,
                },
            )
            await self._session.execute(stmt)
            await self._session.commit()
        except SQLAlchemyError as exc:
            await self._session.rollback()
            logger.error("Fallo al guardar evaluación Cold-Start (%s).", type(exc).__name__)
            raise PersistenceError("No fue posible guardar la evaluación diagnóstica.") from exc
        return id_hash

    async def get_user_status(self, id_hash: str) -> UserStatusResponse:
        try:
            result = await self._session.execute(
                select(
                    UsuarioAnonimizado.is_coldstart_completed,
                    UsuarioAnonimizado.fecha_registro,
                ).where(UsuarioAnonimizado.id_hash == id_hash)
            )
            row = result.one_or_none()
        except SQLAlchemyError as exc:
            logger.error("Fallo al consultar estado de usuario (%s).", type(exc).__name__)
            raise PersistenceError("No fue posible consultar el estado del usuario.") from exc

        if row is None:
            return UserStatusResponse(
                id_hash=id_hash,
                registered=False,
                is_coldstart_completed=False,
                cold_start_required=True,
                fecha_registro=None,
            )
        return UserStatusResponse(
            id_hash=id_hash,
            registered=True,
            is_coldstart_completed=row.is_coldstart_completed,
            cold_start_required=not row.is_coldstart_completed,
            fecha_registro=row.fecha_registro,
        )

    async def _ensure_user(self, id_hash: str) -> bool:
        """Crea el usuario si no existe (INSERT ... ON CONFLICT DO NOTHING, libre de condiciones de carrera).

        Returns:
            ``True`` si el Cold-Start sigue pendiente.
        """
        insert_stmt = (
            pg_insert(UsuarioAnonimizado)
            .values(id_hash=id_hash, is_coldstart_completed=False)
            .on_conflict_do_nothing(index_elements=["id_hash"])
            .returning(UsuarioAnonimizado.id_hash)
        )
        inserted = (await self._session.execute(insert_stmt)).scalar_one_or_none()
        if inserted is not None:
            return True  # usuario nuevo

        completed: bool = (
            await self._session.execute(
                select(UsuarioAnonimizado.is_coldstart_completed).where(UsuarioAnonimizado.id_hash == id_hash)
            )
        ).scalar_one()
        return not completed
