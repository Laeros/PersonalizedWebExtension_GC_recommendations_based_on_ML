"""Genera la estructura de temas de un sílabo y la guarda en JSON (ejecutar desde 01-backend: generar.py <pdf> <nombre>; tarda ~12 min)."""
import json
import sys
import time

from app.services.silabo import gemini
from app.services.silabo.generacion import generar_estructura
from app.services.silabo.preparacion import preparar

from pathlib import Path

OUT = Path(__file__).resolve().parent / "datos"
pdf, nombre = sys.argv[1], sys.argv[2]
t = time.time()
prep = preparar(pdf)
est, reg = generar_estructura(prep)
json.dump({"metadatos": prep.metadatos.__dict__, "tipo": prep.tipo, "modelo": gemini.ultimo_modelo_usado,
           "segundos": round(time.time() - t), "estructura": est, "registro": reg.__dict__},
          open(f"{OUT}/{nombre}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
n = sum(len(u["temas"]) for u in est["unidades"])
print(nombre, f"{time.time() - t:.0f}s", "modelo:", gemini.ultimo_modelo_usado, "temas:", n,
      "problemas por ronda:", reg.problemas_por_ronda, "descartados:", reg.descartados, flush=True)
