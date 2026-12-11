"""Esquemas de la API de la ruta por temas."""
from datetime import date
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

IdHash = Field(..., pattern=r"^[0-9a-f]{64}$")
Clave = Field(..., pattern=r"^((tema|nivelacion|reto):[A-Za-z0-9]{1,10}|repaso:[A-Za-z0-9]{1,10}:[0-9a-f]{8})$")
TemaId = Field(..., pattern=r"^[A-Za-z0-9]{1,10}$")


class SesionRequest(BaseModel):
    # Correo que lee la extensión: solo se usa en el modo demo (sin GOOGLE_CLIENT_ID) y como sugerencia de cuenta.
    raw_user_id: Optional[str] = Field(None, min_length=3, max_length=320)
    token: Optional[str] = Field(None, max_length=100)
    id_token: Optional[str] = Field(None, max_length=4096)
    nonce: Optional[str] = Field(None, max_length=100)
    consentimiento: Optional[str] = Field(None, max_length=20)


class SesionResponse(BaseModel):
    id_hash: str
    token: str


class RetiroRequest(BaseModel):
    id_hash: str = IdHash


class SUSRequest(BaseModel):
    id_hash: str = IdHash
    respuestas: List[int] = Field(..., min_length=10, max_length=10)


class EmparejarRequest(BaseModel):
    nombres: List[str] = Field(..., min_length=1, max_length=40)


class RegistrarRequest(BaseModel):
    id_hash: str = IdHash
    silabo_id: int
    curso_classroom: Optional[str] = Field(None, max_length=100)
    fecha_inicio: Optional[date] = None


class NivelacionRequest(BaseModel):
    id_hash: str = IdHash
    silabo_id: int
    elecciones: Dict[str, Literal["claro", "repasar", "comprobar"]]


class AvanzarRequest(BaseModel):
    id_hash: str = IdHash
    silabo_id: int
    clave: str = Clave
    paso: Literal["aprender", "comprobar", "practicar"]


class RespuestaRequest(BaseModel):
    id_hash: str = IdHash
    silabo_id: int
    clave: str = Clave
    pregunta_id: str = Field(..., max_length=60)
    tipo: Literal["comprobar", "practicar", "suficiencia", "nivelacion", "reto", "repaso"]
    elegida: int = Field(..., ge=0, le=9)
    pistas_usadas: int = Field(0, ge=0, le=3)
    tiempo_ms: Optional[int] = Field(None, ge=0, le=3_600_000)


class CerrarRequest(BaseModel):
    id_hash: str = IdHash
    silabo_id: int
    clave: str = Clave
    tipo: Literal["comprobar", "suficiencia", "nivelacion", "reto"]


class CerrarRepasoRequest(BaseModel):
    id_hash: str = IdHash
    silabo_id: int
    tema_id: str = TemaId
    preguntas: List[str] = Field(..., min_length=1, max_length=20)


class ReporteRequest(BaseModel):
    id_hash: str = IdHash
    silabo_id: int
    clave: str = Clave
    pregunta_id: str = Field(..., max_length=60)
    motivo: str = Field("", max_length=500)
