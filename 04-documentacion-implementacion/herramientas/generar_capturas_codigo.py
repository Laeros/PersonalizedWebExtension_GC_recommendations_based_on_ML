"""Genera las páginas HTML de las capturas de código del documento de implementación.

Cada fragmento se lee del archivo fuente real (nada se copia a mano), con sus números de línea.
Después, capturar_html.mjs (03-pruebas-capitulo-IV/herramientas) fotografía cada página.

Uso (desde la raíz del proyecto):
    01-backend\\.venv\\Scripts\\python 04-documentacion-implementacion\\herramientas\\generar_capturas_codigo.py <dir_html>
    node 03-pruebas-capitulo-IV\\herramientas\\capturar_html.mjs <dir_html> 04-documentacion-implementacion\\capturas
"""
from __future__ import annotations

import ast
import html
import json
import sys
from pathlib import Path

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PowerShellLexer, PythonLexer, TypeScriptLexer

RAIZ = Path(__file__).resolve().parents[2]
ESTILO = "default"

CSS = """
* { box-sizing: border-box; }
body { margin: 0; padding: 24px; background: #eef1f5; font-family: "Segoe UI", Arial, sans-serif; }
#capture { width: 1180px; background: #fff; border: 1px solid #cfd6df; border-radius: 10px; overflow: hidden; }
.hdr { display: flex; align-items: center; gap: 12px; padding: 12px 16px; background: #1f2a44; color: #fff; }
.badge { background: #5266c4; border-radius: 6px; padding: 3px 9px; font-weight: 700; font-size: 14px; white-space: nowrap; }
.title { font-weight: 600; font-size: 15px; flex: 1; }
.file { font-family: Consolas, monospace; font-size: 12.5px; color: #c7d2fe; white-space: nowrap; }
.code { font-size: 13.5px; }
.code table { border-collapse: collapse; width: 100%; }
.code td.linenos { background: #f3f4f6; color: #8b95a5; text-align: right; padding: 8px 10px; user-select: none; border-right: 1px solid #e5e7eb; }
.code td.code { padding: 8px 14px; width: 100%; }
.code pre { margin: 0; font-family: Consolas, "Cascadia Mono", monospace; line-height: 1.45; white-space: pre; }
""" + HtmlFormatter(style=ESTILO).get_style_defs(".code")


def rango_python(ruta: Path, nombres: list[str]) -> tuple[int, int]:
    """Líneas de una o varias funciones o clases (Clase.metodo admitido), con sus decoradores."""
    arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    rangos = []
    for nombre in nombres:
        padre, _, hijo = nombre.rpartition(".")
        ambito = arbol.body
        if padre:
            ambito = next(n for n in arbol.body if isinstance(n, ast.ClassDef) and n.name == padre).body
        nodo = next(n for n in ambito if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign))
                    and (getattr(n, "name", None) == hijo
                         or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) == hijo for t in n.targets))))
        inicio = min([nodo.lineno] + [d.lineno for d in getattr(nodo, "decorator_list", [])])
        rangos.append((inicio, nodo.end_lineno))
    return min(a for a, _ in rangos), max(b for _, b in rangos)


def rango_llaves(lineas: list[str], marca: str) -> tuple[int, int]:
    """Desde la primera línea que contiene `marca` hasta que se cierran sus llaves (TypeScript/TSX)."""
    inicio = next(i for i, linea in enumerate(lineas) if marca in linea)
    profundidad, abierto = 0, False
    for fin in range(inicio, len(lineas)):
        for c in lineas[fin]:
            if c == "{":
                profundidad, abierto = profundidad + 1, True
            elif c == "}":
                profundidad -= 1
        if abierto and profundidad <= 0:
            break
    return inicio + 1, fin + 1


def rango_marcas(lineas: list[str], desde: str, hasta: str) -> tuple[int, int]:
    inicio = next(i for i, linea in enumerate(lineas) if desde in linea)
    fin = next(i for i in range(inicio, len(lineas)) if hasta in lineas[i])
    return inicio + 1, fin + 1


