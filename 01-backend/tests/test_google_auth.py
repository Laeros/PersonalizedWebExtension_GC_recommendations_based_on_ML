"""Inicio de sesión con Google: verificación del id_token (sin red; la firma se simula)."""
import pytest

from app.core import google_auth
from app.core.config import settings

VALIDO = {"iss": "https://accounts.google.com", "email": "Ana.Rios@ulasalle.edu.pe", "email_verified": True, "nonce": "n1"}


@pytest.fixture(autouse=True)
def configuracion(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "cliente-de-prueba.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "DOMINIOS_PERMITIDOS", "ulasalle.edu.pe")


def firma(datos):
    return lambda token, audiencia: dict(datos)


def test_token_valido_devuelve_el_correo_en_minusculas():
    assert google_auth.correo_verificado("t", "n1", firma(VALIDO)) == "ana.rios@ulasalle.edu.pe"


def test_la_audiencia_es_nuestro_id_de_cliente():
    vistas = []
    google_auth.correo_verificado("t", "n1", lambda token, aud: vistas.append(aud) or dict(VALIDO))
    assert vistas == ["cliente-de-prueba.apps.googleusercontent.com"]


@pytest.mark.parametrize("cambio", [
    {"iss": "https://otro-emisor.com"},
    {"email_verified": False},
    {"email": ""},
    {"nonce": "otro"},
    {"email": "ana@gmail.com"},
])
def test_rechaza_tokens_que_no_cumplen(cambio):
    with pytest.raises(google_auth.LoginInvalido):
        google_auth.correo_verificado("t", "n1", firma({**VALIDO, **cambio}))


def test_rechaza_firma_invalida():
    def falla(token, audiencia):
        raise ValueError("firma inválida")

    with pytest.raises(google_auth.LoginInvalido):
        google_auth.correo_verificado("t", "n1", falla)


def test_sin_nonce_se_rechaza():
    with pytest.raises(google_auth.LoginInvalido):
        google_auth.correo_verificado("t", None, firma(VALIDO))


def test_sin_dominios_configurados_acepta_cualquier_cuenta_verificada(monkeypatch):
    monkeypatch.setattr(settings, "DOMINIOS_PERMITIDOS", "")
    assert google_auth.correo_verificado("t", "n1", firma({**VALIDO, "email": "ana@gmail.com"})) == "ana@gmail.com"


def test_sin_id_de_cliente_no_hay_inicio_de_sesion(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    with pytest.raises(google_auth.LoginInvalido):
        google_auth.correo_verificado("t", "n1", firma(VALIDO))
