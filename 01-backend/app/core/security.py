"""Anonimización criptográfica de identificadores institucionales."""
import hashlib
import hmac
import unicodedata
from functools import lru_cache

from app.core.config import settings


class InvalidUserIdentifierError(ValueError):
    """El identificador de usuario está vacío o no es una cadena."""


class AnonymizerService:
    """Seudonimización irreversible con HMAC-SHA256.

    El ``SECRET_SALT`` actúa como clave HMAC: sin ella no se puede recalcular el
    hash ni mediante diccionario de correos institucionales. Cambiar la sal
    invalida la correspondencia de todos los hashes ya almacenados.
    """

    def __init__(self, secret_salt: str) -> None:
        if not secret_salt:
            raise ValueError("secret_salt no puede estar vacío.")
        self._key: bytes = secret_salt.encode("utf-8")

    def hash_user_id(self, raw_id: str) -> str:
        """Devuelve el hash hexadecimal (64 caracteres) del ID normalizado."""
        if not isinstance(raw_id, str):
            raise InvalidUserIdentifierError("El identificador de usuario debe ser una cadena.")
        cleaned: str = unicodedata.normalize("NFKC", raw_id).strip().lower()
        if not cleaned:
            raise InvalidUserIdentifierError("El identificador de usuario no puede estar vacío.")
        return hmac.new(self._key, cleaned.encode("utf-8"), hashlib.sha256).hexdigest()


@lru_cache
def get_anonymizer_service() -> AnonymizerService:
    """Instancia única reutilizable (dependencia FastAPI)."""
    return AnonymizerService(settings.SECRET_SALT.get_secret_value())