# Figuras del documento: (nombre del PNG, figura, título, archivo, selector)
# selector: {"py": [...]} | {"ts": "marca"} | {"desde": "...", "hasta": "..."}
FIGURAS = [
    ("B01_redaccion_docente", "Figura 1", "Etapa 0: retiro de los datos personales del docente",
     "01-backend/app/services/silabo/preparacion.py", {"py": ["_nombres_docente", "redactar"]}),
    ("B02_identidad_silabo", "Figura 2", "Etapa 0: identidad del sílabo (clave de la caché)",
     "01-backend/app/services/silabo/preparacion.py", {"py": ["hash_texto", "preparar"]}),
    ("B03_bloom_verbos", "Figura 3", "Nivel de Bloom esperado a partir de los verbos del sílabo",
     "01-backend/app/services/silabo/bloom.py", {"py": ["nivel_por_verbo", "nivel_maximo"]}),
    ("B04_cita_literal_ciclos", "Figura 4", "Etapa 2: anclaje por cita literal y detección de ciclos",
     "01-backend/app/services/silabo/validacion.py", {"py": ["cita_literal", "_ciclo"]}),
    ("B05_validar_estructura", "Figura 5", "Etapa 2: validación determinista del grafo de temas",
     "01-backend/app/services/silabo/validacion.py", {"py": ["validar_estructura"]}),
    ("B06_autocorreccion", "Figura 6", "Etapas 2 y 5: bucle de autocorrección y reparación acotada",
     "01-backend/app/services/silabo/generacion.py", {"py": ["autocorregir"]}),
    ("B07_sympy", "Figura 7", "Etapa 3 (procedimental): verificación exacta con SymPy",
     "01-backend/app/services/silabo/verificacion_sympy.py", {"py": ["verificar_ejercicio"]}),
    ("B08_verificar_preguntas", "Figura 8", "Etapas 2 a 4: verificación de cada lote de preguntas",
     "01-backend/app/services/silabo/generacion.py", {"py": ["verificar_preguntas"]}),
    ("B09_contenido_tema", "Figura 9", "Contenido de un tema con rondas de reposición y umbral mínimo",
     "01-backend/app/services/silabo/contenido.py", {"py": ["_con_reparacion", "contenido_tema"]}),
    ("B10_gemini_respaldo", "Figura 10", "Cliente de Gemini con cadena de modelos de respaldo",
     "01-backend/app/services/silabo/gemini.py", {"py": ["CADENA", "generar_json"]}),
    ("B11_modelos_ruta", "Figura 11", "Modelo de datos de la ruta por temas (PostgreSQL)",
     "01-backend/app/models/ruta.py", {"py": ["Silabo", "ContenidoRuta", "CursoEstudiante", "ProgresoTema"]}),
    ("B12_reglas_ruta", "Figura 12", "Reglas de la ruta: desbloqueo de temas y siguiente paso",
     "01-backend/app/services/ruta_logica.py", {"py": ["estados_temas", "siguiente_tema"]}),
    ("B13_nivel_repaso", "Figura 13", "Nivel alcanzado frente al esperado y decisión del repaso",
     "01-backend/app/services/ruta_logica.py", {"py": ["nivel_alcanzado", "alcanza", "conceptos", "decidir_repaso", "pregunta_publica"]}),
    ("B14_responder", "Figura 14", "Corrección en el servidor: la clave nunca llega al navegador",
     "01-backend/app/services/ruta_service.py", {"py": ["RutaService.responder"]}),
    ("B15_cerrar_tema", "Figura 15", "Cierre de tema, prueba de suficiencia y repaso recomendado",
     "01-backend/app/services/ruta_service.py", {"py": ["RutaService.cerrar"]}),
    ("B16_silabo_nuevo", "Figura 16", "Sílabo nuevo: caché por identidad y generación en segundo plano",
     "01-backend/app/services/silabo_service.py", {"py": ["recibir_pdf", "generar_en_segundo_plano"]}),
    ("B17_endpoints", "Figura 17", "Endpoints de la API de la ruta (FastAPI)",
     "01-backend/app/api/v1/endpoints/ruta.py", {"desde": "@router.post(\"/sesion\"", "hasta": "return await _ejecutar(svc.ruta(id_hash, silabo_id))"}),
    ("F01_leer_cursos", "Figura 18", "Lectura de las tarjetas de cursos de Classroom (sin API ni OAuth)",
     "02-extension-frontend/src/content/domObserver.ts", {"ts": "export function leerCursosClassroom"}),
    ("F02_ruta_permitida", "Figura 19", "Service worker: lista blanca de rutas y llamada a la API",
     "02-extension-frontend/src/services/rutaApi.ts", {"desde": "const RUTA_PERMITIDA", "hasta": "return pedir(ruta, init, RUTA_TIMEOUT_MS);"}),
    ("F03_validacion_mensajes", "Figura 20", "Service worker: validación del origen y de cada mensaje",
     "02-extension-frontend/src/background/serviceWorker.ts", {"desde": "function isExtensionRequest", "hasta": "return true; // respuesta asíncrona"}),
    ("F04_panel_identidad", "Figura 21", "Panel: seudonimización del estudiante y primera vista",
     "02-extension-frontend/src/components/ruta/PanelRuta.tsx", {"desde": "// Identidad: el correo", "hasta": "const atras = (): void"}),
    ("F05_quiz_responder", "Figura 22", "Comprobar: envío de la respuesta, retroalimentación y cierre",
     "02-extension-frontend/src/components/ruta/PantallaQuiz.tsx", {"desde": "const responder = async", "hasta": "const verif = q.verificacion"}),
    ("F06_cierre", "Figura 23", "Cierre de tema: el repaso como recomendación, nunca como riesgo",
     "02-extension-frontend/src/components/ruta/PantallaCierre.tsx", {"desde": "const esperado = NIVELES", "hasta": "{cierre.repaso === 'principal' ? <>"}),
    ("F07_shadow", "Figura 24", "Encapsulamiento del panel en Shadow DOM",
     "02-extension-frontend/src/components/ShadowContainer.tsx", {"ts": "export function withShadowContainer"}),
    ("D01_iniciar_demo", "Figura 25", "Demo: servidor PostgreSQL propio, semilla y backend",
     "01-backend/demo/iniciar_demo.ps1", {"desde": "if (-not (Test-Path (Join-Path $datos 'PG_VERSION')))", "hasta": "& $python -m uvicorn"}),
]


