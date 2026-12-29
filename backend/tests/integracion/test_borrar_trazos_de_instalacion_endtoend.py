"""Borrar en el plano el punto de una salida, la línea de un recorrido o el punto de un origen: lo medido y los recorridos quedan al día en el mismo gesto."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.conftest import Escenario
from tests.integracion.test_matriz_de_losa_endtoend import _trazo, control, residente  # noqa: F401
from tests.integracion.test_muebles_de_instalacion_endtoend import (
    CLAVES,
    Obra,
    _linea,
    _obra,
    _salida,
    _sql,
    _trazados,
)
from tests.integracion.test_primer_artefacto_muro_endtoend import presupuesto  # noqa: F401
from tests.integracion.test_zapata_corrida_endtoend import _calibrar, _zona

# Los conceptos por metro que pagan el exceso de un recorrido, para que lo medido los muestre.
EXCESOS = tuple(f"EJ-{n}" for n in range(870, 877)) + tuple(f"EJ-{n}" for n in range(890, 899))


def _excesos(medido: dict[str, float]) -> float:
    return round(sum(v for k, v in medido.items() if k in EXCESOS), 3)


async def _obra_con_excesos(c: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> Obra:
    obra = Obra(c, escenario, presupuesto)
    await obra.casa.arbol(tuple(("PLANTA BAJA", ("INSTALACIONES",), k, u) for claves, u in ((CLAVES, "pza"), (EXCESOS, "ml")) for k in claves))
    obra.plano, zona = await _zona(c, escenario)
    await _calibrar(c, obra.plano)
    obra.zona = zona["id"]
    return obra


async def _borrar(c: httpx.AsyncClient, camino: str, trazo: str) -> None:
    if camino == "uno":
        r = await c.delete(f"{API}/trazos/{trazo}")
    else:
        r = await c.post(f"{API}/trazos/eliminar", json={"trazo_ids": [trazo]})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("camino", ["uno", "lote"])
async def test_borrar_el_punto_de_una_salida_deja_de_contarla_en_el_mismo_gesto(
    camino: str, control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    contacto = await _salida(obra, "instalaciones-electricas", "SAL-ELE", "POINT(1 1)", aparato="contacto")
    wc = await _salida(obra, "instalaciones-hidrosanitarias", "SAL-HID", "POINT(4 4)", aparato="wc", con_mueble=True)
    assert set(await obra.medido()) >= {"IEC-01011", "MSA-01010", "IHD-01040"}
    await _borrar(control, camino, contacto["trazo_id"])
    assert not any(k.startswith("IEC-") for k in await obra.medido())
    await _borrar(control, camino, wc["trazo_id"])
    assert await obra.medido() == {}


@pytest.mark.parametrize("camino", ["uno", "lote"])
async def test_borrar_la_linea_de_un_recorrido_deja_de_contarlo_en_el_mismo_gesto(
    camino: str, control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra_con_excesos(control, escenario, presupuesto)
    linea = await _trazo(control, obra.plano, "LINESTRING(0 0, 30 0)")
    await ok(await control.post(f"{API}/zonas-de-losa/{obra.zona}/instalaciones-electricas",
                                json={"elemento_clave": "REC-DUC", "trazo_id": linea, "tipo_de_ducto": "poliducto", "diametro": "1/2"}), 201)
    antes = await obra.medido()
    assert _excesos(antes) == 30, antes
    await _borrar(control, camino, linea)
    assert await obra.medido() == {}


async def _estado(obra: Obra) -> tuple[list[list[tuple[float, float]]], dict[str, float]]:
    return sorted([await _linea(t) for t in await obra.lineas()]), await obra.medido()


@pytest.mark.parametrize("camino", ["origen", "uno", "lote"])
async def test_borrar_el_punto_de_un_origen_rehace_los_recorridos_igual_que_quitar_el_origen(
    camino: str, control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra_con_excesos(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    cerca, lejos = await obra.origen("hidraulica", "POINT(10 0)"), await obra.origen("hidraulica", "POINT(40 0)")
    await obra.colocar("MUE-WC", "POINT(2 3)")
    await _salida(obra, "instalaciones-hidrosanitarias", "SAL-HID", "POINT(4 4)", aparato="lavamanos")
    puntos = {str(f["id"]): str(f["trazo_id"]) for f in await _sql("select id, trazo_id from origen_de_instalacion where plano_id = :p", p=obra.plano)}
    assert {x[1] for x in (await _estado(obra))[0]} == {(10, 0)} and len(await _trazados(obra)) == 2

    async def quitar(origen: str) -> None:
        if camino == "origen":
            assert (await control.delete(f"{API}/origenes-de-instalacion/{origen}")).status_code == 204
            await _borrar(control, "uno", puntos[origen])
        else:
            await _borrar(control, camino, puntos[origen])

    await quitar(cerca)
    lineas, medido = await _estado(obra)
    assert [x[1] for x in lineas] == [(40, 0)] * 2
    exceso = _excesos(medido)
    assert exceso > 0, medido
    await quitar(lejos)
    lineas, sin_origen = await _estado(obra)
    assert lineas == [] and await _trazados(obra) == {}
    assert _excesos(sin_origen) == 0 and sin_origen, sin_origen


async def test_quien_marco_el_punto_de_un_origen_lo_borra_y_los_recorridos_cambian_de_origen(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    punto = await _trazo(residente, obra.plano, "POINT(10 0)")
    r = await control.post(f"{API}/planos/{obra.plano}/origenes-de-instalacion", json={"servicio": "hidraulica", "trazo_id": punto, "nombre": ""})
    assert r.status_code == 201, r.text
    await obra.origen("hidraulica", "POINT(40 0)")
    await _salida(obra, "instalaciones-hidrosanitarias", "SAL-HID", "POINT(4 4)", aparato="lavamanos")
    await _borrar(residente, "uno", punto)
    assert [x[1] for x in (await _estado(obra))[0]] == [(40, 0)]


async def test_el_lote_nombra_las_lineas_que_se_fueron_con_su_mueble_aunque_no_se_pidieran(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("MUE-WC")
    await obra.origen("hidraulica", "POINT(10 0)")
    [wc] = await obra.colocar("MUE-WC", "POINT(2 3)")
    lineas = list(await _trazados(obra))
    r = await ok(await control.post(f"{API}/trazos/eliminar", json={"trazo_ids": [wc["trazo_id"]]}))
    assert r["eliminados"] == [wc["trazo_id"]] and r["con_su_mueble"] == lineas
