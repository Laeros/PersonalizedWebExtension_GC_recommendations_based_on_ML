"""Pipeline del sílabo, partes deterministas (etapas 0, 2 y 3 sin IA).

Usa los sílabos reales de 00-especificaciones/Silabos y la malla transcrita. No requiere base de
datos ni conexión a internet. Por privacidad, las pruebas no contienen nombres de docentes:
comprueban que el nombre detectado en el original desaparece del texto redactado.
"""
from pathlib import Path

import pytest

from app.services.silabo.bloom import nivel_maximo, nivel_por_verbo
from app.services.silabo.malla import Malla
from app.services.silabo.preparacion import (
    extraer_texto_pdf,
    hash_texto,
    limpiar_texto,
    normalizar_para_comparar,
    preparar,
    redactar,
)
from app.services.silabo.validacion import cita_literal, validar_estructura, validar_pregunta
from app.services.silabo.verificacion_sympy import ExpresionNoPermitida, analizar, verificar_ejercicio

ESPEC = Path(__file__).resolve().parents[2] / "00-especificaciones"
SILABOS = ESPEC / "Silabos"
MALLA = ESPEC / "Malla" / "malla-ingenieria-software-plan21.json"

CASOS = {
    "1-SILABO DE ING- CALCULO I-2022-II.pdf": dict(codigo="3.2.4.21", periodo="2022-II", tipo="procedimental", previas=3),
    "Silabo-241-ARQUITECTURA.pdf": dict(codigo="3.5.1.21", periodo="2024-I", tipo="conceptual", previas=2),
}

requiere_archivos = pytest.mark.skipif(not (SILABOS.exists() and MALLA.exists()), reason="faltan los sílabos o la malla")


@pytest.fixture(scope="module")
def malla() -> Malla:
    return Malla.cargar(MALLA)


@pytest.fixture(scope="module", params=list(CASOS))
def silabo(request):
    ruta = SILABOS / request.param
    if not ruta.exists():
        pytest.skip(f"no existe {ruta.name}")
    original = limpiar_texto(extraer_texto_pdf(ruta))
    return request.param, original, preparar(ruta)


# --------------------------------------------------------------------------- etapa 0

@requiere_archivos
def test_redaccion_elimina_datos_del_docente(silabo):
    _, original, prep = silabo
    redaccion = redactar(original)
    assert redaccion.nombres_docente, "no se detectó el nombre del docente"
    assert redaccion.correos_eliminados >= 1
    assert "@" not in prep.texto_redactado
    for nombre in redaccion.nombres_docente:
        assert normalizar_para_comparar(nombre) not in normalizar_para_comparar(prep.texto_redactado)
        for parte in nombre.split():
            if len(parte) >= 3 and parte.lower() not in {"del", "las", "los"}:
                assert parte not in prep.texto_redactado.split()
    assert "[DOCENTE]" in prep.texto_redactado


@pytest.mark.parametrize("texto,apellido", [
    # Casos reales con nombres ficticios: apellido compuesto "del X" y apellido pasado a la línea siguiente.
    ("DOCENTE:\n\nPedro Gómez del Valle\nPráctica Dos CORREO: p.gomez@ejemplo.edu.pe\n", "Valle"),
    ("DOCENTE: Mg. Ana Ríos\nQuispe CORREO: a.rios@ejemplo.edu.pe\n", "Quispe"),
])
def test_redaccion_retira_apellidos_compuestos_y_partidos(texto, apellido):
    salida = redactar(texto).texto
    assert apellido not in salida and "@" not in salida and "[DOCENTE]" in salida


@requiere_archivos
def test_metadatos_detectados(silabo, malla):
    nombre, _, prep = silabo
    esperado = CASOS[nombre]
    md = prep.metadatos
    assert prep.dominio_institucional == "ulasalle.edu.pe"
    assert md.codigo == esperado["codigo"]
    assert md.periodo == esperado["periodo"]
    assert md.unidades == ["I", "II", "III", "IV"]
    assert len(md.competencias_previas) == esperado["previas"]
    # El prerrequisito declarado en el sílabo coincide con el de la malla.
    previos = [normalizar_para_comparar(malla.cursos[c]["nombre"]) for c in malla.prerrequisitos(md.codigo)]
    assert normalizar_para_comparar(md.prerrequisito_declarado) in previos


