"""Router raíz de la API v1."""
from fastapi import APIRouter

from app.api.v1.endpoints import recommendations, ruta, silabos, telemetry

api_router = APIRouter()
api_router.include_router(telemetry.router)
api_router.include_router(telemetry.diagnostic_router)
api_router.include_router(telemetry.profile_router)
api_router.include_router(telemetry.users_router)
api_router.include_router(recommendations.router)
api_router.include_router(ruta.router)
api_router.include_router(silabos.router)
