"""Carga en PostgreSQL el contenido generado en demo/semilla/ (crea las tablas si faltan).

Ejecutar desde 01-backend:  .venv/Scripts/python -m scripts.cargar_semilla_demo
Usa DATABASE_URL y SECRET_SALT de 01-backend/.env. Se puede repetir: actualiza lo que ya existe.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from app.core.database import SessionLocal, dispose_engine, init_db
from app.services.silabo_service import cargar_semilla

SEMILLA = Path(__file__).resolve().parents[1] / "demo" / "semilla"


async def main() -> None:
    await init_db()
    async with SessionLocal() as session:
        for dir_curso in sorted(p for p in SEMILLA.iterdir() if (p / "curso.json").exists()):
            silabo_id, n = await cargar_semilla(session, dir_curso)
            print(f"{dir_curso.name}: sílabo {silabo_id}, {n} elementos de contenido cargados")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
