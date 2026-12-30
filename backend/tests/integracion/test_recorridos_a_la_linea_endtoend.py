"""Los recorridos que llegan a una línea principal (I2) por HTTP: terminan en el punto de la línea al que se llega con menos tubo, y al tocarla se rehacen."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.conftest import Escenario
from tests.integracion.test_autotrazo_de_instalaciones_endtoend import (
    _cuarto,
    _geometria,
    _recorridos,
)
from tests.integracion.test_lineas_principales_endtoend import AFR, obra_con_lineas
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    control,
    costos,
    residente,
)
from tests.integracion.test_muebles_de_instalacion_endtoend import Obra, _salida
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    presupuesto,  # noqa: F401
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

CLAVES = (*AFR, "IHD-01040", "IHD-02040", "MSA-01010", "ISN-01040")


async def _hid(o: Obra, punto: str) -> dict[str, Any]:
    return await _salida(o, "instalaciones-hidrosanitarias", "SAL-HID", punto, aparato="wc", con_mueble=True)


async def _los_recorridos(o: Obra) -> list[list[list[float]]]:
    """La línea de cada recorrido de agua, en un orden que no depende de cuál se creó primero."""
    return sorted([await _geometria(o.c, o.plano, r["trazo_id"]) for r in await _recorridos(o.c, "hidraulica", o.zona)])


async def _linea_fria(o: Obra, wkt: str) -> dict[str, Any]:
    [x] = await o.colocar("LIN-AFR", wkt)
    return x


async def test_sin_muros_va_con_un_codo_a_la_linea_y_no_necesita_origen(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, *CLAVES)
    antes = await _hid(obra, "POINT(5 3)")
    assert "Falta marcar la toma o el hidroneumático, o trazar la línea de agua, en esta hoja" in antes["autotrazo"]["aviso"]
    await _linea_fria(obra, "LINESTRING(0 0, 20 0)")
    assert await _los_recorridos(obra) == [[[5.0, 3.0], [5.0, 0.0]]]
    # El drenaje no llega a la línea de agua.
    san = await _salida(obra, "instalaciones-hidrosanitarias", "SAL-SAN", "POINT(5.2 3)", aparato="wc")
    assert "trazar la línea de drenaje" in san["autotrazo"]["aviso"] and san["autotrazo"]["recorridos"] == []
    otra = await _hid(obra, "POINT(12 0)")
    assert otra["autotrazo"]["aviso"] == "La salida está sobre la línea: no necesita recorrido." and otra["autotrazo"]["recorridos"] == []


async def test_por_los_muros_llega_al_punto_de_la_linea_con_menos_tubo_y_se_rehace_al_mover_la_linea(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, *CLAVES)
    await _cuarto(control, obra.plano)
    await obra.origen("hidraulica", "POINT(9.5 1)")
    await _hid(obra, "POINT(1 0.5)")
    al_origen = [[[1.0, 0.5], [1.0, 0.0], [10.0, 0.0], [10.0, 1.0], [9.5, 1.0]]]
    assert await _los_recorridos(obra) == al_origen
    linea = await _linea_fria(obra, "LINESTRING(6 5, 9 5)")
    assert await _los_recorridos(obra) == [[[1.0, 0.5], [1.0, 0.0], [0.0, 0.0], [0.0, 6.0], [6.0, 6.0], [6.0, 5.0]]]
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [linea["trazo_id"]], "dx": "0", "dy": "-4"})
    assert r.status_code == 200, r.text
    assert await _los_recorridos(obra) == [[[1.0, 0.5], [1.0, 0.0], [6.0, 0.0], [6.0, 1.0]]]
    # Más cerca de la línea que de cualquier muro: va directo.
    await _hid(obra, "POINT(7.5 2.5)")
    assert [[7.5, 2.5], [7.5, 1.0]] in await _los_recorridos(obra)


@pytest.mark.parametrize("como", ["borrar_el_trazo", "borrar_varios", "quitar_el_artefacto", "apagarlo"])
async def test_al_quedarse_sin_linea_los_recorridos_y_las_cantidades_vuelven_al_origen(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], como: str
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, *CLAVES)
    await _cuarto(control, obra.plano)
    await obra.origen("hidraulica", "POINT(9.5 1)")
    await _hid(obra, "POINT(1 0.5)")
    lineas_de_antes = await obra.lineas()
    geometria, medido = await _los_recorridos(obra), await obra.medido()
    tramos = [await _linea_fria(obra, "LINESTRING(1 5, 3 5)"), await _linea_fria(obra, "LINESTRING(3 5, 6 5)")]
    assert await _los_recorridos(obra) != geometria
    ids = [t["trazo_id"] for t in tramos]
    if como == "borrar_el_trazo":
        for t in ids:
            assert (await control.delete(f"{API}/trazos/{t}")).status_code in (200, 204)
    elif como == "borrar_varios":
        r = await control.post(f"{API}/trazos/eliminar", json={"trazo_ids": ids})
        assert r.status_code in (200, 204), r.text
    elif como == "quitar_el_artefacto":
        for t in ids:
            assert (await control.delete(f"{API}/trazos/{t}/artefacto")).status_code == 204
    else:
        uid = obra.muebles["LIN-AFR"]["elementos"][0]["uid"]
        for t in tramos:
            await ok(await control.put(f"{API}/artefactos-colocados/{t['id']}", json={"opciones": {uid: {"va": False}}}))
    assert await _los_recorridos(obra) == geometria
    assert await obra.medido() == medido
    if como.startswith("borrar"):
        assert await obra.lineas() == lineas_de_antes


async def test_el_recorrido_a_mano_no_se_toca_y_el_que_no_cambia_de_forma_no_se_reescribe(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, *CLAVES)
    await obra.origen("hidraulica", "POINT(20 0)")
    await _hid(obra, "POINT(2 3)")
    [a_mano] = await _recorridos(control, "hidraulica", obra.zona)
    r = await control.put(f"{API}/recorridos-de-instalacion/{a_mano['id']}/vertices", json={"vertices": [[2, 3], [2, 8], [20, 0]]})
    assert r.status_code == 200, r.text
    await _linea_fria(obra, "LINESTRING(0 0, 20 0)")
    await _hid(obra, "POINT(8 3)")
    manual = await _geometria(control, obra.plano, a_mano["trazo_id"])
    assert manual == [[2.0, 3.0], [2.0, 8.0], [20.0, 0.0]]
    [auto] = [x for x in await _recorridos(control, "hidraulica", obra.zona) if x["trazo_id"] != a_mano["trazo_id"]]
    version = "select xmin::text as v from trazo where id = :i"
    antes = (await _sql(version, i=auto["trazo_id"]))[0]["v"]
    await _linea_fria(obra, "LINESTRING(30 30, 40 30)")  # otro tramo, lejos: nada cambia de forma
    assert (await _sql(version, i=auto["trazo_id"]))[0]["v"] == antes


async def test_da_lo_mismo_trazar_primero_la_linea_o_primero_los_muebles(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, *CLAVES, validar=("LIN-AFR", "MUE-WC"))
    await _cuarto(control, obra.plano)
    await obra.origen("hidraulica", "POINT(9.5 1)")
    linea = await _linea_fria(obra, "LINESTRING(1 5, 6 5)")
    wcs = await obra.colocar("MUE-WC", "POINT(1 0.5)", "POINT(8 3)")
    geometria, medido = await _los_recorridos(obra), await obra.medido()
    assert (await control.delete(f"{API}/trazos/{linea['trazo_id']}")).status_code in (200, 204)
    for x in wcs:
        assert (await control.delete(f"{API}/trazos/{x['trazo_id']}")).status_code in (200, 204)
    await obra.colocar("MUE-WC", "POINT(1 0.5)", "POINT(8 3)")
    await _linea_fria(obra, "LINESTRING(1 5, 6 5)")
    assert await _los_recorridos(obra) == geometria
    assert await obra.medido() == medido


async def test_quien_traza_sin_ser_control_de_obra_pone_y_quita_su_linea_y_los_recorridos_quedan_bien(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await obra_con_lineas(control, escenario, presupuesto, *CLAVES)
    await _hid(obra, "POINT(5 3)")  # sin origen ni línea: todavía no trae recorrido
    obra.c = residente
    linea = await _linea_fria(obra, "LINESTRING(0 0, 20 0)")
    obra.c = control
    assert await _los_recorridos(obra) == [[[5.0, 3.0], [5.0, 0.0]]]
    r = await residente.delete(f"{API}/trazos/{linea['trazo_id']}")
    assert r.status_code == 200, r.text
    assert await _los_recorridos(obra) == []
    assert len(await obra.lineas()) == 0
