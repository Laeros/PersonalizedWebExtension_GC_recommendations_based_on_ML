"""Configuración centralizada del Módulo 1 (Pydantic-Settings).

Todas las variables se leen del entorno o de un archivo ``.env``.
``SECRET_SALT`` no tiene valor por defecto: la aplicación falla al arrancar si falta,
para evitar anonimizar con una clave conocida.
"""
import re
from functools import lru_cache
from typing import List

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_EXTENSION_ID_RE = re.compile(r"^[a-p]{32}$")


def normalizar_database_url(value: str) -> str:
    """Acepta la cadena de conexión tal como la entregan Neon o Render y la adapta al driver asyncpg.

    "postgresql://u:p@host/db?sslmode=require&channel_binding=require" -> "postgresql+asyncpg://u:p@host/db?ssl=require"
    (asyncpg no entiende sslmode ni channel_binding).
    """
    value = value.strip()
    for prefijo in ("postgres://", "postgresql://"):
        if value.startswith(prefijo):
            value = "postgresql+asyncpg://" + value[len(prefijo):]
    if not value.startswith("postgresql+asyncpg://"):
        raise ValueError("DATABASE_URL debe ser una cadena de PostgreSQL (postgresql:// o postgresql+asyncpg://).")
    base, _, consulta = value.partition("?")
    parametros = []
    for par in filter(None, consulta.split("&")):
        clave, _, valor = par.partition("=")
        if clave == "channel_binding":
            continue
        if clave == "sslmode":
            clave, valor = "ssl", ("require" if valor in ("require", "verify-ca", "verify-full") else valor)
        parametros.append(f"{clave}={valor}")
    return base + ("?" + "&".join(parametros) if parametros else "")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # --- Aplicación ---
    PROJECT_NAME: str = "Módulo Extensible e-Learning Inteligente para Google Classroom - Módulo 1"
    VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    # --- Base de datos ---
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/elearning_telemetry"
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_ECHO: bool = False
    AUTO_CREATE_TABLES: bool = True

    # --- Seguridad / anonimización ---
    SECRET_SALT: SecretStr

    # --- Inicio de sesión con Google (piloto) ---
    # ID de cliente OAuth (tipo "Aplicación web") cuyo URI de redirección es https://<id de la extensión>.chromiumapp.org/
    # Vacío = modo demo: se acepta el correo que lee la extensión sin verificarlo (no se permite en producción).
    GOOGLE_CLIENT_ID: str = ""
    # Dominios de correo admitidos, separados por comas (p. ej. "ulasalle.edu.pe"). Vacío = cualquiera.
    DOMINIOS_PERMITIDOS: str = ""

    # --- CORS (extensiones Chromium) ---
    # Lista separada por comas de IDs de extensión (32 letras a-p). Vacío = cualquier extensión.
    ALLOWED_EXTENSION_IDS: str = ""

    @field_validator("DATABASE_URL")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        return normalizar_database_url(value)

    @field_validator("SECRET_SALT")
    @classmethod
    def _validate_secret_salt(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("SECRET_SALT debe tener al menos 32 caracteres.")
        return value

    @field_validator("ALLOWED_EXTENSION_IDS")
    @classmethod
    def _validate_extension_ids(cls, value: str) -> str:
        for ext_id in (item.strip() for item in value.split(",") if item.strip()):
            if not _EXTENSION_ID_RE.match(ext_id):
                raise ValueError(f"ID de extensión inválido: '{ext_id}'. Debe ser [a-p]{{32}}.")
        return value

    @property
    def dominios_permitidos(self) -> List[str]:
        return [d.strip().lower() for d in self.DOMINIOS_PERMITIDOS.split(",") if d.strip()]

    @property
    def extension_ids(self) -> List[str]:
        return [item.strip() for item in self.ALLOWED_EXTENSION_IDS.split(",") if item.strip()]

    @property
    def cors_origin_regex(self) -> str:
        """Regex de orígenes permitidos.

        Starlette no admite comodines parciales en ``allow_origins`` (``chrome-extension://*``),
        por eso se usa ``allow_origin_regex``. Con IDs configurados la política es
        estricta (solo esas extensiones).
        """
        ids = self.extension_ids
        if ids:
            return rf"^chrome-extension://({'|'.join(re.escape(i) for i in ids)})$"
        return r"^chrome-extension://[a-p]{32}$"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings: Settings = get_settings()
