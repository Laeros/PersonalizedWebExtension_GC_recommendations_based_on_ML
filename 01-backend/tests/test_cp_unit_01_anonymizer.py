"""CP-UNIT-01 · Verificación de AnonymizerService (RF-09).

Componente: app/core/security.py::AnonymizerService (HMAC-SHA256 con SECRET_SALT).
Criterios: hash determinista de 64 hex, la sal interviene, irreversibilidad práctica y 0 colisiones.
"""
import hashlib
import hmac
import re
import string

import pytest

from app.core.security import AnonymizerService, InvalidUserIdentifierError

SALT = "salt-unitaria-0123456789-0123456789-abcdef"
HEX64 = re.compile(r"^[0-9a-f]{64}$")


@pytest.fixture
def service() -> AnonymizerService:
    return AnonymizerService(SALT)


def test_anonymizer_sha256_integrity(service: AnonymizerService) -> None:
    # Precondición: servicio con sal conocida. Ejecución: se hashea un correo institucional.
    raw = "  Ana.Perez@LaSalle.edu.pe "
    digest = service.hash_user_id(raw)

    # Assertions: 64 caracteres hexadecimales en minúscula y coincide con HMAC-SHA256 calculado aparte.
    assert len(digest) == 64
    assert HEX64.fullmatch(digest)
    expected = hmac.new(SALT.encode(), b"ana.perez@lasalle.edu.pe", hashlib.sha256).hexdigest()
    assert digest == expected


def test_hash_user_id_plan_example_is_64_hex_deterministic_and_not_reversible(service: AnonymizerService) -> None:
    # Pasos literales del plan (CP-UNIT-01): hashUserId("estudiante@unmsm.edu.pe").
    raw = "estudiante@unmsm.edu.pe"
    digest = service.hash_user_id(raw)

    # Paso 2: 64 caracteres hexadecimales.
    assert HEX64.fullmatch(digest)
    # Paso 3: determinismo (mismo input + misma sal = mismo hash).
    assert all(service.hash_user_id(raw) == digest for _ in range(1_000))
    # Paso 4: sin la clave no se reconstruye (ni SHA-256 plano, ni otra sal) y el hash no contiene el correo.
    assert digest != hashlib.sha256(raw.encode()).hexdigest()
    assert digest != AnonymizerService("clave-del-atacante-" + "x" * 30).hash_user_id(raw)
    assert "estudiante" not in digest and "unmsm" not in digest


def test_anonymizer_is_deterministic_and_normalizes_input(service: AnonymizerService) -> None:
    variants = ["ana.perez@lasalle.edu.pe", "ANA.PEREZ@LASALLE.EDU.PE", "  ana.perez@lasalle.edu.pe\n", "\tAna.Perez@LaSalle.edu.pe "]
    digests = {service.hash_user_id(v) for v in variants}
    assert len(digests) == 1, "lowercase + strip deben producir siempre el mismo hash"
    # Repetir la misma llamada no cambia el resultado (determinismo entre ejecuciones).
    assert service.hash_user_id(variants[0]) == service.hash_user_id(variants[0])


def test_anonymizer_applies_secret_salt(service: AnonymizerService) -> None:
    raw = "ana.perez@lasalle.edu.pe"
    plain_sha256 = hashlib.sha256(raw.encode()).hexdigest()
    other_salt = AnonymizerService("otra-sal-9876543210-9876543210-zyxwvu").hash_user_id(raw)

    assert service.hash_user_id(raw) != plain_sha256, "un SHA-256 sin sal no es aceptable"
    assert service.hash_user_id(raw) != other_salt, "la sal debe cambiar el resultado"
    assert service.hash_user_id(raw) != hashlib.sha256((SALT + raw).encode()).hexdigest(), "no es una simple concatenación"


def test_anonymizer_irreversibility_against_dictionary_attack(service: AnonymizerService) -> None:
    # Precondición: un atacante conoce el algoritmo pero NO la sal y dispone de un diccionario de correos.
    target_email = "ana.perez@lasalle.edu.pe"
    target_hash = service.hash_user_id(target_email)
    dictionary = [target_email, "ana.perez@lasalle.edu.pe ", "ANA.PEREZ@LASALLE.EDU.PE"] + [
        f"{name}@lasalle.edu.pe" for name in ("ana", "ana.perez", "aperez", "perez.ana", "admin", "docente")
    ]

    # Ejecución: intenta recuperar el ID con SHA-256 plano y con sal incorrecta.
    plain_matches = [e for e in dictionary if hashlib.sha256(e.strip().lower().encode()).hexdigest() == target_hash]
    wrong_salt_matches = [
        e for e in dictionary if AnonymizerService("sal-incorrecta-" + "x" * 30).hash_user_id(e) == target_hash
    ]

    # Assertions: ninguna coincidencia y el hash no filtra el identificador original.
    assert plain_matches == []
    assert wrong_salt_matches == []
    assert "ana" not in target_hash and "lasalle" not in target_hash
    assert set(target_hash) <= set(string.hexdigits.lower())


def test_anonymizer_zero_collisions_over_100k_ids(service: AnonymizerService) -> None:
    total = 100_000
    digests = {service.hash_user_id(f"u{i:06d}@lasalle.edu.pe") for i in range(total)}
    assert len(digests) == total, "colisiones detectadas"


def test_anonymizer_avalanche_effect(service: AnonymizerService) -> None:
    # Cambiar un solo carácter debe alterar ~50 % de los bits del hash (difusión).
    ratios = []
    for i in range(200):
        a = int(service.hash_user_id(f"alumno{i}@lasalle.edu.pe"), 16)
        b = int(service.hash_user_id(f"alumno{i + 1}@lasalle.edu.pe"), 16)
        ratios.append(bin(a ^ b).count("1") / 256)
    mean_ratio = sum(ratios) / len(ratios)
    assert 0.45 < mean_ratio < 0.55


@pytest.mark.parametrize("invalid", ["", "   ", "\n\t"])
def test_anonymizer_rejects_empty_identifiers(service: AnonymizerService, invalid: str) -> None:
    with pytest.raises(InvalidUserIdentifierError):
        service.hash_user_id(invalid)


def test_anonymizer_rejects_non_string_identifier(service: AnonymizerService) -> None:
    with pytest.raises(InvalidUserIdentifierError):
        service.hash_user_id(None)  # type: ignore[arg-type]


def test_anonymizer_requires_non_empty_secret() -> None:
    with pytest.raises(ValueError):
        AnonymizerService("")
