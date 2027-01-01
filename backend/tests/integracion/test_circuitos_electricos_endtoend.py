"""Los circuitos eléctricos de una hoja (0243) por HTTP contra Postgres real: el cuadro, lo que Control de obra cambia a mano, lo guardado antes, quién puede y el costo en consultas."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import asyncio
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine, event

from obractrl.infrastructure.db.sesion import ContextoSesion
from tests.integracion.casa_de_capas import API, ok
from tests.integracion.conftest import Escenario
from tests.integracion.test_autotrazo_de_instalaciones_endtoend import (
    _geometria,
    _origen,
    _recorridos,
    _salida,
)
from tests.integracion.test_espacios_endtoend import _espacio, _rama_de_espacio
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    _cliente,
    _trazo,
    control,
    residente,
)
from tests.integracion.test_muebles_de_instalacion_endtoend import _obra
from tests.integracion.test_plantillas_de_prototipo_endtoend import _medido, arbol  # noqa: F401
from tests.integracion.test_primer_artefacto_muro_endtoend import presupuesto  # noqa: F401
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql
from tests.integracion.test_reiniciar_organizacion import _reiniciar
from tests.integracion.test_zapata_corrida_endtoend import _calibrar, _catalogo, _zona

ORIGEN = "POINT(0 0)"


async def _hoja(c: httpx.AsyncClient, e: Escenario, *, origen: bool = True) -> tuple[str, str]:
    plano, z = await _zona(c, e)
    await _calibrar(c, plano)  # 1 m por unidad
    if origen:
        await _origen(c, plano, "electrica", ORIGEN)
    return plano, z["id"]


async def _poner(c: httpx.AsyncClient, plano: str, zona: str, punto: str, aparato: str = "contacto") -> dict[str, Any]:
    trazo = await _trazo(c, plano, punto)
    r = await c.post(f"{API}/zonas-de-losa/{zona}/instalaciones-electricas", json={"elemento_clave": "SAL-ELE", "trazo_id": trazo, "aparato": aparato})
    assert r.status_code == 201, r.text
    return r.json()


async def _cuadro(c: httpx.AsyncClient, plano: str) -> dict[str, Any]:
    return await ok(await c.get(f"{API}/planos/{plano}/circuitos"))


def _por_numero(cuadro: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {c["numero"]: c for c in cuadro["circuitos"]}


def _salidas(c: dict[str, Any]) -> set[str]:
    return {s["id"] for s in c["salidas"]}


def _metros(cuadro: dict[str, Any]) -> list[tuple[int, Any, Any]]:
    return [(c["numero"], c["mangueras"], c["cables"]) for c in cuadro["circuitos"]]


async def _lineas_que_llegan_al_centro(c: httpx.AsyncClient, plano: str, zona: str) -> int:
    ductos = [r for r in await _recorridos(c, "electrica", zona) if r["elemento_clave"] == "REC-DUC"]
    lineas = [await _geometria(c, plano, r["trazo_id"]) for r in ductos]
    return sum([0.0, 0.0] in linea for linea in lineas)


async def test_el_cuadro_dice_cada_circuito_y_al_centro_de_carga_llega_una_manguera_por_circuito(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    contactos = [(await _poner(control, plano, zona, f"POINT({x} 3)"))["id"] for x in (2, 4, 6)]
    focos = [(await _poner(control, plano, zona, f"POINT({x} 5)", "centro"))["id"] for x in (2, 4)]
    cuadro = await _cuadro(control, plano)
    assert cuadro["avisos"] == [] and cuadro["por_armar"] is None and cuadro["sin_circuito"] == []
    # Los números se dan en el orden en que van naciendo: primero se pusieron los contactos.
    de_contactos, alumbrado = _por_numero(cuadro)[1], _por_numero(cuadro)[2]
    assert (alumbrado["nombre"], _salidas(alumbrado), alumbrado["amperes"], alumbrado["calibre"], alumbrado["cuentan"], alumbrado["limite"], alumbrado["watts"]) == (
        "Alumbrado", set(focos), 15, "14", 2, 25, 120,
    )
    assert (de_contactos["nombre"], _salidas(de_contactos), de_contactos["amperes"], de_contactos["calibre"], de_contactos["tierra"], de_contactos["watts"]) == (
        "Contactos", set(contactos), 20, "12", "14", 540,
    )
    [manguera] = de_contactos["mangueras"]
    assert (manguera["tipo"], manguera["diametro"]) == ("poliducto", "1/2") and manguera["metros"] > 0
    # Cada circuito lleva fase, neutro y tierra: el cable sale de esos metros.
    assert {k["calibre"] for k in de_contactos["cables"]} == {"12", "14"}
    assert await _lineas_que_llegan_al_centro(control, plano, zona) == 2
    # Los trazos del plano dicen su circuito y por dónde van.
    trazos = (await ok(await control.get(f"{API}/planos/{plano}/trazos")))["features"]
    assert {(t["properties"].get("circuito"), t["properties"].get("va_por")) for t in trazos if t["properties"].get("circuito")} == {(2, "techo"), (1, "piso")}


async def test_lo_cambiado_a_mano_no_se_rearma_solo_y_volver_a_armar_lo_olvida(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    a, b = [(await _poner(control, plano, zona, f"POINT({x} 3)"))["id"] for x in (2, 4)]
    [primero] = (await _cuadro(control, plano))["circuitos"]
    # Un circuito nuevo con una salida.
    cuadro = await ok(await control.post(f"{API}/planos/{plano}/circuitos", json={"salidas": [b]}))
    assert [_salidas(c) for c in cuadro["circuitos"]] == [{a}, {b}] and all(c["a_mano"] for c in cuadro["circuitos"])
    assert await _lineas_que_llegan_al_centro(control, plano, zona) == 2
    nuevo = cuadro["circuitos"][1]
    cuadro = await ok(await control.put(f"{API}/circuitos-electricos/{nuevo['id']}", json={"amperes": 30, "calibre": "10"}))
    assert (cuadro["circuitos"][1]["amperes"], cuadro["circuitos"][1]["calibre"]) == (30, "10")
    assert "10" in {k["calibre"] for k in cuadro["circuitos"][1]["cables"]}
    # Otra salida no deshace lo hecho a mano.
    d = (await _poner(control, plano, zona, "POINT(6 3)"))["id"]
    cuadro = await _cuadro(control, plano)
    assert _salidas(_por_numero(cuadro)[primero["numero"]]) >= {a} and b in _salidas(_por_numero(cuadro)[nuevo["numero"]])
    assert (_por_numero(cuadro)[nuevo["numero"]]["calibre"], d in {s for c in cuadro["circuitos"] for s in _salidas(c)}) == ("10", True)
    # Pasar todo a uno deja vacío al otro; solo vacío se quita.
    destino = _por_numero(cuadro)[primero["numero"]]["id"]
    r = await control.delete(f"{API}/circuitos-electricos/{nuevo['id']}")
    assert r.status_code == 422 and "vacío" in r.text
    cuadro = await ok(await control.put(f"{API}/circuitos-electricos/{destino}/salidas", json={"salidas": [a, b, d]}))
    assert _salidas(_por_numero(cuadro)[primero["numero"]]) == {a, b, d} and await _lineas_que_llegan_al_centro(control, plano, zona) == 1
    cuadro = await ok(await control.delete(f"{API}/circuitos-electricos/{nuevo['id']}"))
    assert [c["numero"] for c in cuadro["circuitos"]] == [primero["numero"]]
    # Volver a armar olvida lo cambiado.
    cuadro = await ok(await control.post(f"{API}/planos/{plano}/circuitos/armar"))
    assert [(c["a_mano"], c["calibre"], len(c["salidas"])) for c in cuadro["circuitos"]] == [(False, "12", 3)]
    # Lo que no vale se dice.
    mini = (await _poner(control, plano, zona, "POINT(8 3)", "mini_split"))["id"]
    uno = cuadro["circuitos"][0]["id"]
    r = await control.put(f"{API}/circuitos-electricos/{uno}/salidas", json={"salidas": [mini]})
    assert r.status_code == 422 and "mini split" in r.text.lower()
    assert (await control.put(f"{API}/circuitos-electricos/{uno}/salidas", json={"salidas": [str(uuid.uuid4())]})).status_code == 422
    assert (await control.put(f"{API}/circuitos-electricos/{uuid.uuid4()}", json={"amperes": 20})).status_code == 404
    assert (await control.put(f"{API}/circuitos-electricos/{uno}", json={"calibre": "18"})).status_code == 422
    # El mini split queda solo y sin cable: el catálogo no lo trae.
    suyo = next(c for c in (await _cuadro(control, plano))["circuitos"] if c["clase"] == "mini_split")
    assert (_salidas(suyo), suyo["calibre"], suyo["polos"], suyo["watts"], suyo["cables"]) == ({mini}, None, 2, None, [])


async def test_lo_guardado_antes_conserva_sus_metros_hasta_que_alguien_agrega_una_salida(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    salida = await _poner(control, plano, zona, "POINT(2 3)")
    # Como una hoja guardada antes: sus recorridos automáticos y ningún circuito.
    await _sql("delete from circuito_electrico where plano_id = :p", p=plano)
    antes = [(r["id"], await _geometria(control, plano, r["trazo_id"])) for r in await _recorridos(control, "electrica", zona)]
    cuadro = await _cuadro(control, plano)
    assert cuadro["circuitos"] == [] and "todavía no tiene circuitos" in cuadro["por_armar"]
    # Calibrar no arma nada.
    await _calibrar(control, plano)
    assert (await _cuadro(control, plano))["circuitos"] == []
    assert [(r["id"], await _geometria(control, plano, r["trazo_id"])) for r in await _recorridos(control, "electrica", zona)] == antes
    otra = await _poner(control, plano, zona, "POINT(4 3)")
    assert "Se armaron los circuitos de esta hoja" in otra["autotrazo"]["aviso"]
    [c] = (await _cuadro(control, plano))["circuitos"]
    assert _salidas(c) == {salida["id"], otra["id"]}


async def test_quitar_una_salida_y_volver_a_ponerla_da_los_mismos_metros(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    await _poner(control, plano, zona, "POINT(2 3)")
    ultima = await _poner(control, plano, zona, "POINT(6 3)")
    antes = _metros(await _cuadro(control, plano))
    assert (await control.delete(f"{API}/instalaciones-electricas-de-zona/{ultima['id']}")).status_code == 204
    assert _metros(await _cuadro(control, plano)) != antes
    await _poner(control, plano, zona, "POINT(6 3)")
    assert _metros(await _cuadro(control, plano)) == antes
    # Quitar todas quita los circuitos.
    for c in (await _cuadro(control, plano))["circuitos"]:
        for s in c["salidas"]:
            assert (await control.delete(f"{API}/instalaciones-electricas-de-zona/{s['id']}")).status_code == 204
    assert (await _cuadro(control, plano))["circuitos"] == []
    assert await _recorridos(control, "electrica", zona) == []


async def test_dos_salidas_puestas_a_la_vez_quedan_las_dos_en_sus_circuitos(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    uno, dos = await asyncio.gather(_poner(control, plano, zona, "POINT(2 3)"), _poner(control, plano, zona, "POINT(4 3)"))
    [c] = (await _cuadro(control, plano))["circuitos"]
    assert _salidas(c) == {uno["id"], dos["id"]} and (await _cuadro(control, plano))["por_armar"] is None
    assert len(await _recorridos(control, "electrica", zona)) == 4 and await _lineas_que_llegan_al_centro(control, plano, zona) == 1


async def test_el_residente_ve_y_no_cambia_y_otra_organizacion_no_ve_nada(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, zona = await _hoja(control, escenario)
    salida = (await _poner(control, plano, zona, "POINT(2 3)"))["id"]
    [c] = (await _cuadro(residente, plano))["circuitos"]
    assert _salidas(c) == {salida}
    for peticion in (
        residente.post(f"{API}/planos/{plano}/circuitos/armar"),
        residente.post(f"{API}/planos/{plano}/circuitos", json={"salidas": [salida]}),
        residente.put(f"{API}/circuitos-electricos/{c['id']}", json={"amperes": 30}),
        residente.put(f"{API}/circuitos-electricos/{c['id']}/salidas", json={"salidas": [salida]}),
        residente.delete(f"{API}/circuitos-electricos/{c['id']}"),
    ):
        assert (await peticion).status_code == 403
    async with _cliente(ContextoSesion(org_id=uuid.uuid4(), usuario_id=uuid.uuid4(), rol="control_obra")) as ajeno:
        assert (await ajeno.get(f"{API}/planos/{plano}/circuitos")).status_code == 404
        assert (await ajeno.put(f"{API}/circuitos-electricos/{c['id']}", json={"amperes": 30})).status_code == 404


async def test_el_residente_coloca_un_contacto_y_se_arma_sin_danar_los_recorridos_de_los_demas(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    obra = await _obra(control, escenario, presupuesto)
    await obra.cargar()
    await obra.validar("SAL-CON")
    await obra.origen("electrica", ORIGEN)
    [primero] = await obra.colocar("SAL-CON", "POINT(2 3)")
    antes = await obra.recorridos()
    cuerpo = {"artefacto_id": obra.muebles["SAL-CON"]["id"], "version_plano": 1, "instancias": [{"geometria_wkt": "POINT(4 3)"}]}
    [segundo] = await ok(await residente.post(f"{API}/planos/{obra.plano}/artefactos", json=cuerpo), 201)
    assert segundo["circuito"] == primero["circuito"] and segundo["circuito"]["nombre"] == "Contactos"
    cuadro = await _cuadro(control, obra.plano)
    [c] = cuadro["circuitos"]
    assert {i.split(":")[0] for i in _salidas(c)} == {primero["id"], segundo["id"]} and cuadro["por_armar"] is None
    despues = await obra.recorridos()
    assert {k: len(v) for k, v in despues.items()} == {k: 2 * len(v) for k, v in antes.items()}


async def test_las_lecturas_al_poner_una_salida_no_crecen_con_las_que_ya_hay(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    consultas: list[str] = []

    def anota(_c: Any, _cu: Any, sql: str, *_: Any) -> None:
        consultas.append(sql)

    async def contar(punto: str) -> int:
        trazo = await _trazo(control, plano, punto)
        cuerpo = {"elemento_clave": "SAL-ELE", "trazo_id": trazo, "aparato": "contacto"}
        consultas.clear()
        event.listen(Engine, "before_cursor_execute", anota)
        try:
            await ok(await control.post(f"{API}/zonas-de-losa/{zona}/instalaciones-electricas", json=cuerpo), 201)
        finally:
            event.remove(Engine, "before_cursor_execute", anota)
        return sum(1 for s in consultas if s.lstrip().lower().startswith(("select", "with")))

    await _salida(control, "electrica", zona, plano, "POINT(1 3)")
    segunda = await contar("POINT(2 3)")
    for i in range(20):
        await _poner(control, plano, zona, f"POINT({i % 10} {4 + i // 10})")
    vigesima = await contar("POINT(9 9)")
    print(f"\nlecturas al poner la segunda salida: {segunda}; con 22: {vigesima}")
    assert vigesima <= segunda + 6


async def test_los_arcos_de_un_circuito_no_se_borran_solos_ni_se_arrastran_con_la_salida_de_al_lado(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    primera = await _poner(control, plano, zona, "POINT(2 3)")
    segunda = await _poner(control, plano, zona, "POINT(4 3)")  # cuelga de la primera
    recorridos = await _recorridos(control, "electrica", zona)
    ajenos = [r["trazo_id"] for r in recorridos if r["salidas_conectadas"] == [segunda["id"]]]
    assert len(ajenos) == 2
    # Una sola línea de circuito no se borra: la traza su circuito.
    r = await control.delete(f"{API}/trazos/{ajenos[0]}")
    assert r.status_code in (403, 422) and "circuito" in r.text, r.text
    # Mover la primera salida con una ventana que alcanzó los arcos de la segunda: se rehacen y siguen automáticos.
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [primera["trazo_id"], *ajenos], "dx": "0", "dy": "2"})
    assert r.status_code == 200, r.text
    assert {x["trazado"] for x in await _recorridos(control, "electrica", zona)} == {"auto"}
    assert (await _cuadro(control, plano))["por_armar"] is None
    # Borrarlas juntas: los arcos de la que se queda no se borran (al deshacer no se duplican).
    r = await control.post(f"{API}/trazos/eliminar", json={"trazo_ids": [primera["trazo_id"], *ajenos]})
    assert r.status_code == 200, r.text
    assert r.json()["eliminados"] == [primera["trazo_id"]] and set(ajenos) <= set(r.json()["con_su_mueble"])
    quedan = await _recorridos(control, "electrica", zona)
    assert len(quedan) == 2 and all(x["salidas_conectadas"] == [segunda["id"]] and x["trazado"] == "auto" for x in quedan)
    assert await _lineas_que_llegan_al_centro(control, plano, zona) == 1


async def test_reiniciar_la_organizacion_se_lleva_los_circuitos(
    control: httpx.AsyncClient, contexto_control: ContextoSesion, escenario: Escenario
) -> None:
    plano, zona = await _hoja(control, escenario)
    await _poner(control, plano, zona, "POINT(2 3)")
    await _reiniciar(contexto_control)
    for tabla in ("circuito_electrico", "circuito_salida"):
        [fila] = await _sql(f"select count(*) as n from {tabla} where org_id = :o", o=str(escenario.org_id))
        assert fila["n"] == 0, tabla


async def _cuarto_con_partidas(c: httpx.AsyncClient, e: Escenario, arbol: dict[str, str], nombre: str, conceptos: dict[str, Any]) -> tuple[str, dict[str, str]]:
    """Un espacio con su partida de cada concepto: ``(espacio_id, clave → actividad)``."""
    espacio = await _espacio(c, e.obra_id, nombre)
    ramas = {clave: await _rama_de_espacio(e, arbol, f"{nombre} {clave}", concepto, "ml") for clave, concepto in conceptos.items()}
    assert (await c.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [r["rama"] for r in ramas.values()]})).status_code == 200
    return espacio["id"], {clave: r["actividad"] for clave, r in ramas.items()}


async def _el_presupuesto_cuadra_con_el_cuadro(c: httpx.AsyncClient, e: Escenario, plano: str, partidas: list[dict[str, str]]) -> dict[str, float]:
    """Lo que llega a las partidas (ducto EJ-890, cable 14 EJ-895 y 12 EJ-896) es lo que el cuadro dice que se paga de más."""
    cuadro = await _cuadro(c, plano)
    del_cuadro = {
        "EJ-890": sum(m["de_mas"] for k in cuadro["circuitos"] for m in k["mangueras"]),
        "EJ-895": sum(m["de_mas"] for k in cuadro["circuitos"] for m in k["cables"] if m["calibre"] == "14"),
        "EJ-896": sum(m["de_mas"] for k in cuadro["circuitos"] for m in k["cables"] if m["calibre"] == "12"),
    }
    for clave, de_mas in del_cuadro.items():
        escrito = sum([await _medido(c, e, p[clave]) or 0.0 for p in partidas])
        assert escrito == pytest.approx(de_mas, abs=0.005), (clave, escrito, de_mas)
    return del_cuadro


async def test_lo_que_llega_a_las_partidas_es_lo_que_dice_el_cuadro_con_el_circuito_en_dos_zonas_y_dos_espacios(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    plano, zona = await _hoja(control, escenario)
    r = await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Ala", "altura_libre_m": "2.50", "espesor_m": "0.14"})
    assert r.status_code == 201, r.text
    otra_zona = r.json()["id"]
    conceptos = {clave: await _catalogo(escenario, clave, "ml") for clave in ("EJ-890", "EJ-895", "EJ-896")}
    sala, de_sala = await _cuarto_con_partidas(control, escenario, arbol, "Sala", conceptos)
    comedor, de_comedor = await _cuarto_con_partidas(control, escenario, arbol, "Comedor", conceptos)
    salidas = []
    for x, z, espacio in ((32, zona, sala), (34, zona, sala), (36, otra_zona, comedor), (38, otra_zona, comedor)):
        trazo = await _trazo(control, plano, f"POINT({x} 3)")
        r = await control.post(
            f"{API}/zonas-de-losa/{z}/instalaciones-electricas", json={"elemento_clave": "SAL-ELE", "trazo_id": trazo, "aparato": "contacto", "espacio_id": espacio}
        )
        assert r.status_code == 201, r.text
        salidas.append(r.json())
    partidas = [de_sala, de_comedor]
    [circuito] = (await _cuadro(control, plano))["circuitos"]
    antes = await _el_presupuesto_cuadra_con_el_cuadro(control, escenario, plano, partidas)
    # La primera manguera es larga y a las demás les sobra: la tierra llega y el excedente se comparte entre las dos zonas.
    assert antes["EJ-890"] > 0 and antes["EJ-895"] > 0  # EJ-895: la tierra
    medido = sum(m["metros"] for m in circuito["mangueras"])
    assert antes["EJ-890"] == pytest.approx(medido - 4 * 4.0, abs=0.005)

    # Mover una salida.
    r = await control.post(f"{API}/trazos/transformar", json={"trazo_ids": [salidas[3]["trazo_id"]], "dx": "6", "dy": "0"})
    assert r.status_code == 200, r.text
    movida = await _el_presupuesto_cuadra_con_el_cuadro(control, escenario, plano, partidas)
    assert movida["EJ-890"] > antes["EJ-890"]
    # Borrar una salida.
    assert (await control.delete(f"{API}/instalaciones-electricas-de-zona/{salidas[1]['id']}")).status_code == 204
    await _el_presupuesto_cuadra_con_el_cuadro(control, escenario, plano, partidas)
    # Pasar una salida a otro circuito y «Volver a armar».
    await ok(await control.post(f"{API}/planos/{plano}/circuitos", json={"salidas": [salidas[3]["id"]]}))
    await _el_presupuesto_cuadra_con_el_cuadro(control, escenario, plano, partidas)
    await ok(await control.post(f"{API}/planos/{plano}/circuitos/armar"))
    await _el_presupuesto_cuadra_con_el_cuadro(control, escenario, plano, partidas)


async def test_el_recorrido_a_mano_cuenta_en_su_circuito_solo_si_todas_sus_salidas_son_de_el_y_toma_su_cable(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    # Dibujado a mano antes de marcar el centro de carga: un ducto que alimenta las dos salidas.
    plano, zona = await _hoja(control, escenario, origen=False)
    conceptos = {clave: await _catalogo(escenario, clave, "ml") for clave in ("EJ-890", "EJ-895", "EJ-896")}
    sala, de_sala = await _cuarto_con_partidas(control, escenario, arbol, "Sala", conceptos)
    a, b = [(await _poner(control, plano, zona, f"POINT({x} 3)"))["id"] for x in (2, 4)]
    linea = await _trazo(control, plano, "LINESTRING(0 0, 30 0, 30 3)")
    r = await control.post(
        f"{API}/zonas-de-losa/{zona}/instalaciones-electricas",
        json={"elemento_clave": "REC-DUC", "trazo_id": linea, "salidas_conectadas": [a, b], "espacio_id": sala},
    )
    assert r.status_code == 201, r.text
    await _origen(control, plano, "electrica", ORIGEN)
    await ok(await control.post(f"{API}/planos/{plano}/circuitos/armar"))
    [uno] = (await _cuadro(control, plano))["circuitos"]
    # 33 m de línea − 2 × 4 m que traen las dos: las dos salidas restan en el cuadro, no solo la primera.
    assert sum(m["de_mas"] for m in uno["mangueras"]) == pytest.approx(25.0, abs=0.005)
    await _el_presupuesto_cuadra_con_el_cuadro(control, escenario, plano, [de_sala])
    # Con sus salidas en dos circuitos se mide solo, igual en los dos lados.
    await ok(await control.post(f"{API}/planos/{plano}/circuitos", json={"salidas": [b]}))
    await _el_presupuesto_cuadra_con_el_cuadro(control, escenario, plano, [de_sala])


async def test_el_cable_ajustado_a_mano_toma_el_calibre_y_la_tierra_del_circuito_al_que_pasa(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    a, b = [(await _poner(control, plano, zona, f"POINT({x} 3)"))["id"] for x in (2, 4)]
    linea = await _trazo(control, plano, "LINESTRING(0 0, 2 0, 2 3)")
    # El cable que trazó el circuito para `a`, ajustado a mano (otra línea y otro calibre).
    url = f"{API}/zonas-de-losa/{zona}/instalaciones-electricas"
    mano = next(f["id"] for f in await ok(await control.get(url)) if f["elemento_clave"] == "REC-CAB" and f["salidas_conectadas"] == [a])
    r = await control.put(f"{API}/instalaciones-electricas-de-zona/{mano}", json={"elemento_clave": "REC-CAB", "trazo_id": linea, "salidas_conectadas": [a], "calibre": "8"})
    assert r.status_code == 200, r.text
    r = await control.put(f"{API}/recorridos-de-instalacion/{mano}/vertices", json={"vertices": [[0, 0], [2, 0], [2, 3]]})
    assert r.status_code == 200 and r.json()["trazado"] == "manual", r.text

    async def calibre() -> str:
        filas = (await ok(await control.get(f"{API}/zonas-de-losa/{zona}/instalaciones-electricas")))
        return next(f["calibre"] for f in filas if f["id"] == mano)

    await ok(await control.post(f"{API}/planos/{plano}/circuitos", json={"salidas": [a]}))
    assert await calibre() == "12"
    destino = next(c for c in (await _cuadro(control, plano))["circuitos"] if b in _salidas(c))
    await ok(await control.put(f"{API}/circuitos-electricos/{destino['id']}", json={"calibre": "10"}))
    await ok(await control.put(f"{API}/circuitos-electricos/{destino['id']}/salidas", json={"salidas": [a]}))
    assert await calibre() == "10"


async def test_el_contacto_de_fuerza_acompanado_a_mano_se_avisa(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, zona = await _hoja(control, escenario)
    a = (await _poner(control, plano, zona, "POINT(2 3)"))["id"]
    trazo = await _trazo(control, plano, "POINT(4 3)")
    r = await control.post(f"{API}/zonas-de-losa/{zona}/instalaciones-electricas", json={"elemento_clave": "SAL-ELE", "trazo_id": trazo, "aparato": "contacto", "tipo": "fuerza"})
    assert r.status_code == 201, r.text
    cuadro = await _cuadro(control, plano)
    assert cuadro["avisos"] == []
    destino = next(c for c in cuadro["circuitos"] if a in _salidas(c))
    cuadro = await ok(await control.put(f"{API}/circuitos-electricos/{destino['id']}/salidas", json={"salidas": [r.json()["id"]]}))
    assert cuadro["avisos"] == [f"C{destino['numero']} lleva un contacto de fuerza con otras salidas: la regla general es que vaya solo."]
