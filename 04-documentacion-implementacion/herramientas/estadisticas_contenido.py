"""Métricas de la autocorrección sobre el contenido generado para el demo (01-backend/demo/semilla).

Uso (desde la raíz):  01-backend\\.venv\\Scripts\\python 04-documentacion-implementacion\\herramientas\\estadisticas_contenido.py
Imprime una tabla en Markdown por curso y guarda el detalle en 04-documentacion-implementacion/estadisticas_contenido.json.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SEMILLA = RAIZ / "01-backend" / "demo" / "semilla"


def resumen_curso(dir_curso: Path) -> dict:
    curso = json.loads((dir_curso / "curso.json").read_text(encoding="utf-8"))
    total_temas = sum(len(u["temas"]) for u in curso["unidades"])
    r = {"curso": curso["nombre"], "codigo": curso["codigo"], "tipo": curso["tipo"], "temas_en_ruta": total_temas,
         "elementos": Counter(), "estados": Counter(), "generadas": 0, "aceptadas": 0, "aceptadas_primera_ronda": 0,
         "rechazadas_por_etapa": Counter(), "metodo": Counter(), "rondas_reparacion": 0, "segundos": 0, "modelos": Counter()}
    for carpeta in ("temas", "nivelacion", "retos"):
        for archivo in sorted((dir_curso / carpeta).glob("*.json")) if (dir_curso / carpeta).exists() else []:
            d = json.loads(archivo.read_text(encoding="utf-8"))
            r["elementos"][carpeta] += 1
            r["estados"][d.get("estado", "?")] += 1
            reg = d.get("registro", {})
            r["generadas"] += reg.get("generadas", 0)
            r["aceptadas_primera_ronda"] += reg.get("aceptadas_primera_ronda", 0) or 0
            r["rondas_reparacion"] += reg.get("rondas_reparacion", 0)
            r["segundos"] += d.get("segundos", 0)
            r["modelos"].update(m for m in reg.get("modelos", []) if m)
            preguntas = d.get("comprobar", []) + d.get("practicar", []) + d.get("preguntas", [])
            r["aceptadas"] += len(preguntas)
            r["metodo"].update((q.get("verificacion") or {}).get("metodo", "?") for q in preguntas)
            r["rechazadas_por_etapa"].update(str(x.get("etapa")) for x in d.get("rechazadas", []))
    return {k: (dict(v) if isinstance(v, Counter) else v) for k, v in r.items()}


def main() -> None:
    cursos = [resumen_curso(d) for d in sorted(SEMILLA.iterdir()) if (d / "curso.json").exists()]
    (RAIZ / "04-documentacion-implementacion" / "estadisticas_contenido.json").write_text(
        json.dumps(cursos, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in cursos:
        print(f"\n{c['curso']} ({c['codigo']}, {c['tipo']}): {json.dumps(c, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
