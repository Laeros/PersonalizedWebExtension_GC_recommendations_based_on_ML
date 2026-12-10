"""Modelo ``usuarios_anonimizados``."""
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import Boolean, DateTime, String, false, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.telemetry import TelemetriaLog


class UsuarioAnonimizado(Base):
    __tablename__ = "usuarios_anonimizados"

    # La clave primaria ya crea un índice único B-tree sobre id_hash.
    id_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    fecha_registro: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), server_default=func.now(), nullable=False
    )
    perfil_coldstart: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    is_coldstart_completed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    # lazy="raise": evita lazy-loading implícito (inválido en contexto async).
    logs: Mapped[List["TelemetriaLog"]] = relationship(
        back_populates="usuario", lazy="raise", passive_deletes=True
    )
