"""El recorrido de una instalación se autotraza desde su salida (fase 3.3, migración 0175) por HTTP de punta a punta contra Postgres real.

El usuario marca dónde está la salida del mueble y el recorrido sale con ella: una línea ortogonal hacia el origen más cercano de su servicio en la hoja. Se rehace solo al mover la
salida o el origen; si la persona lo ajusta a mano nadie lo toca hasta «volver a trazar».
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import math
from typing import Any

import httpx
import pytest

from obractrl.domain.cuantificacion.circuitos_electricos import largo_del_arco
from tests.integracion.conftest import Escenario
from tests.integracion.red_de_prueba import tramo
from tests.integracion.test_espacios_endtoend import (  # noqa: F401
    _espacio,
    _rama_de_espacio,
)
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    _trazo,
    control,
    costos,
    residente,
)
from tests.integracion.test_plantillas_de_prototipo_endtoend import (  # noqa: F401
    _medido,
    arbol,
)
from tests.integracion.test_zapata_corrida_endtoend import _calibrar, _zona

API = "/api/v1"

# servicio → (ruta de la zona, ruta de una instalación, salida, cuerpo de la salida, recorridos que trae)
SERVICIOS = {
    "hidraulica": ("instalaciones-hidrosanitarias", "instalaciones-hidrosanitarias-de-zona", "SAL-HID", {"aparato": "wc"}, ["REC-HID"]),
    "sanitaria": ("instalaciones-hidrosanitarias", "instalaciones-hidrosanitarias-de-zona", "SAL-SAN", {"aparato": "wc"}, ["REC-SAN"]),
    "gas": ("instalaciones-de-gas", "instalaciones-de-gas-de-zona", "SAL-GAS", {"aparato": "estufa"}, ["REC-GAS"]),
    "electrica": ("instalaciones-electricas", "instalaciones-electricas-de-zona", "SAL-ELE", {"aparato": "contacto"}, ["REC-DUC", "REC-CAB"]),
}


_POR_CODO_O_MUROS = [s for s in SERVICIOS if s != "electrica"]
"""La eléctrica va por circuitos y en arco (0243): sus mismos pasos se prueban aparte, al final."""


def _zona_url(servicio: str, zona: str) -> str:
    return f"{API}/zonas-de-losa/{zona}/{SERVICIOS[servicio][0]}"


def _una(servicio: str, id_: str) -> str:
    return f"{API}/{SERVICIOS[servicio][1]}/{id_}"


async def _origen(c: httpx.AsyncClient, plano: str, servicio: str, punto: str, nombre: str = "") -> dict[str, Any]:
    trazo = await _trazo(c, plano, punto)
    r = await c.post(f"{API}/planos/{plano}/origenes-de-instalacion", json={"servicio": servicio, "trazo_id": trazo, "nombre": nombre})
    assert r.status_code == 201, r.text
    return r.json()


async def _salida(c: httpx.AsyncClient, servicio: str, zona: str, plano: str, punto: str) -> dict[str, Any]:
    _, _, clave, cuerpo, _ = SERVICIOS[servicio]
    trazo = await _trazo(c, plano, punto)
    r = await c.post(_zona_url(servicio, zona), json={"elemento_clave": clave, "trazo_id": trazo, **cuerpo})
    assert r.status_code == 201, r.text
    return r.json()


async def _instalaciones(c: httpx.AsyncClient, servicio: str, zona: str) -> list[dict[str, Any]]:
    r = await c.get(_zona_url(servicio, zona))
    assert r.status_code == 200, r.text
    return r.json()


async def _recorridos(c: httpx.AsyncClient, servicio: str, zona: str) -> list[dict[str, Any]]:
    return [i for i in await _instalaciones(c, servicio, zona) if i["elemento_clave"].startswith("REC-")]


async def _geometria(c: httpx.AsyncClient, plano: str, trazo: str) -> list[list[float]]:
    r = await c.get(f"{API}/planos/{plano}/trazos")
    assert r.status_code == 200, r.text
    [f] = [f for f in r.json()["features"] if f["id"] == trazo]
    return f["geometry"]["coordinates"]


async def _largo(c: httpx.AsyncClient, servicio: str, zona: str, recorrido: str) -> float:
    r = await c.get(f"{_zona_url(servicio, zona)}/calculo")
    assert r.status_code == 200, r.text
    [i] = [i for i in r.json()["instalaciones"] if i["id"] == recorrido]
    return i["longitud_m"]


@pytest.mark.parametrize("servicio", _POR_CODO_O_MUROS)
async def test_la_salida_trae_su_recorrido_hacia_el_origen_y_se_rehace_al_mover_la_salida_o_el_origen(control: httpx.AsyncClient, escenario: Escenario, servicio: str) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)  # 4 unidades = 4 m: 1 m por unidad
    claves = SERVICIOS[servicio][4]
    origen = await _origen(control, plano, servicio, "POINT(10 0)", "Origen")
    assert origen["servicio"] == servicio and origen["nombre"] == "Origen"
    salida = await _salida(control, servicio, z["id"], plano, "POINT(2 3)")
    # La salida trae su recorrido (el ducto y el cableado en la eléctrica): lo traza el sistema, ortogonal, de la salida al origen.
    # La hoja no tiene muros: no hay por dónde rutear, se traza con un codo y se avisa.
    assert "no tiene muros" in salida["autotrazo"]["aviso"] and len(salida["autotrazo"]["recorridos"]) == len(claves)
    recs = await _recorridos(control, servicio, z["id"])
    assert sorted(r["elemento_clave"] for r in recs) == sorted(claves)
    assert all(r["trazado"] == "auto" and r["salidas_conectadas"] == [salida["id"]] for r in recs)
    assert salida["trazado"] == "manual"
    rec = recs[0]
    assert await _geometria(control, plano, rec["trazo_id"]) == [[2.0, 3.0], [10.0, 3.0], [10.0, 0.0]]
    assert await _largo(control, servicio, z["id"], rec["id"]) == pytest.approx(11.0)
    # Mover la salida rehace el recorrido (misma línea, otro largo) sin crear otro.
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "0", "dy": "-3"})
    assert r.status_code == 200, r.text
    recs = await _recorridos(control, servicio, z["id"])
    assert sorted(x["id"] for x in recs) == sorted(salida["autotrazo"]["recorridos"]) and all(x["trazado"] == "auto" for x in recs)
    assert await _geometria(control, plano, recs[0]["trazo_id"]) == [[2.0, 0.0], [10.0, 0.0]]
    # Un origen más cercano gana: el recorrido se rehace hacia él.
    cercano = await _origen(control, plano, servicio, "POINT(3 0)", "Más cerca")
    recs = await _recorridos(control, servicio, z["id"])
    assert await _geometria(control, plano, recs[0]["trazo_id"]) == [[2.0, 0.0], [3.0, 0.0]]
    # Quitar ese origen devuelve el recorrido al otro; quitar los dos lo quita (y avisa al volver a trazar).
    assert (await control.delete(f"{API}/origenes-de-instalacion/{cercano['id']}")).status_code == 204
    assert await _geometria(control, plano, (await _recorridos(control, servicio, z["id"]))[0]["trazo_id"]) == [[2.0, 0.0], [10.0, 0.0]]
    assert (await control.delete(f"{API}/origenes-de-instalacion/{origen['id']}")).status_code == 204
    assert await _recorridos(control, servicio, z["id"]) == []
    # El origen vuelve y el recorrido regresa solo.
    await _origen(control, plano, servicio, "POINT(10 0)")
    assert len(await _recorridos(control, servicio, z["id"])) == len(claves)
    # El recorrido que trazó el sistema se mide en el espacio de su salida (aunque cambie).
    cocina = await _espacio(control, escenario.obra_id, "Cocina")
    r = await control.put(_una(servicio, salida["id"]), json={"elemento_clave": SERVICIOS[servicio][2], "trazo_id": salida["trazo_id"], **SERVICIOS[servicio][3], "espacio_id": cocina["id"]})
    assert r.status_code == 200, r.text
    assert {x["espacio_id"] for x in await _recorridos(control, servicio, z["id"])} == {cocina["id"]}
    # Quitar la salida se lleva su recorrido automático.
    assert (await control.delete(_una(servicio, salida["id"]))).status_code == 204
    assert await _recorridos(control, servicio, z["id"]) == []


@pytest.mark.parametrize("servicio", list(SERVICIOS))
async def test_sin_origen_en_la_hoja_la_salida_no_trae_recorrido_y_avisa(control: httpx.AsyncClient, escenario: Escenario, servicio: str) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    salida = await _salida(control, servicio, z["id"], plano, "POINT(2 3)")
    assert salida["autotrazo"]["recorridos"] == [] and "origen" in salida["autotrazo"]["aviso"].lower()
    assert await _recorridos(control, servicio, z["id"]) == []
    # El origen de otro servicio no sirve: cada servicio tiene el suyo.
    otro = "gas" if servicio != "gas" else "electrica"
    await _origen(control, plano, otro, "POINT(9 9)")
    assert await _recorridos(control, servicio, z["id"]) == []
    # Pedir que no se autotrace deja la salida sola y sin aviso.
    trazo = await _trazo(control, plano, "POINT(5 5)")
    _, _, clave, cuerpo, _ = SERVICIOS[servicio]
    r = await control.post(_zona_url(servicio, z["id"]), json={"elemento_clave": clave, "trazo_id": trazo, "autotrazar": False, **cuerpo})
    assert r.status_code == 201 and r.json().get("autotrazo") is None, r.text


@pytest.mark.parametrize("servicio", ["hidraulica"])
async def test_ajustar_a_mano_lo_deja_manual_y_volver_a_trazar_lo_rehace(control: httpx.AsyncClient, escenario: Escenario, servicio: str) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    await _origen(control, plano, servicio, "POINT(10 0)")
    salida = await _salida(control, servicio, z["id"], plano, "POINT(2 3)")
    [rec, *_] = await _recorridos(control, servicio, z["id"])
    # Vértices a mano: la línea queda como se pidió y pasa a manual.
    r = await control.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[2, 3], [2, 8], [10, 8], [10, 0]]})
    assert r.status_code == 200 and r.json()["trazado"] == "manual", r.text
    assert await _geometria(control, plano, rec["trazo_id"]) == [[2.0, 3.0], [2.0, 8.0], [10.0, 8.0], [10.0, 0.0]]
    assert await _largo(control, servicio, z["id"], rec["id"]) == pytest.approx(5 + 8 + 8)
    # Mover la salida ya no toca el recorrido manual.
    assert (await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "1", "dy": "0"})).status_code == 200
    assert await _geometria(control, plano, rec["trazo_id"]) == [[2.0, 3.0], [2.0, 8.0], [10.0, 8.0], [10.0, 0.0]]
    # Volver a trazar lo rehace desde la salida (ya movida) y lo deja automático; el codo se alterna.
    r = await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={"horizontal_primero": False})
    assert r.status_code == 200 and r.json()["trazado"] == "auto", r.text
    assert await _geometria(control, plano, rec["trazo_id"]) == [[3.0, 3.0], [3.0, 0.0], [10.0, 0.0]]
    r = await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={})
    assert await _geometria(control, plano, rec["trazo_id"]) == [[3.0, 3.0], [3.0, 0.0], [10.0, 0.0]]  # sin pedir otro codo conserva el que tenía
    # Mover la línea a mano (no la salida) la deja manual.
    assert (await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [rec["trazo_id"]], "dx": "0", "dy": "2"})).status_code == 200
    [rec2, *_] = [x for x in await _recorridos(control, servicio, z["id"]) if x["id"] == rec["id"]]
    assert rec2["trazado"] == "manual"
    # Lo que no vale se rechaza.
    assert (await control.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[1, 1], [1, 1]]})).status_code == 422
    assert (await control.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[1, 1]]})).status_code == 422
    assert (await control.put(f"{API}/recorridos-de-instalacion/{salida['id']}/vertices", json={"vertices": [[1, 1], [2, 2]]})).status_code == 422


async def test_los_origenes_se_marcan_solo_con_un_punto_libre_de_la_hoja_y_solo_control_de_obra(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    otro = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Otra", "archivo_url": "e2e/o.pdf"})).json()["id"]
    punto, linea, ajeno = await _trazo(control, plano, "POINT(1 1)"), await _trazo(control, plano, "LINESTRING(0 0, 3 0)"), await _trazo(control, otro, "POINT(1 1)")
    url = f"{API}/planos/{plano}/origenes-de-instalacion"
    r = await control.post(url, json={"servicio": "electrica", "trazo_id": punto, "nombre": "Tablero"})
    assert r.status_code == 201 and r.json()["nombre"] == "Tablero", r.text
    origen = r.json()
    assert [o["id"] for o in (await control.get(url)).json()] == [origen["id"]]
    assert (await residente.get(url)).status_code == 200
    # Un punto mide una sola cosa; el origen es un punto de ESTA hoja.
    assert (await control.post(url, json={"servicio": "gas", "trazo_id": punto})).status_code == 422
    assert (await control.post(url, json={"servicio": "gas", "trazo_id": linea})).status_code == 422
    assert (await control.post(url, json={"servicio": "gas", "trazo_id": ajeno})).status_code == 422
    assert (await control.post(url, json={"servicio": "agua", "trazo_id": await _trazo(control, plano, "POINT(5 5)")})).status_code == 422
    # El punto de una salida tampoco puede ser origen.
    salida = await _salida(control, "hidraulica", z["id"], plano, "POINT(7 7)")
    assert (await control.post(url, json={"servicio": "hidraulica", "trazo_id": salida["trazo_id"]})).status_code == 422
    # Solo Control de obra marca, cambia y quita.
    libre = await _trazo(control, plano, "POINT(8 8)")
    assert (await residente.post(url, json={"servicio": "gas", "trazo_id": libre})).status_code == 403
    assert (await residente.put(f"{API}/origenes-de-instalacion/{origen['id']}", json={"nombre": "x"})).status_code == 403
    assert (await residente.delete(f"{API}/origenes-de-instalacion/{origen['id']}")).status_code == 403
    r = await control.put(f"{API}/origenes-de-instalacion/{origen['id']}", json={"servicio": "gas", "nombre": "Tanque"})
    assert r.status_code == 200 and (r.json()["servicio"], r.json()["nombre"]) == ("gas", "Tanque"), r.text
    assert (await control.delete(f"{API}/origenes-de-instalacion/{origen['id']}")).status_code == 204
    assert (await control.delete(f"{API}/origenes-de-instalacion/{origen['id']}")).status_code == 404
    assert (await control.get(url)).json() == []


async def test_la_salida_se_muestra_como_artefacto_de_sus_partes_cada_una_un_elemento_de_un_concepto(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    for servicio, partes in (("electrica", ["salida", "ranura", "cableado", "mecanismo"]), ("hidraulica", ["salida", "ranura", "mueble"]), ("gas", ["salida", "ranura", "mueble"])):
        s = await _salida(control, servicio, z["id"], plano, f"POINT({len(partes)} {len(servicio)})")
        calculo = (await control.get(f"{_zona_url(servicio, z['id'])}/calculo")).json()
        [i] = [i for i in calculo["instalaciones"] if i["id"] == s["id"]]
        art = i["calculo"]["artefacto"]
        clave = SERVICIOS[servicio][2]
        assert art["clave"] == clave and [p["parte"] for p in art["partes"]] == partes
        assert [p["elemento_clave"] for p in art["partes"]] == [f"{clave}.{p}" for p in partes]
        # Cada parte con concepto es UN elemento de UN concepto; la que no va (sin mueble, sin cableado) no tiene concepto ni cantidad.
        assert all((p["concepto"] is not None) == p["incluida"] for p in art["partes"]) and any(p["incluida"] for p in art["partes"])


# ── El recorrido va por los muros ────────────────────────────────────────────────────────────────────────
# Un cuarto de 10 × 6 (1 m por unidad) con un tabique que sale del muro sur en x = 4 hasta y = 4:
#   D(0,6) ───────────── E(10,6)
#     │         C(4,4)      │
#   A(0,0) ── B(4,0) ──── F(10,0)
CUARTO = [((0, 0), (4, 0)), ((4, 0), (10, 0)), ((10, 0), (10, 6)), ((10, 6), (0, 6)), ((0, 6), (0, 0)), ((4, 0), (4, 4))]


async def _cuarto(c: httpx.AsyncClient, plano: str, tramos: list[tuple[tuple[int, int], tuple[int, int]]] = CUARTO) -> list[str]:
    return [await tramo(c, plano, a, b) for a, b in tramos]


@pytest.mark.parametrize("servicio", _POR_CODO_O_MUROS)
async def test_el_recorrido_sigue_los_muros_por_el_camino_mas_corto_y_se_rehace_al_mover_la_salida(control: httpx.AsyncClient, escenario: Escenario, servicio: str) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    await _cuarto(control, plano)
    claves = SERVICIOS[servicio][4]
    await _origen(control, plano, servicio, "POINT(9.5 1)", "Origen")
    salida = await _salida(control, servicio, z["id"], plano, "POINT(1 0.5)")
    # Sin aviso: hay camino por los muros. La línea sale perpendicular al muro sur, corre por él y llega perpendicular al muro este.
    assert salida["autotrazo"]["aviso"] is None and len(salida["autotrazo"]["recorridos"]) == len(claves)
    recs = await _recorridos(control, servicio, z["id"])
    assert all(r["trazado"] == "auto" for r in recs)
    for r in recs:
        assert await _geometria(control, plano, r["trazo_id"]) == [[1.0, 0.5], [1.0, 0.0], [10.0, 0.0], [10.0, 1.0], [9.5, 1.0]]
    # El largo que se cobra es el de la línea por los muros (0.5 + 9 + 1 + 0.5 = 11 m), no el del codo (8.5 + 0.5 = 9 m).
    assert await _largo(control, servicio, z["id"], recs[0]["id"]) == pytest.approx(11.0)
    # Mover la salida pegada al muro oeste: la vuelta más corta es por la esquina sur-oeste (4.5 + 10 + 1 = 15.5), no por la noroeste (1.5 + 10 + 5 = 16.5).
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "-0.5", "dy": "4"})
    assert r.status_code == 200, r.text
    recs = await _recorridos(control, servicio, z["id"])
    assert all(r["trazado"] == "auto" for r in recs)
    assert await _geometria(control, plano, recs[0]["trazo_id"]) == [[0.5, 4.5], [0.0, 4.5], [0.0, 0.0], [10.0, 0.0], [10.0, 1.0], [9.5, 1.0]]
    assert await _largo(control, servicio, z["id"], recs[0]["id"]) == pytest.approx(0.5 + 4.5 + 10 + 1 + 0.5)


async def test_sin_camino_por_muros_cae_al_codo_y_avisa_sin_inventar_el_ruteo(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    # Dos muros que no se tocan (red incompleta): la salida junto al primero y el origen junto al segundo.
    await _cuarto(control, plano, [((0, 0), (10, 0)), ((0, 8), (10, 8))])
    await _origen(control, plano, "hidraulica", "POINT(9 7.5)")
    salida = await _salida(control, "hidraulica", z["id"], plano, "POINT(2 1)")
    assert "No hay camino por los muros" in salida["autotrazo"]["aviso"] and len(salida["autotrazo"]["recorridos"]) == 1
    [rec] = await _recorridos(control, "hidraulica", z["id"])
    assert rec["trazado"] == "auto" and await _geometria(control, plano, rec["trazo_id"]) == [[2.0, 1.0], [9.0, 1.0], [9.0, 7.5]]
    # Completar la red con un muro que los une y volver a trazar: ahora sí va por los muros.
    await tramo(control, plano, (10, 0), (10, 8))
    r = await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={})
    assert r.status_code == 200, r.text
    assert await _geometria(control, plano, rec["trazo_id"]) == [[2.0, 1.0], [2.0, 0.0], [10.0, 0.0], [10.0, 8.0], [9.0, 8.0], [9.0, 7.5]]


async def test_el_recorrido_a_mano_no_se_sobrescribe_por_el_ruteo_y_volver_a_trazar_lo_rehace_por_muros(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    await _origen(control, plano, "gas", "POINT(9 1)")
    salida = await _salida(control, "gas", z["id"], plano, "POINT(1 1.5)")  # sin muros: codo y aviso
    assert "no tiene muros" in salida["autotrazo"]["aviso"]
    [rec] = await _recorridos(control, "gas", z["id"])
    r = await control.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[1, 1.5], [1, 4], [9, 4], [9, 1]]})
    assert r.status_code == 200 and r.json()["trazado"] == "manual", r.text
    manual = [[1.0, 1.5], [1.0, 4.0], [9.0, 4.0], [9.0, 1.0]]
    assert await _geometria(control, plano, rec["trazo_id"]) == manual
    # Aparecen los muros y se mueve la salida: lo que está a mano se queda como está.
    await _cuarto(control, plano)
    assert (await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "0.2", "dy": "0"})).status_code == 200
    assert await _geometria(control, plano, rec["trazo_id"]) == manual
    # Marcar otro origen del servicio rehace los automáticos, pero este es manual: no se toca.
    await _origen(control, plano, "gas", "POINT(8 1)")
    assert await _geometria(control, plano, rec["trazo_id"]) == manual
    # «Volver a trazar» sí lo rehace, ahora por los muros hacia el origen más cercano, y lo deja automático.
    r = await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={})
    assert r.status_code == 200 and r.json()["trazado"] == "auto", r.text
    assert await _geometria(control, plano, rec["trazo_id"]) == [[1.2, 1.5], [0.0, 1.5], [0.0, 0.0], [8.0, 0.0], [8.0, 1.0]]


# ── La eléctrica: los mismos pasos, en arco (0243) ───────────────────────────────────────────────────────


async def _arcos(c: httpx.AsyncClient, plano: str, zona: str, a: tuple[float, float], b: tuple[float, float]) -> list[list[float]]:
    """El ducto y el cable de la salida son el mismo arco de `a` a `b`, con la flecha del 10 % de la cuerda. Devuelve esa línea."""
    recs = await _recorridos(c, "electrica", zona)
    assert sorted(r["elemento_clave"] for r in recs) == ["REC-CAB", "REC-DUC"] and all(r["trazado"] == "auto" for r in recs)
    lineas = [await _geometria(c, plano, r["trazo_id"]) for r in recs]
    linea = lineas[0]
    assert lineas[1] == linea and len(linea) == 13
    assert linea[0] == pytest.approx(list(a)) and linea[-1] == pytest.approx(list(b))
    medio = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    assert math.dist(linea[6], medio) == pytest.approx(0.10 * math.dist(a, b), abs=1e-6)
    assert await _largo(c, "electrica", zona, recs[0]["id"]) == pytest.approx(largo_del_arco(a, b, 1.0), abs=0.01)
    return linea


async def test_en_la_electrica_la_salida_trae_su_arco_hasta_el_origen_y_se_rehace_al_mover_la_salida_o_el_origen(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    origen = await _origen(control, plano, "electrica", "POINT(10 0)", "Origen")
    salida = await _salida(control, "electrica", z["id"], plano, "POINT(2 3)")
    # No hay muros y no hace falta: el poliducto va por la losa, así que no se avisa nada.
    assert salida["autotrazo"]["aviso"] is None and len(salida["autotrazo"]["recorridos"]) == 2
    assert salida["trazado"] == "manual"
    assert all(r["salidas_conectadas"] == [salida["id"]] for r in await _recorridos(control, "electrica", z["id"]))
    await _arcos(control, plano, z["id"], (2, 3), (10, 0))
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "0", "dy": "-3"})
    assert r.status_code == 200, r.text
    assert sorted(x["id"] for x in await _recorridos(control, "electrica", z["id"])) == sorted(salida["autotrazo"]["recorridos"])
    await _arcos(control, plano, z["id"], (2, 0), (10, 0))
    cercano = await _origen(control, plano, "electrica", "POINT(4 0)", "Más cerca")
    await _arcos(control, plano, z["id"], (2, 0), (4, 0))
    assert (await control.delete(f"{API}/origenes-de-instalacion/{cercano['id']}")).status_code == 204
    await _arcos(control, plano, z["id"], (2, 0), (10, 0))
    assert (await control.delete(f"{API}/origenes-de-instalacion/{origen['id']}")).status_code == 204
    assert await _recorridos(control, "electrica", z["id"]) == []
    await _origen(control, plano, "electrica", "POINT(10 0)")
    assert len(await _recorridos(control, "electrica", z["id"])) == 2
    cocina = await _espacio(control, escenario.obra_id, "Cocina")
    r = await control.put(_una("electrica", salida["id"]), json={"elemento_clave": "SAL-ELE", "trazo_id": salida["trazo_id"], "aparato": "contacto", "espacio_id": cocina["id"]})
    assert r.status_code == 200, r.text
    assert {x["espacio_id"] for x in await _recorridos(control, "electrica", z["id"])} == {cocina["id"]}
    assert (await control.delete(_una("electrica", salida["id"]))).status_code == 204
    assert await _recorridos(control, "electrica", z["id"]) == []


async def test_en_la_electrica_ajustar_a_mano_lo_deja_manual_y_volver_a_trazar_pasa_el_arco_al_otro_lado(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    await _origen(control, plano, "electrica", "POINT(10 0)")
    salida = await _salida(control, "electrica", z["id"], plano, "POINT(2 3)")
    [rec] = [r for r in await _recorridos(control, "electrica", z["id"]) if r["elemento_clave"] == "REC-DUC"]
    r = await control.put(f"{API}/recorridos-de-instalacion/{rec['id']}/vertices", json={"vertices": [[2, 3], [2, 8], [10, 8], [10, 0]]})
    assert r.status_code == 200 and r.json()["trazado"] == "manual", r.text
    assert await _largo(control, "electrica", z["id"], rec["id"]) == pytest.approx(5 + 8 + 8)
    assert (await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "1", "dy": "0"})).status_code == 200
    assert await _geometria(control, plano, rec["trazo_id"]) == [[2.0, 3.0], [2.0, 8.0], [10.0, 8.0], [10.0, 0.0]]
    # Volver a trazar: automático otra vez, y el ducto y el cable van juntos.
    r = await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={"horizontal_primero": False})
    assert r.status_code == 200 and r.json()["trazado"] == "auto", r.text
    volteado = await _arcos(control, plano, z["id"], (3, 3), (10, 0))
    assert (await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={})).status_code == 200
    assert await _arcos(control, plano, z["id"], (3, 3), (10, 0)) == volteado  # sin pedir el otro lado conserva el que tenía
    assert (await control.post(f"{API}/recorridos-de-instalacion/{rec['id']}/volver-a-trazar", json={"horizontal_primero": True})).status_code == 200
    assert await _arcos(control, plano, z["id"], (3, 3), (10, 0)) != volteado
    assert (await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [rec["trazo_id"]], "dx": "0", "dy": "2"})).status_code == 200
    [rec2] = [x for x in await _recorridos(control, "electrica", z["id"]) if x["id"] == rec["id"]]
    assert rec2["trazado"] == "manual"


async def test_en_la_electrica_los_muros_no_cambian_el_arco_y_mover_la_salida_lo_rehace(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    await _cuarto(control, plano)
    await _origen(control, plano, "electrica", "POINT(9.5 1)", "Origen")
    salida = await _salida(control, "electrica", z["id"], plano, "POINT(1 0.5)")
    assert salida["autotrazo"]["aviso"] is None and len(salida["autotrazo"]["recorridos"]) == 2
    await _arcos(control, plano, z["id"], (1, 0.5), (9.5, 1))
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salida["trazo_id"]], "dx": "-0.5", "dy": "4"})
    assert r.status_code == 200, r.text
    await _arcos(control, plano, z["id"], (0.5, 4.5), (9.5, 1))
