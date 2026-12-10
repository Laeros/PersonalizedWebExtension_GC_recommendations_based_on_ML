"""Carga en PostgreSQL (local o Neon) el contenido generado de una o varias carpetas de semilla.

Uso (desde 01-backend):
    .venv/Scripts/python -m scripts.cargar_semilla piloto/semilla demo/semilla
Toma DATABASE_URL del entorno (acepta la cadena de Neon tal cual) y crea las tablas si faltan. Se puede repetir:
actualiza lo que ya existe y no toca el progreso de los estudiantes. Para usar la base del piloto sin escribir la
cadena en la terminal, guárdala en 01-backend/.env.produccion (no se sube al repositorio) y ejecuta con
    .venv/Scripts/python -m scripts.cargar_semilla --env .env.produccion piloto/semilla
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path


def _cargar_env(ruta: Path) -> None:
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*([A-Z_]+)\s*=\s*(.+)", linea)
        if m:
            os.environ[m.group(1)] = m.group(2).strip().strip("\"'")


async def main(carpetas: list[Path]) -> None:
    from app.core.database import SessionLocal, dispose_engine, init_db
    from app.services.silabo_service import cargar_semilla

    await init_db()
    async with SessionLocal() as session:
        for carpeta in carpetas:
            for dir_curso in sorted(p for p in carpeta.iterdir() if (p / "curso.json").exists()):
                silabo_id, n = await cargar_semilla(session, dir_curso)
                print(f"{carpeta.name}/{dir_curso.name}: sílabo {silabo_id}, {n} elementos de contenido")
    await dispose_engine()


if __name__ == "__main__":
    argumentos = sys.argv[1:]
    if "--env" in argumentos:
        i = argumentos.index("--env")
        _cargar_env(Path(argumentos[i + 1]))
        del argumentos[i:i + 2]
    if not argumentos:
        print(__doc__)
        sys.exit(2)
    os.environ.setdefault("SECRET_SALT", "solo-para-cargar-la-semilla-no-seudonimiza-nada")
    asyncio.run(main([Path(a) for a in argumentos]))
