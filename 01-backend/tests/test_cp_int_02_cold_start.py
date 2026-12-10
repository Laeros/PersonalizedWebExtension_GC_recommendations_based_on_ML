"""CP-INT-02 · Flujo de evaluación diagnóstica Cold-Start (RF-04) — lado servidor.

Flujo del plan: GET /api/v1/profile/status -> cold_start_required: true -> POST /api/v1/diagnostic
con 5 respuestas -> HTTP 201 Created -> perfil JSONB actualizado en usuarios_anonimizados -> la
bandera pasa a false. La inyección del ColdStartModal en el Shadow DOM y el cambio a panel colapsado
se verifican en el navegador (CP-SYS-01, pruebas 2 y 3).
"""
import httpx

DIAGNOSTIC_CREATED = 201
ANSWERS = {
    "experiencia_previa": "basica",
    "confianza_tema": "media",
    "formato_preferido": "video",
    "horas_semana": "3-5",
    "objetivo": "aprobar",
}


def first_event(email: str) -> dict:
    return {"raw_user_id": email, "event_type": "CLICK", "course_id": "curso-cs", "payload": {"element_id": "nav:stream"}}


async def test_cold_start_new_user_end_to_end_flow(
    client: httpx.AsyncClient, ingest_path: str, cold_start_path: str, profile_status_path: str,
    anonymizer, unique_email: str, sql,
) -> None:
    id_hash = anonymizer.hash_user_id(unique_email)

    # Precondición del plan: GET /api/v1/profile/status retorna cold_start_required: true.
    first = await client.post(ingest_path, json=first_event(unique_email))
    assert first.status_code == 200 and first.json()["cold_start_required"] is True
    status_before = await client.get(profile_status_path, params={"id_hash": id_hash})
    assert status_before.status_code == 200
    assert status_before.json()["registered"] is True and status_before.json()["cold_start_required"] is True
    assert (await sql("SELECT perfil_coldstart, is_coldstart_completed FROM usuarios_anonimizados WHERE id_hash = :h", h=id_hash))[0] == {
        "perfil_coldstart": None, "is_coldstart_completed": False}

    # Ejecución: envío de las 5 respuestas diagnósticas.
    response = await client.post(cold_start_path, json={"raw_user_id": unique_email, "quiz_answers": ANSWERS})

    # Assertions (HTTP): 201 Created.
    assert response.status_code == DIAGNOSTIC_CREATED
    body = response.json()
    assert body["status"] == "success" and body["id_hash"] == id_hash and body["cold_start_required"] is False

    # Assertions (BD): perfil JSONB actualizado y bandera completada.
    row = (await sql("SELECT perfil_coldstart, is_coldstart_completed FROM usuarios_anonimizados WHERE id_hash = :h", h=id_hash))[0]
    assert row["is_coldstart_completed"] is True
    assert row["perfil_coldstart"] == ANSWERS
    assert len(row["perfil_coldstart"]) == 5
    contained = await sql(
        "SELECT count(*) AS n FROM usuarios_anonimizados WHERE id_hash = :h AND perfil_coldstart @> CAST(:p AS jsonb)",
        h=id_hash, p='{"formato_preferido": "video"}')
    assert contained[0]["n"] == 1

    # Efecto posterior: ya no se solicita el diagnóstico (el panel queda habilitado).
    again = await client.post(ingest_path, json=first_event(unique_email))
    assert again.json()["cold_start_required"] is False
    assert (await client.get(profile_status_path, params={"id_hash": id_hash})).json()["cold_start_required"] is False


async def test_cold_start_creates_profile_for_unregistered_user(
    client: httpx.AsyncClient, cold_start_path: str, anonymizer, unique_email: str, sql
) -> None:
    id_hash = anonymizer.hash_user_id(unique_email)
    assert await sql("SELECT 1 FROM usuarios_anonimizados WHERE id_hash = :h", h=id_hash) == []

    response = await client.post(cold_start_path, json={"raw_user_id": unique_email, "quiz_answers": ANSWERS})

    assert response.status_code == DIAGNOSTIC_CREATED
    row = (await sql("SELECT perfil_coldstart, is_coldstart_completed FROM usuarios_anonimizados WHERE id_hash = :h", h=id_hash))[0]
    assert row == {"perfil_coldstart": ANSWERS, "is_coldstart_completed": True}


