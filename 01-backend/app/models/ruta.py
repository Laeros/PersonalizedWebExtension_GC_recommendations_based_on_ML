"""Modelos de la ruta por temas (rediseño, sección 9 de la especificación).

El contenido generado se guarda como documentos JSONB por sílabo (caché compartida entre estudiantes).
El progreso y las respuestas se guardan por estudiante seudonimizado (id_hash), nunca con su correo.
"""
from datetime import date, datetime
from typing import Any, Dict, Optional

from sqlalchemy import (
    BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func, literal_column,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

def _usuario_fk() -> ForeignKey:
    return ForeignKey("usuarios_anonimizados.id_hash", ondelete="CASCADE")  # derecho de supresión


def _silabo_fk() -> ForeignKey:
    return ForeignKey("silabos.id", ondelete="CASCADE")


class Silabo(Base):
    """Un sílabo procesado: identidad (institución, código, periodo, hash) y su grafo de temas."""

    __tablename__ = "silabos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    institucion: Mapped[str] = mapped_column(String(120), nullable=False)
    codigo: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    periodo: Mapped[str] = mapped_column(String(20), nullable=False)
    hash_texto: Mapped[str] = mapped_column(String(64), nullable=False)
    nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)  # procedimental | conceptual
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="listo")  # generando | listo | error
    version_pipeline: Mapped[str] = mapped_column(String(20), nullable=False, default="1")
    # unidades (con temas), competencias_previas, prerrequisitos, lectura, autocorreccion, avance
    datos: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("institucion", "codigo", "periodo", "hash_texto", name="uq_silabo_identidad"),)


# Consultas ligeras sobre `silabos.datos`. El documento completo pesa 15-25 KB, sobre todo por el texto del sílabo
# (`preparacion`), que solo necesita la generación. Neon cobra la transferencia de salida, así que lo que se consulta
# a menudo (estado, Mis cursos, la ruta) se calcula dentro de PostgreSQL y solo viaja lo que se muestra.
_UNIDADES = "coalesce(silabos.datos->'unidades', '[]'::jsonb)"
SQL_UNIDADES = literal_column(f"jsonb_array_length({_UNIDADES})", Integer)
SQL_TEMAS = literal_column(
    f"(SELECT coalesce(sum(jsonb_array_length(u->'temas')), 0) FROM jsonb_array_elements({_UNIDADES}) AS u)", Integer)
SQL_DATOS_LIGEROS = literal_column(
    "(silabos.datos - ARRAY['preparacion', 'autocorreccion', 'consumo_estructura']::text[])", JSONB)
SQL_TIENE_PREPARACION = literal_column("(silabos.datos->'preparacion') IS NOT NULL", Boolean)


