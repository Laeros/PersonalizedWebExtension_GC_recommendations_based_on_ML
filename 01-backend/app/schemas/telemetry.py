"""Esquemas Pydantic v2: Clickstream, Dwell Time y payload heterogéneo."""
import json
import re
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional, Type

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

MAX_PAYLOAD_BYTES: int = 16_384
MAX_PAYLOAD_DEPTH: int = 6
QUIZ_QUESTIONS_REQUIRED: int = 5

_SIMPLE_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_EMAIL_IN_TEXT_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


class EventType(str, Enum):
    CLICK = "CLICK"
    DWELL_TIME = "DWELL_TIME"
    MATERIAL_VIEW = "MATERIAL_VIEW"
    SUBMISSION_RETRY = "SUBMISSION_RETRY"


# --------------------------------------------------------------------------- #
# Utilidades de validación
# --------------------------------------------------------------------------- #
def _json_depth(value: Any, current: int = 1) -> int:
    if isinstance(value, dict):
        return max([current] + [_json_depth(v, current + 1) for v in value.values()])
    if isinstance(value, list):
        return max([current] + [_json_depth(v, current + 1) for v in value])
    return current


def _redact_pii(value: Any) -> Any:
    """Privacidad por diseño: enmascara correos que lleguen dentro del payload."""
    if isinstance(value, str):
        return _EMAIL_IN_TEXT_RE.sub("[REDACTED_EMAIL]", value)
    if isinstance(value, dict):
        return {key: _redact_pii(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_pii(item) for item in value]
    return value


def _check_json_document(value: Dict[str, Any], field_name: str) -> Dict[str, Any]:
    try:
        size = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} debe ser JSON serializable.") from exc
    if size > MAX_PAYLOAD_BYTES:
        raise ValueError(f"{field_name} excede el tamaño máximo de {MAX_PAYLOAD_BYTES} bytes.")
    if _json_depth(value) > MAX_PAYLOAD_DEPTH:
        raise ValueError(f"{field_name} excede la profundidad máxima de {MAX_PAYLOAD_DEPTH} niveles.")
    return value


# --------------------------------------------------------------------------- #
# Payloads por tipo de evento (se permiten claves extra: esquema polimórfico)
# --------------------------------------------------------------------------- #
class ClickstreamPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    element_id: Optional[str] = Field(default=None, max_length=200)
    element_tag: Optional[str] = Field(default=None, max_length=50)
    x: Optional[int] = Field(default=None, ge=0)
    y: Optional[int] = Field(default=None, ge=0)
    page_url: Optional[str] = Field(default=None, max_length=2048)


class DwellTimePayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    dwell_time_ms: int = Field(..., ge=0, le=86_400_000)
    material_id: Optional[str] = Field(default=None, max_length=200)
    scroll_depth_pct: Optional[float] = Field(default=None, ge=0, le=100)


class MaterialViewPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    material_id: str = Field(..., min_length=1, max_length=200)
    material_type: Optional[str] = Field(default=None, max_length=50)
    view_duration_ms: Optional[int] = Field(default=None, ge=0)


class SubmissionRetryPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    assignment_id: str = Field(..., min_length=1, max_length=200)
    attempt_number: int = Field(..., ge=1)
    time_since_last_attempt_ms: Optional[int] = Field(default=None, ge=0)


PAYLOAD_MODELS: Dict[EventType, Type[BaseModel]] = {
    EventType.CLICK: ClickstreamPayload,
    EventType.DWELL_TIME: DwellTimePayload,
    EventType.MATERIAL_VIEW: MaterialViewPayload,
    EventType.SUBMISSION_RETRY: SubmissionRetryPayload,
}


# --------------------------------------------------------------------------- #
# Requests
# --------------------------------------------------------------------------- #
class TelemetryEventRequest(BaseModel):
    raw_user_id: str = Field(..., min_length=1, max_length=320, description="Correo/ID institucional en bruto.")
    event_type: EventType
    course_id: str = Field(..., min_length=1, max_length=100)
    payload: Dict[str, Any]
    timestamp: Optional[datetime] = None

    @field_validator("raw_user_id")
    @classmethod
    def _validate_raw_user_id(cls, value: str) -> str:
        candidate = value.strip()
        if "@" in candidate and not _SIMPLE_EMAIL_RE.match(candidate):
            raise ValueError("raw_user_id tiene formato de correo inválido.")
        return value

    @field_validator("course_id")
    @classmethod
    def _validate_course_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("course_id no puede estar vacío.")
        return cleaned

    @field_validator("payload")
    @classmethod
    def _validate_payload(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        if not value:
            raise ValueError("payload no puede estar vacío.")
        return _check_json_document(value, "payload")

    @field_validator("timestamp")
    @classmethod
    def _normalize_timestamp(cls, value: Optional[datetime]) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def _validate_payload_shape(self) -> "TelemetryEventRequest":
        model_cls = PAYLOAD_MODELS[self.event_type]
        try:
            validated = model_cls.model_validate(self.payload)
        except ValidationError as exc:
            details = "; ".join(
                f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()
            )
            raise ValueError(f"payload inválido para {self.event_type.value}: {details}") from exc
        normalized = validated.model_dump(mode="json", exclude_none=True)
        self.payload = _redact_pii(normalized)
        return self


class ColdStartEvaluationRequest(BaseModel):
    raw_user_id: str = Field(..., min_length=1, max_length=320)
    quiz_answers: Dict[str, Any] = Field(..., description="Respuestas de las 5 preguntas diagnósticas.")

    @field_validator("raw_user_id")
    @classmethod
    def _validate_raw_user_id(cls, value: str) -> str:
        candidate = value.strip()
        if "@" in candidate and not _SIMPLE_EMAIL_RE.match(candidate):
            raise ValueError("raw_user_id tiene formato de correo inválido.")
        return value

    @field_validator("quiz_answers")
    @classmethod
    def _validate_quiz_answers(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        if len(value) != QUIZ_QUESTIONS_REQUIRED:
            raise ValueError(f"quiz_answers debe contener exactamente {QUIZ_QUESTIONS_REQUIRED} respuestas.")
        _check_json_document(value, "quiz_answers")
        return _redact_pii(value)


# --------------------------------------------------------------------------- #
# Responses
# --------------------------------------------------------------------------- #
class TelemetryResponse(BaseModel):
    status: str = "success"
    id_hash: str
    cold_start_required: bool
    latency_ms: float


class UserStatusResponse(BaseModel):
    id_hash: str
    registered: bool
    is_coldstart_completed: bool
    cold_start_required: bool
    fecha_registro: Optional[datetime] = None
