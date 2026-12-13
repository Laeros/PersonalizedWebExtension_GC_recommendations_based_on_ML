"""Cliente mínimo de la API de Gemini (nivel gratuito de Google AI Studio).

Claves (nunca salen del backend ni se registran en logs):
- Del proyecto: GEMINI_API_KEY y, opcionalmente, GEMINI_API_KEYS (varias separadas por comas), en el entorno o en
  01-backend/.env. Si una clave agota su cuota en un modelo, se pasa a la siguiente.
- Del estudiante: cuando la cuota del proyecto se agota, el estudiante puede dar su propia clave gratuita. Se usa solo
  durante la generación que él inicia (con `con_clave`) y no se guarda en la base de datos.
Solo se envía texto de sílabos ya redactado (sin datos del docente) y nunca datos de estudiantes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, TypeVar

import httpx

MODELO_GENERADOR = "gemini-3.8-flash"
MODELO_REVISOR = "gemini-3.5-flash-lite"
MODELO_RESPALDO = "gemini-3.1-flash-lite"
_URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"

# Tiempo durante el que una clave sin cuota no se vuelve a intentar con ese modelo.
ESPERA_CUOTA_DIARIA_S = 6 * 3600
ESPERA_CUOTA_MINUTO_S = 120
# Admite el formato clásico ("AIza...") y el nuevo de Google AI Studio ("AQ." seguido de la clave).
_CLAVE_VALIDA = re.compile(r"^[A-Za-z0-9._\-]{20,200}$")


class ErrorGemini(RuntimeError):
    pass


class CuotaAgotada(ErrorGemini):
    """Ninguna clave disponible tiene cuota en ningún modelo de la cadena."""


class ClaveInvalida(ErrorGemini):
    """Google rechazó la clave (no existe, está revocada o no tiene la API habilitada)."""


class _SinCuota(Exception):
    def __init__(self, diaria: bool) -> None:
        super().__init__("sin cuota")
        self.diaria = diaria


def _leer_env() -> dict[str, str]:
    valores = {k: v for k, v in os.environ.items() if k in ("GEMINI_API_KEY", "GEMINI_API_KEYS")}
    env = Path(__file__).resolve().parents[3] / ".env"
    if env.exists():
        for linea in env.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*(GEMINI_API_KEYS?)\s*=\s*(.+)", linea)
            if m and m.group(1) not in valores:
                valores[m.group(1)] = m.group(2).strip().strip("\"'")
    return valores


def claves_proyecto() -> list[str]:
    valores = _leer_env()
    claves = [valores.get("GEMINI_API_KEY", "")] + valores.get("GEMINI_API_KEYS", "").split(",")
    return list(dict.fromkeys(c.strip() for c in claves if c.strip()))


def clave_con_formato_valido(clave: str) -> bool:
    return bool(_CLAVE_VALIDA.match(clave or ""))


def huella(clave: str) -> str:
    """Identificador no reversible de una clave, para el registro de cuotas (nunca la clave misma)."""
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()[:12]


# Clave del estudiante para la generación en curso (por hilo/tarea, nunca global).
_clave_estudiante: ContextVar[str | None] = ContextVar("clave_estudiante", default=None)
# (huella de la clave, modelo) -> momento hasta el que no se vuelve a intentar.
_sin_cuota_hasta: dict[tuple[str, str], float] = {}

T = TypeVar("T")


def con_clave(clave: str | None, funcion: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Ejecuta `funcion` usando la clave del estudiante en lugar de las del proyecto (si se da una)."""
    token = _clave_estudiante.set(clave or None)
    try:
        return funcion(*args, **kwargs)
    finally:
        _clave_estudiante.reset(token)


@dataclass
class Consumo:
    """Tokens que Gemini informa en `usageMetadata`, para medir el costo real de generar cada elemento.

    `fallidas` cuenta los intentos sin respuesta útil (saturación, límite por minuto, tiempo agotado): no consumen
    tokens, pero muestran cuánto se esperó a Gemini.
    """
    llamadas: int = 0
    fallidas: int = 0
    entrada: int = 0
    salida: int = 0
    pensamiento: int = 0
    por_modelo: dict[str, dict[str, int]] = field(default_factory=dict)

    def sumar(self, modelo: str, uso: dict) -> None:
        fila = self.por_modelo.setdefault(modelo, {"llamadas": 0, "entrada": 0, "salida": 0, "pensamiento": 0})
        valores = {"entrada": int(uso.get("promptTokenCount") or 0),
                   "salida": int(uso.get("candidatesTokenCount") or 0),
                   "pensamiento": int(uso.get("thoughtsTokenCount") or 0)}
        self.llamadas += 1
        fila["llamadas"] += 1
        for k, v in valores.items():
            setattr(self, k, getattr(self, k) + v)
            fila[k] += v

    def a_dict(self) -> dict:
        return {"llamadas": self.llamadas, "fallidas": self.fallidas, "entrada": self.entrada, "salida": self.salida,
                "pensamiento": self.pensamiento, "por_modelo": self.por_modelo}


# Acumulador de la tarea en curso (por hilo/tarea, como la clave del estudiante).
_consumo: ContextVar[Consumo | None] = ContextVar("consumo_gemini", default=None)


