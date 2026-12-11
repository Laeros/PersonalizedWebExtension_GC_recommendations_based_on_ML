"""Endpoints de la ruta por temas (rediseño): cursos, ruta, contenido, respuestas, cierre, reportes y piloto.

Autenticación: `POST /ruta/sesion` identifica al estudiante con su cuenta de Google (id_token verificado; en el demo,
con el correo que lee la extensión), exige el consentimiento en el primer uso y entrega un token de sesión por navegador. Todos los endpoints que reciben un `id_hash` exigen ese token en la cabecera
`X-Ruta-Token`, de modo que conocer el correo de otro estudiante no basta para leer o modificar su progreso.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import AnonymizerService, InvalidUserIdentifierError, get_anonymizer_service
from app.schemas.ruta import (
    AvanzarRequest, CerrarRepasoRequest, CerrarRequest, EmparejarRequest, NivelacionRequest, RegistrarRequest, ReporteRequest,
    RespuestaRequest, RetiroRequest, SesionRequest, SesionResponse, SUSRequest,
)
from app.core.google_auth import LoginInvalido
from app.services import silabo_service
from app.services.ruta_service import LoginRequerido, NoAutorizado, NoEncontrado, RutaService, SinConsentimiento

router = APIRouter(prefix="/ruta", tags=["ruta"])
_HASH = Path(..., pattern=r"^[0-9a-f]{64}$")


def get_ruta_service(session: AsyncSession = Depends(get_db_session),
                     anonymizer: AnonymizerService = Depends(get_anonymizer_service)) -> RutaService:
    return RutaService(session, anonymizer)


async def _ejecutar(coro: Any) -> Any:
    try:
        return await coro
    except NoEncontrado as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No encontrado: {e}") from e
    except NoAutorizado as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="La sesión de la extensión no es válida. Recarga Classroom.") from e
    except SinConsentimiento as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="consentimiento_requerido") from e
    except LoginRequerido as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="login_requerido") from e
    except LoginInvalido as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e)) from e
    except (ValueError, InvalidUserIdentifierError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


async def _autorizado(svc: RutaService, id_hash: str, token: Optional[str]) -> None:
    await _ejecutar(svc.verificar(id_hash, token))


@router.post("/sesion", response_model=SesionResponse)
async def sesion(req: SesionRequest, svc: RutaService = Depends(get_ruta_service)) -> SesionResponse:
    """Abre o reanuda la sesión: inicio de sesión con Google (o correo en el demo), consentimiento y token propio."""
    id_hash, token = await _ejecutar(svc.sesion(req.raw_user_id, req.token, req.id_token, req.nonce, req.consentimiento))
    return SesionResponse(id_hash=id_hash, token=token)


@router.post("/cursos/emparejar")
async def emparejar(req: EmparejarRequest, svc: RutaService = Depends(get_ruta_service)) -> List[Dict[str, Any]]:
    """Empareja los nombres de las tarjetas de Classroom con la malla y con los sílabos en caché."""
    return await _ejecutar(svc.emparejar([n[:200] for n in req.nombres]))


@router.post("/cursos", status_code=status.HTTP_201_CREATED)
async def registrar(req: RegistrarRequest, svc: RutaService = Depends(get_ruta_service),
                    x_ruta_token: Optional[str] = Header(None)) -> Dict[str, str]:
    await _autorizado(svc, req.id_hash, x_ruta_token)
    await _ejecutar(svc.registrar(req.id_hash, req.silabo_id, req.curso_classroom, req.fecha_inicio))
    return {"status": "registrado"}


@router.get("/cursos/{id_hash}")
async def mis_cursos(id_hash: str = _HASH, svc: RutaService = Depends(get_ruta_service),
                     x_ruta_token: Optional[str] = Header(None)) -> List[Dict[str, Any]]:
    await _autorizado(svc, id_hash, x_ruta_token)
    return await _ejecutar(svc.mis_cursos(id_hash))


@router.post("/nivelacion")
async def nivelacion(req: NivelacionRequest, svc: RutaService = Depends(get_ruta_service),
                     x_ruta_token: Optional[str] = Header(None)) -> Dict[str, str]:
    await _autorizado(svc, req.id_hash, x_ruta_token)
    await _ejecutar(svc.guardar_nivelacion(req.id_hash, req.silabo_id, req.elecciones))
    return {"status": "guardado"}


@router.post("/retiro")
async def retiro(req: RetiroRequest, svc: RutaService = Depends(get_ruta_service),
                 x_ruta_token: Optional[str] = Header(None)) -> Dict[str, str]:
    """Retiro voluntario del piloto: borra todos los datos del estudiante."""
    await _autorizado(svc, req.id_hash, x_ruta_token)
    await _ejecutar(svc.retirarse(req.id_hash))
    return {"status": "datos eliminados"}


@router.post("/sus")
async def sus(req: SUSRequest, svc: RutaService = Depends(get_ruta_service),
              x_ruta_token: Optional[str] = Header(None)) -> Dict[str, Any]:
    """Cuestionario SUS (10 respuestas de 1 a 5)."""
    await _autorizado(svc, req.id_hash, x_ruta_token)
    return await _ejecutar(svc.guardar_sus(req.id_hash, req.respuestas))


@router.get("/sus/{id_hash}")
async def sus_estado(id_hash: str = _HASH, svc: RutaService = Depends(get_ruta_service),
                     x_ruta_token: Optional[str] = Header(None)) -> Dict[str, bool]:
    await _autorizado(svc, id_hash, x_ruta_token)
    return {"respondida": await _ejecutar(svc.sus_respondida(id_hash))}


@router.get("/{id_hash}/{silabo_id}")
async def ruta(silabo_id: int, id_hash: str = _HASH, svc: RutaService = Depends(get_ruta_service),
               x_ruta_token: Optional[str] = Header(None)) -> Dict[str, Any]:
    await _autorizado(svc, id_hash, x_ruta_token)
    return await _ejecutar(svc.ruta(id_hash, silabo_id))


@router.get("/{id_hash}/{silabo_id}/contenido/{clave}")
async def contenido(silabo_id: int, clave: str = Path(..., pattern=r"^(tema|nivelacion|reto):[A-Za-z0-9]{1,10}$"),
                    id_hash: str = _HASH, svc: RutaService = Depends(get_ruta_service),
                    x_ruta_token: Optional[str] = Header(None)) -> Dict[str, Any]:
    await _autorizado(svc, id_hash, x_ruta_token)
    return await _ejecutar(svc.contenido(id_hash, silabo_id, clave))


@router.post("/avanzar")
async def avanzar(req: AvanzarRequest, svc: RutaService = Depends(get_ruta_service),
                  x_ruta_token: Optional[str] = Header(None)) -> Dict[str, str]:
    await _autorizado(svc, req.id_hash, x_ruta_token)
    await _ejecutar(svc.avanzar(req.id_hash, req.silabo_id, req.clave, req.paso))
    return {"status": "ok"}


@router.post("/respuestas")
async def responder(req: RespuestaRequest, svc: RutaService = Depends(get_ruta_service),
                    x_ruta_token: Optional[str] = Header(None)) -> Dict[str, Any]:
    await _autorizado(svc, req.id_hash, x_ruta_token)
    return await _ejecutar(svc.responder(req.id_hash, req.silabo_id, req.clave, req.pregunta_id, req.tipo,
                                         req.elegida, req.pistas_usadas, req.tiempo_ms))


@router.post("/cerrar")
async def cerrar(req: CerrarRequest, svc: RutaService = Depends(get_ruta_service),
                 x_ruta_token: Optional[str] = Header(None)) -> Dict[str, Any]:
    await _autorizado(svc, req.id_hash, x_ruta_token)
    cierre = await _ejecutar(svc.cerrar(req.id_hash, req.silabo_id, req.clave, req.tipo))
    if req.clave.startswith("tema:") and cierre["reforzar"]:
        # El material de repaso de los conceptos fallados se prepara mientras el estudiante lee su cierre.
        silabo_service.asegurar_repasos(req.silabo_id, req.clave.split(":", 1)[1], cierre["reforzar"])
    return cierre


@router.get("/{id_hash}/{silabo_id}/repaso/{tema_id}")
async def plan_repaso(silabo_id: int, tema_id: str = Path(..., pattern=r"^[A-Za-z0-9]{1,10}$"),
                      id_hash: str = _HASH, svc: RutaService = Depends(get_ruta_service),
                      x_ruta_token: Optional[str] = Header(None)) -> Dict[str, Any]:
    """Plan de repaso adaptativo de un tema: conceptos pendientes, escalón de apoyo, material y preguntas no vistas."""
    await _autorizado(svc, id_hash, x_ruta_token)
    return await _ejecutar(svc.plan_repaso(id_hash, silabo_id, tema_id))


@router.post("/repaso/cerrar")
async def cerrar_repaso(req: CerrarRepasoRequest, svc: RutaService = Depends(get_ruta_service),
                        x_ruta_token: Optional[str] = Header(None)) -> Dict[str, Any]:
    await _autorizado(svc, req.id_hash, x_ruta_token)
    return await _ejecutar(svc.cerrar_repaso(req.id_hash, req.silabo_id, req.tema_id, req.preguntas))


@router.post("/reportes")
async def reportar(req: ReporteRequest, svc: RutaService = Depends(get_ruta_service),
                   x_ruta_token: Optional[str] = Header(None)) -> Dict[str, Any]:
    await _autorizado(svc, req.id_hash, x_ruta_token)
    return await _ejecutar(svc.reportar(req.id_hash, req.silabo_id, req.clave, req.pregunta_id, req.motivo))
