"""Cliente de Gemini: rotación de claves del proyecto, clave propia del estudiante y cuota agotada (sin red)."""
import json

import httpx
import pytest

from app.services.silabo import gemini

CLAVE_A = "A" * 39
CLAVE_B = "B" * 39
CLAVE_ESTUDIANTE = "E" * 39
OK = {"candidates": [{"content": {"parts": [{"text": json.dumps({"ok": True})}]}}]}
CUOTA_DIARIA = {"error": {"code": 429, "message": "Quota exceeded", "details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}
CLAVE_MALA = {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", CLAVE_A)
    monkeypatch.setenv("GEMINI_API_KEYS", CLAVE_B)
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    gemini._sin_cuota_hasta.clear()
    yield
    gemini._sin_cuota_hasta.clear()


def simular(monkeypatch, respuestas):
    """respuestas: función (clave, modelo) -> (status, cuerpo). Devuelve la lista de llamadas hechas."""
    llamadas = []

    def post(url, headers, json, timeout):
        clave, modelo = headers["x-goog-api-key"], url.split("/models/")[1].split(":")[0]
        llamadas.append((clave, modelo))
        status, cuerpo = respuestas(clave, modelo)
        return httpx.Response(status, json=cuerpo, request=httpx.Request("POST", url))

    monkeypatch.setattr(gemini.httpx, "post", post)
    return llamadas


def test_claves_del_proyecto_desde_ambas_variables():
    assert gemini.claves_proyecto() == [CLAVE_A, CLAVE_B]


def test_si_una_clave_agota_su_cuota_diaria_se_usa_la_siguiente(monkeypatch):
    llamadas = simular(monkeypatch, lambda c, m: (429, CUOTA_DIARIA) if c == CLAVE_A else (200, OK))
    assert gemini.generar_json("p", {}) == {"ok": True}
    assert llamadas == [(CLAVE_A, gemini.MODELO_GENERADOR), (CLAVE_B, gemini.MODELO_GENERADOR)]
    # La clave sin cuota no se vuelve a intentar con ese modelo en la siguiente llamada.
    llamadas.clear()
    gemini.generar_json("p", {})
    assert llamadas == [(CLAVE_B, gemini.MODELO_GENERADOR)]


def test_cuota_agotada_en_todas_las_claves_y_modelos(monkeypatch):
    simular(monkeypatch, lambda c, m: (429, CUOTA_DIARIA))
    with pytest.raises(gemini.CuotaAgotada):
        gemini.generar_json("p", {})


def test_la_clave_del_estudiante_se_usa_sola_y_solo_dentro_de_con_clave(monkeypatch):
    llamadas = simular(monkeypatch, lambda c, m: (200, OK))
    assert gemini.con_clave(CLAVE_ESTUDIANTE, gemini.generar_json, "p", {}) == {"ok": True}
    assert llamadas == [(CLAVE_ESTUDIANTE, gemini.MODELO_GENERADOR)]
    llamadas.clear()
    gemini.generar_json("p", {})
    assert llamadas == [(CLAVE_A, gemini.MODELO_GENERADOR)]


def test_clave_invalida_del_estudiante(monkeypatch):
    simular(monkeypatch, lambda c, m: (400, CLAVE_MALA))
    with pytest.raises(gemini.ClaveInvalida):
        gemini.con_clave(CLAVE_ESTUDIANTE, gemini.generar_json, "p", {})


def test_una_clave_invalida_del_proyecto_no_impide_usar_las_demas(monkeypatch):
    llamadas = simular(monkeypatch, lambda c, m: (400, CLAVE_MALA) if c == CLAVE_A else (200, OK))
    assert gemini.generar_json("p", {}) == {"ok": True}
    assert llamadas == [(CLAVE_A, gemini.MODELO_GENERADOR), (CLAVE_B, gemini.MODELO_GENERADOR)]


def test_modelo_saturado_pasa_al_siguiente_modelo_y_no_es_cuota(monkeypatch):
    simular(monkeypatch, lambda c, m: (503, {"error": {"code": 503}}))
    with pytest.raises(gemini.ErrorGemini) as error:
        gemini.generar_json("p", {})
    assert not isinstance(error.value, gemini.CuotaAgotada)


def test_ningun_mensaje_de_error_contiene_la_clave(monkeypatch):
    simular(monkeypatch, lambda c, m: (429, CUOTA_DIARIA))
    with pytest.raises(gemini.CuotaAgotada):
        gemini.con_clave(CLAVE_ESTUDIANTE, gemini.generar_json, "p", {})
    simular(monkeypatch, lambda c, m: (503, {}))
    with pytest.raises(gemini.ErrorGemini) as error:
        gemini.generar_json("p", {})
    for clave in (CLAVE_A, CLAVE_B, CLAVE_ESTUDIANTE):
        assert clave not in str(error.value)


@pytest.mark.parametrize("clave,valida", [("AIza" + "x" * 35, True), ("AQ." + "x" * 50, True), ("corta", False),
                                          ("con espacio " * 3, False), ("", False)])
def test_formato_de_clave(clave, valida):
    assert gemini.clave_con_formato_valido(clave) is valida
