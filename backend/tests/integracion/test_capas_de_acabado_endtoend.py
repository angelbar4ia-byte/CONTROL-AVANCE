"""Acabados del muro por capas (0221) contra Postgres real: el catálogo y su semilla, las capas del artefacto y del muro, las partidas elegidas y la
actualización de los muros de una hoja."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    _muro_con_plantilla,
    _plano,
    _plantilla_confinada,
    control,  # noqa: F401
    presupuesto,  # noqa: F401
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

API = "/api/v1"
CONCEPTOS_DE_ACABADO = (
    "ALB-01010", "ALB-01012", "ALB-01210", "ALB-01212", "ACA-01010", "ACA-01020", "ACA-20011", "ACA-20020", "ACA-03025", "ACA-03047",
    "ACA-30010", "ACA-30011", "ACA-30012", "ACA-30031", "ACA-30032", "ACA-20012", "ACA-05010", "ACA-02050", "ACA-10010",
)


async def _conceptos(escenario: Escenario, claves: tuple[str, ...] = CONCEPTOS_DE_ACABADO) -> dict[str, str]:
    org = str(escenario.org_id)
    unidad = await _sql("select id from unidad where org_id = :o and clave = 'm2'", o=org)
    if not unidad:
        unidad = await _sql("insert into unidad (org_id, clave, nombre) values (:o, 'm2', 'm2') returning id", o=org)
    for clave in claves:
        await _sql(
            "insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, :k, :k, :u) on conflict (org_id, clave) do nothing",
            o=org, k=clave, u=str(unidad[0]["id"]),
        )
    return {f["clave"]: str(f["id"]) for f in await _sql("select id, clave from concepto where org_id = :o", o=org)}


async def _ok(r: httpx.Response, estado: int = 200) -> Any:
    assert r.status_code == estado, r.text
    return r.json()


async def test_la_semilla_solo_agrega_las_capas_con_todos_sus_conceptos(control: httpx.AsyncClient, escenario: Escenario) -> None:
    await _conceptos(escenario, tuple(c for c in CONCEPTOS_DE_ACABADO if c != "ACA-30032"))
    vista = await _ok(await control.get(f"{API}/semilla-de-capas"))
    por_nombre = {c["nombre"]: c for c in vista["capas"]}
    assert por_nombre["Pintura Comex"]["estado"] == "faltan_conceptos" and por_nombre["Pintura Comex"]["faltan"] == ["ACA-30032"]
    carga = await _ok(await control.post(f"{API}/semilla-de-capas"))
    assert carga["agregadas"] == 8
    assert (await _ok(await control.post(f"{API}/semilla-de-capas")))["agregadas"] == 0
    catalogo = await _ok(await control.get(f"{API}/capas-de-acabado"))
    assert [c["nombre"] for c in catalogo] == [
        "Repello", "Fina", "Pintura Titan", "Fina exterior", "Pintura exterior", "Chapeo de piedra", "Mármol travertino", "Fachaleta de cantera",
    ]
    repello = catalogo[0]
    assert repello["sigue_bajo_azulejo"] is True
    assert [(c["cara"], c["clave"], float(c["desde_m"]), c["hasta_m"] and float(c["hasta_m"])) for c in repello["conceptos"]] == [
        ("interior", "ALB-01010", 0, 3), ("interior", "ALB-01012", 3, None), ("fachada", "ALB-01210", 0, 3), ("fachada", "ALB-01212", 3, None),
    ]
    await _conceptos(escenario, ("ACA-30032",))
    assert (await _ok(await control.post(f"{API}/semilla-de-capas")))["agregadas"] == 1


async def test_el_catalogo_no_repite_un_concepto_en_una_cara_y_desactiva(control: httpx.AsyncClient, escenario: Escenario) -> None:
    ids = await _conceptos(escenario)
    linea = {"cara": "interior", "concepto_id": ids["ACA-01010"], "desde_m": "0"}
    r = await control.post(f"{API}/capas-de-acabado", json={"nombre": "Fina", "dibujo": "fina", "conceptos": [linea, linea]})
    assert r.status_code == 422 and "ACA-01010 ya está en la capa Fina de esta cara" in r.text
    capa = await _ok(await control.post(f"{API}/capas-de-acabado", json={"nombre": "Fina", "conceptos": [linea]}), 201)
    assert (await control.post(f"{API}/capas-de-acabado", json={"nombre": "fina", "conceptos": []})).status_code == 422
    cambiada = await _ok(await control.put(f"{API}/capas-de-acabado/{capa['id']}", json={"nombre": "Fina", "activa": False, "conceptos": []}))
    assert cambiada["activa"] is False and cambiada["conceptos"] == []


async def test_las_capas_del_artefacto_son_copia_y_las_del_muro_se_quitan(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    await _conceptos(escenario)
    await control.post(f"{API}/semilla-de-capas")
    await control.post(f"{API}/semilla-de-confinado")
    catalogo = {c["nombre"]: c for c in await _ok(await control.get(f"{API}/capas-de-acabado"))}
    repello, fina = catalogo["Repello"]["id"], catalogo["Fina"]["id"]

    plantilla = await _plantilla_confinada(control, capas={"interior": [{"capa_id": repello}], "fachada": [{"capa_id": repello}]})
    leida = await _ok(await control.get(f"{API}/muro-plantillas/{plantilla}"))
    assert [c["clave"] for c in leida["capas"]["interior"][0]["conceptos"]] == ["ALB-01010", "ALB-01012"]
    # Cambiar el catálogo no cambia lo guardado.
    assert (await control.put(f"{API}/capas-de-acabado/{repello}", json={"nombre": "Repello", "conceptos": []})).status_code == 200
    assert (await _ok(await control.get(f"{API}/muro-plantillas/{plantilla}")))["capas"] == leida["capas"]

    plano = await _plano(control, escenario)
    muro = await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1], en_la_red=True)
    inicial = await _ok(await control.get(f"{API}/trazos/{muro}/muro/capas"))
    assert [(x["lado"], x["cara"], x["capas_elegidas"], [r["clave"] for r in x["renglones"]]) for x in inicial["lados"]] == [
        ("a", "interior", False, ["ALB-01010", "ALB-01012"]), ("b", "interior", False, ["ALB-01010", "ALB-01012"]),
    ]
    puesto = await _ok(await control.put(f"{API}/trazos/{muro}/muro/capas", json={"lado": "b", "cara": "fachada", "capas": [{"capa_id": fina}]}))
    b = puesto["lados"][1]
    assert (b["cara"], b["cara_elegida"], b["capas_elegidas"], [r["clave"] for r in b["renglones"]]) == ("fachada", "fachada", True, ["ACA-20011", "ACA-20020"])
    assert puesto["lados"][0]["capas_elegidas"] is False
    # Solo la cara: las capas puestas se guardan, pero eran para fachada y el lado vuelve a ser interior: valen las del artefacto y se avisa.
    solo = await _ok(await control.put(f"{API}/trazos/{muro}/muro/capas", json={"lado": "b", "cara": None}))
    assert (solo["lados"][1]["cara"], solo["lados"][1]["capas_elegidas"]) == ("interior", False)
    assert any("eran para fachada" in x for x in solo["avisos"]), solo["avisos"]
    otra = await _ok(await control.put(f"{API}/trazos/{muro}/muro/capas", json={"lado": "b", "cara": "fachada"}))
    assert (otra["lados"][1]["cara"], otra["lados"][1]["capas_elegidas"]) == ("fachada", True)
    vuelta = await _ok(await control.delete(f"{API}/trazos/{muro}/muro/capas", params={"lado": "b"}))
    assert vuelta["lados"] == inicial["lados"]


async def test_los_muros_de_la_hoja_se_actualizan_de_una_vez(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    await _conceptos(escenario)
    await control.post(f"{API}/semilla-de-capas")
    await control.post(f"{API}/semilla-de-confinado")
    repello = next(c for c in await _ok(await control.get(f"{API}/capas-de-acabado")) if c["nombre"] == "Repello")["id"]
    plantilla = await _plantilla_confinada(control)
    plano = await _plano(control, escenario)
    muro = await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1], en_la_red=True)
    anterior = await _ok(await control.get(f"{API}/muro-plantillas/{plantilla}"))
    cuerpo = {k: anterior[k] for k in ("nombre", "tipo", "material", "ubicacion", "partes")}
    cuerpo["elementos"] = [{"ref": "K-1", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}]
    nueva = await _ok(await control.put(f"{API}/muro-plantillas/{plantilla}", json={**cuerpo, "capas": {"interior": [{"capa_id": repello}]}}))
    assert nueva["version_nueva"] is True
    ruta = f"{API}/planos/{plano}/muro-plantillas/{plantilla}/actualizar"
    # Sin autorizar la versión nueva no hay a qué actualizar.
    assert (await _ok(await control.get(ruta)))["muros"] == 0
    await _sql("update muro_plantilla set validacion = 'validada', clave = 'T-2', validada_en = now(), validada_por = propuso_id where id = :i", i=nueva["id"])
    vista = await _ok(await control.get(ruta))
    assert (vista["muros"], vista["hacia"]["version"], vista["desde_versiones"], vista["cambian_las_capas"]) == (1, 2, [1], True)
    hecho = await _ok(await control.post(ruta))
    assert (hecho["actualizados"], hecho["trazos"]) == (1, [muro])
    assert (await _ok(await control.get(ruta)))["muros"] == 0
    assert (await _ok(await control.get(f"{API}/trazos/{muro}/muro/capas")))["plantilla_id"] == nueva["id"]


async def test_las_partidas_elegidas_son_de_la_obra(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    ids = await _conceptos(escenario)
    ruta = f"{API}/obras/{escenario.obra_id}/partidas-de-capa"
    assert (await _ok(await control.get(ruta)))["elegidas"] == []
    nodo = (await _sql("select id, concepto_id from prototipo_nodo where prototipo_id = :p and tipo = 'concepto' limit 1", p=str(escenario.prototipo_id)))[0]
    mal = await control.put(ruta, json={"concepto_id": ids["ALB-01010"], "fachada": True, "nodo_id": str(nodo["id"])})
    assert mal.status_code == 422, mal.text
    peticion = {"concepto_id": str(nodo["concepto_id"]), "fachada": True, "nodo_id": str(nodo["id"])}
    assert len((await _ok(await control.put(ruta, json=peticion)))["elegidas"]) == 1
    assert (await _ok(await control.put(ruta, json={**peticion, "nodo_id": None})))["elegidas"] == []
    assert (await control.get(f"{API}/obras/00000000-0000-0000-0000-000000000000/partidas-de-capa")).status_code == 404


@pytest.mark.parametrize("metodo", ["get", "put"])
async def test_un_trazo_que_no_existe_no_tiene_capas(control: httpx.AsyncClient, metodo: str) -> None:
    ruta = f"{API}/trazos/00000000-0000-0000-0000-000000000000/muro/capas"
    r = await (control.get(ruta) if metodo == "get" else control.put(ruta, json={"lado": "a", "cara": "interior"}))
    assert r.status_code == 404, r.text
