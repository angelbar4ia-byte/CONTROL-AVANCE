"""La instalación de gas (SAL-GAS, REC-GAS, migración 0155) por HTTP de punta a punta contra Postgres real."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid

import httpx
import pytest

from obractrl.domain.cuantificacion.instalacion_gas import (
    Conectada,
    EntradaDeRecorrido,
    calcular_recorrido,
    tubo_de_salida,
)
from tests.integracion.conftest import Escenario, nivel_de_la_hoja, quitar_escala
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
from tests.integracion.test_zapata_corrida_endtoend import (
    _calibrar,
    _catalogo,
    _zona,
)

API = "/api/v1"


def _url(zona: str) -> str:
    return f"{API}/zonas-de-losa/{zona}/instalaciones-de-gas"


def _una(id_: str) -> str:
    return f"{API}/instalaciones-de-gas-de-zona/{id_}"


async def _calculo(c: httpx.AsyncClient, zona: str) -> dict:
    r = await c.get(f"{_url(zona)}/calculo")
    assert r.status_code == 200, r.text
    return r.json()


async def _salida(c: httpx.AsyncClient, zona: str, plano: str, aparato: str, punto: str = "POINT(1 1)", **extra: object) -> dict:
    trazo = await _trazo(c, plano, punto)
    r = await c.post(_url(zona), json={"elemento_clave": "SAL-GAS", "trazo_id": trazo, "aparato": aparato, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def test_la_salida_toma_sus_conceptos_del_catalogo_con_la_variante_y_no_depende_de_la_escala(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await quitar_escala(plano)
    estufa = await _salida(control, z["id"], plano, "estufa")
    assert (estufa["aparato"], estufa["variante"], estufa["con_ranura"], estufa["con_mueble"], estufa["diametro"], estufa["salidas_conectadas"]) == ("estufa", "IGAS-01030", True, False, None, [])
    rec = await _salida(control, z["id"], plano, "recamara", "POINT(2 1)", variante="IGAS-01111")
    assert rec["variante"] == "IGAS-01111"
    c = await _calculo(control, z["id"])
    assert c["escala_definida"] is False and c["totales"]["salidas"] == 2 and c["totales"]["recorridos"] == 0
    por_id = {i["id"]: i["calculo"] for i in c["instalaciones"]}
    assert [(x["parte"], x["concepto"]["clave"]) for x in por_id[estufa["id"]]["conceptos"]] == [("salida", "IGAS-01030"), ("ranura", "IGAS-02030")]
    assert por_id[estufa["id"]]["tubo_incluido_m"] == pytest.approx(12.0)
    assert [(x["parte"], x["concepto"]["clave"]) for x in por_id[rec["id"]]["conceptos"]] == [("salida", "IGAS-01111"), ("ranura", "IGAS-02110")]
    assert por_id[rec["id"]]["tubo_incluido_m"] == pytest.approx(10.0)
    # Cambiar el aparato con el equipo; sin `espacio_id` conserva su espacio.
    r = await control.put(_una(estufa["id"]), json={"elemento_clave": "SAL-GAS", "trazo_id": estufa["trazo_id"], "aparato": "asador", "con_mueble": True, "con_ranura": False})
    assert r.status_code == 200 and r.json()["aparato"] == "asador" and r.json()["con_mueble"] is True, r.text
    [e] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == estufa["id"]]
    assert [(x["parte"], x["concepto"]["clave"], x["unidad"]) for x in e["calculo"]["conceptos"]] == [("salida", "IGAS-01141", "sal"), ("mueble", "EQU-01030", "pza")]
    # La caja de válvulas no trae salida: solo su ranura.
    caja = await _salida(control, z["id"], plano, "caja_de_valvulas", "POINT(3 1)")
    [k] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == caja["id"]]
    assert [(x["parte"], x["concepto"]["clave"]) for x in k["calculo"]["conceptos"]] == [("ranura", "IGAS-02130")] and k["calculo"]["salida"] is None
    assert (await control.delete(_una(estufa["id"]))).status_code == 204
    assert (await control.delete(_una(estufa["id"]))).status_code == 404
    assert [x["id"] for x in (await control.get(_url(z["id"]))).json()] == [rec["id"], caja["id"]]


async def test_la_instalacion_tipo_estufa_boiler_y_el_recorrido_resta_el_tubo_y_sigue_a_la_escala(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)  # 4 unidades = 4 m
    estufa = await _salida(control, z["id"], plano, "estufa")
    boiler = await _salida(control, z["id"], plano, "boiler", "POINT(2 1)")
    linea = await _trazo(control, plano, "LINESTRING(0 0, 10 0)")
    r = await control.post(_url(z["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": linea, "diametro": "3/8", "subida_m": 2.8, "salidas_conectadas": [estufa["id"], boiler["id"]]})
    assert r.status_code == 201, r.text
    nuevo = r.json()
    assert sorted(nuevo["salidas_conectadas"]) == sorted([estufa["id"], boiler["id"]]) and (nuevo["diametro"], nuevo["subida_m"]) == ("3/8", 2.8)
    c = await _calculo(control, z["id"])
    [rec] = [i for i in c["instalaciones"] if i["id"] == nuevo["id"]]
    k = rec["calculo"]
    # 10 m de línea + 2.8 m de subida = 12.8 m medidos − (12 + 8) m que ya traen la estufa y el boiler (a mano del APU: 0.12 y 0.08 rollos de 100 m) → no suma.
    assert rec["longitud_m"] == pytest.approx(10.0) and k["medido_m"] == pytest.approx(12.8) and k["resta_m"] == pytest.approx(20.0) and k["exceso_m"] == 0.0 and k["suma"] is False
    assert sorted(x["tubo_m"] for x in k["restas"]) == [8.0, 12.0] and k["mano_de_obra"]["estado"] == "sin_mano_de_obra" and any("no suma" in a for a in k["advertencias"])
    [conc] = k["conceptos"]
    assert (conc["concepto"]["clave"], conc["unidad"], conc["cantidad"], conc["concepto"]["estado"]) == ("EJ-880", "ml", 0.0, "propuesto")
    # Medición derivada: al calibrar (3 m por unidad) la línea mide 30 m y el exceso con ella, sin tocarla.
    assert (await control.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "12"})).status_code == 200
    [rec] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == nuevo["id"]]
    esperado = calcular_recorrido(
        EntradaDeRecorrido("REC-GAS", largo_m=30.0, subida_m=2.8, conectadas=tuple(Conectada(str(i), a, tubo=tuple(tubo_de_salida("SAL-GAS", aparato=a))) for i, a in enumerate(("estufa", "boiler"))))
    )
    assert rec["longitud_m"] == pytest.approx(30.0) and rec["calculo"]["exceso_m"] == pytest.approx(12.8) == pytest.approx(esperado["exceso_m"])
    assert rec["calculo"]["conceptos"][0]["cantidad"] == pytest.approx(12.8) and rec["calculo"]["suma"] is True
    # Quitar una conexión (reemplaza las conexiones) devuelve su tubo al exceso; quitar una salida la desconecta sola.
    r = await control.put(_una(nuevo["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": linea, "diametro": "3/8", "subida_m": 2.8, "salidas_conectadas": [estufa["id"]]})
    assert r.status_code == 200 and r.json()["salidas_conectadas"] == [estufa["id"]], r.text
    [rec] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == nuevo["id"]]
    assert rec["calculo"]["exceso_m"] == pytest.approx(30.0 + 2.8 - 12.0)
    assert (await control.delete(_una(estufa["id"]))).status_code == 204
    assert (await control.get(_url(z["id"]))).json()[-1]["salidas_conectadas"] == []


async def test_lo_que_no_vale_se_rechaza_y_no_se_guarda(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    otro_plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Otro", "archivo_url": "e2e/g.pdf"})).json()["id"]
    punto, linea = await _trazo(control, plano, "POINT(1 1)"), await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    primera = await control.post(_url(z["id"]), json={"elemento_clave": "SAL-GAS", "trazo_id": punto, "aparato": "estufa"})
    assert primera.status_code == 201
    est, sec = primera.json(), await _salida(control, z["id"], plano, "secadora", "POINT(4 4)")
    rec_ok = await control.post(_url(z["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": linea, "diametro": "3/8", "salidas_conectadas": [sec["id"]]})
    assert rec_ok.status_code == 201, rec_ok.text
    segunda = await _trazo(control, plano, "LINESTRING(0 2, 5 2)")
    malos = [
        ({"elemento_clave": "SAL-GAS", "trazo_id": punto, "aparato": "estufa"}, "ya mide otra"),
        ({"elemento_clave": "SAL-GAS", "trazo_id": await _trazo(control, plano, "POINT(5 5)"), "aparato": "bidet"}, "no es un aparato"),
        ({"elemento_clave": "SAL-GAS", "trazo_id": await _trazo(control, plano, "POINT(6 6)")}, "aparato"),
        ({"elemento_clave": "SAL-GAS", "trazo_id": await _trazo(control, plano, "POINT(7 7)"), "aparato": "estufa", "variante": "IGAS-01010"}, "no es de Estufa"),
        ({"elemento_clave": "SAL-GAS", "trazo_id": await _trazo(control, plano, "POINT(8 8)"), "aparato": "caja_de_valvulas", "variante": "IGAS-01030"}, "no tiene salida ni variantes"),
        ({"elemento_clave": "SAL-GAS", "trazo_id": await _trazo(control, plano, "POINT(9 9)"), "aparato": "boiler", "con_mueble": True}, "no trae mueble"),
        ({"elemento_clave": "SAL-GAS", "trazo_id": segunda, "aparato": "estufa"}, "con un punto"),
        ({"elemento_clave": "REC-GAS", "trazo_id": await _trazo(control, plano, "POINT(3 3)"), "diametro": "3/8"}, "con una línea"),
        ({"elemento_clave": "REC-GAS", "trazo_id": segunda, "diametro": "1/2"}, "no es de la tubería de gas"),
        ({"elemento_clave": "REC-GAS", "trazo_id": segunda, "subida_m": 99}, ""),
        ({"elemento_clave": "REC-GAS", "trazo_id": segunda, "salidas_conectadas": [sec["id"]]}, "otro recorrido"),
        ({"elemento_clave": "REC-GAS", "trazo_id": segunda, "salidas_conectadas": [str(uuid.uuid4())]}, "no existe en esta zona"),
        ({"elemento_clave": "REC-GAS", "trazo_id": segunda, "salidas_conectadas": [rec_ok.json()["id"]]}, ""),
        ({"elemento_clave": "SAL-GAS", "trazo_id": await _trazo(control, plano, "POINT(1 5)"), "aparato": "estufa", "salidas_conectadas": [est["id"]]}, "no lleva salidas"),
        ({"elemento_clave": "REC-GAS", "trazo_id": await _trazo(control, otro_plano, "LINESTRING(0 0, 4 0)")}, "otro plano"),
        ({"elemento_clave": "REC-GAS", "trazo_id": str(uuid.uuid4())}, ""),
        ({"elemento_clave": "SAL-GAS", "trazo_id": await _trazo(control, plano, "POINT(2 5)"), "aparato": "estufa", "espacio_id": str(uuid.uuid4())}, "espacio no existe"),
        ({"elemento_clave": "SAL-HID", "trazo_id": await _trazo(control, plano, "POINT(3 5)"), "aparato": "estufa"}, ""),
    ]
    for mal, texto in malos:
        r = await control.post(_url(z["id"]), json=mal)
        assert r.status_code in (404, 422) and texto in r.text, (mal, r.text)
    assert len((await control.get(_url(z["id"]))).json()) == 3  # lo que se rechazó no se guardó
    # Una salida no se vuelve recorrido.
    r = await control.put(_una(est["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": linea, "diametro": "3/8"})
    assert r.status_code == 422 and "no se vuelve recorrido" in r.text
    assert (await control.post(_url(str(uuid.uuid4())), json={"elemento_clave": "SAL-GAS", "trazo_id": punto, "aparato": "estufa"})).status_code == 404
    assert (await control.put(_una(str(uuid.uuid4())), json={"elemento_clave": "SAL-GAS", "trazo_id": punto, "aparato": "estufa"})).status_code == 404


async def test_una_salida_alimenta_a_un_solo_recorrido_y_una_zona_no_conecta_salidas_de_otra(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    ajena_plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Otro", "archivo_url": "e2e/g2.pdf"})).json()["id"]
    await nivel_de_la_hoja(ajena_plano)
    z3 = (await control.post(f"{API}/planos/{ajena_plano}/zonas-de-losa", json={"nombre": "PA", "altura_libre_m": "0.50", "espesor_m": "0.14", "uso_de_losa": "entrepiso"})).json()
    s = await _salida(control, z["id"], plano, "estufa")
    otra = await _salida(control, z3["id"], ajena_plano, "estufa")
    uno = await control.post(_url(z["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": await _trazo(control, plano, "LINESTRING(0 0, 5 0)"), "salidas_conectadas": [s["id"]]})
    assert uno.status_code == 201
    dos = await control.post(_url(z["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": await _trazo(control, plano, "LINESTRING(0 2, 5 2)"), "salidas_conectadas": [s["id"]]})
    assert dos.status_code == 422 and "otro recorrido" in dos.text
    ajena = await control.post(_url(z["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": await _trazo(control, plano, "LINESTRING(0 3, 5 3)"), "salidas_conectadas": [otra["id"]]})
    assert ajena.status_code == 422 and "no existe en esta zona" in ajena.text


async def test_solo_control_de_obra_escribe_y_los_demas_roles_leen(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    est = await _salida(control, z["id"], plano, "estufa")
    punto = await _trazo(control, plano, "POINT(5 5)")
    for otro in (costos, residente):
        assert (await otro.post(_url(z["id"]), json={"elemento_clave": "SAL-GAS", "trazo_id": punto, "aparato": "estufa"})).status_code == 403
        assert (await otro.put(_una(est["id"]), json={"elemento_clave": "SAL-GAS", "trazo_id": est["trazo_id"], "aparato": "boiler"})).status_code == 403
        assert (await otro.delete(_una(est["id"]))).status_code == 403
        assert [x["id"] for x in (await otro.get(_url(z["id"]))).json()] == [est["id"]]
        assert (await otro.get(f"{_url(z['id'])}/calculo")).status_code == 200
    assert (await control.get(_url(z["id"]))).json()[0]["aparato"] == "estufa"  # nadie la cambió


async def test_el_concepto_nuevo_se_propone_con_clave_provisional_y_el_ciclo_es_idempotente(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    base = f"{API}/biblioteca-de-elementos/instalacion-de-gas"
    ficha = (await control.get(f"{base}/REC-GAS")).json()
    assert ficha["forma"] == "recorrido" and [c["clave"] for c in ficha["conceptos_nuevos"]] == ["EJ-880"] and ficha["pendientes"] and ficha["servicio"] == "gas"
    sal = (await control.get(f"{base}/SAL-GAS")).json()
    assert sal["forma"] == "salida" and {a["clave"] for a in sal["aparatos"]} >= {"estufa", "boiler", "tanque_estacionario", "caja_de_valvulas"}
    assert (await control.get(f"{base}/OTRA")).status_code == 404
    assert (await costos.post(f"{_url(z['id'])}/proponer-conceptos")).json() == {"creadas": [], "omitidas": []}  # sin recorridos no hay nada que proponer
    await _calibrar(control, plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    assert (await control.post(_url(z["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": linea})).status_code == 201
    primera = await costos.post(f"{_url(z['id'])}/proponer-conceptos")
    assert primera.status_code == 201 and len(primera.json()["creadas"]) == 1, primera.text
    otra = await costos.post(f"{base}/REC-GAS/propuestas/concepto")
    assert otra.status_code == 201 and otra.json()["creadas"] == [] and otra.json()["omitidas"] == ["EJ-880"]
    props = (await costos.get(f"{base}/REC-GAS/propuestas")).json()
    assert {(p["concepto_clave"], p["clase"], p["estado"], p["elemento_clave"]) for p in props} == {("EJ-880", "concepto_nuevo", "pendiente", "REC-GAS")}
    assert all(p["cambios"] == [] for p in props)
    [rec] = (await _calculo(control, z["id"]))["instalaciones"]
    assert rec["calculo"]["conceptos"][0]["propuesta"]["estado"] == "pendiente"
    assert (await costos.post(f"{base}/SAL-GAS/propuestas/concepto")).status_code == 404
    # El cálculo suelto: salida y recorrido, y lo que no vale.
    suelta = await control.post(f"{base}/SAL-GAS/calcular", json={"aparato": "estufa"})
    assert suelta.status_code == 200 and suelta.json()["salida"]["clave"] == "IGAS-01030" and suelta.json()["tubo_incluido_m"] == pytest.approx(12.0)
    rec = await control.post(f"{base}/REC-GAS/calcular", json={"largo_m": 25, "salidas": [{"aparato": "estufa"}, {"aparato": "boiler"}]})
    assert rec.status_code == 200 and rec.json()["exceso_m"] == pytest.approx(5.0) and rec.json()["resta_m"] == pytest.approx(20.0)
    corto = await control.post(f"{base}/REC-GAS/calcular", json={"largo_m": 10, "salidas": [{"aparato": "estufa"}, {"aparato": "boiler"}]})
    assert corto.status_code == 200 and corto.json()["exceso_m"] == 0.0 and corto.json()["suma"] is False
    for clave, cuerpo, texto in (("REC-GAS", {"diametro": "3/8"}, "Falta el largo"), ("SAL-GAS", {"aparato": "bidet"}, "no es un aparato"), ("REC-GAS", {"largo_m": 5, "diametro": "9"}, "no es de la tubería")):
        r = await control.post(f"{base}/{clave}/calcular", json=cuerpo)
        assert r.status_code == 422 and texto in r.text, r.text
    assert (await control.post(f"{base}/OTRA/calcular", json={"largo_m": 1})).status_code == 404


async def test_cada_concepto_se_escribe_en_la_partida_de_su_espacio_sin_doble_conteo_y_el_recorrido_necesita_escala(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 40 0)")
    await quitar_escala(plano)
    e1, e2 = await _espacio(control, escenario.obra_id, "Cocina norte"), await _espacio(control, escenario.obra_id, "Cocina sur")
    salida, ranura, ejc = (await _catalogo(escenario, "IGAS-01030", "sal"), await _catalogo(escenario, "IGAS-02030", "sal"), await _catalogo(escenario, "EJ-880", "ml"))
    ramas = {}
    for espacio, nombre in ((e1, "Cocina norte"), (e2, "Cocina sur")):
        ramas[nombre] = [await _rama_de_espacio(escenario, arbol, f"{nombre} {n}", c, u) for n, (c, u) in enumerate(((salida, "sal"), (ranura, "sal"), (ejc, "ml")))]
        assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [r["rama"] for r in ramas[nombre]]})).status_code == 200
    a = await _salida(control, z["id"], plano, "estufa", espacio_id=e1["id"])
    b = await _salida(control, z["id"], plano, "estufa", "POINT(2 1)", espacio_id=e1["id"])
    c_ = await _salida(control, z["id"], plano, "estufa", "POINT(3 1)", espacio_id=e2["id"])
    # Las salidas se miden sin escala: dos estufas en la cocina norte, una en la sur; cada concepto en su partida.
    assert await _medido(control, escenario, ramas["Cocina norte"][0]["actividad"]) == pytest.approx(2.0)
    assert await _medido(control, escenario, ramas["Cocina norte"][1]["actividad"]) == pytest.approx(2.0)
    assert await _medido(control, escenario, ramas["Cocina sur"][0]["actividad"]) == pytest.approx(1.0)
    # El recorrido no cuenta mientras no haya escala.
    rec = (await control.post(_url(z["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": e1["id"]})).json()
    assert not await _medido(control, escenario, ramas["Cocina norte"][2]["actividad"])
    await _calibrar(control, plano)  # 4 unidades = 4 m: la línea de 40 unidades mide 40 m
    assert (await control.put(_una(rec["id"]), json={"elemento_clave": "REC-GAS", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": e1["id"]})).status_code == 200
    assert await _medido(control, escenario, ramas["Cocina norte"][2]["actividad"]) == pytest.approx(40.0 - 2 * 12.0)  # 40 m − 2 × 12 m del tubo de IGAS-01030
    c = await _calculo(control, z["id"])
    norte = next(g for g in c["por_espacio"] if g["espacio_nombre"] == "Cocina norte")
    assert {x["concepto"]["clave"]: x["cantidad"] for x in norte["conceptos"]} == {"IGAS-01030": 2.0, "IGAS-02030": 2.0, "EJ-880": pytest.approx(16.0)}
    assert all(x["resolucion"]["estado"] == "cuenta" for x in norte["conceptos"])
    # Sin doble conteo: lo escrito en las partidas es lo que suman los grupos; sin espacio no se escribe; quitar lo deja sin lo suyo.
    assert sum(x["cantidad"] for g in c["por_espacio"] for x in g["conceptos"] if x["concepto"]["clave"] == "IGAS-01030") == pytest.approx(3.0)
    assert (await control.put(_una(c_["id"]), json={"elemento_clave": "SAL-GAS", "trazo_id": c_["trazo_id"], "aparato": "estufa", "espacio_id": None})).status_code == 200
    assert not await _medido(control, escenario, ramas["Cocina sur"][0]["actividad"])
    assert (await control.delete(_una(a["id"]))).status_code == 204
    assert await _medido(control, escenario, ramas["Cocina norte"][0]["actividad"]) == pytest.approx(1.0)
    assert await _medido(control, escenario, ramas["Cocina norte"][2]["actividad"]) == pytest.approx(40.0 - 12.0)
