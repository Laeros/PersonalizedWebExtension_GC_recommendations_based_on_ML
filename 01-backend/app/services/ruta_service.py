"""Servicio de la ruta por temas: registro de cursos, ruta, contenido, respuestas, cierre de tema y reportes."""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.google_auth import LoginInvalido, correo_verificado
from app.core.security import AnonymizerService
from app.models.ruta import (
    SQL_DATOS_LIGEROS, SQL_TEMAS, SQL_TIENE_PREPARACION, SQL_UNIDADES, ContenidoRuta, CursoEstudiante, DominioConcepto,
    Participante, ProgresoTema, ReportePregunta, RespuestaSUS, ResultadoQuiz, SesionExtension, Silabo,
)
from app.models.telemetry import TelemetriaLog
from app.models.user import UsuarioAnonimizado
from app.services import ruta_logica as L
from app.services.silabo.malla import Malla

logger = logging.getLogger(__name__)

RUTA_MALLA = Path(__file__).resolve().parents[3] / "00-especificaciones" / "Malla" / "malla-ingenieria-software-plan21.json"
PASOS = ("aprender", "comprobar", "practicar")


@dataclass
class SilaboLigero:
    """Un sílabo sin el texto de su preparación ni el registro de la generación (lo que la ruta no necesita)."""
    id: int
    codigo: str
    nombre: str
    periodo: str
    tipo: str
    estado: str
    datos: dict
    tiene_preparacion: bool


@dataclass
class ResumenContenido:
    """Lo que la ruta muestra de un elemento generado, sin sus preguntas ni su explicación."""
    clave: str
    tipo: str
    estado: str
    titulo: str
    origen: str


class NoEncontrado(LookupError):
    """Sílabo, tema o pregunta inexistente (HTTP 404)."""


class NoAutorizado(PermissionError):
    """Falta el token de sesión o no corresponde al estudiante (HTTP 401)."""


class SinConsentimiento(PermissionError):
    """Primer uso sin consentimiento informado (HTTP 403)."""


class LoginRequerido(PermissionError):
    """Hay que iniciar sesión con Google para abrir una sesión nueva en este navegador (HTTP 401)."""


# Versiones del consentimiento informado aceptadas (el texto está en la extensión: PantallaConsentimiento.tsx).
CONSENTIMIENTOS_VALIDOS = {"piloto-v1"}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@lru_cache
def get_malla() -> Malla:
    return Malla.cargar(RUTA_MALLA)


def _riesgo_rf(perfil: Optional[dict], eventos: list[tuple[str, dict]]) -> Optional[bool]:
    """Inferencia del Random Forest con la telemetría del estudiante (entrenado con datos sintéticos)."""
    try:
        from app.services.risk_classifier_service import features_from_activity, get_risk_classifier
        return get_risk_classifier().predict(features_from_activity(perfil, eventos)).at_risk
    except Exception:  # el repaso se decide igual sin el modelo
        logger.warning("No se pudo consultar el clasificador de riesgo.")
        return None