def medir(consumo: Consumo, funcion: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Ejecuta `funcion` sumando en `consumo` los tokens de todas las llamadas a Gemini que haga.

    El mismo `consumo` puede pasarse en varios reintentos: así se cuentan también los tokens de un intento que falló.
    """
    token = _consumo.set(consumo)
    try:
        return funcion(*args, **kwargs)
    finally:
        _consumo.reset(token)


def _anotar_uso(modelo: str, uso: dict | None) -> None:
    consumo = _consumo.get()
    if consumo is not None:
        consumo.sumar(modelo, uso or {})


def _anotar_fallo() -> None:
    consumo = _consumo.get()
    if consumo is not None:
        consumo.fallidas += 1


def _claves() -> list[str]:
    propia = _clave_estudiante.get()
    if propia:
        return [propia]
    claves = claves_proyecto()
    if not claves:
        raise ClaveInvalida("No hay clave de Gemini configurada en el backend.")
    return claves


# Degradación controlada: si un modelo está saturado (503), sin cuota (429) o no responde,
# se intenta con el siguiente modelo gratuito de la cadena.
CADENA = {
    MODELO_GENERADOR: [MODELO_GENERADOR, "gemini-3.6-flash", MODELO_REVISOR],
    MODELO_REVISOR: [MODELO_REVISOR, MODELO_RESPALDO],
}
ultimo_modelo_usado: str | None = None


def generar_json(prompt: str, esquema: dict, modelo: str = MODELO_GENERADOR, sistema: str | None = None,
                 temperatura: float = 0.2, reintentos: int = 2, timeout: float = 300) -> dict:
    """Llama a Gemini con salida estructurada; recorre las claves y los modelos de respaldo.

    Lanza CuotaAgotada si todos los intentos fallaron por cuota, ClaveInvalida si Google rechazó todas las
    claves, y ErrorGemini en cualquier otro caso.
    """
    global ultimo_modelo_usado
    errores: list[str] = []
    claves = _claves()
    invalidas: set[str] = set()
    sin_cuota = otros = 0
    for candidato in CADENA.get(modelo, [modelo]):
        for clave in claves:
            if clave in invalidas:
                continue  # una clave inválida lo es para todos los modelos
            marca = (huella(clave), candidato)
            if _sin_cuota_hasta.get(marca, 0) > time.time():
                sin_cuota += 1
                continue
            try:
                resultado = _llamar(prompt, esquema, candidato, clave, sistema, temperatura, reintentos, timeout)
                ultimo_modelo_usado = candidato
                return resultado
            except _SinCuota as e:
                _sin_cuota_hasta[marca] = time.time() + (ESPERA_CUOTA_DIARIA_S if e.diaria else ESPERA_CUOTA_MINUTO_S)
                sin_cuota += 1
                errores.append(f"{candidato} con la clave {huella(clave)}: sin cuota")
            except ClaveInvalida:
                invalidas.add(clave)
                errores.append(f"clave {huella(clave)}: inválida")
            except ErrorGemini as e:
                otros += 1
                errores.append(f"{candidato}: {e}")
                break  # el modelo falló (saturado, JSON inválido): se pasa al siguiente modelo
    if len(invalidas) == len(claves):
        raise ClaveInvalida("Google rechazó la clave de Gemini.")
    if otros == 0 and sin_cuota > 0:
        raise CuotaAgotada("Se agotó la cuota gratuita de Gemini en todas las claves y modelos.")
    raise ErrorGemini("Ningún modelo respondió. " + " | ".join(errores))


def _llamar(prompt: str, esquema: dict, modelo: str, clave: str, sistema: str | None, temperatura: float,
            reintentos: int, timeout: float) -> dict:
    cuerpo: dict = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": esquema,
                             "temperature": temperatura},
    }
    if sistema:
        cuerpo["systemInstruction"] = {"parts": [{"text": sistema}]}
    ultimo_error = ""
    for intento in range(reintentos):
        try:
            r = httpx.post(_URL.format(modelo=modelo), headers={"x-goog-api-key": clave}, json=cuerpo, timeout=timeout)
        except httpx.TimeoutException:
            ultimo_error = "tiempo de espera agotado"
            _anotar_fallo()
            continue
        except httpx.TransportError as e:  # conexión reiniciada o caída: se reintenta como un 503
            ultimo_error = f"error de red ({type(e).__name__})"
            _anotar_fallo()
            time.sleep(min(60, 10 * (intento + 1)))
            continue
        if r.status_code != 200:
            _anotar_fallo()
        if r.status_code == 200:
            datos = r.json()
            # Los tokens se cobran aunque la respuesta no traiga un JSON válido: se anotan antes de leerla.
            _anotar_uso(modelo, datos.get("usageMetadata"))
            try:
                partes = datos["candidates"][0]["content"]["parts"]
                texto = "".join(p.get("text", "") for p in partes if not p.get("thought"))
                return json.loads(texto)
            except (KeyError, IndexError, json.JSONDecodeError) as e:
                ultimo_error = f"respuesta sin JSON válido: {e}"
        elif r.status_code == 429:
            # Cuota diaria agotada: no tiene sentido reintentar hoy con esta clave y este modelo.
            if "PerDay" in r.text or "per day" in r.text.lower():
                raise _SinCuota(diaria=True)
            ultimo_error = "HTTP 429 (límite por minuto)"
            time.sleep(min(60, 10 * (intento + 1)))
            continue
        elif r.status_code in (500, 503):
            ultimo_error = f"HTTP {r.status_code}"
            time.sleep(min(60, 10 * (intento + 1)))
            continue
        elif r.status_code in (400, 401, 403) and ("API key" in r.text or "API_KEY" in r.text or r.status_code != 400):
            raise ClaveInvalida(f"HTTP {r.status_code}")
        else:
            raise ErrorGemini(f"HTTP {r.status_code}: {r.text[:300]}")
    if ultimo_error.startswith("HTTP 429"):
        raise _SinCuota(diaria=False)
    raise ErrorGemini(f"Gemini no respondió correctamente tras {reintentos} intentos ({ultimo_error})")
