"""La zona sin losa (vacío) y la doble altura como losa más alta (fase 1.2b, migración 0161) por HTTP de punta a punta contra Postgres real.

Dos excepciones que cruzan niveles (D-659 §10):
  · DOBLE ALTURA: las alturas viven en la losa (la zona), no en el espacio. En el nivel de abajo una losa más alta sobre la sala (una zona con su propia altura de piso a
    techo: dos entrepisos menos la losa) y sus muros la toman en lugar de la del nivel; en el de arriba una ZONA SIN LOSA (un vacío) descuenta su área, su concreto y su cimbra
    de la losa del nivel.
  · CUBO DE ESCALERA: la escalera se traza y se cuenta UNA sola vez en el nivel de abajo; en el de arriba el cubo es un vacío que descuenta de la losa y no vuelve a contar la escalera."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from decimal import Decimal

import httpx
import pytest

from tests.integracion.conftest import Escenario, nivel_de_la_hoja
from tests.integracion.test_escalera_endtoend import (  # noqa: F401
    _calculo,
    _catalogo_de_la_escalera,
    _escaleras,
)
from tests.integracion.test_espacios_endtoend import (  # noqa: F401
    _espacio,
    _rama_de_espacio,
)
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    _trazo,
    control,
    residente,
)
from tests.integracion.test_niveles_de_obra_endtoend import _catalogo, _poner
from tests.integracion.test_plantillas_de_prototipo_endtoend import (  # noqa: F401
    _medido,
    arbol,
)

API = "/api/v1"
D = Decimal
LOSA_N2 = "POLYGON((0 -4, 6 -4, 6 0, 0 0, 0 -4))"  # 24 m²
CUBO = "POLYGON((1 -3, 3 -3, 3 -1, 1 -1, 1 -3))"  # 4 m², dentro de la losa
FUERA = "POLYGON((20 -3, 22 -3, 22 -1, 20 -1, 20 -3))"  # 4 m², lejos de la losa
MURO = "LINESTRING(0 0, 5 0)"


async def _dos_niveles(control: httpx.AsyncClient, escenario: Escenario) -> tuple[str, str]:
    """Nivel 1 y Nivel 2 de la obra (entrepiso de 3.00 m y losa de 12 cm), cada uno con su hoja: devuelve (hoja del Nivel 1, hoja del Nivel 2)."""
    catalogo = await _catalogo(escenario)
    planos = []
    for clave, cota in (("pb", "0"), ("pa", "3.00")):
        nivel = await _poner(control, escenario, catalogo[clave], tipo="planta", cota_piso_m=cota, altura_entrepiso_m="3.00", espesor_losa_m="0.12")
        assert nivel.status_code == 200, nivel.text
        plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": clave, "archivo_url": f"e2e/{clave}.pdf"})).json()["id"]
        assert (await control.put(f"{API}/planos/{plano}/nivel", json={"nivel_de_obra_id": nivel.json()["id"]})).status_code == 200
        planos.append(plano)
    return planos[0], planos[1]


async def _zona(control: httpx.AsyncClient, plano: str, nombre: str, **cuerpo: object) -> dict:
    r = await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": nombre, **cuerpo})
    assert r.status_code == 201, r.text
    return r.json()


async def _poligono_de(control: httpx.AsyncClient, plano: str, zona: str, wkt: str) -> str:
    trazo = await _trazo(control, plano, wkt)
    assert (await control.put(f"{API}/trazos/{trazo}/losa", json={"zona_id": zona})).status_code == 200
    return trazo


async def _matriz(control: httpx.AsyncClient, zona: str) -> dict:
    r = await control.get(f"{API}/zonas-de-losa/{zona}/matriz")
    assert r.status_code == 200, r.text
    return r.json()


async def _altura_del_muro(control: httpx.AsyncClient, trazo: str) -> D:
    r = await control.get(f"{API}/trazos/{trazo}/muro")
    assert r.status_code == 200, r.text
    return D(str(r.json()["altura_efectiva_m"]))


async def _muro(control: httpx.AsyncClient, plano: str) -> str:
    r = await control.post(
        f"{API}/planos/{plano}/trazos",
        json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": MURO, "grosor_m": "0.15", "alineacion": "centro", "enlaces": []},
    )
    assert r.status_code == 201, r.text
    return r.json()["trazo_id"]


# ── Doble altura ────────────────────────────────────────────────────────────────────────────────────


async def test_doble_altura_la_losa_mas_alta_da_la_altura_a_sus_muros_y_el_vacio_del_nivel_2_descuenta_la_losa(control: httpx.AsyncClient, escenario: Escenario) -> None:
    n1, n2 = await _dos_niveles(control, escenario)

    # Nivel 1: la doble altura es una LOSA MÁS ALTA sobre la sala (una zona del nivel con su propia altura de piso a techo, 5.88 m = dos entrepisos menos la losa);
    # el espacio no lleva alturas. Los muros de la sala toman la de su zona (5.88 m) y los del resto del nivel, la del nivel (2.88 m).
    alta = await _zona(control, n1, "Sala doble altura", altura_libre_m="5.88")
    assert D(str(alta["altura_libre_m"])) == D("5.88") and alta["ajusta_altura_libre"] is True
    await _poligono_de(control, n1, alta["id"], "POLYGON((-1 -4, 6 -4, 6 1, -1 1, -1 -4))")
    de_la_sala = await _muro(control, n1)  # LINESTRING(0 0, 5 0): dentro de la zona alta
    fuera = (
        await control.post(
            f"{API}/planos/{n1}/trazos",
            json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(20 0, 25 0)", "grosor_m": "0.15", "alineacion": "centro", "enlaces": []},
        )
    ).json()["trazo_id"]
    r = (await control.get(f"{API}/trazos/{de_la_sala}/zonas-de-losa")).json()
    assert [(D(str(t["altura_m"])), t["origen_de_altura"]) for t in r["tramos"]] == [(D("5.88"), "zona")]
    r = (await control.get(f"{API}/trazos/{fuera}/zonas-de-losa")).json()
    assert [(D(str(t["altura_m"])), t["origen_de_altura"]) for t in r["tramos"]] == [(D("2.88"), "nivel")]
    assert await _altura_del_muro(control, fuera) == D("2.88")
    # Aplicar la zona al muro de la sala le fija los 5.88 m (la altura que ve la cantidad).
    assert (await control.post(f"{API}/trazos/{de_la_sala}/zonas-de-losa/aplicar")).status_code == 200
    assert await _altura_del_muro(control, de_la_sala) == D("5.88")

    # Nivel 2: la losa de 24 m² y, encima de la sala, el vacío de 4 m² (sin losa).
    losa = await _zona(control, n2, "Losa del nivel 2")
    await _poligono_de(control, n2, losa["id"], LOSA_N2)
    antes = await _matriz(control, losa["id"])
    assert antes["area_m2"] == pytest.approx(24.0) and antes["losas"][0]["area_descontada_m2"] == 0
    vacio = await _zona(control, n2, "Doble altura", sin_losa=True)
    assert vacio["sin_losa"] is True and alta["sin_losa"] is False
    await _poligono_de(control, n2, vacio["id"], CUBO)

    despues = await _matriz(control, losa["id"])
    assert despues["area_m2"] == pytest.approx(20.0)  # 24 − 4
    assert despues["losas"][0]["area_descontada_m2"] == pytest.approx(4.0)
    assert despues["concreto"]["geometrico_m3"] == pytest.approx(20.0 * 0.12)  # el volumen se descuenta con el área
    assert despues["cimbra"]["m2"] == pytest.approx(20.0)
    assert despues["conceptos"][0]["cantidad"] == pytest.approx(20.0)
    assert any("vacíos" in a for a in despues["advertencias"])
    # El vacío no genera nada de losa y avisa por qué.
    m_vacio = await _matriz(control, vacio["id"])
    assert m_vacio["area_m2"] == 0 and m_vacio["zona"]["sin_losa"] is True
    assert m_vacio["concreto"]["geometrico_m3"] == 0 and m_vacio["cimbra"]["m2"] == 0
    assert any("sin losa" in a for a in m_vacio["advertencias"])
    # Un vacío no lleva trabes ni nervaduras.
    r = await control.post(f"{API}/zonas-de-losa/{vacio['id']}/elementos", json={"elemento_clave": "T-1-15x25", "cantidad": 3})
    assert r.status_code == 422 and "sin losa" in r.text
    # El nombre sigue siendo único por nivel: otra zona del nivel 2 no repite «Doble altura» (y el nivel 1 sí puede usarlo).
    assert (await control.post(f"{API}/planos/{n2}/zonas-de-losa", json={"nombre": "doble altura", "sin_losa": True})).status_code == 422
    assert (await control.post(f"{API}/planos/{n1}/zonas-de-losa", json={"nombre": "Doble altura"})).status_code == 201

    # Quitar la marca devuelve el polígono a la losa: la del nivel 2 deja de descontar y el vacío cuenta como losa (4 m²); sin ninguna otra cosa que cambie.
    quitada = await control.put(f"{API}/zonas-de-losa/{vacio['id']}", json={"nombre": "Doble altura", "sin_losa": False})
    assert quitada.status_code == 200 and quitada.json()["sin_losa"] is False
    assert (await _matriz(control, losa["id"]))["area_m2"] == pytest.approx(24.0)
    assert (await _matriz(control, vacio["id"]))["area_m2"] == pytest.approx(4.0)
    # Un PUT que no trae la marca la conserva.
    assert (await control.put(f"{API}/zonas-de-losa/{vacio['id']}", json={"nombre": "Doble altura", "sin_losa": True})).json()["sin_losa"] is True
    assert (await control.put(f"{API}/zonas-de-losa/{vacio['id']}", json={"nombre": "Doble altura"})).json()["sin_losa"] is True


async def test_el_descuento_solo_toca_lo_que_el_vacio_cubre_y_no_cuenta_dos_veces_vacios_traslapados(control: httpx.AsyncClient, escenario: Escenario) -> None:
    _, n2 = await _dos_niveles(control, escenario)
    losa = await _zona(control, n2, "Losa")
    await _poligono_de(control, n2, losa["id"], LOSA_N2)
    vacio = await _zona(control, n2, "Vacío", sin_losa=True)
    # Un vacío lejos de la losa no descuenta nada.
    await _poligono_de(control, n2, vacio["id"], FUERA)
    assert (await _matriz(control, losa["id"]))["area_m2"] == pytest.approx(24.0)
    # Dos vacíos que se traslapan (1×1 a 3×3 y 2×2 a 4×4: traslape de 1 m²) descuentan la unión, 4 + 4 − 1 = 7 m², no 8.
    await _poligono_de(control, n2, vacio["id"], CUBO)
    otro = await _zona(control, n2, "Vacío 2", sin_losa=True)
    await _poligono_de(control, n2, otro["id"], "POLYGON((2 -2, 4 -2, 4 0, 2 0, 2 -2))")
    m = await _matriz(control, losa["id"])
    assert m["area_m2"] == pytest.approx(24.0 - 7.0) and m["losas"][0]["area_descontada_m2"] == pytest.approx(7.0)


async def test_un_vacio_no_da_altura_ni_cara_a_un_muro_y_no_se_marca_con_elementos(control: httpx.AsyncClient, escenario: Escenario) -> None:
    n1, _ = await _dos_niveles(control, escenario)
    zona = await _zona(control, n1, "Zona")
    await _poligono_de(control, n1, zona["id"], "POLYGON((0 -4, 6 -4, 6 4, 0 4, 0 -4))")
    r = await control.post(f"{API}/zonas-de-losa/{zona['id']}/elementos", json={"elemento_clave": "T-1-15x25", "cantidad": 3})
    assert r.status_code == 201, r.text
    # Con elementos de losa no se puede marcar sin losa.
    cuerpo = {"nombre": "Zona", "sin_losa": True}
    marcada = await control.put(f"{API}/zonas-de-losa/{zona['id']}", json=cuerpo)
    assert marcada.status_code == 422 and "elementos" in marcada.text
    assert (await control.delete(f"{API}/elementos-de-losa/{r.json()['id']}")).status_code == 204
    assert (await control.put(f"{API}/zonas-de-losa/{zona['id']}", json=cuerpo)).status_code == 200
    # Marcada sin losa, el polígono ya no es losa para el muro: sin zona, sin caras y con la altura del nivel.
    muro = await _muro(control, n1)
    resolucion = (await control.get(f"{API}/trazos/{muro}/zonas-de-losa")).json()
    assert resolucion["con_zona"] is False
    assert {t["origen_de_altura"] for t in resolucion["tramos"]} == {"nivel"}


async def test_un_vacio_no_exige_cotas_pero_no_lleva_escaleras_si_no_las_tiene(control: httpx.AsyncClient, escenario: Escenario) -> None:
    # La hoja nace en un nivel sin entrepiso ni espesor: una zona con losa los exige (422), un vacío no (su altura y su espesor salen nulos).
    plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "SC", "archivo_url": "e2e/sc.pdf"})).json()["id"]
    await nivel_de_la_hoja(plano)
    assert (await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Con losa"})).status_code == 422
    r = await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Cubo", "sin_losa": True})
    assert r.status_code == 201, r.text
    cubo = r.json()
    assert cubo["sin_losa"] is True and cubo["altura_libre_m"] is None and cubo["espesor_m"] is None and cubo["cota_inferior_m"] is None
    zonas = (await control.get(f"{API}/planos/{plano}/zonas-de-losa")).json()["zonas"]
    assert [z["nombre"] for z in zonas] == ["Cubo"]
    await _poligono_de(control, plano, cubo["id"], CUBO)
    m = await _matriz(control, cubo["id"])
    assert m["area_m2"] == 0 and m["zona"]["altura_libre_m"] is None
    assert (await control.post(_escaleras(cubo["id"]), json={})).status_code == 422
    # Con sus cotas ajustadas el vacío pasa a poder llevar escaleras; y marcarlo de nuevo como losa sin cotas se rechaza.
    assert (await control.put(f"{API}/zonas-de-losa/{cubo['id']}", json={"nombre": "Cubo", "sin_losa": False})).status_code == 422


# ── Cubo de escalera ────────────────────────────────────────────────────────────────────────────────


async def test_cubo_de_escalera_la_escalera_cuenta_una_vez_en_el_nivel_1_y_el_vacio_del_nivel_2_solo_descuenta_la_losa(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    n1, n2 = await _dos_niveles(control, escenario)
    est = await _catalogo_de_la_escalera(escenario)
    espacio = await _espacio(control, escenario.obra_id, "Escalera")
    rama = await _rama_de_espacio(escenario, arbol, "Escalera", est, "pza")
    assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [rama["rama"]]})).status_code == 200

    # Nivel 1: la escalera se traza y se cuenta aquí (zona del nivel de abajo).
    zona1 = await _zona(control, n1, "Escalera N1")
    escalera = await control.post(_escaleras(zona1["id"]), json={"espacio_id": espacio["id"]})
    assert escalera.status_code == 201, escalera.text
    contada = await _medido(control, escenario, rama["actividad"])
    assert contada is not None and contada > 0
    [item] = (await _calculo(control, zona1["id"]))["escaleras"]
    assert item["calculo"] is not None

    # Nivel 2: la losa y, sobre la escalera, el cubo (vacío) con el mismo espacio.
    losa = await _zona(control, n2, "Losa del nivel 2")
    await _poligono_de(control, n2, losa["id"], LOSA_N2)
    cubo = await _zona(control, n2, "Cubo de escalera", sin_losa=True)
    trazo_del_cubo = await _poligono_de(control, n2, cubo["id"], CUBO)
    assert (await control.put(f"{API}/trazos/{trazo_del_cubo}/espacio", json={"espacio_id": espacio["id"]})).status_code == 200
    assert (await control.post(f"{API}/obras/{escenario.obra_id}/tomas/sincronizar")).status_code in (200, 204)

    # La escalera sigue contada UNA vez (el cubo no la repite) y el cubo no escribe losa en la partida del espacio.
    assert await _medido(control, escenario, rama["actividad"]) == pytest.approx(contada)
    assert (await _calculo(control, cubo["id"]))["escaleras"] == []
    assert (await _calculo(control, zona1["id"]))["escaleras"][0]["calculo"]["conceptos"] == item["calculo"]["conceptos"]
    # La losa del nivel 2 descuenta el cubo (24 − 4) y el vacío no genera cantidades de losa.
    m = await _matriz(control, losa["id"])
    assert m["area_m2"] == pytest.approx(20.0) and m["concreto"]["geometrico_m3"] == pytest.approx(20.0 * 0.12)
    assert (await _matriz(control, cubo["id"]))["area_m2"] == 0