@requiere_archivos
def test_clasificacion_procedimental_o_conceptual(silabo):
    nombre, _, prep = silabo
    assert prep.tipo == CASOS[nombre]["tipo"]


@requiere_archivos
def test_identidad_estable_ante_cambios_de_formato(silabo):
    _, _, prep = silabo
    variante = prep.texto_redactado.replace("\n", "  \n ").upper()
    assert hash_texto(variante) == prep.hash_texto
    assert hash_texto(prep.texto_redactado + " Unidad adicional") != prep.hash_texto
    institucion, codigo, periodo, h = prep.identidad
    assert (institucion, codigo, periodo) == ("ulasalle.edu.pe", CASOS[silabo[0]]["codigo"], CASOS[silabo[0]]["periodo"])
    assert len(h) == 64


# --------------------------------------------------------------------------- malla

@requiere_archivos
def test_malla_sin_errores_estructurales(malla):
    assert malla.validar() == []
    assert len(malla.cursos) == 73


@requiere_archivos
@pytest.mark.parametrize("nombre_classroom,codigo", [
    ("ARQUITECTURA DE SOFTWARE 2024-I A", "3.5.1.21"),
    ("Cálculo 1", "3.2.4.21"),
    ("CALCULO II - Sección B", "3.3.7.21"),
    ("Seminario de Tesis 2", "3.10.4.21"),
    ("Base de Datos I", "3.5.3.21"),
    ("Curso 3.6.2.21 (grupo A)", "3.6.2.21"),
    # Classroom real (2026-12-10): el sufijo "ING-X" hacía fallar a los cursos de una sola palabra.
    ("Ciberseguridad ING-X", "3.10.1.21"),
    ("Cloud Computing ING-X", "3.10.3.21"),
    ("Seminario de Tesis II ING-X", "3.10.4.21"),
])
def test_emparejar_cursos_de_classroom(malla, nombre_classroom, codigo):
    resultado = malla.emparejar(nombre_classroom)
    assert resultado is not None and resultado.codigo == codigo


@requiere_archivos
def test_emparejar_rechaza_cursos_ajenos(malla):
    assert malla.emparejar("Club de ajedrez") is None


@pytest.mark.parametrize("nombre", ["Programación Web I", "Desarrollo Web"])
def test_emparejar_exige_que_las_palabras_distintivas_esten_en_la_malla(malla, nombre):
    # Caso real del demo: "Programación Web I" se emparejaba con "Lenguaje de Programación I" (similitud 0,58).
    assert malla.emparejar(nombre) is None


@requiere_archivos
def test_prerrequisitos_transitivos(malla):
    # Compiladores ← Teoría de la Computación ← Álgebra Abstracta ← Matemática Discreta
    assert malla.prerrequisitos("3.5.6.21", transitivos=True) == ["3.4.6.21", "3.3.4.21", "3.2.3.21"]


# --------------------------------------------------------------------------- Bloom

@pytest.mark.parametrize("frase,nivel", [
    ("Entender la importancia de las decisiones de diseño arquitectónico.", "Comprender"),
    ("Conocer la naturaleza de mecanismos de reutilización de software.", "Recordar"),
    ("Distinguir los diversos estilos arquitectónicos de software.", "Analizar"),
    ("Elaborar vistas arquitectónicas.", "Crear"),
    ("Desarrollar en el estudiante, habilidades para aplicar las funciones a la vida cotidiana.", "Aplicar"),
    ("Desarrollar en el estudiante, habilidades para resolver problemas de aplicación sobre límites.", "Aplicar"),
])
def test_nivel_por_verbo(frase, nivel):
    assert nivel_por_verbo(frase).nivel == nivel


