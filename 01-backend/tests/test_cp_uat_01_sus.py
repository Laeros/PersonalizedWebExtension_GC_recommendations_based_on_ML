"""CP-UAT-01 · Escala SUS: verificación del cálculo y del criterio de aceptación (> 80/100).

Las pruebas de cálculo usan vectores de referencia (no son datos de usuarios).
La prueba de aceptación real exige el archivo uat/sus_respuestas.csv con las respuestas reales
de los participantes y se OMITE (skip) mientras ese archivo no exista.
"""
from pathlib import Path

import pytest

from uat.sus_scoring import (
    ACCEPTANCE_THRESHOLD,
    load_responses,
    meets_acceptance,
    summarize,
    sus_score,
)

pytestmark = pytest.mark.uat
REAL_DATA = Path(__file__).parent.parent / "uat" / "sus_respuestas.csv"


def test_sus_score_reference_vectors() -> None:
    assert sus_score([5, 1, 5, 1, 5, 1, 5, 1, 5, 1]) == 100.0   # mejor caso
    assert sus_score([1, 5, 1, 5, 1, 5, 1, 5, 1, 5]) == 0.0     # peor caso
    assert sus_score([3] * 10) == 50.0                          # neutro
    # Cálculo manual: impares (4+4+3+4+4)=19 ; pares (3+4+3+4+3)=17 -> (19+17)*2.5 = 90.0
    assert sus_score([5, 2, 5, 1, 4, 2, 5, 1, 5, 2]) == 90.0


def test_sus_score_alternation_odd_even_items() -> None:
    # Responder 5 a TODOS los ítems penaliza los negativos: impares 20 + pares 0 -> 50.
    assert sus_score([5] * 10) == 50.0
    assert sus_score([1] * 10) == 50.0


@pytest.mark.parametrize("bad", [[3] * 9, [3] * 11, [0] + [3] * 9, [6] + [3] * 9, [3.5] + [3] * 9, [True] + [3] * 9])
def test_sus_score_rejects_invalid_responses(bad) -> None:
    with pytest.raises(ValueError):
        sus_score(bad)


def test_sus_acceptance_threshold_is_strictly_greater_than_80() -> None:
    assert ACCEPTANCE_THRESHOLD == 80.0
    assert meets_acceptance(80.1) is True
    assert meets_acceptance(80.0) is False
    assert meets_acceptance(79.9) is False


def test_sus_summary_statistics() -> None:
    summary = summarize([85.0, 90.0, 75.0, 80.0, 95.0])
    assert summary["n"] == 5 and summary["media"] == pytest.approx(85.0)
    assert summary["minimo"] == 75.0 and summary["maximo"] == 95.0
    assert summary["ic95_inferior"] < summary["media"] < summary["ic95_superior"]


def test_sus_csv_roundtrip_and_validation(tmp_path: Path) -> None:
    csv_file = tmp_path / "sus.csv"
    csv_file.write_text("participante,q1,q2,q3,q4,q5,q6,q7,q8,q9,q10\nP01,5,1,5,1,5,1,5,1,5,1\nP02,3,3,3,3,3,3,3,3,3,3\n")
    data = load_responses(csv_file)
    assert {pid: sus_score(r) for pid, r in data.items()} == {"P01": 100.0, "P02": 50.0}

    duplicated = tmp_path / "dup.csv"
    duplicated.write_text("participante,q1,q2,q3,q4,q5,q6,q7,q8,q9,q10\nP01,3,3,3,3,3,3,3,3,3,3\nP01,3,3,3,3,3,3,3,3,3,3\n")
    with pytest.raises(ValueError):
        load_responses(duplicated)
    wrong_header = tmp_path / "bad.csv"
    wrong_header.write_text("id,a,b\nP01,1,2\n")
    with pytest.raises(ValueError):
        load_responses(wrong_header)


@pytest.mark.skipif(not REAL_DATA.exists(), reason="Falta uat/sus_respuestas.csv con las respuestas reales de los participantes.")
def test_sus_real_participants_meet_acceptance_criterion() -> None:
    scores = [sus_score(r) for r in load_responses(REAL_DATA).values()]
    summary = summarize(scores)
    assert summary["n"] >= 5, "se recomiendan al menos 5 participantes (idealmente 10-12)"
    assert meets_acceptance(summary["media"]), f"SUS medio = {summary['media']:.2f} (se exige > {ACCEPTANCE_THRESHOLD})"
