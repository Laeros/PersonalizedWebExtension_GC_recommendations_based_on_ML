"""Genera con Gemini el contenido completo del demo: pasos de los 40 temas, nivelación y retos de unidad.

Ejecutar desde 01-backend:  .venv/Scripts/python -m scripts.generar_contenido_demo
Se puede reanudar: lo que ya existe en demo/semilla/ no se vuelve a generar. Si Gemini agota la cuota,
el elemento se registra como fallido y se sigue con el siguiente; basta con volver a ejecutar el script.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

from app.services.silabo import gemini
from app.services.silabo.contenido import contenido_nivelacion, contenido_tema, reto_unidad
from app.services.silabo.malla import Malla
from app.services.silabo.preparacion import preparar

BACKEND = Path(__file__).resolve().parents[1]
RAIZ = BACKEND.parent
SALIDA = BACKEND / "demo" / "semilla"
PROTOTIPO = RAIZ / "00-especificaciones" / "prototipo-ruta-por-temas" / "datos"
SILABOS = RAIZ / "00-especificaciones" / "Silabos"

CURSOS = [
    ("arquitectura", "Silabo-241-ARQUITECTURA.pdf",
     "Clements et al., Documenting Software Architectures (2.ª ed.), sección 2.4; Ingeno, Software Architect's Handbook, secciones 7.2 a 7.8."),
    ("calculo", "1-SILABO DE ING- CALCULO I-2022-II.pdf",
     "Aguilar y Bravo, Matemáticas Simplificadas (2.ª ed.), Cálculo Diferencial, capítulos 2 y 3."),
]


def log(msg: str) -> None:
    linea = f"{time.strftime('%H:%M:%S')} {msg}"
    print(linea, flush=True)
    with (SALIDA / "progreso.log").open("a", encoding="utf-8") as f:
        f.write(linea + "\n")


def guardar(ruta: Path, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)


def paso(ruta: Path, nombre: str, funcion) -> None:
    if ruta.exists():
        return
    inicio = time.time()
    try:
        datos = funcion()
    except Exception as e:  # cuota agotada, red, JSON inválido: se registra y se sigue
        log(f"FALLO {nombre}: {type(e).__name__}: {str(e)[:300]}")
        (SALIDA / "errores.log").open("a", encoding="utf-8").write(f"--- {nombre}\n{traceback.format_exc()}\n")
        return
    datos["segundos"] = round(time.time() - inicio)
    guardar(ruta, datos)
    n = len(datos.get("comprobar", datos.get("preguntas", [])))
    log(f"ok {nombre}: {n} preguntas, {len(datos.get('practicar', []))} de práctica, estado {datos.get('estado')}, "
        f"{datos['segundos']} s, modelos {datos.get('registro', {}).get('modelos')}")


def main() -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    malla = Malla.cargar(RAIZ / "00-especificaciones" / "Malla" / "malla-ingenieria-software-plan21.json")
    solo = set(sys.argv[1:])  # opcional: limitar a "arquitectura" o "calculo"
    for cid, pdf, lectura in CURSOS:
        if solo and cid not in solo:
            continue
        prep = preparar(SILABOS / pdf)
        gen = json.loads((PROTOTIPO / f"{cid}.json").read_text(encoding="utf-8"))
        md = gen["metadatos"]
        previos = [malla.cursos[c]["nombre"] for c in malla.prerrequisitos(md["codigo"])]
        dir_curso = SALIDA / cid
        guardar(dir_curso / "curso.json", {
            "id": cid, "codigo": md["codigo"], "nombre": malla.cursos[md["codigo"]]["nombre"], "periodo": md["periodo"],
            "tipo": gen["tipo"], "prerrequisitos": previos, "competencias_previas": md["competencias_previas"],
            "lectura": lectura, "hash_texto": prep.hash_texto, "unidades": gen["estructura"]["unidades"],
            "autocorreccion_estructura": gen["registro"], "modelo_estructura": gen["modelo"],
        })
        log(f"== {cid}: {sum(len(u['temas']) for u in gen['estructura']['unidades'])} temas")
        for unidad in gen["estructura"]["unidades"]:
            for tema in unidad["temas"]:
                paso(dir_curso / "temas" / f"{tema['id']}.json", f"{cid}/{tema['id']} {tema['nombre']}",
                     lambda t=tema: contenido_tema(prep, t))
        items = [(f"n{i + 1}", f"Repaso de {p}", "curso_prerrequisito") for i, p in enumerate(previos)]
        items += [(f"n{len(previos) + i + 1}", c, "competencia_previa") for i, c in enumerate(md["competencias_previas"])]
        for nid, titulo, origen in items:
            paso(dir_curso / "nivelacion" / f"{nid}.json", f"{cid}/{nid} {titulo[:50]}",
                 lambda n=nid, t=titulo, o=origen: contenido_nivelacion(prep, n, t, o))
        for unidad in gen["estructura"]["unidades"]:
            paso(dir_curso / "retos" / f"{unidad['numero']}.json", f"{cid}/reto {unidad['numero']}",
                 lambda u=unidad: reto_unidad(prep, u))
    log("fin de la pasada")


if __name__ == "__main__":
    main()
