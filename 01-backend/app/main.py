"""Punto de entrada FastAPI del Módulo 1 (Ingesta, Anonimización y Persistencia)."""
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Dict

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import dispose_engine, get_db_session, init_db
from app.services.risk_classifier_service import get_risk_classifier
from app.services.silabo_service import mantener_despierto, reanudar_pendientes

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.AUTO_CREATE_TABLES:
        await init_db()
    # Entrena el clasificador de riesgo antes de aceptar tráfico: la primera recomendación no
    # debe pagar el coste de entrenamiento (la UI aplica un tiempo límite de 200 ms).
    get_risk_classifier()
    # Generaciones de sílabos cortadas por un reinicio: se retoman, y el servicio se mantiene despierto mientras duren.
    try:
        await reanudar_pendientes()
    except Exception:  # noqa: BLE001 - el servidor debe arrancar aunque no se pueda retomar
        logger.exception("No se pudieron retomar las generaciones pendientes.")
    despierto = asyncio.create_task(mantener_despierto())
    logger.info("Módulo 1 iniciado (entorno: %s).", settings.ENVIRONMENT)
    yield
    despierto.cancel()
    await dispose_engine()
    logger.info("Pool de conexiones liberado.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
)

# CORS restringido a extensiones Chromium (chrome-extension://<id>).
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Gemini-Key", "X-Ruta-Id", "X-Ruta-Token"],
    max_age=600,
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    """422 sin reflejar el valor recibido (podría contener el correo en bruto)."""
    errors = [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg", ""), "type": err.get("type", "")}
        for err in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Excepción no controlada (%s).", type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "Error interno del servidor."})


app.include_router(api_router, prefix=settings.API_V1_PREFIX)

# Maqueta local de Classroom para presentar el demo sin cuenta de Google (no se publica en producción).
_MAQUETA = Path(__file__).resolve().parents[1] / "demo" / "classroom" / "index.html"
if settings.ENVIRONMENT != "production" and _MAQUETA.exists():
    @app.get("/demo-classroom/{ruta:path}", include_in_schema=False)
    async def maqueta_classroom(ruta: str = "") -> FileResponse:
        return FileResponse(_MAQUETA, media_type="text/html")


@app.get("/vivo", tags=["health"])
async def vivo() -> Dict[str, str]:
    """Para el aviso de actividad del alojamiento gratuito: no toca la base de datos (Neon sigue durmiendo)."""
    return {"status": "ok"}


@app.get("/health", tags=["health"])
async def health(session: AsyncSession = Depends(get_db_session)) -> Dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ok"}
