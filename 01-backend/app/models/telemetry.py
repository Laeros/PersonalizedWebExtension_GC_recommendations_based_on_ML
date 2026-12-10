"""Modelo ``telemetria_logs`` (eventos polimórficos en JSONB con índice GIN)."""
from datetime import datetime
from typing import Any, Dict

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.user import UsuarioAnonimizado


class TelemetriaLog(Base):
    __tablename__ = "telemetria_logs"

    id_log: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    id_hash: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("usuarios_anonimizados.id_hash", ondelete="CASCADE"),  # derecho de supresión
        index=True,
        nullable=False,
    )
    tipo_evento: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    curso_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    payload_json: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), server_default=func.now(), index=True, nullable=False
    )

    usuario: Mapped[UsuarioAnonimizado] = relationship(back_populates="logs", lazy="raise")

    __table_args__ = (
        # GIN con jsonb_path_ops: más compacto y rápido para consultas de contención (@>, @?, @@).
        # Si se requieren operadores de existencia de clave (?, ?|, ?&), usar "jsonb_ops".
        Index(
            "ix_telemetria_logs_payload_gin",
            "payload_json",
            postgresql_using="gin",
            postgresql_ops={"payload_json": "jsonb_path_ops"},
        ),
    )
