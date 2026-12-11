"""Material de repaso adaptativo: generación por concepto y lanzamiento en segundo plano (sin base de datos ni red)."""
import asyncio

from app.services import silabo_service
from app.services.ruta_logica import clave_repaso
from app.services.silabo import contenido

TEMA = {"id": "t13", "nombre": "Fundamentos de redes neuronales", "cita": "Fundamentos de redes neuronales",
        "conceptos": ["Perceptrón", "Función de activación"], "nivel_esperado": "Aplicar"}


def test_el_repaso_explica_solo_el_concepto_fallado_un_nivel_mas_abajo(monkeypatch):
    pedidos = []

    def falso(prep, tema, objetivo, encargo=None):
        pedidos.append((tema, objetivo, encargo))
        preguntas = [{"id": f"{tema['id']}-q{i}"} for i in range(1, 4)]
        return {"explicacion": "Otra forma de verlo.", "ejemplo": "1. Uno. 2. Dos.", "aceptadas": preguntas,
                "rechazadas": [], "registro": {}}

    monkeypatch.setattr(contenido, "_con_reparacion", falso)
    r = contenido.repaso_concepto(object(), TEMA, "Función de activación", "e4d96d50")

    tema, objetivo, encargo = pedidos[0]
    assert tema["conceptos"] == ["Función de activación"]
    assert tema["nivel_esperado"] == "Comprender"           # un nivel de Bloom por debajo de Aplicar
    assert tema["id"] == "t13-rpe4d96d50"                    # ids de preguntas que no chocan con las del tema
    assert objetivo == contenido.OBJETIVO_REPASO
    assert "«Función de activación»" in encargo and "no la repitas" in encargo
    assert r["concepto"] == "Función de activación" and r["estado"] == "completo" and len(r["preguntas"]) == 3


def test_con_pocas_preguntas_verificadas_el_repaso_queda_limitado(monkeypatch):
    monkeypatch.setattr(contenido, "_con_reparacion", lambda *a, **k: {
        "explicacion": "x", "ejemplo": "", "aceptadas": [{"id": "a"}], "rechazadas": [{"id": "b"}], "registro": {}})
    assert contenido.repaso_concepto(object(), TEMA, "Perceptrón", "aaaaaaaa")["estado"] == "contenido_limitado"


def test_un_tema_de_nivel_recordar_no_baja_de_comprender(monkeypatch):
    monkeypatch.setattr(contenido, "_con_reparacion", lambda prep, tema, *a, **k: {
        "explicacion": "", "ejemplo": "", "aceptadas": [], "rechazadas": [], "registro": {}, "nivel": tema["nivel_esperado"]})
    r = contenido.repaso_concepto(object(), {**TEMA, "nivel_esperado": "Recordar"}, "Perceptrón", "aaaaaaaa")
    assert r["nivel"] == "Comprender"


async def test_el_material_de_un_concepto_se_pide_una_sola_vez(monkeypatch):
    lanzados = []
    bloqueo = asyncio.Event()

    async def generar(silabo_id, tema_id, concepto, clave):
        lanzados.append(clave)
        await bloqueo.wait()
        silabo_service._REPASOS_EN_CURSO.discard((silabo_id, clave))

    monkeypatch.setattr(silabo_service, "_generar_repaso", generar)
    monkeypatch.setattr(silabo_service, "_REPASOS_EN_CURSO", set())

    primera = silabo_service.asegurar_repasos(8, "t13", ["Perceptrón", "Función de activación"])
    segunda = silabo_service.asegurar_repasos(8, "t13", ["Perceptrón"])  # otro estudiante falla lo mismo
    await asyncio.sleep(0)
    assert primera == [clave_repaso("t13", "Perceptrón"), clave_repaso("t13", "Función de activación")]
    assert segunda == []
    assert silabo_service.repaso_en_curso(8, clave_repaso("t13", "Perceptrón"))
    bloqueo.set()
    await asyncio.gather(*list(silabo_service._TAREAS))
    assert len(lanzados) == 2
    assert not silabo_service.repaso_en_curso(8, clave_repaso("t13", "Perceptrón"))


def test_tras_un_fallo_el_repaso_no_se_relanza_enseguida(monkeypatch):
    monkeypatch.setattr(silabo_service, "_REPASOS_EN_CURSO", set())
    monkeypatch.setattr(silabo_service, "_REPASOS_FALLIDOS", {(8, clave_repaso("t13", "Perceptrón")): silabo_service._ahora()})
    assert silabo_service.asegurar_repasos(8, "t13", ["Perceptrón"]) == []
