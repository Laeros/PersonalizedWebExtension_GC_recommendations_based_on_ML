"""Exporta los datos del piloto a CSV para el análisis estadístico del capítulo de resultados.

Uso (desde 01-backend):
    .venv/Scripts/python -m scripts.exportar_piloto --env .env.produccion ../05-piloto/exportaciones/2027-03-15
Genera un CSV por tabla. Los participantes aparecen solo con su seudónimo (id_hash); no hay correos ni nombres.
La carpeta 05-piloto/exportaciones/ está en .gitignore: estos datos no se suben al repositorio.
"""
from __future__ import annotations

import asyncio
import csv
import json
import os
import sys
from pathlib import Path

_ELEMENTOS_CON_CONSUMO = """WITH elementos AS (
        SELECT silabo_id, tipo, datos->'consumo' AS c FROM contenido_ruta WHERE datos ? 'consumo'
        UNION ALL
        SELECT id, 'estructura', datos->'consumo_estructura' FROM silabos WHERE datos ? 'consumo_estructura')"""

CONSULTAS = {
    "participantes": """SELECT u.id_hash, u.fecha_registro, p.consentimiento_version, p.consentimiento_fecha,
                               (SELECT count(*) FROM sesiones_extension x WHERE x.id_hash = u.id_hash) AS sesiones
                        FROM usuarios_anonimizados u JOIN participantes p USING (id_hash) ORDER BY u.fecha_registro""",
    "cursos_estudiante": """SELECT c.id_hash, s.codigo, s.nombre AS curso, s.periodo, c.fecha_inicio, c.nivelacion, c.creado
                            FROM cursos_estudiante c JOIN silabos s ON s.id = c.silabo_id ORDER BY c.creado""",
    "progreso_tema": """SELECT p.id_hash, s.codigo, p.clave, p.estado, p.paso, p.nivel_alcanzado, p.repaso_recomendado,
                               p.actualizado
                        FROM progreso_tema p JOIN silabos s ON s.id = p.silabo_id ORDER BY p.actualizado""",
    "resultados_quiz": """SELECT r.id_hash, s.codigo, r.clave, r.pregunta_id, r.tipo, r.elegida, r.correcta, r.intento,
                                 r.pistas_usadas, r.tiempo_ms, r.creado
                          FROM resultados_quiz r JOIN silabos s ON s.id = r.silabo_id ORDER BY r.creado""",
    "respuestas_sus": "SELECT id_hash, respuestas, puntaje, creado FROM respuestas_sus ORDER BY creado",
    # Aprendizaje adaptativo: estado de cada concepto por estudiante y rondas de repaso (las respuestas de repaso
    # están en resultados_quiz con tipo = 'repaso').
    "dominio_concepto": """SELECT d.id_hash, s.codigo, d.clave, d.concepto, d.estado, d.aciertos, d.fallos, d.racha,
                                  d.repasos, d.proximo_repaso, d.actualizado
                           FROM dominio_concepto d JOIN silabos s ON s.id = d.silabo_id ORDER BY d.actualizado""",
    "reportes_pregunta": """SELECT r.id_hash, s.codigo, r.clave, r.pregunta_id, r.motivo, r.creado
                            FROM reportes_pregunta r JOIN silabos s ON s.id = r.silabo_id ORDER BY r.creado""",
    # Costo de la IA: tokens que Gemini informó al generar cada elemento (estructura del sílabo, temas, nivelación,
    # retos y material de repaso). Solo hay datos de lo generado desde que se registra el consumo (2026-12-13).
    "consumo_gemini": f"""{_ELEMENTOS_CON_CONSUMO}
                          SELECT s.codigo, s.nombre AS curso, s.periodo, e.tipo, count(*) AS elementos,
                                 sum((e.c->>'llamadas')::int) AS llamadas, sum((e.c->>'fallidas')::int) AS fallidas,
                                 sum((e.c->>'entrada')::bigint) AS tokens_entrada,
                                 sum((e.c->>'salida')::bigint) AS tokens_salida,
                                 sum((e.c->>'pensamiento')::bigint) AS tokens_pensamiento
                          FROM elementos e JOIN silabos s ON s.id = e.silabo_id
                          GROUP BY s.codigo, s.nombre, s.periodo, e.tipo ORDER BY s.codigo, e.tipo""",
    "consumo_gemini_por_modelo": f"""{_ELEMENTOS_CON_CONSUMO}
                          SELECT s.codigo, m.key AS modelo, sum((m.value->>'llamadas')::int) AS llamadas,
                                 sum((m.value->>'entrada')::bigint) AS tokens_entrada,
                                 sum((m.value->>'salida')::bigint) AS tokens_salida,
                                 sum((m.value->>'pensamiento')::bigint) AS tokens_pensamiento
                          FROM elementos e JOIN silabos s ON s.id = e.silabo_id,
                               jsonb_each(e.c->'por_modelo') AS m
                          GROUP BY s.codigo, m.key ORDER BY s.codigo, m.key""",
    "telemetria_resumen":"""SELECT id_hash, curso_id, tipo_evento, count(*) AS eventos, min(timestamp) AS primero,
                                    max(timestamp) AS ultimo
                             FROM telemetria_logs GROUP BY id_hash, curso_id, tipo_evento ORDER BY id_hash""",
}


async def main(salida: Path) -> None:
    from sqlalchemy import text

    from app.core.database import SessionLocal, dispose_engine

    salida.mkdir(parents=True, exist_ok=True)
    async with SessionLocal() as s:
        for nombre, consulta in CONSULTAS.items():
            resultado = await s.execute(text(consulta))
            columnas = list(resultado.keys())
            filas = resultado.all()
            with (salida / f"{nombre}.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(columnas)
                for fila in filas:
                    w.writerow([json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in fila])
            print(f"{nombre}.csv: {len(filas)} filas")
    await dispose_engine()


if __name__ == "__main__":
    argumentos = sys.argv[1:]
    if "--env" in argumentos:
        i = argumentos.index("--env")
        from scripts.cargar_semilla import _cargar_env
        _cargar_env(Path(argumentos[i + 1]))
        del argumentos[i:i + 2]
    if len(argumentos) != 1:
        print(__doc__)
        sys.exit(2)
    os.environ.setdefault("SECRET_SALT", "solo-para-exportar-no-seudonimiza-nada-0000")
    asyncio.run(main(Path(argumentos[0])))
