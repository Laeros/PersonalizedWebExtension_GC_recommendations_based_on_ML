"""Verificación del inicio de sesión con Google (OpenID Connect) para el piloto.

La extensión obtiene un `id_token` de Google con chrome.identity.launchWebAuthFlow (alcances "openid email", que no
son sensibles y no requieren verificación de la aplicación por Google). Aquí se comprueba:
- la firma, con las claves públicas de Google, y la vigencia;
- que el token fue emitido para nuestro ID de cliente (aud) y por Google (iss);
- que el correo está verificado y pertenece a un dominio permitido (p. ej. ulasalle.edu.pe);
- que el nonce coincide con el que generó la extensión (evita reutilizar un token interceptado).
Del token solo se usa el correo, para calcular el seudónimo; no se guarda.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from app.core.config import settings


class LoginInvalido(PermissionError):
    """El token de Google no es válido o la cuenta no está permitida (HTTP 401)."""


def _verificar_firma(token: str, audiencia: str) -> dict[str, Any]:
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    return id_token.verify_oauth2_token(token, google_requests.Request(), audiencia, clock_skew_in_seconds=30)


def correo_verificado(token: str, nonce: Optional[str],
                      verificar: Callable[[str, str], dict[str, Any]] = _verificar_firma) -> str:
    """Devuelve el correo de la cuenta de Google del token, o lanza LoginInvalido."""
    if not settings.GOOGLE_CLIENT_ID:
        raise LoginInvalido("El inicio de sesión con Google no está configurado.")
    try:
        datos = verificar(token, settings.GOOGLE_CLIENT_ID)
    except Exception as e:  # firma, vigencia o audiencia inválidas
        raise LoginInvalido("El inicio de sesión con Google no es válido.") from e
    if datos.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise LoginInvalido("El token no fue emitido por Google.")
    if not datos.get("email") or datos.get("email_verified") not in (True, "true"):
        raise LoginInvalido("La cuenta de Google no tiene un correo verificado.")
    if not nonce or datos.get("nonce") != nonce:
        raise LoginInvalido("El inicio de sesión no corresponde a esta solicitud.")
    correo = str(datos["email"]).strip().lower()
    dominios = settings.dominios_permitidos
    if dominios and correo.rsplit("@", 1)[-1] not in dominios:
        raise LoginInvalido(f"Usa tu cuenta institucional ({', '.join('@' + d for d in dominios)}).")
    return correo
