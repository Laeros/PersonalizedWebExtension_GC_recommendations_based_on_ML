"""Cierra todas las sesiones de la extensión de un estudiante (por ejemplo, si perdió su computadora).

Su avance se conserva: en cualquier computadora vuelve a entrar iniciando sesión con su cuenta de Google.
Con --borrar-datos se eliminan además todos sus datos (mismo efecto que «Retirarme del estudio»), útil en el demo.

Uso (desde 01-backend, con DATABASE_URL y SECRET_SALT del entorno donde está el piloto, los mismos de Render):
    .venv/Scripts/python -m scripts.cerrar_sesiones --env .env.produccion correo@ulasalle.edu.pe
    .venv/Scripts/python -m scripts.cerrar_sesiones correo@ulasalle.edu.pe --borrar-datos
El correo solo se usa para calcular el seudónimo; no se guarda ni se imprime.
"""
from __future__ import annotations

import asyncio
import sys

async def main(correo: str, borrar_datos: bool) -> None:
    # Importaciones aquí: la configuración se lee después de cargar --env.
    from sqlalchemy import delete

    from app.core.database import SessionLocal, dispose_engine
    from app.core.security import get_anonymizer_service
    from app.models.ruta import SesionExtension
    from app.models.user import UsuarioAnonimizado

    id_hash = get_anonymizer_service().hash_user_id(correo)
    async with SessionLocal() as s:
        if borrar_datos:
            resultado = await s.execute(delete(UsuarioAnonimizado).where(UsuarioAnonimizado.id_hash == id_hash))
        else:
            resultado = await s.execute(delete(SesionExtension).where(SesionExtension.id_hash == id_hash))
        await s.commit()
    await dispose_engine()
    if borrar_datos:
        print("Datos borrados." if resultado.rowcount else "Ese correo no tenía datos.")
    else:
        print(f"Sesiones cerradas: {resultado.rowcount}. El avance se conserva.")


if __name__ == "__main__":
    argumentos = [a for a in sys.argv[1:] if a != "--borrar-datos"]
    if "--env" in argumentos:  # por ejemplo: --env .env.produccion (DATABASE_URL y SECRET_SALT del piloto)
        i = argumentos.index("--env")
        from scripts.cargar_semilla import _cargar_env
        _cargar_env(__import__("pathlib").Path(argumentos[i + 1]))
        del argumentos[i:i + 2]
    if len(argumentos) != 1:
        print(__doc__)
        sys.exit(2)
    asyncio.run(main(argumentos[0], "--borrar-datos" in sys.argv))
