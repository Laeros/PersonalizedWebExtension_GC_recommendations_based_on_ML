"""Guarda la preparación (etapa 0, sin IA) de sílabos cargados desde una semilla, para el repaso adaptativo.

Los sílabos de las semillas se generaron antes de que la base guardara el texto ya redactado. Sin ese texto no se
puede pedir a Gemini el material de repaso de un concepto fallado (el repaso funciona igual, con el material del
tema). Este script vuelve a ejecutar la etapa 0 sobre los PDF locales y la guarda SOLO si el hash del texto coincide
con el del sílabo cargado, para no mezclar versiones. Solo se guarda el texto redactado: nunca datos del docente.

Uso (desde 01-backend):
    .venv/Scripts/python -m scripts.completar_preparacion --env .env.produccion ../00-especificaciones/Silabos
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from scripts.cargar_semilla import _cargar_env


async def main(pdfs: list[Path]) -> None:
    from sqlalchemy import select

    from app.core.database import SessionLocal, dispose_engine
    from app.models.ruta import Silabo
    from app.services.silabo.preparacion import preparar
    from app.services.silabo_service import _prep_a_dict

    async with SessionLocal() as session:
        for pdf in pdfs:
            prep = preparar(pdf.read_bytes())
            md = prep.metadatos
            silabo = (await session.execute(select(Silabo).where(
                Silabo.codigo == md.codigo, Silabo.periodo == md.periodo))).scalars().first()
            if silabo is None:
                print(f"{pdf.name}: sin sílabo cargado para {md.codigo} {md.periodo}")
                continue
            if silabo.hash_texto != prep.hash_texto:
                print(f"{pdf.name}: el hash no coincide con el sílabo {silabo.id}; no se toca")
                continue
            if "preparacion" in silabo.datos:
                print(f"{pdf.name}: el sílabo {silabo.id} ya tenía su preparación")
                continue
            silabo.datos = {**silabo.datos, "preparacion": _prep_a_dict(prep)}
            await session.commit()
            print(f"{pdf.name}: preparación guardada en el sílabo {silabo.id} ({md.codigo} {md.periodo})")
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
    os.environ.setdefault("SECRET_SALT", "solo-para-completar-la-preparacion-no-seudonimiza-nada")
    rutas = [Path(a) for a in argumentos]
    archivos = sorted(p for r in rutas for p in ([r] if r.is_file() else r.rglob("*.pdf")))
    asyncio.run(main(archivos))
