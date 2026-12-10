"""Generación de sílabos frente a reinicios del servidor (Render, plan gratuito), sin base de datos ni red."""
import asyncio

import pytest

from app.services import silabo_service


class _Resultado:
    def __init__(self, ids):
        self._ids = ids

    def scalars(self):
        return self._ids


class _SesionFalsa:
    def __init__(self, ids):
        self._ids = ids

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, _consulta):
        return _Resultado(self._ids)


async def test_al_arrancar_se_retoman_los_silabos_que_quedaron_generando(monkeypatch):
    retomados = []

    async def generar(silabo_id, clave_gemini=None):
        retomados.append((silabo_id, clave_gemini))

    monkeypatch.setattr(silabo_service, "SessionLocal", lambda: _SesionFalsa([8, 9]))
    monkeypatch.setattr(silabo_service, "generar_en_segundo_plano", generar)

    assert await silabo_service.reanudar_pendientes() == [8, 9]
    await asyncio.gather(*list(silabo_service._TAREAS))
    # Se retoma con las claves del proyecto: la clave propia del estudiante nunca se guarda.
    assert retomados == [(8, None), (9, None)]


class _ClienteFalso:
    def __init__(self, llamadas):
        self._llamadas = llamadas

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url):
        self._llamadas.append(url)


async def _correr_un_rato(monkeypatch, en_curso):
    import httpx

    llamadas = []
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: _ClienteFalso(llamadas))
    monkeypatch.setattr(silabo_service, "_EN_CURSO", set(en_curso))
    tarea = asyncio.create_task(silabo_service.mantener_despierto("https://servicio.example/", intervalo=0.01))
    await asyncio.sleep(0.05)
    tarea.cancel()
    with pytest.raises(asyncio.CancelledError):
        await tarea
    return llamadas


async def test_mantiene_despierto_el_servicio_mientras_hay_una_generacion(monkeypatch):
    llamadas = await _correr_un_rato(monkeypatch, {8})
    assert llamadas and set(llamadas) == {"https://servicio.example/vivo"}


async def test_sin_generaciones_deja_que_el_servicio_se_suspenda(monkeypatch):
    assert await _correr_un_rato(monkeypatch, set()) == []


async def test_fuera_de_render_no_hace_nada(monkeypatch):
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    await asyncio.wait_for(silabo_service.mantener_despierto(), timeout=1)


async def test_si_gemini_esta_saturado_se_espera_y_se_reintenta(monkeypatch):
    from app.services.silabo import gemini

    monkeypatch.setattr(silabo_service, "ESPERAS_SATURACION_S", (0, 0))
    intentos = []

    async def llamada():
        intentos.append(1)
        if len(intentos) < 3:
            raise gemini.ErrorGemini("Ningún modelo respondió (HTTP 503)")
        return "ok"

    assert await silabo_service._con_espera(1, llamada) == "ok"
    assert len(intentos) == 3


async def test_si_la_saturacion_persiste_se_deja_en_pausa(monkeypatch):
    from app.services.silabo import gemini

    monkeypatch.setattr(silabo_service, "ESPERAS_SATURACION_S", (0,))

    async def llamada():
        raise gemini.ErrorGemini("HTTP 503")

    with pytest.raises(gemini.ErrorGemini):
        await silabo_service._con_espera(1, llamada)


async def test_la_cuota_agotada_no_se_reintenta(monkeypatch):
    from app.services.silabo import gemini

    monkeypatch.setattr(silabo_service, "ESPERAS_SATURACION_S", (0, 0))
    intentos = []

    async def llamada():
        intentos.append(1)
        raise gemini.CuotaAgotada("cuota")

    with pytest.raises(gemini.CuotaAgotada):
        await silabo_service._con_espera(1, llamada)
    assert len(intentos) == 1
