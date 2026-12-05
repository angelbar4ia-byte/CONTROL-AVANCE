"""La zapata corrida (ZAP-CORRIDA, migración 0152) por HTTP de punta a punta contra Postgres real."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.domain.cuantificacion.zapata_corrida import (
    EntradaZapataCorrida,
    calcular_zapata_corrida,
)
from tests.integracion.conftest import (
    DATABASE_URL_ADMIN,
    Escenario,
    nivel_de_la_hoja,
    quitar_escala,
)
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

API = "/api/v1"


def _zapatas(zona: str) -> str:
    return f"{API}/zonas-de-losa/{zona}/zapatas-corridas"


async def _calculo(c: httpx.AsyncClient, zona: str) -> dict:
    r = await c.get(f"{_zapatas(zona)}/calculo")
    assert r.status_code == 200, r.text
    return r.json()


async def _calibrar(c: httpx.AsyncClient, plano: str) -> None:
    assert (await c.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200


async def _zona(c: httpx.AsyncClient, escenario: Escenario, **cuerpo: str) -> tuple[str, dict]:
    plano = (await c.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Cimentación", "archivo_url": "e2e/zc.pdf"})).json()["id"]
    await nivel_de_la_hoja(plano)
    r = await c.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Cimentación", "altura_libre_m": "0.50", "espesor_m": "0.14", "uso_de_losa": "cimentacion", **cuerpo})
    assert r.status_code == 201, r.text
    return plano, r.json()


async def test_la_zapata_toma_su_longitud_de_la_linea_y_su_zanja_de_las_cotas_y_sigue_a_la_escala(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario, cota_piso_m="0")
    linea = await _trazo(control, plano, "LINESTRING(0 0, 10 0)")
    await quitar_escala(plano)
    r = await control.post(_zapatas(z["id"]), json={"trazo_id": linea, "cota_desplante_m": -0.8})
    assert r.status_code == 201, r.text
    nueva = r.json()
    assert (nueva["elemento_clave"], nueva["cota_desplante_m"], nueva["cota_terreno_m"], nueva["ancho_cm"], nueva["peralte_cm"], nueva["holgura_zanja_cm"]) == (
        "ZAP-CORRIDA", -0.8, None, 60.0, 20.0, 20.0
    )
    c = await _calculo(control, z["id"])
    [e] = c["zapatas"]
    assert c["escala_definida"] is False and e["origen_de_cotas"] == {"desplante": "explicita", "terreno": "piso_de_la_zona"}
    esperado = calcular_zapata_corrida(EntradaZapataCorrida(longitud_m=10.0, cota_desplante_m=-0.8, cota_terreno_m=0.0))
    v = e["calculo"]["volumenes"]
    assert e["longitud_m"] == pytest.approx(10.0) and v["concreto_m3"] == pytest.approx(esperado["volumenes"]["concreto_m3"]) == pytest.approx(1.2)
    assert v["excavacion_m3"] == pytest.approx(0.8 * 0.8 * 10) and v["relleno_m3"] == pytest.approx(v["excavacion_m3"] - v["concreto_m3"])
    assert any("no tiene escala calibrada" in a for a in e["calculo"]["advertencias"])
    [conc] = e["calculo"]["conceptos"]
    assert (conc["concepto"]["clave"], conc["unidad"], conc["cantidad"]) == ("EJ-860", "m", pytest.approx(10.0)) and conc["concepto"]["estado"] == "propuesto"
    assert c["totales"]["conceptos"][0]["concepto"]["clave"] == "EJ-860" and c["totales"]["excavacion_m3"] == pytest.approx(v["excavacion_m3"])
    # Medición derivada: al calibrar (2 m por unidad) la línea mide el doble y la zapata con ella, sin tocarla.
    assert (await control.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "8"})).status_code == 200
    [e] = (await _calculo(control, z["id"]))["zapatas"]
    assert e["longitud_m"] == pytest.approx(20.0) and e["calculo"]["volumenes"]["concreto_m3"] == pytest.approx(2.4)
    # Cambiar: sección, holgura, terreno y acero editables; sin `espacio_id` conserva su espacio.
    cuerpo = {
        "trazo_id": linea, "cota_desplante_m": -1.2, "cota_terreno_m": 0.2, "ancho_cm": 80, "peralte_cm": 25, "holgura_zanja_cm": 40, "ancho_de_lo_que_desplanta_cm": 15,
        "varilla_transversal": 4, "separacion_transversal_cm": 20, "varilla_longitudinal": 3, "separacion_longitudinal_cm": 25, "recubrimiento_cm": 4,
    }
    cambiada = await control.put(f"{API}/zapatas-corridas-de-zona/{nueva['id']}", json=cuerpo)
    assert cambiada.status_code == 200, cambiada.text
    [e] = (await _calculo(control, z["id"]))["zapatas"]
    editada = calcular_zapata_corrida(
        EntradaZapataCorrida(
            longitud_m=20.0, cota_desplante_m=-1.2, cota_terreno_m=0.2, ancho_cm=80, peralte_cm=25, holgura_zanja_cm=40, ancho_de_lo_que_desplanta_cm=15,
            varilla_transversal=4, separacion_transversal_cm=20, varilla_longitudinal=3, separacion_longitudinal_cm=25, recubrimiento_cm=4,
        )
    )
    assert e["origen_de_cotas"]["terreno"] == "explicita" and e["calculo"]["volumenes"] == pytest.approx(editada["volumenes"])
    assert e["calculo"]["acero"]["metros"] == pytest.approx(editada["acero"]["metros"])
    assert (await control.delete(f"{API}/zapatas-corridas-de-zona/{nueva['id']}")).status_code == 204
    assert (await control.get(_zapatas(z["id"]))).json() == []
    assert (await control.delete(f"{API}/zapatas-corridas-de-zona/{nueva['id']}")).status_code == 404


async def test_el_desplante_puede_salir_de_un_punto_de_nivel_exterior_y_la_zapata_sigue_al_punto(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    punto = await _trazo(control, plano, "POINT(2 2)")
    assert (await control.put(f"{API}/trazos/{punto}/nivel-exterior", json={"cota_m": "-0.60", "rotulo": "Desplante ZC-1"})).status_code == 200
    r = await control.post(_zapatas(z["id"]), json={"trazo_id": linea, "punto_nivel_id": punto})
    assert r.status_code == 201, r.text
    [e] = (await _calculo(control, z["id"]))["zapatas"]
    assert e["origen_de_cotas"]["desplante"] == "punto_de_nivel" and e["calculo"]["cotas"]["desplante_m"] == pytest.approx(-0.60)
    assert (await control.put(f"{API}/trazos/{punto}/nivel-exterior", json={"cota_m": "-1.00", "rotulo": "Desplante ZC-1"})).status_code == 200
    [e] = (await _calculo(control, z["id"]))["zapatas"]
    assert e["calculo"]["cotas"]["profundidad_m"] == pytest.approx(1.0)
    zapata = r.json()
    # La cota tecleada manda sobre el punto.
    assert (await control.put(f"{API}/zapatas-corridas-de-zona/{zapata['id']}", json={"trazo_id": linea, "punto_nivel_id": punto, "cota_desplante_m": -1.5})).status_code == 200
    [e] = (await _calculo(control, z["id"]))["zapatas"]
    assert e["origen_de_cotas"]["desplante"] == "explicita" and e["calculo"]["cotas"]["desplante_m"] == -1.5
    # Un punto que se borra deja la zapata sin cota y lo dice, sin romper el cálculo de la zona.
    assert (await control.put(f"{API}/zapatas-corridas-de-zona/{zapata['id']}", json={"trazo_id": linea, "punto_nivel_id": punto})).status_code == 200
    assert (await control.delete(f"{API}/trazos/{punto}")).status_code in (200, 204)
    c = await _calculo(control, z["id"])
    [e] = c["zapatas"]
    assert e["calculo"] is None and "ya no existe" in e["error"] and any("no se puede calcular" in a for a in c["advertencias"])
    assert c["totales"]["conceptos"] == [] and c["por_espacio"] == []


async def test_un_terreno_por_debajo_del_desplante_se_avisa_y_lo_que_no_vale_se_rechaza(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    otro_plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Otro", "archivo_url": "e2e/o.pdf"})).json()["id"]
    linea, segunda = await _trazo(control, plano, "LINESTRING(0 0, 5 0)"), await _trazo(control, plano, "LINESTRING(0 2, 5 2)")
    r = await control.post(_zapatas(z["id"]), json={"trazo_id": linea, "cota_desplante_m": 0.5})  # el piso de la zona (0) queda bajo el desplante
    assert r.status_code == 201
    c = await _calculo(control, z["id"])
    assert "por encima del desplante" in c["zapatas"][0]["error"] and c["zapatas"][0]["calculo"] is None
    url = _zapatas(z["id"])
    punto = await _trazo(control, plano, "POINT(1 1)")  # un punto sin cota de nivel
    malos = [
        ({"trazo_id": linea, "cota_desplante_m": -1.0}, "ya mide otra zapata"),
        ({"trazo_id": segunda}, "Falta la cota de desplante"),
        ({"trazo_id": segunda, "punto_nivel_id": punto}, "punto de nivel no existe"),
        ({"trazo_id": segunda, "punto_nivel_id": str(uuid.uuid4())}, "punto de nivel no existe"),
        ({"trazo_id": await _trazo(control, plano, "POLYGON((20 20, 22 20, 22 22, 20 22, 20 20))"), "cota_desplante_m": -1}, "Solo una línea"),
        ({"trazo_id": await _trazo(control, otro_plano, "LINESTRING(0 0, 4 0)"), "cota_desplante_m": -1}, "otro plano"),
        ({"trazo_id": str(uuid.uuid4()), "cota_desplante_m": -1}, ""),
        ({"trazo_id": segunda, "cota_desplante_m": -1, "espacio_id": str(uuid.uuid4())}, "espacio no existe"),
        ({"trazo_id": segunda, "cota_desplante_m": -1, "elemento_clave": "ZAP-OTRA"}, ""),
        ({"trazo_id": segunda, "cota_desplante_m": -1, "ancho_cm": 5}, ""),
        ({"trazo_id": segunda, "cota_desplante_m": -1, "peralte_cm": 500}, ""),
        ({"trazo_id": segunda, "cota_desplante_m": -1, "varilla_transversal": 9}, ""),
        ({"trazo_id": segunda, "cota_desplante_m": -1, "ancho_de_lo_que_desplanta_cm": 70}, "más angosto"),
        ({"trazo_id": segunda, "cota_desplante_m": -90}, ""),
    ]
    for mal, texto in malos:
        r = await control.post(url, json=mal)
        assert r.status_code in (404, 422) and texto in r.text, (mal, r.text)
    assert len((await control.get(url)).json()) == 1  # lo que se rechazó no se guardó
    assert (await control.post(_zapatas(str(uuid.uuid4())), json={"trazo_id": linea, "cota_desplante_m": -1})).status_code == 404
    assert (await control.put(f"{API}/zapatas-corridas-de-zona/{uuid.uuid4()}", json={"trazo_id": linea, "cota_desplante_m": -1})).status_code == 404


async def test_una_linea_sirve_a_un_solo_cimiento_en_los_dos_sentidos(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    de_piedra, de_zapata = await _trazo(control, plano, "LINESTRING(0 0, 5 0)"), await _trazo(control, plano, "LINESTRING(0 2, 5 2)")
    assert (await control.post(f"{API}/zonas-de-losa/{z['id']}/cimientos", json={"trazo_id": de_piedra, "cota_desplante_m": -0.8})).status_code == 201
    assert (await control.post(_zapatas(z["id"]), json={"trazo_id": de_zapata, "cota_desplante_m": -0.8})).status_code == 201
    # La zapata no se agrega a la línea del muro de piedra, ni el muro de piedra a la de la zapata (Q107).
    r = await control.post(_zapatas(z["id"]), json={"trazo_id": de_piedra, "cota_desplante_m": -0.8})
    assert r.status_code == 422 and "muro de cimentación" in r.text
    r = await control.post(f"{API}/zonas-de-losa/{z['id']}/cimientos", json={"trazo_id": de_zapata, "cota_desplante_m": -0.8})
    assert r.status_code == 422 and "zapata corrida" in r.text
    # Cambiar una zapata hacia la línea del muro de piedra tampoco se admite.
    [zapata] = (await control.get(_zapatas(z["id"]))).json()
    r = await control.put(f"{API}/zapatas-corridas-de-zona/{zapata['id']}", json={"trazo_id": de_piedra, "cota_desplante_m": -0.8})
    assert r.status_code == 422 and "muro de cimentación" in r.text
    # Cada uno sigue con lo suyo, sin doble conteo.
    assert len((await control.get(_zapatas(z["id"]))).json()) == 1 and len((await control.get(f"{API}/zonas-de-losa/{z['id']}/cimientos")).json()) == 1


async def test_solo_control_de_obra_escribe_las_zapatas_y_los_demas_roles_leen(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    nueva = (await control.post(_zapatas(z["id"]), json={"trazo_id": linea, "cota_desplante_m": -0.8})).json()
    for otro in (costos, residente):
        assert (await otro.post(_zapatas(z["id"]), json={"trazo_id": linea, "cota_desplante_m": -1})).status_code == 403
        assert (await otro.put(f"{API}/zapatas-corridas-de-zona/{nueva['id']}", json={"trazo_id": linea, "cota_desplante_m": -9})).status_code == 403
        assert (await otro.delete(f"{API}/zapatas-corridas-de-zona/{nueva['id']}")).status_code == 403
        assert [x["id"] for x in (await otro.get(_zapatas(z["id"]))).json()] == [nueva["id"]]
        assert (await otro.get(f"{_zapatas(z['id'])}/calculo")).status_code == 200
    assert (await control.get(_zapatas(z["id"]))).json()[0]["cota_desplante_m"] == -0.8  # nadie la cambió


async def test_el_concepto_se_propone_con_clave_provisional_y_el_ciclo_es_idempotente(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    ficha = (await control.get(f"{API}/biblioteca-de-elementos/zapata-corrida/ZAP-CORRIDA")).json()
    assert ficha["concepto"]["clave"] == "EJ-860" and ficha["concepto"]["unidad"] == "m" and ficha["formulas"] and ficha["pendientes"]
    assert (await control.get(f"{API}/biblioteca-de-elementos/zapata-corrida/OTRA")).status_code == 404
    assert (await costos.post(f"{_zapatas(z['id'])}/proponer-conceptos")).json() == {"creadas": [], "omitidas": []}  # sin zapatas no hay nada que proponer
    linea = await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    assert (await control.post(_zapatas(z["id"]), json={"trazo_id": linea, "cota_desplante_m": -0.8})).status_code == 201
    primera = await costos.post(f"{_zapatas(z['id'])}/proponer-conceptos")
    assert primera.status_code == 201 and len(primera.json()["creadas"]) == 1, primera.text
    segunda = await costos.post(f"{API}/biblioteca-de-elementos/zapata-corrida/ZAP-CORRIDA/propuestas/concepto")
    assert segunda.json() == {"creadas": [], "omitidas": ["EJ-860"]}
    [p] = (await costos.get(f"{API}/biblioteca-de-elementos/zapata-corrida/ZAP-CORRIDA/propuestas")).json()
    assert (p["concepto_clave"], p["clase"], p["estado"], p["elemento_clave"]) == ("EJ-860", "concepto_nuevo", "pendiente", "ZAP-CORRIDA")
    [e] = (await _calculo(control, z["id"]))["zapatas"]
    assert e["calculo"]["conceptos"][0]["propuesta"]["estado"] == "pendiente"
    suelto = await control.post(
        f"{API}/biblioteca-de-elementos/zapata-corrida/ZAP-CORRIDA/calcular", json={"longitud_m": 10, "cota_desplante_m": -0.8, "ancho_cm": 80}
    )
    assert suelto.status_code == 200 and suelto.json()["volumenes"]["concreto_m3"] == pytest.approx(0.8 * 0.2 * 10)
    malo = await control.post(f"{API}/biblioteca-de-elementos/zapata-corrida/ZAP-CORRIDA/calcular", json={"longitud_m": 10, "cota_desplante_m": 0.5})
    assert malo.status_code == 422 and "por encima del desplante" in malo.text
    assert (await control.post(f"{API}/biblioteca-de-elementos/zapata-corrida/OTRA/calcular", json={"longitud_m": 1, "cota_desplante_m": -1})).status_code == 404


async def _catalogo(escenario: Escenario, clave: str, unidad: str) -> str:
    """El concepto dado de alta en el catálogo, como si ya se hubiera autorizado, para que su partida exista en el árbol."""
    org = str(escenario.org_id)
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(text("insert into unidad (org_id, clave, nombre, sinonimos) values (:o, :u, :u, '{}') on conflict (org_id, clave) do nothing"), {"o": org, "u": unidad})
            u = (await c.execute(text("select id from unidad where org_id = :o and clave = :u"), {"o": org, "u": unidad})).scalar_one()
            return str((await c.execute(text("insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, :k, :k, :u) returning id"), {"o": org, "k": clave, "u": str(u)})).scalar_one())
    finally:
        await motor.dispose()


async def test_la_zapata_de_cada_espacio_se_escribe_en_la_partida_de_ese_espacio_solo_con_el_concepto_autorizado_sin_doble_conteo(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    e1, e2 = await _espacio(control, escenario.obra_id, "Zapata norte"), await _espacio(control, escenario.obra_id, "Zapata sur")
    # 4 unidades = 4 m con la escala calibrada: dos líneas de 4 m y de 8 m.
    norte, sur = await _trazo(control, plano, "LINESTRING(0 0, 4 0)"), await _trazo(control, plano, "LINESTRING(0 2, 8 2)")
    a = (await control.post(_zapatas(z["id"]), json={"trazo_id": norte, "cota_desplante_m": -0.8, "espacio_id": e1["id"]})).json()
    # Mientras el concepto es una propuesta no cuenta en ninguna partida (regla F7).
    assert {g["conceptos"][0]["resolucion"]["estado"] for g in (await _calculo(control, z["id"]))["por_espacio"]} == {"propuesto"}
    ejc = await _catalogo(escenario, "EJ-860", "m")
    de_1, de_2 = await _rama_de_espacio(escenario, arbol, "Zapata norte", ejc, "m"), await _rama_de_espacio(escenario, arbol, "Zapata sur", ejc, "m")
    for espacio, rama in ((e1, de_1), (e2, de_2)):
        assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [rama["rama"]]})).status_code == 200
    assert (await control.put(f"{API}/zapatas-corridas-de-zona/{a['id']}", json={"trazo_id": norte, "cota_desplante_m": -0.8, "espacio_id": e1["id"]})).status_code == 200
    assert await _medido(control, escenario, de_1["actividad"]) == pytest.approx(4.0)
    b = await control.post(_zapatas(z["id"]), json={"trazo_id": sur, "cota_desplante_m": -0.8, "espacio_id": e2["id"]})
    assert b.status_code == 201, b.text
    assert await _medido(control, escenario, de_2["actividad"]) == pytest.approx(8.0)
    c = await _calculo(control, z["id"])
    assert sum(g["conceptos"][0]["cantidad"] for g in c["por_espacio"]) == pytest.approx(c["totales"]["longitud_m"]) == pytest.approx(12.0)
    assert {g["espacio_nombre"] for g in c["por_espacio"]} == {"Zapata norte", "Zapata sur"}
    # Sin espacio no se escribe; quitar la zapata deja la partida sin lo suyo.
    assert (await control.put(f"{API}/zapatas-corridas-de-zona/{b.json()['id']}", json={"trazo_id": sur, "cota_desplante_m": -0.8, "espacio_id": None})).status_code == 200
    assert not await _medido(control, escenario, de_2["actividad"])
    assert (await control.delete(f"{API}/zapatas-corridas-de-zona/{a['id']}")).status_code == 204
    assert not await _medido(control, escenario, de_1["actividad"])