def test_sin_verbo_claro_devuelve_none():
    # "uso" y "diseño" son sustantivos; el nivel lo propondrá Gemini.
    assert nivel_por_verbo("Desarrollar en el estudiante, técnicas y uso de la derivada en la modelación y diseño.") is None


def test_nivel_maximo_de_una_unidad():
    unidad_i = ["Entender la importancia de las decisiones.", "Elaborar vistas arquitectónicas.", "Conocer la reutilización."]
    assert nivel_maximo(unidad_i).nivel == "Crear"


# --------------------------------------------------------------------------- etapa 2

TEXTO = """UNIDAD I Funciones de variables reales
1 Funciones. Dominio, rango y gráfica de funciones.
2 Funciones especiales.
UNIDAD II Límite y continuidad de funciones
6 Límite de funciones. Limites laterales."""


def _tema(tid, cita, previos=(), nivel="Aplicar"):
    return {"id": tid, "nombre": tid, "cita": cita, "prerrequisitos": list(previos), "nivel_esperado": nivel}


def test_cita_literal_tolera_formato_pero_no_invenciones():
    assert cita_literal("dominio, RANGO y grafica\nde funciones", TEXTO)
    assert not cita_literal("Funciones de varias variables", TEXTO)
    assert not cita_literal("Funciones", TEXTO)  # demasiado corta para anclar un tema


def test_estructura_valida_no_tiene_problemas():
    borrador = {"unidades": [
        {"numero": "I", "temas": [_tema("t1", "Dominio, rango y gráfica de funciones"), _tema("t2", "Funciones especiales.", ["t1"])]},
        {"numero": "II", "temas": [_tema("t3", "Límite de funciones. Limites laterales", ["t2"])]},
    ]}
    assert validar_estructura(borrador, TEXTO, ["I", "II"]) == []


def test_cita_partida_con_guion_al_final_de_linea():
    # Caso real del sílabo de Arquitectura: "Modelo-Vista-\nControlador".
    assert cita_literal("Modelo-Vista-Controlador", "Arquitectura de capas. Modelo-Vista-\nControlador. Arquitectura")


def test_dos_temas_no_pueden_compartir_cita():
    # Caso real: al reparar el tema MVC, Gemini reutilizó la cita del tema "Arquitectura de capas".
    borrador = {"unidades": [{"numero": "I", "temas": [_tema("t1", "Funciones especiales."), _tema("t2", "Funciones especiales.")]},
                             {"numero": "II", "temas": [_tema("t3", "Límite de funciones. Limites laterales")]}]}
    assert [(p.item, p.regla) for p in validar_estructura(borrador, TEXTO, ["I", "II"])] == [("t2", "cita_repetida")]


def test_borrador_con_nivel_propuesto_es_valido():
    # Gemini devuelve "nivel_propuesto"; el nivel esperado definitivo se asigna después de validar.
    tema = _tema("t1", "Dominio, rango y gráfica de funciones")
    tema["nivel_propuesto"] = tema.pop("nivel_esperado")
    borrador = {"unidades": [{"numero": "I", "temas": [tema]}, {"numero": "II", "temas": [_tema("t2", "Límite de funciones. Limites laterales")]}]}
    assert validar_estructura(borrador, TEXTO, ["I", "II"]) == []


def test_estructura_detecta_unidad_inventada_cita_falsa_y_ciclo():
    # Caso real: la Evidencia 4 de Cálculo I menciona "Funciones de varias variables", que no es una unidad.
    borrador = {"unidades": [
        {"numero": "I", "temas": [_tema("t1", "Dominio, rango y gráfica de funciones", ["t2"]),
                                  _tema("t2", "Funciones especiales.", ["t1"], nivel="Memorizar")]},
        {"numero": "V", "temas": [_tema("t9", "Funciones de varias variables")]},
    ]}
    reglas = {(p.item, p.regla) for p in validar_estructura(borrador, TEXTO, ["I", "II"])}
    assert ("unidad:V", "unidad_inexistente") in reglas
    assert ("t9", "cita_no_literal") in reglas
    assert ("unidad:II", "unidad_sin_temas") in reglas
    assert ("t2", "nivel_invalido") in reglas
    assert any(regla == "ciclo" for _, regla in reglas)


