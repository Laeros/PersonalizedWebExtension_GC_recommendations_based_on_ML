"""Alta de sílabos: carga de contenido ya generado (semilla del demo) y proceso de un PDF nuevo en segundo plano.

El proceso de un PDF nuevo sigue la sección 4.1: si la identidad (institución, código, periodo, hash) ya está en
caché, el curso queda listo al instante; si no, se genera una sola vez y se guarda para todos los estudiantes.

La generación se puede reanudar: si se agota la cuota gratuita de Gemini, el sílabo queda en estado "sin_cuota"
con lo ya generado guardado, y se continúa con otra clave (por ejemplo, la propia del estudiante) sin repetir nada.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import bindparam, func, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.database import SessionLocal
from app.models.ruta import SQL_TEMAS, SQL_TIENE_PREPARACION, SQL_UNIDADES, ContenidoRuta, Silabo
from app.services.ruta_logica import clave_repaso
from app.services.ruta_service import get_malla
from app.services.silabo import gemini
from app.services.silabo.preparacion import MetadatosSilabo, SilaboPreparado, preparar

logger = logging.getLogger(__name__)
VERSION_PIPELINE = "2"
# Sílabos con una generación activa en este proceso (evita dos generaciones simultáneas del mismo sílabo).
_EN_CURSO: set[int] = set()


# Referencias a las tareas lanzadas al arrancar: asyncio solo guarda referencias débiles.
_TAREAS: set[asyncio.Task] = set()
# Render (plan gratuito) suspende el servicio tras 15 minutos sin peticiones y eso detendría la generación.
INTERVALO_DESPIERTO_S = 600
# Gemini se satura (HTTP 503) durante minutos: antes de dejar el sílabo en pausa se espera y se reintenta el elemento.
ESPERAS_SATURACION_S = (60, 180, 600)


class GeneracionEnCurso(RuntimeError):
    """Ya hay una generación activa para ese sílabo (HTTP 409)."""


async def _guardar_contenido(session: AsyncSession, silabo_id: int, clave: str, tipo: str, datos: dict) -> None:
    stmt = pg_insert(ContenidoRuta).values(silabo_id=silabo_id, clave=clave, tipo=tipo,
                                           estado=datos.get("estado", "completo"), datos=datos)
    await session.execute(stmt.on_conflict_do_update(
        index_elements=["silabo_id", "clave"], set_={"estado": stmt.excluded.estado, "datos": stmt.excluded.datos}))


async def cargar_semilla(session: AsyncSession, dir_curso: Path, institucion: str = "ulasalle.edu.pe") -> tuple[int, int]:
    """Carga un curso de demo/semilla/<curso>/ (curso.json, temas/, nivelacion/, retos/). Devuelve (id, elementos)."""
    curso = json.loads((dir_curso / "curso.json").read_text(encoding="utf-8"))
    datos = {k: curso[k] for k in ("unidades", "competencias_previas", "prerrequisitos", "lectura")}
    datos["autocorreccion"] = curso.get("autocorreccion_estructura", {})
    if curso.get("consumo_estructura"):
        datos["consumo_estructura"] = curso["consumo_estructura"]
    stmt = pg_insert(Silabo).values(institucion=institucion, codigo=curso["codigo"], periodo=curso["periodo"],
                                    hash_texto=curso["hash_texto"], nombre=curso["nombre"], tipo=curso["tipo"],
                                    estado="listo", version_pipeline=VERSION_PIPELINE, datos=datos)
    # Al recargar la semilla se conserva la preparación ya guardada (scripts/completar_preparacion.py): sin ella no se
    # puede generar el material de repaso adaptativo.
    conservar = func.jsonb_strip_nulls(func.jsonb_build_object("preparacion", Silabo.datos["preparacion"]))
    fila = await session.execute(stmt.on_conflict_do_update(
        constraint="uq_silabo_identidad",
        set_={"datos": stmt.excluded.datos.op("||")(conservar), "nombre": stmt.excluded.nombre, "estado": "listo"},
    ).returning(Silabo.id))
    silabo_id = fila.scalar_one()
    n = 0
    for carpeta, tipo in (("temas", "tema"), ("nivelacion", "nivelacion"), ("retos", "reto")):
        for archivo in sorted((dir_curso / carpeta).glob("*.json")) if (dir_curso / carpeta).exists() else []:
            await _guardar_contenido(session, silabo_id, f"{tipo}:{archivo.stem}", tipo,
                                     json.loads(archivo.read_text(encoding="utf-8")))
            n += 1
    await session.commit()
    return silabo_id, n


# --------------------------------------------------------------------------- PDF nuevo

def _prep_a_dict(prep: SilaboPreparado) -> dict:
    """Solo datos ya redactados (sin datos del docente): permiten reanudar sin volver a subir el PDF."""
    return {"texto_redactado": prep.texto_redactado, "metadatos": asdict(prep.metadatos),
            "dominio_institucional": prep.dominio_institucional, "hash_texto": prep.hash_texto,
            "tipo": prep.tipo, "puntaje_procedimental": prep.puntaje_procedimental}


def _prep_de_dict(d: dict) -> SilaboPreparado:
    return SilaboPreparado(texto_redactado=d["texto_redactado"], metadatos=MetadatosSilabo(**d["metadatos"]),
                           dominio_institucional=d["dominio_institucional"], hash_texto=d["hash_texto"],
                           tipo=d["tipo"], puntaje_procedimental=d["puntaje_procedimental"])


async def recibir_pdf(session: AsyncSession, contenido: bytes, codigo_esperado: Optional[str],
                      periodo: Optional[str]) -> dict:
    """Etapa 0 (sin IA) y consulta de la caché. Si hace falta generar, devuelve el sílabo en estado 'generando'.

    `codigo_esperado` es el código del curso de Classroom en el que el estudiante subió el PDF: si el sílabo es de
    otro curso, se rechaza en lugar de generar una ruta con el código equivocado.
    """
    prep = await run_in_threadpool(preparar, contenido)
    md = prep.metadatos
    malla = get_malla()
    if codigo_esperado and md.codigo and md.codigo != codigo_esperado:
        detectado = malla.cursos.get(md.codigo, {}).get("nombre") or md.nombre_curso or md.codigo
        esperado = malla.cursos.get(codigo_esperado, {}).get("nombre") or codigo_esperado
        raise ValueError(f"Este sílabo es de {detectado} ({md.codigo}), no de {esperado} ({codigo_esperado}).")
    codigo = md.codigo or codigo_esperado
    periodo = md.periodo or periodo
    if not codigo or not periodo:
        raise ValueError("No se detectó el código o el periodo del curso: confírmalos en el formulario.")
    institucion = prep.dominio_institucional or "desconocida"
    existente = (await session.execute(select(Silabo).where(
        Silabo.institucion == institucion, Silabo.codigo == codigo, Silabo.periodo == periodo,
        Silabo.hash_texto == prep.hash_texto))).scalars().first()
    if existente:
        return {"silabo_id": existente.id, "estado": existente.estado, "en_cache": True,
                "generar": existente.estado != "listo" and existente.id not in _EN_CURSO}
    nombre = malla.cursos[codigo]["nombre"] if codigo in malla.cursos else (md.nombre_curso or codigo)
    previos = [malla.cursos[c]["nombre"] for c in malla.prerrequisitos(codigo)] if codigo in malla.cursos else []
    silabo = Silabo(institucion=institucion, codigo=codigo, periodo=periodo, hash_texto=prep.hash_texto, nombre=nombre,
                    tipo=prep.tipo, estado="generando", version_pipeline=VERSION_PIPELINE,
                    datos={"unidades": [], "competencias_previas": md.competencias_previas, "prerrequisitos": previos,
                           "lectura": None, "preparacion": _prep_a_dict(prep),
                           "avance": {"etapa": "estructura", "listos": 0, "total": 0}})
    session.add(silabo)
    await session.commit()
    return {"silabo_id": silabo.id, "estado": "generando", "en_cache": False, "generar": True}


async def preparar_reanudacion(session: AsyncSession, silabo_id: int) -> None:
    """Valida que el sílabo se pueda reanudar y lo marca como 'generando'."""
    silabo = await session.get(Silabo, silabo_id)
    if silabo is None:
        raise LookupError("sílabo")
    if silabo_id in _EN_CURSO:
        raise GeneracionEnCurso("La generación de este sílabo ya está en curso.")
    if silabo.estado == "listo":
        raise ValueError("El sílabo ya está listo.")
    if "preparacion" not in silabo.datos:
        raise ValueError("Este sílabo no guarda su preparación: vuelve a subir el PDF.")
    silabo.estado = "generando"
    silabo.datos = {**silabo.datos, "motivo": None}
    await session.commit()


async def _actualizar(silabo_id: int, **cambios: Any) -> None:
    """Cambia el estado y mezcla claves en `datos` sin descargar el documento (se escribe con `||` en PostgreSQL)."""
    valores: dict[str, Any] = {}
    if "estado" in cambios:
        valores["estado"] = cambios.pop("estado")
    if cambios:
        valores["datos"] = Silabo.datos.op("||", return_type=JSONB)(bindparam("cambios", cambios, type_=JSONB))
    async with SessionLocal() as s:
        await s.execute(update(Silabo).where(Silabo.id == silabo_id).values(**valores))
        await s.commit()


async def _ya_generados(silabo_id: int) -> set[str]:
    async with SessionLocal() as s:
        return set((await s.execute(select(ContenidoRuta.clave).where(ContenidoRuta.silabo_id == silabo_id))).scalars())


async def _con_espera(silabo_id: int, llamada):
    """Reintenta un paso de la generación si Gemini está saturado. La cuota agotada o la clave rechazada no se reintentan."""
    for espera in (*ESPERAS_SATURACION_S, None):
        try:
            return await llamada()
        except (gemini.CuotaAgotada, gemini.ClaveInvalida):
            raise
        except gemini.ErrorGemini as e:
            if espera is None:
                raise
            logger.warning("Sílabo %s: Gemini no respondió (%s); se reintenta en %s s.", silabo_id, e, espera)
            await asyncio.sleep(espera)


async def generar_en_segundo_plano(silabo_id: int, clave_gemini: Optional[str] = None) -> None:
    """Etapas 1 a 6 con Gemini, reanudables. Corre en el proceso del servidor; tarda varios minutos por sílabo.

    `clave_gemini` es la clave propia del estudiante: se usa solo en esta ejecución y no se guarda.
    """
    from app.services.silabo.contenido import contenido_nivelacion, contenido_tema, reto_unidad
    from app.services.silabo.generacion import generar_estructura

    if silabo_id in _EN_CURSO:
        return
    _EN_CURSO.add(silabo_id)
    try:
        async with SessionLocal() as s:
            silabo = await s.get(Silabo, silabo_id)
            datos = dict(silabo.datos)
        prep = _prep_de_dict(datos["preparacion"])

        def ia(consumo, funcion, *args):
            return run_in_threadpool(gemini.con_clave, clave_gemini, gemini.medir, consumo, funcion, *args)

        unidades = datos.get("unidades") or []
        if not unidades:  # etapas 1, 2 y 5 sobre la estructura (solo si no se generó antes)
            consumo = gemini.Consumo()
            estructura, registro = await _con_espera(silabo_id, lambda: ia(consumo, generar_estructura, prep))
            unidades = estructura["unidades"]
            await _actualizar(silabo_id, unidades=unidades, autocorreccion=registro.__dict__,
                              consumo_estructura=consumo.a_dict())

        temas = [t for u in unidades for t in u["temas"]]
        niveles = [(f"n{i + 1}", f"Repaso de {p}", "curso_prerrequisito") for i, p in enumerate(datos.get("prerrequisitos", []))]
        niveles += [(f"n{len(niveles) + i + 1}", c, "competencia_previa") for i, c in enumerate(datos.get("competencias_previas", []))]
        pendientes = ([(f"tema:{t['id']}", "tema", (contenido_tema, prep, t)) for t in temas]
                      + [(f"nivelacion:{n}", "nivelacion", (contenido_nivelacion, prep, n, titulo, origen))
                         for n, titulo, origen in niveles]
                      + [(f"reto:{u['numero']}", "reto", (reto_unidad, prep, u)) for u in unidades])
        hechos = await _ya_generados(silabo_id)
        total = len(pendientes)
        listos = sum(1 for clave, _, _ in pendientes if clave in hechos)
        await _actualizar(silabo_id, avance={"etapa": "contenido", "listos": listos, "total": total})
        for clave, tipo, (funcion, *args) in pendientes:
            if clave in hechos:
                continue
            consumo = gemini.Consumo()
            resultado = await _con_espera(silabo_id, lambda: ia(consumo, funcion, *args))
            resultado["consumo"] = consumo.a_dict()
            async with SessionLocal() as s:
                await _guardar_contenido(s, silabo_id, clave, tipo, resultado)
                await s.commit()
            listos += 1
            await _actualizar(silabo_id, avance={"etapa": "contenido", "listos": listos, "total": total})
        await _actualizar(silabo_id, estado="listo", motivo=None)
    except gemini.CuotaAgotada:
        logger.warning("Sílabo %s en pausa: se agotó la cuota de Gemini.", silabo_id)
        await _actualizar(silabo_id, estado="sin_cuota", motivo="cuota")
    except gemini.ClaveInvalida:
        logger.warning("Sílabo %s en pausa: Google rechazó la clave de Gemini.", silabo_id)
        await _actualizar(silabo_id, estado="sin_cuota", motivo="clave_invalida")
    except Exception:
        logger.exception("Falló la generación del sílabo %s.", silabo_id)
        await _actualizar(silabo_id, estado="error", motivo="error")
    finally:
        _EN_CURSO.discard(silabo_id)


async def reanudar_pendientes() -> list[int]:
    """Al arrancar el servidor, retoma los sílabos que quedaron en 'generando'.

    La generación corre dentro del proceso: un reinicio (despliegue, suspensión del plan gratuito) la corta y el
    sílabo quedaría en 'generando' para siempre. Se retoma con las claves del proyecto desde lo ya guardado.
    """
    async with SessionLocal() as s:
        ids = list((await s.execute(select(Silabo.id).where(Silabo.estado == "generando"))).scalars())
    for silabo_id in ids:
        logger.info("Se retoma la generación del sílabo %s tras el reinicio.", silabo_id)
        _lanzar(silabo_id)
    return ids


def _lanzar(silabo_id: int) -> None:
    tarea = asyncio.create_task(generar_en_segundo_plano(silabo_id))
    _TAREAS.add(tarea)
    tarea.add_done_callback(_TAREAS.discard)


async def mantener_despierto(url_publica: Optional[str] = None, intervalo: float = INTERVALO_DESPIERTO_S) -> None:
    """Mientras haya una generación activa, se pide /vivo a la URL pública para que Render no suspenda el servicio.

    Render define RENDER_EXTERNAL_URL; fuera de Render no hace nada. Una petición fallida no detiene el ciclo.
    """
    import httpx

    url = url_publica or os.environ.get("RENDER_EXTERNAL_URL")
    if not url:
        return
    async with httpx.AsyncClient(timeout=30) as cliente:
        while True:
            await asyncio.sleep(intervalo)
            if _EN_CURSO or _REPASOS_EN_CURSO:
                try:
                    await cliente.get(f"{url.rstrip('/')}/vivo")
                except httpx.HTTPError:
                    logger.warning("No se pudo mantener despierto el servicio.")


# --------------------------------------------------------------------------- repaso adaptativo

# Material de repaso en generación en este proceso, por (sílabo, clave): evita pedir dos veces lo mismo a Gemini.
_REPASOS_EN_CURSO: set[tuple[int, str]] = set()
# Si un repaso falló (sin cuota, Gemini caído), no se vuelve a intentar hasta pasado este tiempo.
ESPERA_TRAS_FALLO_S = 1800
_REPASOS_FALLIDOS: dict[tuple[int, str], float] = {}


def asegurar_repasos(silabo_id: int, tema_id: str, conceptos: list[str]) -> list[str]:
    """Lanza en segundo plano el material de repaso de los conceptos que aún no lo tienen. Devuelve las claves lanzadas.

    Se usa solo con las claves del proyecto. Si no hay cuota o el sílabo no guarda su preparación, el repaso funciona
    igual con el material del propio tema (sin IA).
    """
    import time

    lanzadas = []
    for concepto in conceptos:
        clave = clave_repaso(tema_id, concepto)
        if (silabo_id, clave) in _REPASOS_EN_CURSO:
            continue
        if time.monotonic() - _REPASOS_FALLIDOS.get((silabo_id, clave), -ESPERA_TRAS_FALLO_S) < ESPERA_TRAS_FALLO_S:
            continue
        _REPASOS_EN_CURSO.add((silabo_id, clave))
        tarea = asyncio.create_task(_generar_repaso(silabo_id, tema_id, concepto, clave))
        _TAREAS.add(tarea)
        tarea.add_done_callback(_TAREAS.discard)
        lanzadas.append(clave)
    return lanzadas


def _ahora() -> float:
    import time

    return time.monotonic()


def repaso_en_curso(silabo_id: int, clave: str) -> bool:
    return (silabo_id, clave) in _REPASOS_EN_CURSO


async def _generar_repaso(silabo_id: int, tema_id: str, concepto: str, clave: str) -> None:
    from app.services.silabo.contenido import repaso_concepto

    try:
        async with SessionLocal() as s:
            if await s.get(ContenidoRuta, (silabo_id, clave)) is not None:
                return
            silabo = await s.get(Silabo, silabo_id)
            datos = dict(silabo.datos) if silabo else {}
        tema = next((t for u in datos.get("unidades", []) for t in u["temas"] if t["id"] == tema_id), None)
        if "preparacion" not in datos or tema is None:
            # Sílabo de una semilla sin preparación: el repaso usa el material del tema y no se reintenta enseguida.
            _REPASOS_FALLIDOS[(silabo_id, clave)] = _ahora()
            return
        prep = _prep_de_dict(datos["preparacion"])
        huella = clave.rsplit(":", 1)[1]
        consumo = gemini.Consumo()
        resultado = await _con_espera(
            silabo_id, lambda: run_in_threadpool(gemini.medir, consumo, repaso_concepto, prep, tema, concepto, huella))
        resultado["consumo"] = consumo.a_dict()
        async with SessionLocal() as s:
            await _guardar_contenido(s, silabo_id, clave, "repaso", resultado)
            await s.commit()
        logger.info("Repaso generado: sílabo %s, %s (%s).", silabo_id, clave, resultado["estado"])
    except (gemini.CuotaAgotada, gemini.ClaveInvalida):
        logger.warning("Sin cuota para el repaso %s del sílabo %s: se usa el material del tema.", clave, silabo_id)
        _REPASOS_FALLIDOS[(silabo_id, clave)] = _ahora()
    except Exception:
        logger.exception("Falló el repaso %s del sílabo %s.", clave, silabo_id)
        _REPASOS_FALLIDOS[(silabo_id, clave)] = _ahora()
    finally:
        _REPASOS_EN_CURSO.discard((silabo_id, clave))


async def estado_silabo(session: AsyncSession, silabo_id: int) -> dict:
    """Estado de la generación. El panel lo consulta cada pocos segundos: solo se leen los campos que muestra."""
    fila = (await session.execute(select(
        Silabo.id, Silabo.nombre, Silabo.codigo, Silabo.periodo, Silabo.estado,
        Silabo.datos["motivo"].astext.label("motivo"), Silabo.datos["avance"].label("avance"),
        SQL_TIENE_PREPARACION.label("tiene_preparacion"), SQL_TEMAS.label("temas"), SQL_UNIDADES.label("unidades"),
    ).where(Silabo.id == silabo_id))).mappings().first()
    if fila is None:
        raise LookupError("sílabo")
    if fila["estado"] == "generando" and silabo_id not in _EN_CURSO and fila["tiene_preparacion"]:
        # Figura en curso pero ningún proceso lo está generando (el proceso se cortó): se retoma desde lo guardado.
        logger.info("Se retoma la generación huérfana del sílabo %s.", silabo_id)
        _lanzar(silabo_id)
    return {"silabo_id": fila["id"], "nombre": fila["nombre"], "codigo": fila["codigo"], "periodo": fila["periodo"],
            "estado": fila["estado"], "motivo": fila["motivo"], "avance": fila["avance"],
            "temas": fila["temas"], "unidades": fila["unidades"]}
