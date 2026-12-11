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


# --------------------------------------------------------------------------- aprendizaje adaptativo

HOY = date(2027, 4, 5)


def test_un_concepto_nunca_fallado_queda_dominado_con_el_primer_acierto():
    d = L.actualizar_dominio(None, True, HOY)
    assert d["estado"] == "dominado" and d["proximo_repaso"] is None
    assert L.motivo_repaso(d, HOY) is None


def test_un_fallo_deja_el_concepto_por_reforzar_y_disponible_desde_hoy():
    d = L.actualizar_dominio(None, False, HOY)
    assert d["estado"] == "por_reforzar" and d["proximo_repaso"] == HOY
    assert L.motivo_repaso(d, HOY) == "reforzar"
    assert L.escalon(d) == 1


def test_recuperar_un_concepto_fallado_exige_aciertos_seguidos():
    d = L.actualizar_dominio(None, False, HOY)
    d = L.actualizar_dominio(d, True, HOY)
    assert d["estado"] == "en_progreso"  # un acierto tras el fallo aún no basta
    d = L.actualizar_dominio(d, True, HOY)
    assert d["estado"] == "dominado" and d["racha"] == L.RACHA_DOMINIO


def test_la_escalera_sube_con_cada_ronda_que_no_recupera_el_concepto():
    d = L.actualizar_dominio(None, False, HOY)
    assert L.escalon(d) == 1
    d = L.cerrar_ronda(L.actualizar_dominio(d, False, HOY), HOY)
    assert L.escalon(d) == 2 and d["proximo_repaso"] == HOY
    d = L.cerrar_ronda(L.actualizar_dominio(d, False, HOY), HOY)
    assert L.escalon(d) == 3
    d = L.cerrar_ronda(L.actualizar_dominio(d, False, HOY), HOY)
    assert L.escalon(d) == 3  # el último escalón no sube más


def test_un_concepto_recuperado_vuelve_con_repaso_espaciado_creciente():
    from datetime import timedelta

    d = L.actualizar_dominio(None, False, HOY)
    for _ in range(L.RACHA_DOMINIO):
        d = L.actualizar_dominio(d, True, HOY)
    d = L.cerrar_ronda(d, HOY)
    assert d["proximo_repaso"] == HOY + timedelta(days=L.INTERVALOS_REPASO_DIAS[0])
    assert L.motivo_repaso(d, HOY) is None
    assert L.motivo_repaso(d, HOY + timedelta(days=1)) == "espaciado"
    assert L.escalon(d) == 1
    d = L.cerrar_ronda(L.actualizar_dominio(d, True, HOY), HOY)
    assert d["proximo_repaso"] == HOY + timedelta(days=L.INTERVALOS_REPASO_DIAS[1])
    for _ in range(len(L.INTERVALOS_REPASO_DIAS)):
        d = L.cerrar_ronda(L.actualizar_dominio(d, True, HOY), HOY)
    assert d["proximo_repaso"] is None  # consolidado: ya no se programa


def test_fallar_en_el_repaso_espaciado_lo_devuelve_a_reforzar():
    d = L.cerrar_ronda(L.actualizar_dominio(L.actualizar_dominio(L.actualizar_dominio(None, False, HOY), True, HOY), True, HOY), HOY)
    d = L.actualizar_dominio(d, False, HOY)
    assert d["estado"] == "por_reforzar" and L.escalon(d) == 2  # recaída: no empieza de cero


def _q(pid, concepto):
    return {"id": pid, "concepto": concepto, "enunciado": pid, "opciones": ["a", "b", "c", "d"], "pistas": ["p1", "p2", "p3"]}


def test_el_repaso_prefiere_preguntas_no_vistas_y_solo_repite_si_no_quedan():
    banco = [
        ("repaso:t1:aaaaaaaa", _q("rp1", "X"), "Sesgo"),       # material de repaso: el concepto lo fija la fila
        ("tema:t1", _q("q1", "Sesgo"), "Sesgo"),
        ("tema:t1", _q("q2", "Sesgo"), "Sesgo"),
        ("tema:t1", _q("q3", "Pesos"), "Pesos"),
    ]
    elegidas = L.elegir_preguntas(["Sesgo", "Pesos"], banco, respondidas={"q1", "q3"})
    assert [(e["id"], e["clave"], e["vista"]) for e in elegidas] == [
        ("rp1", "repaso:t1:aaaaaaaa", False), ("q2", "tema:t1", False), ("q3", "tema:t1", True)]
    assert all(e["pistas"] for e in elegidas) and all("correcta" not in e for e in elegidas)


def test_claves_de_repaso():
    clave = L.clave_repaso("t13", "Función de activación")
    assert clave.startswith("repaso:t13:") and len(clave) <= 40
    assert clave == L.clave_repaso("t13", "  función de activación ")
    assert L.clave_de_dominio(clave) == "tema:t13"
    assert L.clave_de_dominio("tema:t2") == "tema:t2"
    assert L.preguntas_de({"comprobar": [1], "practicar": [2], "preguntas": [3]}, "repaso") == [1, 2, 3]
