"""CP-UAT-01 · Cálculo y verificación de la Escala de Usabilidad del Sistema (SUS, Brooke 1996).

Uso:  python -m uat.sus_scoring uat/sus_respuestas.csv        (código de salida 0 si media > 80, 1 si no)

Formato CSV (una fila por participante, valores 1-5):
    participante,q1,q2,q3,q4,q5,q6,q7,q8,q9,q10
Ítems impares (1,3,5,7,9) están redactados en positivo; los pares (2,4,6,8,10) en negativo.
"""
import csv
import math
import statistics
import sys
from pathlib import Path
from typing import Dict, List, Sequence

from scipy import stats

ACCEPTANCE_THRESHOLD = 80.0
ITEMS = 10


def sus_score(responses: Sequence[int]) -> float:
    """Puntaje SUS (0-100) de un participante.

    Impares: (respuesta - 1). Pares: (5 - respuesta). Suma total x 2.5.
    """
    if len(responses) != ITEMS:
        raise ValueError(f"SUS requiere exactamente {ITEMS} respuestas (recibidas {len(responses)}).")
    if any((not isinstance(r, int)) or isinstance(r, bool) or not 1 <= r <= 5 for r in responses):
        raise ValueError("Cada respuesta debe ser un entero entre 1 y 5.")
    odd = sum(r - 1 for r in responses[0::2])   # ítems 1,3,5,7,9
    even = sum(5 - r for r in responses[1::2])  # ítems 2,4,6,8,10
    return (odd + even) * 2.5


def adjective_rating(score: float) -> str:
    """Escala de adjetivos de Bangor, Kortum y Miller (2009), referencia orientativa."""
    if score >= 85.5:
        return "Mejor imaginable"
    if score >= 72.75:
        return "Excelente"
    if score >= 52.0:
        return "Bueno"
    if score >= 39.0:
        return "Aceptable bajo"
    return "Pobre"


def load_responses(path: Path) -> Dict[str, List[int]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        expected = ["participante"] + [f"q{i}" for i in range(1, ITEMS + 1)]
        if reader.fieldnames != expected:
            raise ValueError(f"Encabezado inválido. Se esperaba: {','.join(expected)}")
        data: Dict[str, List[int]] = {}
        for row in reader:
            pid = row["participante"].strip()
            if not pid or pid in data:
                raise ValueError(f"Identificador de participante vacío o repetido: '{pid}'")
            data[pid] = [int(row[f"q{i}"]) for i in range(1, ITEMS + 1)]
    return data


def summarize(scores: Sequence[float]) -> Dict[str, float]:
    n = len(scores)
    mean = statistics.fmean(scores)
    sd = statistics.stdev(scores) if n > 1 else 0.0
    margin = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n) if n > 1 else float("nan")
    return {"n": n, "media": mean, "desviacion": sd, "minimo": min(scores), "maximo": max(scores),
            "ic95_inferior": mean - margin, "ic95_superior": mean + margin}


def meets_acceptance(mean_score: float, threshold: float = ACCEPTANCE_THRESHOLD) -> bool:
    """Criterio de aceptación estricto: media > umbral (80.0 exacto NO aprueba)."""
    return mean_score > threshold


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    responses = load_responses(Path(argv[1]))
    scores = {pid: sus_score(r) for pid, r in responses.items()}
    summary = summarize(list(scores.values()))
    print(f"{'Participante':<16}{'SUS':>8}  Valoración")
    for pid, score in scores.items():
        print(f"{pid:<16}{score:>8.1f}  {adjective_rating(score)}")
    print(f"\nn = {summary['n']}  media = {summary['media']:.2f}  DE = {summary['desviacion']:.2f}  "
          f"min-max = {summary['minimo']:.1f}-{summary['maximo']:.1f}  IC95% = [{summary['ic95_inferior']:.2f}, {summary['ic95_superior']:.2f}]")
    approved = meets_acceptance(summary["media"])
    print(f"Criterio SUS > {ACCEPTANCE_THRESHOLD:.0f}: {'CUMPLE' if approved else 'NO CUMPLE'}")
    return 0 if approved else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
