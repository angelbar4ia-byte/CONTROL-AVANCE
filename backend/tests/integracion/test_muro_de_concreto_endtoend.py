"""El muro de concreto armado (MUR-CONCRETO, migración 0151) por HTTP de punta a punta contra Postgres real."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.domain.cuantificacion.muro_de_concreto import (
    EntradaMuroDeConcreto,
    TramoDeMuroDeConcreto,
    calcular_muro_de_concreto,
)
from tests.integracion.conftest import (
    DATABASE_URL_ADMIN,
    Escenario,
    nivel_de_la_hoja,
    quitar_escala,
)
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

API = "/api/v1"


def _muros(zona: str) -> str:
    return f"{API}/zonas-de-losa/{zona}/muros-de-concreto"


async def _calculo(c: httpx.AsyncClient, zona: str) -> dict:
    r = await c.get(f"{_muros(zona)}/calculo")
    assert r.status_code == 200, r.text
    return r.json()


async def _calibrar(c: httpx.AsyncClient, plano: str) -> None:
    assert (await c.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200


async def _zona(c: httpx.AsyncClient, escenario: Escenario) -> tuple[str, dict]:
    plano = (await c.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "PB", "archivo_url": "e2e/mc.pdf"})).json()["id"]
    await nivel_de_la_hoja(plano)
    r = await c.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "PB", "altura_libre_m": "3.00", "espesor_m": "0.12"})
    assert r.status_code == 201, r.text
    return plano, r.json()


async def test_el_muro_toma_largo_y_altura_de_la_linea_su_espesor_y_su_parrilla_son_editables_y_sigue_a_la_escala(
    control: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 10 0)")
    await quitar_escala(plano)
    r = await control.post(_muros(z["id"]), json={"trazo_id": linea})
    assert r.status_code == 201, r.text
    nuevo = r.json()
    assert (nuevo["elemento_clave"], nuevo["espesor_cm"], nuevo["parrillas"], nuevo["varilla_vertical"], nuevo["separacion_vertical_cm"], nuevo["espacio_id"]) == (
        "MUR-CONCRETO", 12.0, 1, 3, 20.0, None
    )
    c = await _calculo(control, z["id"])
    [m] = c["muros"]
    # Sin escala: 1 unidad = 1 m; sin altura propia vale la de la herramienta de trazo (3.00 m).
    assert c["escala_definida"] is False and m["origen_de_altura"][0]["origen_de_altura"] == "herramienta"
    esperado = calcular_muro_de_concreto(EntradaMuroDeConcreto(tramos=(TramoDeMuroDeConcreto(10.0, 3.0),)))
    assert m["calculo"]["volumen_m3"] == pytest.approx(esperado["volumen_m3"]) == pytest.approx(10 * 3 * 0.12)
    assert any("no tiene escala calibrada" in a for a in m["calculo"]["advertencias"])
    por_parte = {x["parte"]: x for x in m["calculo"]["conceptos"]}
    assert (por_parte["concreto"]["concepto"]["clave"], por_parte["concreto"]["unidad"]) == ("EJ-850", "m³")
    assert (por_parte["acero_y_cimbra"]["concepto"]["clave"], por_parte["acero_y_cimbra"]["unidad"]) == ("EJ-851", "m²")
    assert por_parte["acero_y_cimbra"]["cantidad"] == pytest.approx(30.0)
    assert {t["concepto"]["clave"] for t in c["totales"]["conceptos"]} == {"EJ-850", "EJ-851"}
    # Medición derivada: al calibrar (2 m por unidad) la línea mide el doble y el muro con ella, sin tocarlo.
    assert (await control.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "8"})).status_code == 200
    [m] = (await _calculo(control, z["id"]))["muros"]
    assert m["calculo"]["longitud_m"] == pytest.approx(20.0) and m["calculo"]["volumen_m3"] == pytest.approx(20 * 3 * 0.12)
    # Cambiar: espesor y parrilla editables.
    cuerpo = {"trazo_id": linea, "espesor_cm": 20, "parrillas": 2, "varilla_vertical": 4, "separacion_vertical_cm": 25, "varilla_horizontal": 3, "separacion_horizontal_cm": 15}
    assert (await control.put(f"{API}/muros-de-concreto-de-zona/{nuevo['id']}", json=cuerpo)).status_code == 200
    [m] = (await _calculo(control, z["id"]))["muros"]
    editado = calcular_muro_de_concreto(
        EntradaMuroDeConcreto(
            tramos=(TramoDeMuroDeConcreto(20.0, 3.0),), espesor_cm=20, parrillas=2, varilla_vertical=4, separacion_vertical_cm=25, separacion_horizontal_cm=15
        )
    )
    assert m["calculo"]["volumen_m3"] == pytest.approx(20 * 3 * 0.20) and m["calculo"]["acero"]["metros"] == pytest.approx(editado["acero"]["metros"])
    assert (await control.delete(f"{API}/muros-de-concreto-de-zona/{nuevo['id']}")).status_code == 204
    assert (await control.get(_muros(z["id"]))).json() == []
    assert (await control.delete(f"{API}/muros-de-concreto-de-zona/{nuevo['id']}")).status_code == 404


async def test_la_altura_sigue_la_cadena_de_los_muros_y_los_vanos_restan_menos_el_castillo(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    linea = await tramo(control, plano, (0, 0), (4, 0))  # el vano solo se coloca sobre un tramo de la red (fase 2.3)
    assert (await control.post(_muros(z["id"]), json={"trazo_id": linea})).status_code == 201
    [m] = (await _calculo(control, z["id"]))["muros"]
    assert m["calculo"]["area_bruta_m2"] == pytest.approx(12.0) and m["origen_de_altura"][0]["origen_de_altura"] == "herramienta"
    # La altura propia del trazo manda.
    assert (await control.put(f"{API}/trazos/{linea}/muro", json={"altura_m": "2.5", "caras": 2})).status_code == 200
    [m] = (await _calculo(control, z["id"]))["muros"]
    assert m["calculo"]["area_bruta_m2"] == pytest.approx(10.0) and m["origen_de_altura"][0]["origen_de_altura"] == "trazo"
    # Un vano resta (1.00 × 2.00 = 2 m²); un castillo no.
    vano = await control.post(f"{API}/trazos/{linea}/vanos", json={"clave": "P-1", "tipo": "puerta", "ancho_m": "1", "alto_m": "2", "posicion_m": "1"})
    assert vano.status_code == 201, vano.text
    [m] = (await _calculo(control, z["id"]))["muros"]
    assert m["calculo"]["vanos_m2"] == pytest.approx(2.0) and m["calculo"]["area_neta_m2"] == pytest.approx(8.0)
    assert m["calculo"]["volumen_m3"] == pytest.approx(8.0 * 0.12)
    # Un castillo sembrado como vano (en un muro suelto con cadena) no resta como vano.
    suelto = await _trazo(control, plano, "LINESTRING(0 6, 4 6)")
    assert (await control.post(_muros(z["id"]), json={"trazo_id": suelto})).status_code == 201
    await control.put(f"{API}/trazos/{suelto}/muro/clasificacion", json={"tipo": "con_cadena"})
    castillo = await control.post(f"{API}/trazos/{suelto}/vanos", json={"clave": "K-01", "tipo": "castillo", "ancho_m": "0.15", "alto_m": "1", "posicion_m": "3"})
    assert castillo.status_code == 201, castillo.text
    assert sorted(m["calculo"]["vanos_m2"] for m in (await _calculo(control, z["id"]))["muros"]) == pytest.approx([0.0, 2.0])


async def test_lo_que_no_vale_se_rechaza_una_linea_mide_un_solo_muro_y_solo_control_de_obra_escribe(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    otro_plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Otro", "archivo_url": "e2e/o.pdf"})).json()["id"]
    linea, segunda = await _trazo(control, plano, "LINESTRING(0 0, 5 0)"), await _trazo(control, plano, "LINESTRING(0 2, 5 2)")
    nuevo = await control.post(_muros(z["id"]), json={"trazo_id": linea})
    assert nuevo.status_code == 201
    url = _muros(z["id"])
    malos = [
        ({"trazo_id": linea}, "ya mide otro"),
        ({"trazo_id": await _trazo(control, plano, "POLYGON((20 20, 22 20, 22 22, 20 22, 20 20))")}, "Solo una línea"),
        ({"trazo_id": await _trazo(control, otro_plano, "LINESTRING(0 0, 4 0)")}, "otro plano"),
        ({"trazo_id": str(uuid.uuid4())}, ""),
        ({"trazo_id": segunda, "espacio_id": str(uuid.uuid4())}, "espacio no existe"),
        ({"trazo_id": segunda, "elemento_clave": "MUR-OTRO"}, ""),
        ({"trazo_id": segunda, "espesor_cm": 3}, ""),
        ({"trazo_id": segunda, "parrillas": 3}, ""),
        ({"trazo_id": segunda, "varilla_vertical": 9}, ""),
        ({"trazo_id": segunda, "separacion_horizontal_cm": 1}, ""),
    ]
    for mal, texto in malos:
        r = await control.post(url, json=mal)
        assert r.status_code in (404, 422) and texto in r.text, (mal, r.text)
    assert len((await control.get(url)).json()) == 1
    for otro in (costos, residente):
        assert (await otro.post(url, json={"trazo_id": segunda})).status_code == 403
        assert (await otro.put(f"{API}/muros-de-concreto-de-zona/{nuevo.json()['id']}", json={"trazo_id": linea, "espesor_cm": 30})).status_code == 403
        assert (await otro.delete(f"{API}/muros-de-concreto-de-zona/{nuevo.json()['id']}")).status_code == 403
        assert len((await otro.get(url)).json()) == 1 and (await otro.get(f"{url}/calculo")).status_code == 200
    assert (await control.get(url)).json()[0]["espesor_cm"] == 12.0
    assert (await control.post(_muros(str(uuid.uuid4())), json={"trazo_id": linea})).status_code == 404


async def test_los_dos_conceptos_se_proponen_con_clave_provisional_y_el_ciclo_es_idempotente(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    # La ficha trae los dos conceptos y la biblioteca tiene el elemento.
    ficha = (await control.get(f"{API}/biblioteca-de-elementos/muro-de-concreto/MUR-CONCRETO")).json()
    assert (ficha["concepto_de_concreto"]["clave"], ficha["concepto_de_acero_y_cimbra"]["clave"]) == ("EJ-850", "EJ-851")
    assert (await control.get(f"{API}/biblioteca-de-elementos/muro-de-concreto/OTRO")).status_code == 404
    # Una zona sin muros no propone nada; con uno, propone los dos (Costos deja pendiente).
    assert (await costos.post(f"{_muros(z['id'])}/proponer-conceptos")).json() == {"creadas": [], "omitidas": []}
    linea = await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    assert (await control.post(_muros(z["id"]), json={"trazo_id": linea})).status_code == 201
    primera = await costos.post(f"{_muros(z['id'])}/proponer-conceptos")
    assert primera.status_code == 201 and len(primera.json()["creadas"]) == 2, primera.text
    segunda = await costos.post(f"{API}/biblioteca-de-elementos/muro-de-concreto/MUR-CONCRETO/propuestas/concepto")
    assert segunda.json()["creadas"] == [] and sorted(segunda.json()["omitidas"]) == ["EJ-850", "EJ-851"]
    propuestas = (await costos.get(f"{API}/biblioteca-de-elementos/muro-de-concreto/MUR-CONCRETO/propuestas")).json()
    assert {(p["concepto_clave"], p["clase"], p["estado"]) for p in propuestas} == {("EJ-850", "concepto_nuevo", "pendiente"), ("EJ-851", "concepto_nuevo", "pendiente")}
    # El cálculo muestra la propuesta vigente de cada concepto.
    [m] = (await _calculo(control, z["id"]))["muros"]
    assert {c["propuesta"]["estado"] for c in m["calculo"]["conceptos"]} == {"pendiente"}
    # El cálculo suelto no guarda nada y valida.
    suelto = await control.post(
        f"{API}/biblioteca-de-elementos/muro-de-concreto/MUR-CONCRETO/calcular", json={"tramos": [{"longitud_m": 4, "altura_m": 3, "vanos_m2": 2}], "espesor_cm": 15}
    )
    assert suelto.status_code == 200 and suelto.json()["volumen_m3"] == pytest.approx(10 * 0.15)
    assert (await control.post(f"{API}/biblioteca-de-elementos/muro-de-concreto/MUR-CONCRETO/calcular", json={"tramos": [{"longitud_m": 1, "altura_m": 1, "vanos_m2": 5}]})).status_code == 422
    assert (await control.post(f"{API}/biblioteca-de-elementos/muro-de-concreto/OTRO/calcular", json={"tramos": [{"longitud_m": 1, "altura_m": 1}]})).status_code == 404


async def _catalogo(escenario: Escenario, claves: dict[str, str]) -> dict[str, str]:
    """Los conceptos (clave → unidad) dados de alta en el catálogo, como si ya se hubieran autorizado, para que su partida exista en el árbol."""
    org = str(escenario.org_id)
    motor = create_async_engine(DATABASE_URL_ADMIN)
    salida: dict[str, str] = {}
    try:
        async with motor.begin() as c:
            for clave, unidad in claves.items():
                await c.execute(text("insert into unidad (org_id, clave, nombre, sinonimos) values (:o, :u, :u, '{}') on conflict (org_id, clave) do nothing"), {"o": org, "u": unidad})
                u = (await c.execute(text("select id from unidad where org_id = :o and clave = :u"), {"o": org, "u": unidad})).scalar_one()
                cid = (await c.execute(text("insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, :k, :k, :u) returning id"), {"o": org, "k": clave, "u": str(u)})).scalar_one()
                salida[clave] = str(cid)
    finally:
        await motor.dispose()
    return salida


async def test_el_muro_de_cada_espacio_se_escribe_en_las_partidas_de_ese_espacio_solo_con_los_conceptos_autorizados_sin_doble_conteo(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    muro = await _trazo(control, plano, "LINESTRING(0 0, 4 0)")  # 4 m × 3.00 m
    espacio = await _espacio(control, escenario.obra_id, "Muro norte")
    a = (await control.post(_muros(z["id"]), json={"trazo_id": muro, "espacio_id": espacio["id"]})).json()
    por_espacio = (await _calculo(control, z["id"]))["por_espacio"][0]["conceptos"]
    # Los conceptos propuestos no cuentan hasta que estén en el catálogo (regla F7).
    assert {c["resolucion"]["estado"] for c in por_espacio} == {"propuesto"}
    ids = await _catalogo(escenario, {"EJ-850": "m3", "EJ-851": "m2"})
    ramas = {
        "EJ-850": await _rama_de_espacio(escenario, arbol, "Muro norte concreto", ids["EJ-850"], "m3"),
        "EJ-851": await _rama_de_espacio(escenario, arbol, "Muro norte acero y cimbra", ids["EJ-851"], "m2"),
    }
    assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [r["rama"] for r in ramas.values()]})).status_code == 200
    assert (await control.put(f"{API}/muros-de-concreto-de-zona/{a['id']}", json={"trazo_id": muro, "espacio_id": espacio["id"]})).status_code == 200
    assert await _medido(control, escenario, ramas["EJ-850"]["actividad"]) == pytest.approx(4 * 3 * 0.12)
    assert await _medido(control, escenario, ramas["EJ-851"]["actividad"]) == pytest.approx(12.0)
    c = await _calculo(control, z["id"])
    assert {x["resolucion"]["estado"] for x in c["por_espacio"][0]["conceptos"]} == {"cuenta"}
    assert sum(x["cantidad"] for g in c["por_espacio"] for x in g["conceptos"] if x["unidad"] == "m³") == pytest.approx(c["totales"]["volumen_m3"])
    # Sin espacio no se escribe; quitar el muro deja la partida sin lo suyo.
    assert (await control.put(f"{API}/muros-de-concreto-de-zona/{a['id']}", json={"trazo_id": muro, "espacio_id": None})).status_code == 200
    assert not await _medido(control, escenario, ramas["EJ-850"]["actividad"])
    assert (await control.put(f"{API}/muros-de-concreto-de-zona/{a['id']}", json={"trazo_id": muro, "espacio_id": espacio["id"]})).status_code == 200
    assert (await control.delete(f"{API}/muros-de-concreto-de-zona/{a['id']}")).status_code == 204
    assert not await _medido(control, escenario, ramas["EJ-851"]["actividad"])
