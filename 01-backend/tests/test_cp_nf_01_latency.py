"""CP-NF-01 · Latencia de entrega de recomendaciones < 200 ms (RNF-01).

Mide tiempos punto a punto con time.perf_counter() sobre un servidor uvicorn REAL (TCP en loopback):
  1. GET recomendaciones (perfil + telemetría en BD + inferencia Random Forest + TF-IDF/coseno +
     serialización + red local) -> p95 < 200 ms. La medición en el cliente (performance.now(), hasta el
     renderizado en el Shadow DOM) está en 02-extension-frontend/tests/e2e/classroom.spec.ts.
  2. POST ingesta de telemetría -> p95 < 50 ms (meta del SAD para la ingesta).
  3. Ranking Top-N sobre un catálogo de 1 000 materiales -> p95 < 150 ms.
Los resultados se guardan en tests/reports/latency_results.json para incorporarlos al informe.
La latencia depende del hardware: documenta la máquina usada (RNF-04: i5 / 8 GB).
"""
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Dict, Iterator, List

import httpx
import numpy as np
import pytest

from app.services.recommender_service import CosineSimilarityRecommender, Material

pytestmark = pytest.mark.benchmark

REPORT_PATH = Path(__file__).parent / "reports" / "latency_results.json"
RECOMMENDATION_LIMIT_MS = 200.0
INGEST_LIMIT_MS = 50.0
RANKING_LIMIT_MS = 150.0
WARMUP = 10
SAMPLES = 100
ANSWERS = {"experiencia_previa": "intermedia", "confianza_tema": "media", "formato_preferido": "video",
           "horas_semana": "3-5", "objetivo": "reforzar_bases"}


def summarize(samples_ms: List[float]) -> Dict[str, float]:
    ordered = sorted(samples_ms)
    return {
        "n": len(ordered),
        "mean_ms": round(statistics.fmean(ordered), 3),
        "p50_ms": round(float(np.percentile(ordered, 50)), 3),
        "p95_ms": round(float(np.percentile(ordered, 95)), 3),
        "p99_ms": round(float(np.percentile(ordered, 99)), 3),
        "max_ms": round(ordered[-1], 3),
    }


def save_result(name: str, stats: Dict[str, float]) -> None:
    REPORT_PATH.parent.mkdir(exist_ok=True)
    data = json.loads(REPORT_PATH.read_text()) if REPORT_PATH.exists() else {}
    data[name] = stats
    data["_entorno"] = {"python": platform.python_version(), "so": platform.platform(), "cpu": platform.processor() or platform.machine(),
                        "nucleos": os.cpu_count()}
    REPORT_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False))


@pytest.fixture(scope="module")
def live_server(db_engine) -> Iterator[str]:
    """Levanta uvicorn en un puerto libre (precondición del benchmark real sobre TCP)."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {**os.environ, "AUTO_CREATE_TABLES": "false"}
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "tests.support.recommendation_app:app", "--port", str(port), "--log-level", "warning"],
        env=env, cwd=Path(__file__).parent.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        # El arranque importa scikit-learn y entrena el clasificador de riesgo: no forma parte de la
        # latencia medida (cada petición), por eso se espera hasta 90 s a que /health responda.
        deadline = time.time() + 90
        while time.time() < deadline:
            try:
                if httpx.get(f"{base_url}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            raise RuntimeError("uvicorn no arrancó a tiempo")
        yield base_url
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_recommendation_delivery_latency_p95_under_200ms(live_server: str) -> None:
    email = f"latencia.{uuid.uuid4().hex[:8]}@lasalle.edu.pe"
    with httpx.Client(base_url=live_server, timeout=5) as http:
        # Precondición: usuario registrado con perfil diagnóstico.
        ingest = http.post("/api/v1/telemetry/event", json={"raw_user_id": email, "event_type": "CLICK", "course_id": "c1", "payload": {"a": 1}})
        id_hash = ingest.json()["id_hash"]
        assert http.post("/api/v1/diagnostic", json={"raw_user_id": email, "quiz_answers": ANSWERS}).status_code == 201

        for _ in range(WARMUP):
            http.get(f"/api/v1/recommendations/{id_hash}", params={"course_id": "c1"})

        # Ejecución: 100 solicitudes secuenciales medidas con reloj de alta resolución.
        samples: List[float] = []
        for _ in range(SAMPLES):
            started = time.perf_counter()
            response = http.get(f"/api/v1/recommendations/{id_hash}", params={"course_id": "c1"})
            payload = response.json()
            samples.append((time.perf_counter() - started) * 1000)
            assert response.status_code == 200 and payload["route"]["items"]

    stats = summarize(samples)
    save_result("recomendaciones_http_e2e", stats)
    print(f"\nRecomendaciones E2E: {stats}")
    # Assertions: criterio de aceptación RNF-01.
    assert stats["p95_ms"] < RECOMMENDATION_LIMIT_MS
    assert stats["mean_ms"] < RECOMMENDATION_LIMIT_MS


def test_telemetry_ingest_latency_p95_under_50ms(live_server: str) -> None:
    email = f"ingesta.{uuid.uuid4().hex[:8]}@lasalle.edu.pe"
    event = {"raw_user_id": email, "event_type": "DWELL_TIME", "course_id": "c1", "payload": {"dwell_time_ms": 3000, "material_id": "M01"}}
    with httpx.Client(base_url=live_server, timeout=5) as http:
        for _ in range(WARMUP):
            http.post("/api/v1/telemetry/event", json=event)
        samples: List[float] = []
        for _ in range(SAMPLES):
            started = time.perf_counter()
            response = http.post("/api/v1/telemetry/event", json=event)
            samples.append((time.perf_counter() - started) * 1000)
            assert response.status_code == 200

    stats = summarize(samples)
    save_result("ingesta_http_e2e", stats)
    print(f"\nIngesta E2E: {stats}")
    assert stats["p95_ms"] < INGEST_LIMIT_MS


def test_top_n_ranking_over_1000_materials_under_150ms() -> None:
    rng = np.random.default_rng(seed=42)
    vocabulary = [f"termino{i}" for i in range(400)]
    materials = [
        Material(f"M{i:04d}", f"Material {i}", " ".join(rng.choice(vocabulary, size=25, replace=True)))
        for i in range(1000)
    ]
    engine = CosineSimilarityRecommender(min_score_threshold=0.0, top_n=5).fit(materials)
    gap_vector = engine.gap_vector({vocabulary[i]: float(w) for i, w in enumerate(rng.random(30))})

    for _ in range(WARMUP):
        engine.recommend(gap_vector)
    samples: List[float] = []
    for _ in range(SAMPLES):
        started = time.perf_counter()
        result = engine.recommend(gap_vector)
        samples.append((time.perf_counter() - started) * 1000)

    stats = summarize(samples)
    save_result("ranking_top_n_1000_materiales", stats)
    print(f"\nRanking Top-N (1000 materiales): {stats}")
    assert len(result) == 5 and [r.score for r in result] == sorted((r.score for r in result), reverse=True)
    assert stats["p95_ms"] < RANKING_LIMIT_MS