def fragmento(archivo: str, selector: dict) -> tuple[str, int, int]:
    ruta = RAIZ / archivo
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    if "py" in selector:
        a, b = rango_python(ruta, selector["py"])
    elif "ts" in selector:
        a, b = rango_llaves(lineas, selector["ts"])
    else:
        desde = selector["desde"].split("\n")[0]
        a, b = rango_marcas(lineas, desde, selector["hasta"])
    return "\n".join(lineas[a - 1:b]), a, b


def lexer_para(archivo: str):
    if archivo.endswith(".py"):
        return PythonLexer()
    if archivo.endswith(".ps1"):
        return PowerShellLexer()
    return TypeScriptLexer()


def main(salida: Path) -> None:
    salida.mkdir(parents=True, exist_ok=True)
    manifiesto, indice = [], []
    for nombre, figura, titulo, archivo, selector in FIGURAS:
        codigo, a, b = fragmento(archivo, selector)
        cuerpo = highlight(codigo, lexer_para(archivo), HtmlFormatter(style=ESTILO, linenos="table", linenostart=a))
        pagina = (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>"
                  f"<div id='capture'><div class='hdr'><span class='badge'>{figura}</span>"
                  f"<span class='title'>{html.escape(titulo)}</span><span class='file'>{html.escape(archivo)}:{a}-{b}</span></div>"
                  f"<div class='code'>{cuerpo}</div></div></body></html>")
        destino = salida / f"{nombre}.html"
        destino.write_text(pagina, encoding="utf-8")
        manifiesto.append({"name": nombre, "html": str(destino)})
        indice.append({"nombre": nombre, "figura": figura, "titulo": titulo, "archivo": archivo, "lineas": [a, b]})
        print(f"{figura}: {archivo}:{a}-{b}")
    (salida / "manifest.json").write_text(json.dumps(manifiesto, ensure_ascii=False, indent=1), encoding="utf-8")
    (salida / "indice.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
