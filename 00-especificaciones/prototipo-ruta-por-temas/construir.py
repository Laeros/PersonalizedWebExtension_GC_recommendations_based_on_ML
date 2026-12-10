"""Ejecutar desde 01-backend:  .venv/Scripts/python ../00-especificaciones/prototipo-ruta-por-temas/construir.py

Genera y verifica las preguntas del tema de ejemplo y arma el prototipo HTML con los datos reales."""
import json
import os
from collections import Counter
from pathlib import Path

from app.services.silabo import gemini
from app.services.silabo.generacion import generar_preguntas, verificar_preguntas
from app.services.silabo.malla import Malla
from app.services.silabo.preparacion import normalizar_para_comparar, preparar

AQUI = Path(__file__).resolve().parent
D = AQUI / "datos"
RAIZ = AQUI.parents[1]
SIL = RAIZ / "00-especificaciones" / "Silabos"
malla = Malla.cargar(RAIZ / "00-especificaciones" / "Malla" / "malla-ingenieria-software-plan21.json")

CURSOS = [
    ("arquitectura", SIL / "Silabo-241-ARQUITECTURA.pdf", ["modelo-vista-controlador", "mvc", "capas"],
     "Clements et al., Documenting Software Architectures (2.ª ed.), sección 2.4; Ingeno, Software Architect's Handbook, secciones 7.2 a 7.8."),
    ("calculo", SIL / "1-SILABO DE ING- CALCULO I-2022-II.pdf", ["limites laterales", "limite de funciones", "limite"],
     "Aguilar y Bravo, Matemáticas Simplificadas (2.ª ed.), Cálculo Diferencial, capítulos 2 y 3, páginas 1162 a 1206."),
]

REGLAS = {
    "cita_no_literal": "cita que no aparece literalmente en el sílabo", "nivel_invalido": "nivel de Bloom inválido",
    "unidad_inexistente": "unidad que no existe en el sílabo", "unidad_sin_temas": "unidad sin temas",
    "prerrequisito_inexistente": "prerrequisito inexistente", "cita_repetida": "cita repetida de otro tema", "ciclo": "ciclo de prerrequisitos", "id_duplicado": "id repetido",
}


def elegir_tema(temas, claves):
    for clave in claves:
        for t in temas:
            if clave in normalizar_para_comparar(t["nombre"]):
                return t
    return temas[len(temas) // 2]


cursos = []
for nombre, pdf, claves, lectura in CURSOS:
    gen = json.loads((D / f"{nombre}.json").read_text(encoding="utf-8"))
    est, reg = gen["estructura"], gen["registro"]
    temas = [dict(t, unidad=u["numero"]) for u in est["unidades"] for t in u["temas"]]
    assert temas, f"{nombre}: no hay temas"
    demo = elegir_tema(temas, claves)
    prep = preparar(pdf)

    cache = D / f"preguntas_{nombre}.json"
    if cache.exists():
        q = json.loads(cache.read_text(encoding="utf-8"))
    else:
        lote = generar_preguntas(prep, demo, "básico", cantidad=5)
        modelo_q = gemini.ultimo_modelo_usado
        aceptadas, rechazadas = verificar_preguntas(prep, demo, lote)
        q = {"lote": lote, "aceptadas": aceptadas, "rechazadas": rechazadas, "modelo": modelo_q}
        cache.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")

    eventos = [f"Borrador generado con {gen['modelo']} en {gen['segundos']} s (incluye las rondas de reparación)."]
    pasada = 0
    for paso in reg["detalle"]:
        if "problemas" in paso and paso["ronda"] == 0:
            pasada += 1
            if pasada == 2:
                eventos.append("Revalidación con la regla nueva de citas repetidas:")
        if "problemas" in paso:
            cuenta = Counter(p["regla"] for p in paso["problemas"])
            if paso["problemas"]:
                eventos.append(f"Ronda {paso['ronda']}: el validador encontró " + ", ".join(f"{n} {REGLAS.get(r, r)}" for r, n in cuenta.items()) + ".")
            else:
                eventos.append(f"Ronda {paso['ronda']}: el validador no encontró problemas.")
        elif paso.get("correccion") == "unidades_eliminadas":
            eventos.append(f"Corrección sin IA: se eliminaron unidades que no existen en el sílabo ({', '.join(paso['unidades'])}).")
        elif paso.get("correccion") == "arista_de_ciclo_eliminada":
            eventos.append(f"Corrección sin IA: se quitó el prerrequisito {paso['prerrequisito']} de {paso['tema']} para romper un ciclo.")
    if reg["descartados"]:
        eventos.append(f"Descartados tras 2 rondas de reparación: {', '.join(reg['descartados'])}.")
    por_verbo = sum(t["fuente_nivel"] == "verbo" for t in temas)
    eventos.append(f"Nivel esperado: {por_verbo} de {len(temas)} temas por la tabla de verbos; el resto, propuesto por Gemini.")
    if (D / f"preguntas_{nombre}_intento1.json").exists():
        eventos.append("Primer lote de preguntas: las 5 se rechazaron porque no traían la expresión que SymPy necesita para verificar. Se hizo obligatoria en el esquema y se generó un lote nuevo.")
    for r in q.get("rechazadas_por_error_del_verificador", []):
        eventos.append(f"La pregunta {r['id']} se había rechazado por un error del verificador (no aceptaba «- » con espacio como lado del límite). Se corrigió el verificador y la pregunta pasó.")
    eventos.append(f"Preguntas del tema «{demo['nombre']}»: {len(q['lote']['preguntas'])} generadas, {len(q['aceptadas'])} aceptadas.")
    for r in q["rechazadas"]:
        eventos.append(f"Pregunta {r['id']} rechazada en la etapa {r['etapa']}: {r['motivo']}.")

    primeros = reg["problemas_por_ronda"][0] if reg["problemas_por_ronda"] else 0
    resumen = "sin correcciones" if primeros == 0 else f"{primeros} problema{'s' if primeros != 1 else ''} corregido{'s' if primeros != 1 else ''} por la autocorrección"
    md = gen["metadatos"]
    curso_malla = malla.cursos[md["codigo"]]
    cursos.append({
        "id": nombre, "nombre": curso_malla["nombre"], "codigo": md["codigo"], "periodo": md["periodo"], "tipo": gen["tipo"],
        "prerrequisito": " y ".join(malla.cursos[c]["nombre"] for c in malla.prerrequisitos(md["codigo"])) or md["prerrequisito_declarado"],
        "competencias_previas": md["competencias_previas"], "unidades": est["unidades"], "total_temas": len(temas),
        "nombres": {t["id"]: t["nombre"] for t in temas}, "demo_tema": demo["id"], "lectura": lectura,
        "aprendizaje": {"explicacion": q["lote"]["explicacion"], "ejemplo": q["lote"]["ejemplo"]},
        "preguntas": q["aceptadas"], "rechazadas": q["rechazadas"],
        "autocorreccion": {"problemas_por_ronda": reg["problemas_por_ronda"], "descartados": reg["descartados"], "resumen": resumen, "eventos": eventos},
    })
    print(nombre, "tema demo:", demo["nombre"], "| preguntas aceptadas:", len(q["aceptadas"]), "rechazadas:", [(r["etapa"], r["motivo"]) for r in q["rechazadas"]])

html = (AQUI / "plantilla.html").read_text(encoding="utf-8")
datos = json.dumps({"cursos": cursos}, ensure_ascii=False).replace("</", "<\\/")
(AQUI / "ruta-por-temas.html").write_text(html.replace("/*DATA*/null", datos), encoding="utf-8")
print("prototipo listo")
