"""CP-INT-01 · Ingesta asíncrona de telemetría por lotes (RF-01, RF-08) — lado servidor.

Flujo: lote de eventos (Clickstream + Dwell Time + Material View) -> POST /api/v1/telemetry/event
(concurrente) -> HTTP 200 -> filas en telemetria_logs con payload JSONB vinculado al id_hash.
Nota: el endpoint recibe un evento por petición; el búfer del cliente (cola del service worker)
vacía el lote enviando sus eventos en orden. El lado cliente se prueba en
02-extension-frontend/tests/unit/telemetry-buffer.test.ts y en el E2E.
"""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import httpx
from sqlalchemy import text

BATCH_SIZE = 20


def build_batch(email: str, course_id: str, base: datetime) -> List[Dict[str, Any]]:
    batch: List[Dict[str, Any]] = []
    for i in range(10):
        batch.append({"raw_user_id": email, "event_type": "CLICK", "course_id": course_id,
                      "payload": {"element_id": f"material:M{i:02d}", "element_tag": "A", "x": 100 + i, "y": 200 + i, "page_url": "/c/curso/a/tarea"},
                      "timestamp": (base + timedelta(seconds=i)).isoformat()})
    for i in range(6):
        batch.append({"raw_user_id": email, "event_type": "DWELL_TIME", "course_id": course_id,
                      "payload": {"dwell_time_ms": 2500 + i * 1000, "material_id": f"M{i:02d}", "material_type": "ASSIGNMENT"},
                      "timestamp": (base + timedelta(seconds=20 + i)).isoformat()})
    for i in range(4):
        batch.append({"raw_user_id": email, "event_type": "MATERIAL_VIEW", "course_id": course_id,
                      "payload": {"material_id": f"M{i:02d}", "material_type": "MATERIAL"},
                      "timestamp": (base + timedelta(seconds=40 + i)).isoformat()})
    return batch


async def test_ingest_batch_is_accepted_and_persisted_in_jsonb(
    client: httpx.AsyncClient, ingest_path: str, anonymizer, unique_email: str, sql, db_engine
) -> None:
    # Precondición: usuario inexistente y BD de pruebas vacía para ese id_hash.
    course_id = f"curso-{uuid.uuid4().hex[:8]}"
    id_hash = anonymizer.hash_user_id(unique_email)
    base = datetime(2026, 10, 1, 15, 0, 0, tzinfo=timezone.utc)
    assert await sql("SELECT 1 FROM usuarios_anonimizados WHERE id_hash = :h", h=id_hash) == []

    # Ejecución: se transmite el lote completo de forma concurrente.
    batch = build_batch(unique_email, course_id, base)
    assert len(batch) == BATCH_SIZE
    responses = await asyncio.gather(*(client.post(ingest_path, json=event) for event in batch))

    # Assertions (HTTP): todas 200 OK con el contrato de TelemetryResponse.
    assert all(r.status_code == 200 for r in responses), [r.text for r in responses if r.status_code != 200]
    bodies = [r.json() for r in responses]
    assert {b["status"] for b in bodies} == {"success"}
    assert {b["id_hash"] for b in bodies} == {id_hash}
    assert all(b["cold_start_required"] is True for b in bodies)
    assert all(isinstance(b["latency_ms"], float) and b["latency_ms"] >= 0 for b in bodies)

    # Assertions (BD): persistencia completa y un único usuario pese a la concurrencia.
    users = await sql("SELECT is_coldstart_completed FROM usuarios_anonimizados WHERE id_hash = :h", h=id_hash)
    assert len(users) == 1 and users[0]["is_coldstart_completed"] is False
    rows = await sql("SELECT tipo_evento, curso_id, payload_json, timestamp FROM telemetria_logs WHERE id_hash = :h", h=id_hash)
    assert len(rows) == BATCH_SIZE
    by_type = {t: sum(1 for r in rows if r["tipo_evento"] == t) for t in ("CLICK", "DWELL_TIME", "MATERIAL_VIEW")}
    assert by_type == {"CLICK": 10, "DWELL_TIME": 6, "MATERIAL_VIEW": 4}
    assert {r["curso_id"] for r in rows} == {course_id}

    # Assertions (JSONB): estructura, tipos y consultas de contención.
    dwell = await sql(
        "SELECT (payload_json->>'dwell_time_ms')::int AS ms FROM telemetria_logs "
        "WHERE id_hash = :h AND tipo_evento = 'DWELL_TIME' ORDER BY 1", h=id_hash)
    assert [d["ms"] for d in dwell] == [2500, 3500, 4500, 5500, 6500, 7500]
    assert all(d["ms"] > 2000 for d in dwell), "Dwell Time debe superar 2 s"
    contained = await sql(
        "SELECT count(*) AS n FROM telemetria_logs WHERE id_hash = :h AND payload_json @> CAST(:probe AS jsonb)",
        h=id_hash, probe='{"material_type": "ASSIGNMENT"}')
    assert contained[0]["n"] == 6
    kinds = await sql("SELECT DISTINCT jsonb_typeof(payload_json) AS t FROM telemetria_logs WHERE id_hash = :h", h=id_hash)
    assert kinds == [{"t": "object"}]

    # El timestamp enviado por el cliente se conserva (UTC).
    stored = sorted(r["timestamp"] for r in rows)
    assert stored[0] == base and stored[-1] == base + timedelta(seconds=43)