class ContenidoRuta(Base):
    """Contenido verificado de un elemento de la ruta: 'tema:t1', 'nivelacion:n1' o 'reto:I'."""

    __tablename__ = "contenido_ruta"

    silabo_id: Mapped[int] = mapped_column(_silabo_fk(), primary_key=True)
    clave: Mapped[str] = mapped_column(String(40), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)  # tema | nivelacion | reto
    estado: Mapped[str] = mapped_column(String(30), nullable=False)  # completo | contenido_limitado
    datos: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CursoEstudiante(Base):
    __tablename__ = "cursos_estudiante"

    id_hash: Mapped[str] = mapped_column(String(64), _usuario_fk(), primary_key=True)
    silabo_id: Mapped[int] = mapped_column(_silabo_fk(), primary_key=True)
    curso_classroom: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    fecha_inicio: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    nivelacion: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)  # {nid: claro|repasar|comprobar}
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProgresoTema(Base):
    __tablename__ = "progreso_tema"

    id_hash: Mapped[str] = mapped_column(String(64), _usuario_fk(), primary_key=True)
    silabo_id: Mapped[int] = mapped_column(_silabo_fk(), primary_key=True)
    clave: Mapped[str] = mapped_column(String(40), primary_key=True)
    estado: Mapped[str] = mapped_column(String(30), nullable=False)  # en_curso | completado | saltado_por_suficiencia
    paso: Mapped[str] = mapped_column(String(20), nullable=False, default="aprender")
    nivel_alcanzado: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    repaso_recomendado: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    actualizado: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ResultadoQuiz(Base):
    __tablename__ = "resultados_quiz"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    id_hash: Mapped[str] = mapped_column(String(64), _usuario_fk(), index=True, nullable=False)
    silabo_id: Mapped[int] = mapped_column(_silabo_fk(), nullable=False)
    clave: Mapped[str] = mapped_column(String(40), nullable=False)
    pregunta_id: Mapped[str] = mapped_column(String(60), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)  # comprobar | practicar | nivelacion | suficiencia | reto
    elegida: Mapped[int] = mapped_column(Integer, nullable=False)
    correcta: Mapped[bool] = mapped_column(Boolean, nullable=False)
    intento: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    pistas_usadas: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tiempo_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Participante(Base):
    """Estudiante que aceptó el consentimiento informado del piloto (una fila por estudiante seudonimizado)."""

    __tablename__ = "participantes"

    id_hash: Mapped[str] = mapped_column(String(64), _usuario_fk(), primary_key=True)
    consentimiento_version: Mapped[str] = mapped_column(String(20), nullable=False)
    consentimiento_fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SesionExtension(Base):
    """Sesión de la extensión en un navegador. Se crea tras iniciar sesión con Google (o, en el demo, con el correo).

    Solo se guarda el SHA-256 del token. Un estudiante puede tener varias sesiones (una por computadora), así que su
    avance lo acompaña en cualquier equipo donde inicie sesión con su cuenta.
    """

    __tablename__ = "sesiones_extension"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    id_hash: Mapped[str] = mapped_column(String(64), _usuario_fk(), index=True, nullable=False)
    origen: Mapped[str] = mapped_column(String(10), nullable=False)  # google | demo
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class RespuestaSUS(Base):
    """Cuestionario SUS del piloto (CP-UAT-01): las 10 respuestas de 1 a 5 y el puntaje de 0 a 100."""

    __tablename__ = "respuestas_sus"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    id_hash: Mapped[str] = mapped_column(String(64), _usuario_fk(), index=True, nullable=False)
    respuestas: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    puntaje: Mapped[float] = mapped_column(Float, nullable=False)
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ReportePregunta(Base):
    """Etapa 7: los estudiantes reportan preguntas; con varios reportes la pregunta se retira sola."""

    __tablename__ = "reportes_pregunta"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    id_hash: Mapped[str] = mapped_column(String(64), _usuario_fk(), nullable=False)
    silabo_id: Mapped[int] = mapped_column(_silabo_fk(), nullable=False)
    clave: Mapped[str] = mapped_column(String(40), nullable=False)
    pregunta_id: Mapped[str] = mapped_column(String(60), nullable=False)
    motivo: Mapped[str] = mapped_column(Text, nullable=False, default="")
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("id_hash", "silabo_id", "pregunta_id", name="uq_reporte_unico"),)


class DominioConcepto(Base):
    """Modelo del estudiante por concepto (aprendizaje adaptativo).

    Cada respuesta actualiza el concepto evaluado dentro de su tema. Un concepto fallado queda «por reforzar» y abre
    la escalera de repaso; uno que se recupera se vuelve a preguntar con repaso espaciado (proximo_repaso).
    """

    __tablename__ = "dominio_concepto"

    id_hash: Mapped[str] = mapped_column(String(64), _usuario_fk(), primary_key=True)
    silabo_id: Mapped[int] = mapped_column(_silabo_fk(), primary_key=True)
    clave: Mapped[str] = mapped_column(String(40), primary_key=True)  # tema:<id> (o nivelacion/reto)
    concepto: Mapped[str] = mapped_column(String(200), primary_key=True)
    aciertos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fallos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    racha: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # aciertos seguidos
    estado: Mapped[str] = mapped_column(String(20), nullable=False)  # dominado | en_progreso | por_reforzar
    repasos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # rondas de repaso cerradas
    proximo_repaso: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    actualizado: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
