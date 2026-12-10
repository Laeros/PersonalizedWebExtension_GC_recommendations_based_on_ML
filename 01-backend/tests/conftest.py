"""Infraestructura común de pruebas.

Precondición: PostgreSQL accesible con una BD de pruebas VACÍA y dedicada (se crean/eliminan tablas).
Variables (con valores por defecto para desarrollo local):
  TEST_DATABASE_URL  postgresql+asyncpg://postgres:postgres@localhost:5432/elearning_telemetry_test
  SECRET_SALT        sal de pruebas (>= 32 caracteres)
  TELEMETRY_INGEST_PATH / COLD_START_PATH  rutas de los endpoints bajo prueba
                     (por defecto las del plan: /api/v1/telemetry/event y /api/v1/diagnostic)
"""
import os
import uuid
from typing import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/elearning_telemetry_test"
)
os.environ.setdefault("SECRET_SALT", "salt-de-pruebas-0123456789-0123456789-abcdef")
os.environ["AUTO_CREATE_TABLES"] = "false"

from app.core.database import engine as app_engine  # noqa: E402
from app.core.security import AnonymizerService, get_anonymizer_service  # noqa: E402
from app.models import Base  # noqa: E402
from tests.support.recommendation_app import app  # noqa: E402

# Rutas del plan de pruebas (Capítulo IV). Las rutas históricas siguen activas como alias.
INGEST_PATH = os.getenv("TELEMETRY_INGEST_PATH", "/api/v1/telemetry/event")
COLD_START_PATH = os.getenv("COLD_START_PATH", "/api/v1/diagnostic")
PROFILE_STATUS_PATH = "/api/v1/profile/status"


@pytest.fixture(scope="session")
def ingest_path() -> str:
    return INGEST_PATH


@pytest.fixture(scope="session")
def cold_start_path() -> str:
    return COLD_START_PATH


@pytest.fixture(scope="session")
def profile_status_path() -> str:
    return PROFILE_STATUS_PATH


@pytest.fixture(scope="session")
def anonymizer() -> AnonymizerService:
    return get_anonymizer_service()


@pytest_asyncio.fixture(scope="session")
async def db_engine() -> AsyncIterator[AsyncEngine]:
    """Esquema limpio al inicio y al final de la sesión de pruebas."""
    async with app_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield app_engine
    async with app_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await app_engine.dispose()


@pytest_asyncio.fixture(scope="session")
async def client(db_engine: AsyncEngine) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client


@pytest.fixture
def unique_email() -> str:
    """Usuario nuevo en cada prueba: evita dependencias entre casos."""
    return f"estudiante.{uuid.uuid4().hex[:10]}@lasalle.edu.pe"


@pytest_asyncio.fixture
async def sql(db_engine: AsyncEngine):
    """Ejecuta SQL de verificación y devuelve filas como diccionarios."""

    async def run(statement: str, **params):
        async with db_engine.connect() as conn:
            result = await conn.execute(text(statement), params)
            return [dict(row._mapping) for row in result]

    return run
