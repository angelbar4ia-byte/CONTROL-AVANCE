"""Las capas de acabado (A1e) sobre la casa de `casa_de_capas`: lo puesto a mano, partir o reordenar muros, actualizar la hoja y la partida a elegir."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest

from tests.integracion.casa_de_capas import API, MUROS, Casa, ok, partida
from tests.integracion.conftest import Escenario, autorizar_artefacto
from tests.integracion.test_capas_de_muro_endtoend import BASE, PA, PB, TRES, _casa
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import (
    _rastro,
    _sincronizar,
    _sql,
)


async def _ficha(casa: Casa, muro: str) -> dict[str, Any]:
    return await ok(await casa.c.get(f"{API}/trazos/{muro}/muro/capas"))


def _lado(ficha: dict[str, Any], cara: str) -> dict[str, Any]:
    return next(x for x in ficha["lados"] if x["cara"] == cara)


async def test_el_marmol_a_mano_cambia_solo_la_cara_de_la_base_y_volver_la_quita(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    await partida(escenario, presupuesto, 2, "MÁRMOL", ["ACA-30010"], casa.ids)
    muro = casa.muros[("pa", 6)]  # entre los niveles 3 y 4: hacia el 3 es interior abajo y fachada arriba del techo vecino
    ficha = await _ficha(casa, muro)
    doble = next(x for x in ficha["lados"] if {d["cara"] for d in x["da_a"]} == {"interior", "fachada"})
    antes = await casa.cantidades()
    marmol = {"nombre": "Mármol", "conceptos": [{"concepto_id": casa.ids["ACA-30010"]}]}
    await ok(await control.put(f"{API}/trazos/{muro}/muro/capas", json={"lado": doble["lado"], "capas": [marmol]}))

    medido = await casa.cantidades()
    assert medido[("ACA-30010", "MÁRMOL")] == pytest.approx(17.46, abs=0.011)
    assert medido[("ALB-01010", PA)] == pytest.approx(antes[("ALB-01010", PA)] - 17.46, abs=0.011)
    assert medido[("ALB-01212", "ALBAÑILERÍA AZ")] == antes[("ALB-01212", "ALBAÑILERÍA AZ")]
    assert medido[("ACA-03047", "PINTURA FACHADA")] == antes[("ACA-03047", "PINTURA FACHADA")]

    await ok(await control.delete(f"{API}/trazos/{muro}/muro/capas"))
    assert await casa.cantidades() == pytest.approx(antes)


async def test_la_lista_a_mano_de_un_lado_que_cambia_de_cara_deja_de_aplicar_y_avisa(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    muro = casa.muros[("pa", 0)]
    fuera = _lado(await _ficha(casa, muro), "fachada")["lado"]
    repello = {"capa_id": casa.capas["Repello"]}
    ficha = await ok(await control.put(f"{API}/trazos/{muro}/muro/capas", json={"lado": fuera, "capas": [repello]}))
    assert ficha["avisos"] == []
    antes = await casa.cantidades()
    # Se dibuja un vacío por fuera: ese lado pasa a ser interior y la lista, que era para fachada, deja de aplicar.
    vacio = await ok(await control.post(f"{API}/planos/{casa.hoja['pa']}/zonas-de-losa", json={"nombre": "Cubo", "sin_losa": True}), 201)
    await casa.losa("pa", vacio["id"], "POLYGON((0 -12, 9 -12, 9 -10.05, 0 -10.05, 0 -12))")
    ficha = await _ficha(casa, muro)
    assert any("Las capas puestas a mano eran para fachada" in a for a in ficha["avisos"]), ficha["avisos"]
    assert await casa.cantidades() != antes


async def test_partir_un_muro_ordenarlos_distinto_o_dibujarlos_al_reves_no_cambia_nada(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar(orden=tuple(reversed(range(len(MUROS)))), al_reves=True)
    assert await casa.cantidades() == pytest.approx(BASE, abs=0.011)
    await ok(await control.post(f"{API}/red-de-muros/tramos/{casa.muros[('pb', 0)]}/partir", json={"distancia_m": "4"}))
    await ok(await control.post(f"{API}/red-de-muros/tramos/{casa.muros[('pa', 4)]}/partir", json={"distancia_m": "3.3"}))
    assert await casa.cantidades() == pytest.approx(BASE, abs=0.011)


async def test_actualizar_los_muros_de_la_hoja_da_lo_mismo_que_uno_por_uno(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    casa.plantilla = await casa.artefacto("Sin acabados", [], [])
    await casa.levantar()
    assert await casa.cantidades() == {}
    guardada = next(x for x in await ok(await control.get(f"{API}/muro-plantillas")) if x["id"] == casa.plantilla)
    cuerpo = {k: guardada[k] for k in ("nombre", "tipo", "material", "ubicacion", "altura_m", "partes", "elementos")}
    cuerpo["capas"] = {cara: [{"capa_id": casa.capas[n]} for n in TRES] for cara in ("interior", "fachada")}
    nueva = await ok(await control.put(f"{API}/muro-plantillas/{casa.plantilla}", json=cuerpo))
    await autorizar_artefacto(nueva["id"])
    for k in ("pb", "pa"):
        ruta = f"{API}/planos/{casa.hoja[k]}/muro-plantillas/{nueva['id']}/actualizar"
        vista = await ok(await control.get(ruta))
        assert "capas" in str(vista).lower(), vista
        hecho = await ok(await control.post(ruta, json={}))
        assert hecho["actualizados"] == len(MUROS), (vista, hecho)
    assert await casa.cantidades() == pytest.approx(BASE, abs=0.011)


async def test_la_partida_a_elegir_se_elige_una_vez_por_obra(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    otra = await partida(escenario, presupuesto, 1, "ACABADOS PB", ["ACA-01010"], casa.ids)
    await casa.levantar()
    medido = await casa.cantidades()
    assert ("ACA-01010", PB) not in medido and ("ACA-01010", "ACABADOS PB") not in medido
    filas = [f for f in (await _rastro(control, escenario))["sin_sumar"] if f["motivo"] == "elige_su_partida"]
    assert len(filas) == 1 and filas[0]["muros"] > 1 and filas[0]["nombre"] == f"{filas[0]['muros']} muros", filas
    assert float(filas[0]["cantidad"]) == pytest.approx(246.60, abs=0.011)

    ficha = await _ficha(casa, casa.muros[("pb", 0)])
    claves = {r["motivo_clave"] for x in ficha["lados"] for r in x["renglones"] if r["clave"] == "ACA-01010" and r["m2"] and float(r["m2"]) > 0}
    assert "elige_su_partida" in claves, ficha
    ruta = f"{API}/obras/{escenario.obra_id}/partidas-de-capa"
    pendiente = (await ok(await control.get(ruta)))["por_elegir"]
    assert len(pendiente) == 1 and len(pendiente[0]["opciones"]) == 2 and pendiente[0]["fachada"] is False, pendiente
    nodo = next(o["nodo_id"] for o in pendiente[0]["opciones"] if o["nombre"].startswith("ACA-01010 ACABADOS"))
    cuerpo = {"concepto_id": pendiente[0]["concepto_id"], "planta_id": pendiente[0]["planta_id"], "fachada": False, "nodo_id": nodo}
    assert (await ok(await control.put(ruta, json=cuerpo)))["por_elegir"] == []
    await _sincronizar(control, escenario)
    medido = await casa.cantidades()
    assert medido[("ACA-01010", "ACABADOS PB")] == pytest.approx(246.60, abs=0.011), otra


async def test_un_concepto_puesto_del_catalogo_recibe_su_capa(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    org = str(escenario.org_id)
    unidad = (await _sql("select id from unidad where org_id = :o and clave = 'm2'", o=org))[0]["id"]
    concepto = str(uuid.uuid4())
    await _sql("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, 'ACA-99001', 'Pasta decorativa', :u)", i=concepto, o=org, u=str(unidad))
    pasta = await ok(await control.post(f"{API}/capas-de-acabado", json={
        "nombre": "Pasta", "dibujo": "otro", "sigue_bajo_azulejo": False, "orden": 99, "activa": True,
        "conceptos": [{"cara": "interior", "concepto_id": concepto, "desde_m": 0, "hasta_m": None}],
    }), 201)
    casa.capas["Pasta"] = pasta["id"]
    artefacto = await casa.artefacto("Tabique con pasta", ["Pasta"], [])
    muro = await casa.muro("pb", (3, -7.5), (5, -7.5), nivel=1, plantilla=artefacto)

    renglones = [r for x in (await _ficha(casa, muro))["lados"] for r in x["renglones"]]
    assert {(r["motivo_clave"], r["motivo"]) for r in renglones} == {
        ("falta_partida", "ACA-99001 no está en el presupuesto de la obra: ponlo con «Elegir del catálogo»; mientras tanto no cuenta.")
    }

    puesto = await ok(await control.post(f"{API}/obras/{escenario.obra_id}/cuantificador/conceptos/{concepto}/actividad"))
    renglones = [r for x in (await _ficha(casa, muro))["lados"] for r in x["renglones"]]
    assert [(r["cuenta"], r["motivo_clave"], r["partida_id"], r["partida"]) for r in renglones] == [(True, None, None, "Pasta decorativa")] * 2
    medidas = {n["nodo_id"]: n["cantidad_medida"] for n in await ok(await control.get(f"{API}/obras/{escenario.obra_id}/cuantificacion"))}
    assert float(medidas[puesto["actividad_id"]]) == pytest.approx(12.00, abs=0.011)
    rastro = await _rastro(control, escenario)
    assert [c["partida"] for a in rastro["artefactos"] for c in a["capas"] if c["clave"] == "ACA-99001"] == ["Pasta decorativa"]
    assert [f for f in rastro["sin_sumar"] if "ACA-99001" in str(f)] == []


async def test_un_nodo_repetido_sin_actividad_no_cuenta_para_nada(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await casa.levantar()
    antes = await casa.cantidades()
    org, proto = str(escenario.org_id), str(escenario.prototipo_id)
    capitulo = (await _sql("select id from prototipo_nodo where prototipo_id = :p and tipo = 'nivel' and nivel_id = :n", p=proto, n=presupuesto["nivel"][1]))[0]["id"]
    rama, nodo = str(uuid.uuid4()), str(uuid.uuid4())
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, orden) values (:i, :o, :p, :pa, 'agrupador', 'CHIMENEA PB', 'AG-99', 99)",
        i=rama, o=org, p=proto, pa=str(capitulo),
    )
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', 'Repello', 'ALB-01010', :c, 1)",
        i=nodo, o=org, p=proto, pa=rama, c=casa.ids["ALB-01010"],
    )
    assert await casa.cantidades() == pytest.approx(antes, abs=0.011)
    ruta = f"{API}/obras/{escenario.obra_id}/partidas-de-capa"
    assert (await ok(await control.get(ruta)))["por_elegir"] == []
    mal = await control.put(ruta, json={"concepto_id": casa.ids["ALB-01010"], "planta_id": casa.planta["pb"], "fachada": False, "nodo_id": nodo})
    assert mal.status_code == 422 and "todavía no existe en la obra" in mal.text, mal.text


async def test_un_nodo_sin_actividad_es_falta_de_partida_hasta_que_se_pone_en_la_obra(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    concepto = casa.ids["ACA-30010"]  # el árbol lo trae en un nodo sin actividad
    capitulo = (await _sql(
        "select id from prototipo_nodo where prototipo_id = :p and tipo = 'nivel' and nivel_id = :n",
        p=str(escenario.prototipo_id), n=presupuesto["nivel"][1],
    ))[0]["id"]
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', 'Mármol', 'ACA-30010', :c, 99)",
        i=str(uuid.uuid4()), o=str(escenario.org_id), p=str(escenario.prototipo_id), pa=str(capitulo), c=concepto,
    )
    capa = await ok(await control.post(f"{API}/capas-de-acabado", json={
        "nombre": "Mármol suelto", "dibujo": "otro", "sigue_bajo_azulejo": False, "orden": 99, "activa": True,
        "conceptos": [{"cara": "interior", "concepto_id": concepto, "desde_m": 0, "hasta_m": None}],
    }), 201)
    casa.capas["Mármol suelto"] = capa["id"]
    artefacto = await casa.artefacto("Tabique con mármol", ["Mármol suelto"], [])
    muro = await casa.muro("pb", (3, -7.5), (5, -7.5), nivel=1, plantilla=artefacto)

    async def del_panel() -> set[tuple[Any, ...]]:
        renglones = [r for x in (await _ficha(casa, muro))["lados"] for r in x["renglones"]]
        return {(r["cuenta"], r["motivo_clave"], r["partida"], r["motivo"]) for r in renglones}

    async def sin_sumar() -> list[tuple[str, str]]:
        await _sincronizar(control, escenario)
        return [(f["motivo"], f["texto"]) for f in (await _rastro(control, escenario))["sin_sumar"] if "ACA-30010" in str(f)]

    falta = "ACA-30010 no está en el presupuesto de la obra: ponlo con «Elegir del catálogo»; mientras tanto no cuenta."
    assert await del_panel() == {(False, "falta_partida", None, falta)}
    assert await sin_sumar() == [("falta_partida", falta)]

    puesto = await ok(await control.post(f"{API}/obras/{escenario.obra_id}/cuantificador/conceptos/{concepto}/actividad"))
    medidas = {n["nodo_id"]: n["cantidad_medida"] for n in await ok(await control.get(f"{API}/obras/{escenario.obra_id}/cuantificacion"))}
    assert float(medidas[puesto["actividad_id"]]) == pytest.approx(12.00, abs=0.011)
    assert {(c, m) for c, m, _, _ in await del_panel()} == {(True, None)}
    assert await sin_sumar() == []