async def test_plan_scenario_click_and_dwell_3_5s_are_persisted_with_user_hash(
    client: httpx.AsyncClient, ingest_path: str, anonymizer, unique_email: str, sql
) -> None:
    # Pasos del plan: clic en un recurso + permanencia de 3,5 s -> vaciado del búfer -> BD.
    id_hash = anonymizer.hash_user_id(unique_email)
    buffer = [
        {"raw_user_id": unique_email, "event_type": "CLICK", "course_id": "curso-plan",
         "payload": {"element_id": "material:MAT-001", "element_tag": "A", "x": 120, "y": 340, "page_url": "/c/curso-plan"}},
        {"raw_user_id": unique_email, "event_type": "DWELL_TIME", "course_id": "curso-plan",
         "payload": {"dwell_time_ms": 3500, "material_id": "MAT-001", "material_type": "MATERIAL"}},
    ]

    # Ejecución: vaciado del búfer en orden (como flushQueue del service worker).
    responses = [await client.post(ingest_path, json=event) for event in buffer]

    # Assertions: HTTP 200 OK y estructura JSONB vinculada al userHash (nunca al correo).
    assert [r.status_code for r in responses] == [200, 200]
    rows = await sql(
        "SELECT tipo_evento, payload_json FROM telemetria_logs WHERE id_hash = :h ORDER BY id_log", h=id_hash)
    assert [r["tipo_evento"] for r in rows] == ["CLICK", "DWELL_TIME"]
    assert rows[1]["payload_json"]["dwell_time_ms"] == 3500
    assert rows[0]["payload_json"]["element_id"] == "material:MAT-001"
    jsonb = await sql("SELECT jsonb_typeof(payload_json) AS t FROM telemetria_logs WHERE id_hash = :h", h=id_hash)
    assert {r["t"] for r in jsonb} == {"object"}


async def test_legacy_ingest_alias_still_accepts_events(client: httpx.AsyncClient, unique_email: str) -> None:
    # Compatibilidad: la ruta histórica /ingest sigue activa como alias de /event.
    event = {"raw_user_id": unique_email, "event_type": "CLICK", "course_id": "c-alias", "payload": {"element_id": "x"}}
    response = await client.post("/api/v1/telemetry/ingest", json=event)
    assert response.status_code == 200 and response.json()["status"] == "success"


async def test_ingest_never_persists_raw_identifier(
    client: httpx.AsyncClient, ingest_path: str, anonymizer, unique_email: str, sql
) -> None:
    # Privacidad por diseño (FERPA/GDPR): el correo en bruto no debe aparecer en ninguna tabla.
    event = {"raw_user_id": unique_email, "event_type": "CLICK", "course_id": "c-privacidad",
             "payload": {"element_id": "nav:stream", "note": f"contacto {unique_email}"}}
    response = await client.post(ingest_path, json=event)
    assert response.status_code == 200

    local_part = unique_email.split("@")[0]
    for table in ("usuarios_anonimizados", "telemetria_logs"):
        leaks = await sql(f"SELECT count(*) AS n FROM {table} t WHERE to_jsonb(t)::text ILIKE :needle", needle=f"%{local_part}%")
        assert leaks[0]["n"] == 0, f"fuga del identificador en {table}"
    stored = await sql("SELECT payload_json FROM telemetria_logs WHERE id_hash = :h", h=anonymizer.hash_user_id(unique_email))
    assert stored[0]["payload_json"]["note"] == "contacto [REDACTED_EMAIL]"


async def test_ingest_uses_gin_index_for_jsonb_containment(db_engine, sql) -> None:
    indexes = await sql("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_telemetria_logs_payload_gin'")
    assert len(indexes) == 1
    assert "USING gin" in indexes[0]["indexdef"] and "jsonb_path_ops" in indexes[0]["indexdef"]

    # Con pocas filas el planificador prefiere Seq Scan; se desactiva para comprobar que el índice es utilizable.
    async with db_engine.connect() as conn:
        await conn.execute(text("SET enable_seqscan = off"))
        plan = await conn.execute(text("EXPLAIN SELECT * FROM telemetria_logs WHERE payload_json @> '{\"material_id\": \"M01\"}'::jsonb"))
        plan_text = "\n".join(row[0] for row in plan)
    assert "ix_telemetria_logs_payload_gin" in plan_text


async def test_ingest_rejects_invalid_events_without_persisting(
    client: httpx.AsyncClient, ingest_path: str, anonymizer, unique_email: str, sql
) -> None:
    id_hash = anonymizer.hash_user_id(unique_email)
    invalid_events = [
        {"raw_user_id": unique_email, "event_type": "CLICK", "course_id": "c1", "payload": {}},                       # payload vacío
        {"raw_user_id": unique_email, "event_type": "DWELL_TIME", "course_id": "c1", "payload": {"material_id": "x"}},  # falta dwell_time_ms
        {"raw_user_id": unique_email, "event_type": "TELEPORT", "course_id": "c1", "payload": {"a": 1}},               # tipo inválido
        {"raw_user_id": "no-es@correo", "event_type": "CLICK", "course_id": "c1", "payload": {"a": 1}},                # correo inválido
    ]
    for event in invalid_events:
        response = await client.post(ingest_path, json=event)
        assert response.status_code == 422, event
        # El 422 no debe reflejar el identificador recibido (privacidad).
        assert unique_email not in response.text and "no-es@correo" not in response.text

    blank = await client.post(ingest_path, json={"raw_user_id": "   ", "event_type": "CLICK", "course_id": "c1", "payload": {"a": 1}})
    assert blank.status_code == 400

    assert await sql("SELECT 1 FROM telemetria_logs WHERE id_hash = :h", h=id_hash) == []
