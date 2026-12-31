"""Lo que el plano necesita para dibujar, por HTTP: cómo abre cada tipo de vano, el servicio de cada recorrido y de qué lado del muro queda la fachada.
Nada de esto cambia una cantidad."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.conftest import Escenario
from tests.integracion.test_instalacion_hidrosanitaria_endtoend import (
    _calibrar,
    _trazo,
    _url,
    _zona,
)
from tests.integracion.test_primer_artefacto_muro_endtoend import control, presupuesto
from tests.integracion.test_vano_completo_endtoend import (
    artefacto,
    casa_con_boquillas,
    metros,
    poner,
    vano,
)

__all__ = ["control", "presupuesto"]


async def _tipos(c: httpx.AsyncClient) -> dict[str, dict[str, Any]]:
    return {t["clave"]: t for t in await ok(await c.get(f"{API}/vanos-version"))}


async def test_como_abre_se_elige_en_el_tipo_lo_leen_los_vanos_puestos_y_no_mueve_nada(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    tipos = await _tipos(control)
    p1 = tipos["P-01"]
    assert p1["como_abre"] is None
    muro = casa.muros[("pb", 0)]
    hoja = casa.hoja["pb"]
    puesta = await ok(await control.post(f"{API}/trazos/{muro}/vanos", json={"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1", "version_id": p1["id"], "posicion_m": "4"}), 201)
    await poner(casa, a, puesta["vano_id"])

    async def todo() -> tuple[Any, Any, Any]:
        vanos = await ok(await control.get(f"{API}/planos/{hoja}/vanos"))
        colocados = await ok(await control.get(f"{API}/planos/{hoja}/artefactos"))
        piezas = [{k: v for k, v in x.items() if k != "como_abre"} for x in vanos]
        return await metros(casa), piezas, [(x["caras"], x["medidas"]) for x in colocados]

    antes = await todo()
    # Cada renglón dice en qué cara se pone: la pantalla no lo lee de su nombre.
    ((_caras, medidas),) = antes[2]
    assert medidas and all(m["cara"] in ("interior", "fachada", None) for m in medidas), medidas
    de_cantera = {m["nombre"]: m["cara"] for m in medidas if m["nombre"].startswith("Marco de cantera")}
    assert de_cantera == {n: ("interior" if n.endswith("interior") else "fachada") for n in de_cantera}, medidas
    ruta = f"{API}/vanos-version/{p1['id']}"
    assert (await ok(await control.patch(ruta, json={"como_abre": "dos_hojas"})))["como_abre"] == "dos_hojas"
    (ya_puesta,) = await ok(await control.get(f"{API}/planos/{hoja}/vanos"))
    assert ya_puesta["como_abre"] == "dos_hojas"
    assert await todo() == antes
    # La copia del tipo lo lleva; en un tipo que no abre así, no.
    copia = await ok(await control.post(f"{API}/vanos-version", json={"tipo": "puerta", "copiar_de": p1["id"]}), 201)
    assert copia["como_abre"] == "dos_hojas"
    arco = await ok(await control.post(f"{API}/vanos-version", json={"tipo": "arco", "copiar_de": p1["id"]}), 201)
    assert arco["como_abre"] is None
    # Cambiar otra cosa no lo toca; `null` explícito lo quita.
    assert (await ok(await control.patch(ruta, json={"clave": "P-01"})))["como_abre"] == "dos_hojas"
    assert (await ok(await control.patch(ruta, json={"como_abre": None})))["como_abre"] is None
    (ya_puesta,) = await ok(await control.get(f"{API}/planos/{hoja}/vanos"))
    assert ya_puesta["como_abre"] is None


async def test_lo_que_el_tipo_no_admite_se_rechaza_en_espanol(control: httpx.AsyncClient, escenario: Escenario) -> None:
    tipos = await _tipos(control)
    for clave, valor, mensaje in (
        ("P-01", "proyeccion", "Una puerta no puede ser de proyección: elige una hoja, dos hojas o corrediza."),
        ("P-01", "fija", "Una puerta no puede ser fija"),
        ("A-01", "una_hoja", "En este tipo de vano no se elige cómo abre"),
    ):
        r = await control.patch(f"{API}/vanos-version/{tipos[clave]['id']}", json={"como_abre": valor})
        assert r.status_code == 422 and mensaje in r.text, r.text
    for clave, valor in (("V-01", "proyeccion"), ("V-02", "corrediza"), ("C-01", "fija")):
        assert (await ok(await control.patch(f"{API}/vanos-version/{tipos[clave]['id']}", json={"como_abre": valor})))["como_abre"] == valor
    assert (await control.patch(f"{API}/vanos-version/{tipos['V-01']['id']}", json={"como_abre": "guillotina"})).status_code == 422


@pytest.mark.parametrize("al_reves", [False, True])
async def test_de_que_lado_queda_la_fachada_en_las_cuatro_de_la_casa(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], al_reves: bool
) -> None:
    """La casa se levanta en el sentido del reloj visto en la pantalla (afuera queda a la izquierda de cada muro); al revés, a la derecha."""
    casa = await casa_con_boquillas(control, escenario, presupuesto, levantar=False)
    await casa.levantar(al_reves=al_reves)
    a = await artefacto(casa)
    for i in (0, 2, 4, 5, 6):  # las fachadas de arriba, derecha, abajo e izquierda, y el muro entre los dos cuartos
        await poner(casa, a, await vano(casa, casa.muros[("pb", i)], "ventana", "2", ancho="1.2"))
    por_muro = {x["en_trazo"]: x for x in await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/artefactos"))}
    afuera = ("interior", "fachada") if al_reves else ("fachada", "interior")
    for i in (0, 2, 4, 5):
        x = por_muro[casa.muros[("pb", i)]]
        assert (x["cara_izquierda"], x["cara_derecha"]) == afuera, i
        assert x["caras"] == ["interior", "fachada"]
    entre = por_muro[casa.muros[("pb", 6)]]
    assert (entre["cara_izquierda"], entre["cara_derecha"], entre["caras"]) == ("interior", "interior", ["interior"])


async def test_la_cara_a_mano_y_la_hoja_sin_losas_tambien_dicen_su_lado(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await casa_con_boquillas(control, escenario, presupuesto)
    a = await artefacto(casa)
    muro = casa.muros[("pb", 6)]
    await poner(casa, a, await vano(casa, muro, "puerta", "5"))
    await ok(await control.put(f"{API}/trazos/{muro}/muro/capas", json={"lado": "b", "cara": "fachada"}))
    (x,) = await ok(await control.get(f"{API}/planos/{casa.hoja['pb']}/artefactos"))
    assert (x["cara_izquierda"], x["cara_derecha"]) == ("interior", "fachada")
    # Sin losas manda la ubicación: sin nada que la diga, las dos interiores.
    hoja = str((await ok(await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Sin losas", "archivo_url": "e2e/s.pdf"}), 201))["id"])
    await ok(await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": casa.planta["pb"]}))
    cuerpo = {"version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], "desde": {"x": 0, "y": 0}, "hasta": {"x": 9, "y": 0}}
    trazo = str((await ok(await control.post(f"{API}/planos/{hoja}/red-de-muros/tramos", json=cuerpo), 201))["trazo_id"])
    await poner(casa, a, await vano(casa, trazo, "puerta", "3"))
    (y,) = await ok(await control.get(f"{API}/planos/{hoja}/artefactos"))
    assert (y["cara_izquierda"], y["cara_derecha"]) == ("interior", "interior")


async def test_cada_recorrido_dice_su_servicio_y_lo_demas_no(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    esperado: dict[str, str | None] = {}
    for n, (cuerpo, servicio) in enumerate((
        ({"elemento_clave": "REC-HID", "diametro": "1/2"}, "agua"),
        ({"elemento_clave": "REC-HID", "diametro": "1/2", "servicio_de_agua": "caliente"}, "agua_caliente"),
        ({"elemento_clave": "REC-SAN", "diametro": "4"}, "drenaje"),
    )):
        trazo = await _trazo(control, plano, f"LINESTRING(0 {n}, 5 {n})")
        await ok(await control.post(_url(z["id"]), json={**cuerpo, "trazo_id": trazo}), 201)
        esperado[trazo] = servicio
    for base, cuerpo, servicio in (
        ("instalaciones-electricas", {"elemento_clave": "REC-DUC", "material_ducto": "poliducto", "diametro": "1/2"}, "electrica"),
        ("instalaciones-electricas", {"elemento_clave": "REC-CAB", "calibre": "12", "conductores": 2}, "electrica"),
        ("instalaciones-de-gas", {"elemento_clave": "REC-GAS"}, "gas"),
    ):
        trazo = await _trazo(control, plano, f"LINESTRING(0 {len(esperado)}, 5 {len(esperado)})")
        await ok(await control.post(f"{API}/zonas-de-losa/{z['id']}/{base}", json={**cuerpo, "trazo_id": trazo}), 201)
        esperado[trazo] = servicio
    esperado[await _trazo(control, plano, "LINESTRING(0 9, 5 9)")] = None
    punto = await _trazo(control, plano, "POINT(1 1)")
    await ok(await control.post(_url(z["id"]), json={"elemento_clave": "SAL-HID", "trazo_id": punto, "aparato": "wc"}), 201)
    esperado[punto] = None
    features = (await ok(await control.get(f"{API}/planos/{plano}/trazos")))["features"]
    assert {f["id"]: f["properties"]["servicio"] for f in features if f["id"] in esperado} == esperado
