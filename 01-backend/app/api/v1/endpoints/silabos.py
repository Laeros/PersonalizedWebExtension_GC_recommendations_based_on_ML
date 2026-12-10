"""Alta de sílabos: el estudiante sube el PDF; se reutiliza la caché o se genera en segundo plano.

La cabecera opcional `X-Gemini-Key` trae la clave propia del estudiante (cuando la cuota del proyecto se agotó).
Se usa solo para la generación que se lanza en esa petición: no se guarda ni se registra.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import get_anonymizer_service
from app.services.ruta_service import NoAutorizado, RutaService
from app.services.silabo import gemini
from app.services.silabo_service import (
    GeneracionEnCurso, estado_silabo, generar_en_segundo_plano, preparar_reanudacion, recibir_pdf,
)

router = APIRouter(prefix="/silabos", tags=["silabos"])
MAX_PDF = 10 * 1024 * 1024


async def estudiante_autorizado(x_ruta_id: Optional[str] = Header(None), x_ruta_token: Optional[str] = Header(None),
                                session: AsyncSession = Depends(get_db_session)) -> str:
    """Subir y reanudar sílabos consume cuota de Gemini: solo lo hace un estudiante con su instalación vinculada."""
    try:
        if not x_ruta_id:
            raise NoAutorizado()
        await RutaService(session, get_anonymizer_service()).verificar(x_ruta_id, x_ruta_token)
    except NoAutorizado as e:
        raise HTTPException(status_code=401, detail="La sesión de la extensión no es válida. Recarga Classroom.") from e
    return x_ruta_id


def _clave(x_gemini_key: Optional[str]) -> Optional[str]:
    if not x_gemini_key:
        return None
    if not gemini.clave_con_formato_valido(x_gemini_key.strip()):
        raise HTTPException(status_code=400, detail="La clave de Gemini no tiene un formato válido.")
    return x_gemini_key.strip()


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def subir_silabo(background: BackgroundTasks, archivo: UploadFile = File(...),
                       codigo_esperado: Optional[str] = Form(None, max_length=30),
                       periodo: Optional[str] = Form(None, max_length=20),
                       x_gemini_key: Optional[str] = Header(None),
                       _: str = Depends(estudiante_autorizado),
                       session: AsyncSession = Depends(get_db_session)) -> Dict[str, Any]:
    clave = _clave(x_gemini_key)
    contenido = await archivo.read(MAX_PDF + 1)
    if len(contenido) > MAX_PDF or not contenido.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="El archivo debe ser un PDF de hasta 10 MB.")
    try:
        resultado = await recibir_pdf(session, contenido, codigo_esperado, periodo)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    if resultado.pop("generar"):
        if resultado["en_cache"]:  # el mismo sílabo había quedado en pausa: se reanuda
            await preparar_reanudacion(session, resultado["silabo_id"])
            resultado["estado"] = "generando"
        background.add_task(generar_en_segundo_plano, resultado["silabo_id"], clave)
    return resultado


@router.post("/{silabo_id}/reanudar", status_code=status.HTTP_202_ACCEPTED)
async def reanudar(silabo_id: int, background: BackgroundTasks, x_gemini_key: Optional[str] = Header(None),
                   _: str = Depends(estudiante_autorizado),
                   session: AsyncSession = Depends(get_db_session)) -> Dict[str, Any]:
    """Continúa una generación en pausa (sin cuota o con error) sin repetir lo ya generado."""
    clave = _clave(x_gemini_key)
    try:
        await preparar_reanudacion(session, silabo_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail="Sílabo no encontrado.") from e
    except GeneracionEnCurso as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    background.add_task(generar_en_segundo_plano, silabo_id, clave)
    return {"silabo_id": silabo_id, "estado": "generando", "con_clave_propia": clave is not None}


@router.get("/{silabo_id}")
async def estado(silabo_id: int, session: AsyncSession = Depends(get_db_session)) -> Dict[str, Any]:
    try:
        return await estado_silabo(session, silabo_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail="Sílabo no encontrado.") from e