def test_pregunta_valida_e_invalida():
    buena = {"id": "q1", "tema": "t1", "concepto": "dominio", "nivel_bloom": "Comprender", "enunciado": "¿Dominio de 1/x?",
             "opciones": ["R", "R - {0}", "(0, ∞)", "[0, ∞)"], "correcta": 1, "explicaciones": ["a", "b", "c", "d"]}
    assert validar_pregunta(buena, {"t1"}) == []
    mala = dict(buena, opciones=["R", "r", "(0, ∞)"], correcta=5, concepto="", tema="t7")
    reglas = {p.regla for p in validar_pregunta(mala, {"t1"})}
    assert {"opciones_cantidad", "opciones_repetidas", "correcta_invalida", "explicaciones", "tema_inexistente", "sin_concepto"} <= reglas


# --------------------------------------------------------------------------- etapa 3 (SymPy)

@pytest.mark.parametrize("spec", [
    {"operacion": "derivada", "expresion": "x^2*sin(x)", "respuesta": "2x*sin(x) + x^2*cos(x)", "distractores": ["2x*cos(x)", "x^2*cos(x)"]},
    {"operacion": "derivada", "expresion": "ln(x^2+1)", "respuesta": "2x/(x^2+1)"},
    {"operacion": "limite", "expresion": "sin(x)/x", "punto": "0", "respuesta": "1", "distractores": ["0", "oo"]},
    {"operacion": "limite", "expresion": "1/x", "punto": "0", "lado": "+", "respuesta": "oo"},
    {"operacion": "integral_indefinida", "expresion": "2x", "respuesta": "x^2 + C"},
    {"operacion": "evaluar", "expresion": "x^3 - 2x", "punto": "2", "respuesta": "4"},
    {"operacion": "resolver", "expresion": "x^2 - 5x + 6", "respuesta": ["2", "3"], "distractores": [["-2", "-3"]]},
    {"operacion": "limite", "expresion": "Abs(x-1)/(x-1)", "punto": "1", "lado": "+-", "respuesta": "no_existe", "distractores": ["1", "-1", "0"]},
    {"operacion": "limite", "expresion": "(x^2-9)/(x-3)", "punto": "3", "respuesta": "6", "distractores": ["0", "3", "no_existe"]},
])
def test_sympy_acepta_respuestas_correctas(spec):
    resultado = verificar_ejercicio(spec)
    assert resultado.valida, resultado.motivo


@pytest.mark.parametrize("spec,motivo", [
    ({"operacion": "derivada", "expresion": "x^2*sin(x)", "respuesta": "2x*cos(x)"}, "no coincide"),
    ({"operacion": "limite", "expresion": "sin(x)/x", "punto": "0", "respuesta": "0"}, "no coincide"),
    ({"operacion": "derivada", "expresion": "x^3", "respuesta": "3x^2", "distractores": ["3*x*x"]}, "también es correcto"),
    ({"operacion": "resolver", "expresion": "x^2 - 4", "respuesta": ["2"]}, "no coincide"),
    ({"operacion": "limite", "expresion": "Abs(x-1)/(x-1)", "punto": "1", "respuesta": "1"}, "no coincide"),
    ({"operacion": "limite", "expresion": "(x^2-9)/(x-3)", "punto": "3", "respuesta": "no_existe"}, "no coincide"),
])
def test_sympy_rechaza_respuestas_incorrectas(spec, motivo):
    resultado = verificar_ejercicio(spec)
    assert not resultado.valida and motivo in resultado.motivo


@pytest.mark.parametrize("entrada", ["__import__('os')", "x.__class__", "open(1)", "lambda: 1", "x; 1", "exec(1)"])
def test_sympy_rechaza_expresiones_no_permitidas(entrada):
    with pytest.raises(ExpresionNoPermitida):
        analizar(entrada)
