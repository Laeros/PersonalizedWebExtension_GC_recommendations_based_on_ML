"""Reglas de la ruta por temas (secciones 6 y 7 de la especificación), sin base de datos."""
from datetime import date

import pytest

from app.services import ruta_logica as L

UNIDADES = [
    {"numero": "I", "temas": [
        {"id": "t1", "nombre": "A", "prerrequisitos": []},
        {"id": "t2", "nombre": "B", "prerrequisitos": ["t1"]},
        {"id": "t3", "nombre": "C", "prerrequisitos": []},
    ]},
    {"numero": "II", "temas": [{"id": "t4", "nombre": "D", "prerrequisitos": ["t2", "t3"]}]},
]


def test_estados_iniciales_desbloquean_solo_temas_sin_prerrequisitos():
    assert L.estados_temas(UNIDADES, {}) == {"t1": "disponible", "t2": "bloqueado", "t3": "disponible", "t4": "bloqueado"}


def test_saltar_por_suficiencia_desbloquea_igual_que_completar():
    estados = L.estados_temas(UNIDADES, {"tema:t1": "saltado_por_suficiencia", "tema:t2": "completado",
                                         "tema:t3": "en_curso"})
    assert estados == {"t1": "saltado", "t2": "completado", "t3": "en_curso", "t4": "bloqueado"}
    assert L.siguiente_tema(UNIDADES, estados)["id"] == "t3"


def test_siguiente_tema_prefiere_la_proxima_evaluacion():
    estados = L.estados_temas(UNIDADES, {})
    assert L.siguiente_tema(UNIDADES, estados)["id"] == "t1"
    assert L.siguiente_tema(UNIDADES, estados, prioridad={"t3"})["id"] == "t3"


@pytest.mark.parametrize("aciertos,total,esperado,nivel", [
    (5, 5, "Analizar", "Analizar"), (4, 5, "Analizar", "Analizar"), (3, 5, "Analizar", "Aplicar"),
    (2, 5, "Analizar", "Comprender"), (0, 5, "Comprender", "Recordar"), (0, 0, "Aplicar", "Recordar"),
])
def test_nivel_alcanzado_con_umbrales_provisionales(aciertos, total, esperado, nivel):
    assert L.nivel_alcanzado(aciertos, total, esperado) == nivel


def test_conceptos_dominados_y_por_reforzar():
    preguntas = [{"id": "q1", "concepto": "Modelo"}, {"id": "q2", "concepto": "Vista"}, {"id": "q3", "concepto": "Modelo"}]
    assert L.conceptos(preguntas, {"q1": True, "q2": True, "q3": False}) == (["Vista"], ["Modelo"])


@pytest.mark.parametrize("fraccion,pistas,fallidas,rf,decision", [
    (1.0, 0, 0, True, None), (0.4, 0, 0, False, "principal"), (0.6, 0, 0, True, "principal"),
    (0.6, 0, 0, False, "secundaria"), (0.6, 3, 0, False, "principal"), (0.8, 0, 0, True, "secundaria"),
])
def test_el_repaso_nunca_se_impone_y_rf_solo_decide_si_es_principal(fraccion, pistas, fallidas, rf, decision):
    assert L.decidir_repaso(fraccion, pistas, fallidas, rf) == decision


def test_semana_actual_y_visto_en_clase():
    assert L.semana_actual(date(2026, 3, 16), date(2026, 3, 16)) == 1
    assert L.semana_actual(date(2026, 3, 16), date(2026, 4, 6)) == 4
    assert L.semana_actual(date(2026, 3, 16), date(2026, 3, 1)) is None
    assert L.semana_actual(date(2024, 3, 18), date(2026, 12, 1)) is None  # periodo ya terminado
    assert L.primera_semana("9-12") == 9 and L.primera_semana("Del 16 de agosto") == 16


def test_la_pregunta_publica_no_revela_la_clave():
    q = {"id": "q1", "concepto": "c", "enunciado": "e", "opciones": ["a", "b", "c", "d"], "correcta": 2,
         "explicaciones": ["x"] * 4, "pistas": ["p1", "p2", "p3"], "verificacion": {"metodo": "sympy"}}
    publica = L.pregunta_publica(q, con_pistas=True)
    assert "correcta" not in publica and "explicaciones" not in publica
    assert publica["pistas"] == ["p1", "p2", "p3"] and publica["verificacion"] == "sympy"