async def test_cold_start_requires_exactly_five_answers(
    client: httpx.AsyncClient, cold_start_path: str, anonymizer, unique_email: str, sql
) -> None:
    id_hash = anonymizer.hash_user_id(unique_email)
    four = dict(list(ANSWERS.items())[:4])
    six = {**ANSWERS, "extra": "x"}

    for answers in (four, six, {}):
        response = await client.post(cold_start_path, json={"raw_user_id": unique_email, "quiz_answers": answers})
        assert response.status_code == 422
        assert unique_email not in response.text

    assert await sql("SELECT 1 FROM usuarios_anonimizados WHERE id_hash = :h", h=id_hash) == []


async def test_cold_start_blank_identifier_returns_400(client: httpx.AsyncClient, cold_start_path: str) -> None:
    response = await client.post(cold_start_path, json={"raw_user_id": "   ", "quiz_answers": ANSWERS})
    assert response.status_code == 400


async def test_cold_start_resubmission_overwrites_profile(
    client: httpx.AsyncClient, cold_start_path: str, anonymizer, unique_email: str, sql
) -> None:
    id_hash = anonymizer.hash_user_id(unique_email)
    await client.post(cold_start_path, json={"raw_user_id": unique_email, "quiz_answers": ANSWERS})
    updated = {**ANSWERS, "experiencia_previa": "avanzada", "objetivo": "dominar_tema"}

    response = await client.post(cold_start_path, json={"raw_user_id": unique_email, "quiz_answers": updated})

    assert response.status_code == DIAGNOSTIC_CREATED
    rows = await sql("SELECT perfil_coldstart FROM usuarios_anonimizados WHERE id_hash = :h", h=id_hash)
    assert len(rows) == 1 and rows[0]["perfil_coldstart"] == updated


async def test_cold_start_answers_are_scrubbed_of_emails(
    client: httpx.AsyncClient, cold_start_path: str, anonymizer, unique_email: str, sql
) -> None:
    answers = {**ANSWERS, "objetivo": f"escribirme a {unique_email}"}
    await client.post(cold_start_path, json={"raw_user_id": unique_email, "quiz_answers": answers})

    row = (await sql("SELECT perfil_coldstart FROM usuarios_anonimizados WHERE id_hash = :h", h=anonymizer.hash_user_id(unique_email)))[0]
    assert row["perfil_coldstart"]["objetivo"] == "escribirme a [REDACTED_EMAIL]"


async def test_profile_status_for_unknown_hash_requires_cold_start_and_validates_format(
    client: httpx.AsyncClient, profile_status_path: str
) -> None:
    unknown = await client.get(profile_status_path, params={"id_hash": "0" * 64})
    assert unknown.status_code == 200
    assert unknown.json() == {"id_hash": "0" * 64, "registered": False, "is_coldstart_completed": False,
                              "cold_start_required": True, "fecha_registro": None}
    assert (await client.get(profile_status_path, params={"id_hash": "no-es-un-hash"})).status_code == 422


async def test_legacy_routes_remain_available_as_aliases(
    client: httpx.AsyncClient, anonymizer, unique_email: str
) -> None:
    # Compatibilidad: /telemetry/cold-start (200) y /users/{hash}/status siguen activos.
    legacy = await client.post("/api/v1/telemetry/cold-start", json={"raw_user_id": unique_email, "quiz_answers": ANSWERS})
    assert legacy.status_code == 200
    status = await client.get(f"/api/v1/users/{anonymizer.hash_user_id(unique_email)}/status")
    assert status.status_code == 200 and status.json()["cold_start_required"] is False