class RutaService:
    def __init__(self, session: AsyncSession, anonymizer: AnonymizerService) -> None:
        self.s = session
        self.anon = anonymizer

    # ------------------------------------------------------------------ identidad y cursos

    async def sesion(self, raw_user_id: Optional[str], token: Optional[str], id_token: Optional[str],
                     nonce: Optional[str], consentimiento: Optional[str]) -> tuple[str, str]:
        """Abre (o reanuda) la sesión de la extensión. Devuelve (id_hash, token).

        1. Si el navegador trae un token de sesión válido, se reanuda sin volver a pedir el inicio de sesión.
        2. Si no, el estudiante se identifica con Google (id_token verificado). Sin GOOGLE_CLIENT_ID (solo fuera de
           producción) se acepta el correo que lee la extensión, para el demo con la maqueta de Classroom.
        3. El primer uso exige el consentimiento informado. Cada computadora obtiene su propia sesión, así que el
           avance acompaña al estudiante en cualquier equipo donde inicie sesión.
        """
        if token:
            fila = await self.s.get(SesionExtension, _hash_token(token))
            if fila is not None:
                return fila.id_hash, token

        if settings.GOOGLE_CLIENT_ID:
            if not id_token:
                raise LoginRequerido()
            correo, origen = correo_verificado(id_token, nonce), "google"
            if raw_user_id and raw_user_id.strip().lower() != correo:
                raise LoginInvalido("Inicia sesión con la misma cuenta de Google que tienes abierta en Classroom.")
        elif settings.ENVIRONMENT == "production":
            raise LoginRequerido()  # en producción nunca se acepta un correo sin verificar
        else:
            if not raw_user_id:
                raise ValueError("Falta el correo de la cuenta.")
            correo, origen = raw_user_id, "demo"

        id_hash = self.anon.hash_user_id(correo)
        if await self.s.get(Participante, id_hash) is None:
            if consentimiento not in CONSENTIMIENTOS_VALIDOS:
                raise SinConsentimiento()
            await self.s.execute(pg_insert(UsuarioAnonimizado).values(id_hash=id_hash).on_conflict_do_nothing())
            await self.s.execute(pg_insert(Participante).values(id_hash=id_hash, consentimiento_version=consentimiento)
                                 .on_conflict_do_nothing())
        nuevo = secrets.token_urlsafe(32)
        self.s.add(SesionExtension(token_hash=_hash_token(nuevo), id_hash=id_hash, origen=origen))
        await self.s.commit()
        return id_hash, nuevo

    async def verificar(self, id_hash: str, token: Optional[str]) -> None:
        """Cada petición de la ruta debe traer un token de sesión de ese mismo estudiante."""
        fila = await self.s.get(SesionExtension, _hash_token(token)) if token else None
        if fila is None or not hmac.compare_digest(fila.id_hash, id_hash):
            raise NoAutorizado()

    async def cerrar_sesion(self, token: Optional[str]) -> None:
        if token:
            await self.s.execute(delete(SesionExtension).where(SesionExtension.token_hash == _hash_token(token)))
            await self.s.commit()

    async def retirarse(self, id_hash: str) -> None:
        """Retiro voluntario del estudio: borra en cascada telemetría, cursos, progreso, respuestas y encuestas."""
        await self.s.execute(delete(UsuarioAnonimizado).where(UsuarioAnonimizado.id_hash == id_hash))
        await self.s.commit()

    async def guardar_sus(self, id_hash: str, respuestas: list[int]) -> dict:
        from uat.sus_scoring import sus_score

        puntaje = sus_score(respuestas)
        self.s.add(RespuestaSUS(id_hash=id_hash, respuestas={"items": list(respuestas)}, puntaje=puntaje))
        await self.s.commit()
        return {"puntaje": puntaje}

    async def sus_respondida(self, id_hash: str) -> bool:
        n = (await self.s.execute(select(func.count()).select_from(RespuestaSUS)
                                  .where(RespuestaSUS.id_hash == id_hash))).scalar_one()
        return n > 0

    async def _silabo(self, silabo_id: int) -> SilaboLigero:
        fila = (await self.s.execute(select(
            Silabo.id, Silabo.codigo, Silabo.nombre, Silabo.periodo, Silabo.tipo, Silabo.estado,
            SQL_DATOS_LIGEROS.label("datos"), SQL_TIENE_PREPARACION.label("tiene_preparacion"),
        ).where(Silabo.id == silabo_id))).mappings().first()
        if fila is None:
            raise NoEncontrado("sílabo")
        return SilaboLigero(**fila)

    async def emparejar(self, nombres: list[str]) -> list[dict]:
        """Empareja los nombres de las tarjetas de Classroom con la malla y con los sílabos en caché."""
        malla = get_malla()
        salida = []
        for nombre in nombres:
            m = malla.emparejar(nombre)
            silabo = None
            if m:
                fila = (await self.s.execute(
                    select(Silabo.id, Silabo.periodo, Silabo.estado, Silabo.tipo, SQL_TEMAS.label("temas"),
                           SQL_UNIDADES.label("unidades"))
                    .where(Silabo.codigo == m.codigo).order_by(Silabo.periodo.desc(), Silabo.id.desc())
                )).mappings().first()
                if fila:
                    silabo = dict(fila)
            salida.append({"nombre_classroom": nombre, "codigo": m.codigo if m else None,
                           "nombre_malla": m.nombre if m else None, "silabo": silabo})
        return salida

    async def registrar(self, id_hash: str, silabo_id: int, curso_classroom: Optional[str],
                        fecha_inicio: Optional[date]) -> None:
        await self._silabo(silabo_id)
        await self.s.execute(pg_insert(UsuarioAnonimizado).values(id_hash=id_hash).on_conflict_do_nothing())
        stmt = pg_insert(CursoEstudiante).values(id_hash=id_hash, silabo_id=silabo_id, curso_classroom=curso_classroom,
                                                 fecha_inicio=fecha_inicio, nivelacion={})
        await self.s.execute(stmt.on_conflict_do_update(
            index_elements=["id_hash", "silabo_id"],
            set_={"curso_classroom": stmt.excluded.curso_classroom, "fecha_inicio": stmt.excluded.fecha_inicio}))
        await self.s.commit()

    async def _curso(self, id_hash: str, silabo_id: int) -> CursoEstudiante:
        curso = await self.s.get(CursoEstudiante, (id_hash, silabo_id))
        if curso is None:
            raise NoEncontrado("curso no registrado")
        return curso

    async def guardar_nivelacion(self, id_hash: str, silabo_id: int, elecciones: dict[str, str]) -> None:
        curso = await self._curso(id_hash, silabo_id)
        curso.nivelacion = dict(elecciones)
        await self.s.commit()

    async def _progreso(self, id_hash: str, silabo_id: int) -> dict[str, ProgresoTema]:
        filas = (await self.s.execute(select(ProgresoTema).where(
            ProgresoTema.id_hash == id_hash, ProgresoTema.silabo_id == silabo_id))).scalars().all()
        return {f.clave: f for f in filas}

    async def mis_cursos(self, id_hash: str) -> list[dict]:
        filas = (await self.s.execute(
            select(CursoEstudiante.curso_classroom, Silabo.id, Silabo.codigo, Silabo.nombre, Silabo.periodo,
                   SQL_TEMAS.label("temas"))
            .join(Silabo, Silabo.id == CursoEstudiante.silabo_id).where(CursoEstudiante.id_hash == id_hash))).all()
        salida = []
        for curso_classroom, silabo_id, codigo, nombre, periodo, total in filas:
            progreso = await self._progreso(id_hash, silabo_id)
            hechos = sum(1 for k, p in progreso.items() if k.startswith("tema:") and p.estado in L.HECHO)
            salida.append({"silabo_id": silabo_id, "codigo": codigo, "nombre": nombre,
                           "periodo": periodo, "curso_classroom": curso_classroom,
                           "temas": total, "hechos": hechos})
        return salida

    # ------------------------------------------------------------------ ruta y contenido

    async def _contenidos(self, silabo_id: int, claves: set[str]) -> dict[str, ContenidoRuta]:
        """Elementos completos (con preguntas), solo los pedidos: un sílabo entero pesa unos 250 KB."""
        if not claves:
            return {}
        filas = (await self.s.execute(select(ContenidoRuta).where(
            ContenidoRuta.silabo_id == silabo_id, ContenidoRuta.clave.in_(claves)))).scalars().all()
        return {f.clave: f for f in filas}

    async def _resumen_contenidos(self, silabo_id: int) -> dict[str, ResumenContenido]:
        filas = (await self.s.execute(select(
            ContenidoRuta.clave, ContenidoRuta.tipo, ContenidoRuta.estado,
            func.coalesce(ContenidoRuta.datos["titulo"].astext, "").label("titulo"),
            func.coalesce(ContenidoRuta.datos["origen"].astext, "").label("origen"),
        ).where(ContenidoRuta.silabo_id == silabo_id))).mappings().all()
        return {f["clave"]: ResumenContenido(**f) for f in filas}

    async def ruta(self, id_hash: str, silabo_id: int, hoy: Optional[date] = None) -> dict:
        silabo = await self._silabo(silabo_id)
        curso = await self._curso(id_hash, silabo_id)
        progreso = await self._progreso(id_hash, silabo_id)
        contenidos = await self._resumen_contenidos(silabo_id)
        unidades = silabo.datos["unidades"]
        estados = L.estados_temas(unidades, {k: p.estado for k, p in progreso.items()})
        semana = L.semana_actual(curso.fecha_inicio, hoy or date.today())
        siguiente = L.siguiente_tema(unidades, estados)
        temas_salida = []
        for u in unidades:
            lista = []
            for t in u["temas"]:
                c = contenidos.get(f"tema:{t['id']}")
                inicio = L.primera_semana(t.get("semana", ""))
                lista.append({
                    "id": t["id"], "nombre": t["nombre"], "estado": estados[t["id"]],
                    "nivel_esperado": t["nivel_esperado"], "semana": t.get("semana", ""),
                    "visto_en_clase": bool(semana and inicio and inicio < semana),
                    "contenido": c.estado if c else "en_generacion",
                    "nivel_alcanzado": progreso[f"tema:{t['id']}"].nivel_alcanzado if f"tema:{t['id']}" in progreso else None,
                })
            temas_salida.append({"numero": u["numero"], "nombre": u["nombre"], "semanas": u.get("semanas", ""),
                                 "temas": lista,
                                 "reto": (contenidos[f"reto:{u['numero']}"].estado if f"reto:{u['numero']}" in contenidos
                                          else "en_generacion"),
                                 "reto_disponible": all(estados[t["id"]] in ("completado", "saltado") for t in u["temas"])})
        nivelacion = []
        for clave, c in sorted(contenidos.items()):
            if c.tipo != "nivelacion":
                continue
            nid = clave.split(":", 1)[1]
            p = progreso.get(clave)
            nivelacion.append({"id": nid, "titulo": c.titulo, "origen": c.origen,
                               "eleccion": curso.nivelacion.get(nid, "claro"),
                               "estado": p.estado if p else "pendiente"})
        hechos = sum(1 for e in estados.values() if e in ("completado", "saltado"))
        paso = progreso[f"tema:{siguiente['id']}"].paso if siguiente and f"tema:{siguiente['id']}" in progreso else "aprender"
        return {
            "silabo": {"id": silabo.id, "nombre": silabo.nombre, "codigo": silabo.codigo, "periodo": silabo.periodo,
                       "tipo": silabo.tipo, "prerrequisitos": silabo.datos.get("prerrequisitos", []),
                       "competencias_previas": silabo.datos.get("competencias_previas", [])},
            "semana_actual": semana, "total": len(estados), "hechos": hechos,
            "siguiente": {"id": siguiente["id"], "nombre": siguiente["nombre"], "paso": paso} if siguiente else None,
            "unidades": temas_salida, "nivelacion": nivelacion,
            "repasos": await self.repasos_pendientes(id_hash, silabo_id, silabo, hoy or date.today()),
        }

    async def contenido(self, id_hash: str, silabo_id: int, clave: str) -> dict:
        silabo = await self._silabo(silabo_id)
        c = await self.s.get(ContenidoRuta, (silabo_id, clave))
        if c is None:
            raise NoEncontrado("contenido")
        retiradas = set(await self._retiradas(silabo_id, clave))
        p = (await self._progreso(id_hash, silabo_id)).get(clave)
        base = {"clave": clave, "tipo": c.tipo, "estado": c.estado, "paso": p.paso if p else "aprender",
                "progreso": p.estado if p else None}
        if c.tipo == "reto":
            return {**base, "caso": c.datos["caso"],
                    "preguntas": [L.pregunta_publica(q) for q in c.datos["preguntas"] if q["id"] not in retiradas]}
        tema = None
        apoyo_previo: list[dict] = []
        if c.tipo == "tema":
            tid = clave.split(":", 1)[1]
            tema = next((t for t in L.temas_en_orden(silabo.datos["unidades"]) if t["id"] == tid), None)
            # Si un tema prerrequisito dejó conceptos por reforzar, se sugiere repasarlos antes (sin bloquear).
            if tema and tema.get("prerrequisitos"):
                nombres = {t["id"]: t["nombre"] for t in L.temas_en_orden(silabo.datos["unidades"])}
                hoy = date.today()
                for (clave_p, concepto), d in (await self._dominio(id_hash, silabo_id)).items():
                    pid = clave_p.split(":", 1)[1]
                    if clave_p.startswith("tema:") and pid in tema["prerrequisitos"] and L.motivo_repaso(d, hoy) == "reforzar":
                        apoyo_previo.append({"tema_id": pid, "nombre": nombres.get(pid, pid), "concepto": concepto})
        return {
            **base,
            "apoyo_previo": apoyo_previo[:3],
            "nombre": tema["nombre"] if tema else c.datos.get("titulo", ""),
            "unidad": tema["unidad"] if tema else None,
            "cita": tema["cita"] if tema else None,
            "nivel_esperado": tema["nivel_esperado"] if tema else "Aplicar",
            "lectura": silabo.datos.get("lectura") if tema else None,
            "explicacion": c.datos.get("explicacion", ""), "ejemplo": c.datos.get("ejemplo", ""),
            "comprobar": [L.pregunta_publica(q) for q in c.datos.get("comprobar", []) if q["id"] not in retiradas],
            "practicar": [L.pregunta_publica(q, con_pistas=True) for q in c.datos.get("practicar", [])
                          if q["id"] not in retiradas],
        }

    async def avanzar(self, id_hash: str, silabo_id: int, clave: str, paso: str) -> None:
        if paso not in PASOS:
            raise ValueError("paso inválido")
        await self._curso(id_hash, silabo_id)
        stmt = pg_insert(ProgresoTema).values(id_hash=id_hash, silabo_id=silabo_id, clave=clave, estado="en_curso", paso=paso)
        await self.s.execute(stmt.on_conflict_do_update(
            index_elements=["id_hash", "silabo_id", "clave"],
            set_={"paso": paso, "estado": func.coalesce(
                func.nullif(ProgresoTema.estado, "en_curso"), "en_curso")}))  # no deshace un tema ya cerrado
        await self.s.commit()

    # ------------------------------------------------------------------ respuestas, cierre y reportes

    async def _pregunta(self, silabo_id: int, clave: str, pregunta_id: str, tipo: str) -> dict:
        c = await self.s.get(ContenidoRuta, (silabo_id, clave))
        if c is None:
            raise NoEncontrado("contenido")
        q = next((q for q in L.preguntas_de(c.datos, tipo) if q["id"] == pregunta_id), None)
        if q is None:
            raise NoEncontrado("pregunta")
        if c.tipo == "repaso":  # todas las preguntas del material de repaso evalúan su concepto
            q = {**q, "concepto": c.datos["concepto"]}
        return q

    async def responder(self, id_hash: str, silabo_id: int, clave: str, pregunta_id: str, tipo: str, elegida: int,
                        pistas_usadas: int = 0, tiempo_ms: Optional[int] = None) -> dict:
        await self._curso(id_hash, silabo_id)
        q = await self._pregunta(silabo_id, clave, pregunta_id, tipo)
        if not 0 <= elegida < len(q["opciones"]):
            raise ValueError("opción inválida")
        previos = (await self.s.execute(select(func.count()).select_from(ResultadoQuiz).where(
            ResultadoQuiz.id_hash == id_hash, ResultadoQuiz.silabo_id == silabo_id,
            ResultadoQuiz.pregunta_id == pregunta_id, ResultadoQuiz.tipo == tipo))).scalar_one()
        correcta = elegida == q["correcta"]
        self.s.add(ResultadoQuiz(id_hash=id_hash, silabo_id=silabo_id, clave=clave, pregunta_id=pregunta_id, tipo=tipo,
                                 elegida=elegida, correcta=correcta, intento=previos + 1, pistas_usadas=pistas_usadas,
                                 tiempo_ms=tiempo_ms))
        # Modelo del estudiante por concepto: cada respuesta actualiza el concepto que evalúa la pregunta.
        clave_dominio = L.clave_de_dominio(clave)
        previo = (await self._dominio(id_hash, silabo_id, clave_dominio)).get(q["concepto"][:200])
        await self._guardar_dominio(id_hash, silabo_id, clave_dominio, q["concepto"],
                                    L.actualizar_dominio(previo, correcta, date.today()))
        await self.s.commit()
        return {"correcta": correcta, "indice_correcto": q["correcta"],
                "explicacion_elegida": q["explicaciones"][elegida],
                "explicacion_correcta": q["explicaciones"][q["correcta"]]}

    async def cerrar(self, id_hash: str, silabo_id: int, clave: str, tipo: str) -> dict:
        """Cierre de tema (o prueba de suficiencia, nivelación o reto): nivel alcanzado frente al esperado."""
        silabo = await self._silabo(silabo_id)
        await self._curso(id_hash, silabo_id)
        c = await self.s.get(ContenidoRuta, (silabo_id, clave))
        if c is None:
            raise NoEncontrado("contenido")
        preguntas = L.preguntas_de(c.datos, tipo)
        filas = (await self.s.execute(select(ResultadoQuiz).where(
            ResultadoQuiz.id_hash == id_hash, ResultadoQuiz.silabo_id == silabo_id, ResultadoQuiz.clave == clave,
            ResultadoQuiz.tipo == tipo).order_by(ResultadoQuiz.id))).scalars().all()
        if tipo == "suficiencia":  # para saltar un tema vale solo el primer intento de cada pregunta
            ultima: dict = {}
            for f in filas:
                ultima.setdefault(f.pregunta_id, f)
        else:  # en los demás casos, la última respuesta de cada pregunta
            ultima = {f.pregunta_id: f for f in filas}
        aciertos = {pid: f.correcta for pid, f in ultima.items()}
        respondidas = [q for q in preguntas if q["id"] in aciertos]
        if not respondidas:
            raise ValueError("Responde al menos una pregunta antes de cerrar.")
        n_ok = sum(1 for q in respondidas if aciertos[q["id"]])
        tema = None
        if c.tipo == "tema":
            tid = clave.split(":", 1)[1]
            tema = next(t for t in L.temas_en_orden(silabo.datos["unidades"]) if t["id"] == tid)
        esperado = tema["nivel_esperado"] if tema else "Aplicar"
        alcanzado = L.nivel_alcanzado(n_ok, len(respondidas), esperado)
        domina, reforzar = L.conceptos(preguntas, aciertos)
        fraccion = n_ok / len(respondidas) if respondidas else 0.0

        if tipo == "suficiencia":
            estado = "saltado_por_suficiencia" if L.alcanza(alcanzado, esperado) else "en_curso"
        else:
            estado = "completado"
        repaso = None
        if tipo in ("comprobar", "reto", "nivelacion") and reforzar:
            pistas = sum(f.pistas_usadas for f in filas)
            fallidas = sum(1 for f in filas if not f.correcta)
            perfil = (await self.s.get(UsuarioAnonimizado, id_hash)).perfil_coldstart
            eventos = [(e.tipo_evento, e.payload_json) for e in (await self.s.execute(
                select(TelemetriaLog).where(TelemetriaLog.id_hash == id_hash)
                .order_by(TelemetriaLog.id_log.desc()).limit(500))).scalars().all()]
            repaso = L.decidir_repaso(fraccion, pistas, fallidas, _riesgo_rf(perfil, eventos))

        stmt = pg_insert(ProgresoTema).values(id_hash=id_hash, silabo_id=silabo_id, clave=clave, estado=estado,
                                              paso="practicar", nivel_alcanzado=alcanzado,
                                              repaso_recomendado=repaso == "principal")
        await self.s.execute(stmt.on_conflict_do_update(
            index_elements=["id_hash", "silabo_id", "clave"],
            set_={"estado": stmt.excluded.estado, "nivel_alcanzado": stmt.excluded.nivel_alcanzado,
                  "repaso_recomendado": stmt.excluded.repaso_recomendado}))
        await self.s.commit()

        siguiente = None
        if c.tipo == "tema":
            progreso = {k: p.estado for k, p in (await self._progreso(id_hash, silabo_id)).items()}
            estados = L.estados_temas(silabo.datos["unidades"], progreso)
            s = L.siguiente_tema(silabo.datos["unidades"], estados)
            siguiente = {"id": s["id"], "nombre": s["nombre"]} if s else None
            depende = bool(s and tema["id"] in s.get("prerrequisitos", []))
        else:
            depende = False
        return {"nivel_esperado": esperado, "nivel_alcanzado": alcanzado, "aciertos": n_ok, "total": len(respondidas),
                "domina": domina, "reforzar": reforzar, "repaso": repaso, "estado": estado,
                "siguiente": siguiente, "siguiente_depende": depende}

    async def _retiradas(self, silabo_id: int, clave: str) -> list[str]:
        filas = (await self.s.execute(select(ReportePregunta.pregunta_id, func.count()).where(
            ReportePregunta.silabo_id == silabo_id, ReportePregunta.clave == clave)
            .group_by(ReportePregunta.pregunta_id))).all()
        return [pid for pid, n in filas if n >= L.REPORTES_PARA_RETIRAR]

    async def reportar(self, id_hash: str, silabo_id: int, clave: str, pregunta_id: str, motivo: str) -> dict:
        await self._curso(id_hash, silabo_id)
        await self.s.execute(pg_insert(ReportePregunta).values(
            id_hash=id_hash, silabo_id=silabo_id, clave=clave, pregunta_id=pregunta_id, motivo=motivo[:500])
            .on_conflict_do_nothing())
        await self.s.commit()
        return {"retirada": pregunta_id in await self._retiradas(silabo_id, clave)}

    # ------------------------------------------------------------------ aprendizaje adaptativo

    async def _dominio(self, id_hash: str, silabo_id: int, clave: Optional[str] = None) -> dict:
        """Conceptos del estudiante en un sílabo (o en un tema), como diccionarios {concepto: estado}."""
        consulta = select(DominioConcepto).where(DominioConcepto.id_hash == id_hash,
                                                 DominioConcepto.silabo_id == silabo_id)
        if clave:
            consulta = consulta.where(DominioConcepto.clave == clave)
        filas = (await self.s.execute(consulta)).scalars().all()
        campos = ("aciertos", "fallos", "racha", "estado", "repasos", "proximo_repaso")
        if clave:
            return {f.concepto: {k: getattr(f, k) for k in campos} for f in filas}
        return {(f.clave, f.concepto): {k: getattr(f, k) for k in campos} for f in filas}

    async def _guardar_dominio(self, id_hash: str, silabo_id: int, clave: str, concepto: str, d: dict) -> None:
        valores = {k: d[k] for k in ("aciertos", "fallos", "racha", "estado", "repasos", "proximo_repaso")}
        stmt = pg_insert(DominioConcepto).values(id_hash=id_hash, silabo_id=silabo_id, clave=clave,
                                                 concepto=concepto[:200], **valores)
        await self.s.execute(stmt.on_conflict_do_update(
            index_elements=["id_hash", "silabo_id", "clave", "concepto"], set_=valores))

    async def repasos_pendientes(self, id_hash: str, silabo_id: int, silabo: SilaboLigero, hoy: date) -> list[dict]:
        """Temas con conceptos por reforzar o con un repaso espaciado que ya toca, para «Para repasar» en la ruta."""
        nombres = {f"tema:{t['id']}": t["nombre"] for t in L.temas_en_orden(silabo.datos["unidades"])}
        por_tema: dict[str, dict] = {}
        for (clave, concepto), d in (await self._dominio(id_hash, silabo_id)).items():
            motivo = L.motivo_repaso(d, hoy)
            if not motivo or clave not in nombres:
                continue
            t = por_tema.setdefault(clave, {"tema_id": clave.split(":", 1)[1], "nombre": nombres[clave],
                                            "conceptos": [], "motivo": "espaciado"})
            t["conceptos"].append(concepto)
            if motivo == "reforzar":
                t["motivo"] = "reforzar"
        return sorted(por_tema.values(), key=lambda t: (t["motivo"] != "reforzar", t["nombre"]))

    async def plan_repaso(self, id_hash: str, silabo_id: int, tema_id: str, hoy: Optional[date] = None) -> dict:
        """Plan de repaso de un tema: conceptos pendientes, escalón de apoyo, material y preguntas no vistas."""
        from app.services import silabo_service  # importación diferida: silabo_service importa este módulo

        hoy = hoy or date.today()
        silabo = await self._silabo(silabo_id)
        await self._curso(id_hash, silabo_id)
        clave_tema = f"tema:{tema_id}"
        tema = next((t for t in L.temas_en_orden(silabo.datos["unidades"]) if t["id"] == tema_id), None)
        c = await self.s.get(ContenidoRuta, (silabo_id, clave_tema))
        if tema is None or c is None:
            raise NoEncontrado("tema")
        dominio = await self._dominio(id_hash, silabo_id, clave_tema)
        pendientes = [(k, d, L.motivo_repaso(d, hoy)) for k, d in dominio.items() if L.motivo_repaso(d, hoy)]
        pendientes.sort(key=lambda x: (x[2] != "reforzar", -x[1]["fallos"]))

        resumen = await self._resumen_contenidos(silabo_id)
        contenidos = await self._contenidos(silabo_id, {L.clave_repaso(tema_id, k) for k, _, _ in pendientes})
        reforzar = [k for k, _, m in pendientes if m == "reforzar"]
        faltan = [k for k in reforzar if L.clave_repaso(tema_id, k) not in contenidos]
        if faltan and silabo.tiene_preparacion:  # sin preparación guardada no se puede pedir a Gemini
            silabo_service.asegurar_repasos(silabo_id, tema_id, faltan)

        retiradas = set(await self._retiradas(silabo_id, clave_tema))
        respuestas = (await self.s.execute(select(ResultadoQuiz).where(
            ResultadoQuiz.id_hash == id_hash, ResultadoQuiz.silabo_id == silabo_id).order_by(ResultadoQuiz.id))).scalars().all()
        respondidas = {r.pregunta_id for r in respuestas}
        falladas = {r.pregunta_id for r in respuestas if not r.correcta}

        banco: list[tuple[str, dict, str]] = []
        conceptos_salida = []
        for concepto, d, motivo in pendientes:
            clave_rp = L.clave_repaso(tema_id, concepto)
            rp = contenidos.get(clave_rp)
            if rp is not None:
                retiradas |= set(await self._retiradas(silabo_id, clave_rp))
                banco += [(clave_rp, q, concepto) for q in rp.datos.get("preguntas", []) if q["id"] not in retiradas]
            propias = [q for q in c.datos.get("comprobar", []) + c.datos.get("practicar", [])
                       if q["concepto"] == concepto]
            conceptos_salida.append({
                "concepto": concepto, "motivo": motivo, "escalon": L.escalon(d), "estado": d["estado"],
                "material": ({"explicacion": rp.datos.get("explicacion", ""), "ejemplo": rp.datos.get("ejemplo", ""),
                              "nivel": rp.datos.get("nivel")} if rp is not None and rp.datos.get("explicacion") else None),
                "generando": rp is None and silabo_service.repaso_en_curso(silabo_id, clave_rp),
                "falladas": [{"enunciado": q["enunciado"], "explicacion": q["explicaciones"][q["correcta"]]}
                             for q in propias if q["id"] in falladas][:3],
            })
        escalon = max((x["escalon"] for x in conceptos_salida), default=1)
        # Tras el material de repaso, las del tema; desde el escalón 2, primero las de Practicar (traen pistas).
        tema_banco = ([("practicar", q) for q in c.datos.get("practicar", [])] + [("comprobar", q) for q in c.datos.get("comprobar", [])]
                      if escalon >= 2 else
                      [("comprobar", q) for q in c.datos.get("comprobar", [])] + [("practicar", q) for q in c.datos.get("practicar", [])])
        banco += [(clave_tema, q, q["concepto"]) for _, q in tema_banco if q["id"] not in retiradas]
        preguntas = L.elegir_preguntas([x["concepto"] for x in conceptos_salida], banco, respondidas)

        nombres = {t["id"]: t["nombre"] for t in L.temas_en_orden(silabo.datos["unidades"])}
        nivelacion = [{"id": k.split(":", 1)[1], "titulo": v.titulo}
                      for k, v in sorted(resumen.items()) if v.tipo == "nivelacion"]
        return {
            "tema": {"id": tema_id, "nombre": tema["nombre"], "nivel_esperado": tema["nivel_esperado"],
                     "explicacion": c.datos.get("explicacion", ""), "ejemplo": c.datos.get("ejemplo", "")},
            "escalon": escalon, "conceptos": conceptos_salida, "preguntas": preguntas,
            "apoyos": {"prerrequisitos": [{"id": p, "nombre": nombres[p]} for p in tema.get("prerrequisitos", []) if p in nombres],
                       "nivelacion": nivelacion, "lectura": silabo.datos.get("lectura"), "cita": tema.get("cita")},
        }

    async def cerrar_repaso(self, id_hash: str, silabo_id: int, tema_id: str, pregunta_ids: list[str],
                            hoy: Optional[date] = None) -> dict:
        """Cierra una ronda de repaso: qué conceptos se recuperaron, el nivel tras el repaso y el próximo repaso."""
        hoy = hoy or date.today()
        silabo = await self._silabo(silabo_id)
        await self._curso(id_hash, silabo_id)
        clave_tema = f"tema:{tema_id}"
        tema = next((t for t in L.temas_en_orden(silabo.datos["unidades"]) if t["id"] == tema_id), None)
        if tema is None:
            raise NoEncontrado("tema")
        filas = (await self.s.execute(select(ResultadoQuiz).where(
            ResultadoQuiz.id_hash == id_hash, ResultadoQuiz.silabo_id == silabo_id, ResultadoQuiz.tipo == "repaso",
            ResultadoQuiz.pregunta_id.in_(pregunta_ids)).order_by(ResultadoQuiz.id))).scalars().all()
        ultima = {f.pregunta_id: f for f in filas}
        if not ultima:
            raise ValueError("Responde al menos una pregunta antes de cerrar el repaso.")
        contenidos = await self._contenidos(silabo_id, {f.clave for f in ultima.values()})
        por_concepto: dict[str, list[bool]] = {}
        for pid, f in ultima.items():
            c = contenidos.get(f.clave)
            if c is None:
                continue
            if c.tipo == "repaso":
                concepto = c.datos["concepto"]
            else:
                q = next((q for q in L.preguntas_de(c.datos, "repaso") if q["id"] == pid), None)
                if q is None:
                    continue
                concepto = q["concepto"]
            por_concepto.setdefault(concepto, []).append(f.correcta)

        dominio = await self._dominio(id_hash, silabo_id, clave_tema)
        resultados = []
        for concepto, aciertos in por_concepto.items():
            d = L.cerrar_ronda(dominio.get(concepto[:200]) or L.actualizar_dominio(None, all(aciertos), hoy), hoy)
            await self._guardar_dominio(id_hash, silabo_id, clave_tema, concepto, d)
            resultados.append({"concepto": concepto, "aciertos": sum(aciertos), "total": len(aciertos),
                               "recuperado": d["estado"] == "dominado", "escalon": L.escalon(d),
                               "proximo_repaso": d["proximo_repaso"].isoformat() if d["proximo_repaso"] else None})

        n_ok = sum(sum(a) for a in por_concepto.values())
        total = sum(len(a) for a in por_concepto.values())
        esperado = tema["nivel_esperado"]
        progreso = (await self._progreso(id_hash, silabo_id)).get(clave_tema)
        anterior = progreso.nivel_alcanzado if progreso else None
        tras = L.nivel_alcanzado(n_ok, total, esperado)
        nivel = tras if not anterior or L.NIVELES.index(tras) > L.NIVELES.index(anterior) else anterior
        if progreso is not None:
            progreso.nivel_alcanzado = nivel
            progreso.repaso_recomendado = not all(r["recuperado"] for r in resultados)
        await self.s.commit()
        pendientes = [r["concepto"] for r in resultados if not r["recuperado"]]
        return {"tema": {"id": tema_id, "nombre": tema["nombre"]}, "resultados": resultados,
                "aciertos": n_ok, "total": total, "nivel_esperado": esperado, "nivel_anterior": anterior,
                "nivel_alcanzado": nivel, "pendientes": pendientes}
