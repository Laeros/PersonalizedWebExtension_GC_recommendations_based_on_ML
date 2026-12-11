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
    "telemetria_resumen": """SELECT id_hash, curso_id, tipo_evento, count(*) AS eventos, min(timestamp) AS primero,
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
