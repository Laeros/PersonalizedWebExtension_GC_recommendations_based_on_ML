"""Genera con Gemini la ruta completa de cada sílabo de una carpeta (estructura, temas, nivelación y retos).

Uso (desde 01-backend):
    .venv/Scripts/python -m scripts.generar_silabos <carpeta con PDFs> <carpeta de salida>
Ejemplo para el piloto:
    .venv/Scripts/python -m scripts.generar_silabos ../00-especificaciones/Silabos/2025-II piloto/semilla

Se puede reanudar: lo ya guardado no se vuelve a generar. Si Gemini agota la cuota o falla la red, el elemento se
registra como fallido y se sigue; basta con volver a ejecutar el script. La salida tiene el mismo formato que
demo/semilla, así que se carga con `python -m scripts.cargar_semilla <carpeta de salida>`.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

from app.services.silabo import gemini
from app.services.silabo.contenido import contenido_nivelacion, contenido_tema, reto_unidad
from app.services.silabo.generacion import generar_estructura
from app.services.silabo.malla import Malla
from app.services.silabo.preparacion import preparar

RAIZ = Path(__file__).resolve().parents[2]


class Generador:
    def __init__(self, salida: Path) -> None:
        self.salida = salida
        salida.mkdir(parents=True, exist_ok=True)

    def log(self, msg: str) -> None:
        linea = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        print(linea, flush=True)
        with (self.salida / "progreso.log").open("a", encoding="utf-8") as f:
            f.write(linea + "\n")

    @staticmethod
    def guardar(ruta: Path, datos: dict) -> None:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(ruta)

    def paso(self, ruta: Path, nombre: str, funcion) -> bool:
        if ruta.exists():
            return True
        inicio = time.time()
        consumo = gemini.Consumo()
        try:
            datos = gemini.medir(consumo, funcion)
        except Exception as e:  # cuota, red, JSON inválido: se registra y se sigue
            self.log(f"FALLO {nombre}: {type(e).__name__}: {str(e)[:300]}")
            with (self.salida / "errores.log").open("a", encoding="utf-8") as f:
                f.write(f"--- {nombre}\n{traceback.format_exc()}\n")
            return False
        if isinstance(datos, dict):
            datos["segundos"] = round(time.time() - inicio)
            datos["consumo"] = consumo.a_dict()
        self.guardar(ruta, datos)
        n = len(datos.get("comprobar", datos.get("preguntas", []))) if isinstance(datos, dict) else 0
        self.log(f"ok {nombre}: {n} preguntas, estado {datos.get('estado') if isinstance(datos, dict) else '-'}, "
                 f"{round(time.time() - inicio)} s")
        return True

    def curso(self, pdf: Path, malla: Malla) -> None:
        prep = preparar(pdf)
        md = prep.metadatos
        if not md.codigo or not md.periodo:
            self.log(f"OMITIDO {pdf.name}: no se detectó el código o el periodo")
            return
        dir_curso = self.salida / md.codigo
        ruta_curso = dir_curso / "curso.json"
        if not ruta_curso.exists():
            self.log(f"== {pdf.name}: generando estructura de {md.codigo}")
            inicio = time.time()
            consumo = gemini.Consumo()
            try:
                estructura, registro = gemini.medir(consumo, generar_estructura, prep)
            except Exception as e:
                self.log(f"FALLO estructura {md.codigo}: {type(e).__name__}: {str(e)[:300]}")
                return
            previos = [malla.cursos[c]["nombre"] for c in malla.prerrequisitos(md.codigo)] if md.codigo in malla.cursos else []
            self.guardar(ruta_curso, {
                "id": md.codigo, "codigo": md.codigo,
                "nombre": malla.cursos.get(md.codigo, {}).get("nombre") or md.nombre_curso or md.codigo,
                "periodo": md.periodo, "tipo": prep.tipo, "prerrequisitos": previos,
                "competencias_previas": md.competencias_previas, "lectura": None, "hash_texto": prep.hash_texto,
                "unidades": estructura["unidades"], "autocorreccion_estructura": registro.__dict__,
                "modelo_estructura": gemini.ultimo_modelo_usado, "segundos_estructura": round(time.time() - inicio),
                "consumo_estructura": consumo.a_dict(),
            })
            temas = sum(len(u["temas"]) for u in estructura["unidades"])
            self.log(f"ok estructura {md.codigo}: {temas} temas en {len(estructura['unidades'])} unidades, "
                     f"problemas por ronda {registro.problemas_por_ronda}, descartados {registro.descartados}")
        curso = json.loads(ruta_curso.read_text(encoding="utf-8"))
        unidades = curso["unidades"]
        for unidad in unidades:
            for tema in unidad["temas"]:
                self.paso(dir_curso / "temas" / f"{tema['id']}.json", f"{md.codigo}/{tema['id']} {tema['nombre'][:50]}",
                          lambda t=tema: contenido_tema(prep, t))
        items = [(f"n{i + 1}", f"Repaso de {p}", "curso_prerrequisito") for i, p in enumerate(curso["prerrequisitos"])]
        items += [(f"n{len(items) + i + 1}", c, "competencia_previa") for i, c in enumerate(curso["competencias_previas"])]
        for nid, titulo, origen in items:
            self.paso(dir_curso / "nivelacion" / f"{nid}.json", f"{md.codigo}/{nid} {titulo[:50]}",
                      lambda n=nid, t=titulo, o=origen: contenido_nivelacion(prep, n, t, o))
        for unidad in unidades:
            self.paso(dir_curso / "retos" / f"{unidad['numero']}.json", f"{md.codigo}/reto {unidad['numero']}",
                      lambda u=unidad: reto_unidad(prep, u))


def main() -> None:
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    origen, salida = Path(sys.argv[1]), Path(sys.argv[2])
    malla = Malla.cargar(RAIZ / "00-especificaciones" / "Malla" / "malla-ingenieria-software-plan21.json")
    g = Generador(salida)
    for pdf in sorted(origen.glob("*.pdf")):
        g.curso(pdf, malla)
    g.log("fin de la pasada")


if __name__ == "__main__":
    main()
