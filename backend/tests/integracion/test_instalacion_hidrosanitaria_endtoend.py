"""La instalación hidrosanitaria (SAL-HID, SAL-SAN, REC-HID, REC-SAN, migración 0153) por HTTP de punta a punta contra Postgres real."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid

import httpx
import pytest

from obractrl.domain.cuantificacion.instalacion_hidrosanitaria import (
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
    return f"{API}/zonas-de-losa/{zona}/instalaciones-hidrosanitarias"


def _una(id_: str) -> str:
    return f"{API}/instalaciones-hidrosanitarias-de-zona/{id_}"


async def _calculo(c: httpx.AsyncClient, zona: str) -> dict:
    r = await c.get(f"{_url(zona)}/calculo")
    assert r.status_code == 200, r.text
    return r.json()


async def _salida(c: httpx.AsyncClient, zona: str, plano: str, clave: str, aparato: str, punto: str = "POINT(1 1)", **extra: object) -> dict:
    trazo = await _trazo(c, plano, punto)
    r = await c.post(_url(zona), json={"elemento_clave": clave, "trazo_id": trazo, "aparato": aparato, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def test_la_salida_toma_sus_conceptos_del_catalogo_con_la_variante_y_no_depende_de_la_escala(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await quitar_escala(plano)
    wc = await _salida(control, z["id"], plano, "SAL-HID", "wc")
    assert (wc["aparato"], wc["variante"], wc["con_ranura"], wc["con_mueble"], wc["diametro"], wc["salidas_conectadas"]) == ("wc", None, True, False, None, [])
    san = await _salida(control, z["id"], plano, "SAL-SAN", "wc", "POINT(2 1)", variante="ISN-01041")
    assert (san["variante"], san["con_ranura"]) == ("ISN-01041", False)  # el catálogo vigente no trae ranura sanitaria de WC
    c = await _calculo(control, z["id"])
    assert c["escala_definida"] is False and c["totales"]["salidas"] == 2 and c["totales"]["recorridos"] == 0
    por_id = {i["id"]: i["calculo"] for i in c["instalaciones"]}
    assert [(x["parte"], x["concepto"]["clave"]) for x in por_id[wc["id"]]["conceptos"]] == [("salida", "IHD-01040"), ("ranura", "IHD-02040")]
    assert por_id[wc["id"]]["tubo_incluido_m"] == pytest.approx(1.0)
    assert [(x["parte"], x["concepto"]["clave"]) for x in por_id[san["id"]]["conceptos"]] == [("salida", "ISN-01041")]
    assert por_id[san["id"]]["tubo_incluido_m"] == pytest.approx(3.0)
    # Cambiar el aparato con mueble; sin `espacio_id` conserva su espacio.
    r = await control.put(_una(wc["id"]), json={"elemento_clave": "SAL-HID", "trazo_id": wc["trazo_id"], "aparato": "lavamanos", "con_mueble": True, "con_ranura": False})
    assert r.status_code == 200 and r.json()["aparato"] == "lavamanos" and r.json()["con_mueble"] is True, r.text
    [e] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == wc["id"]]
    assert [(x["parte"], x["concepto"]["clave"], x["unidad"]) for x in e["calculo"]["conceptos"]] == [("salida", "IHD-01030", "sal"), ("mueble", "MSA-01030", "pza")]
    assert (await control.delete(_una(wc["id"]))).status_code == 204
    assert (await control.delete(_una(wc["id"]))).status_code == 404
    assert [x["id"] for x in (await control.get(_url(z["id"]))).json()] == [san["id"]]


async def test_el_recorrido_resta_el_tubo_de_las_salidas_conectadas_y_sigue_a_la_escala(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)  # 4 unidades = 4 m
    wc = await _salida(control, z["id"], plano, "SAL-HID", "wc")
    lav = await _salida(control, z["id"], plano, "SAL-HID", "lavamanos", "POINT(2 1)")
    reg = await _salida(control, z["id"], plano, "SAL-HID", "regadera", "POINT(3 1)")
    linea = await _trazo(control, plano, "LINESTRING(0 0, 10 0)")
    r = await control.post(
        _url(z["id"]), json={"elemento_clave": "REC-HID", "trazo_id": linea, "diametro": "3/4", "servicio_de_agua": "fria", "subida_m": 2.8, "salidas_conectadas": [wc["id"], lav["id"], reg["id"]]}
    )
    assert r.status_code == 201, r.text
    nuevo = r.json()
    assert sorted(nuevo["salidas_conectadas"]) == sorted([wc["id"], lav["id"], reg["id"]]) and (nuevo["diametro"], nuevo["subida_m"]) == ("3/4", 2.8)
    c = await _calculo(control, z["id"])
    [rec] = [i for i in c["instalaciones"] if i["id"] == nuevo["id"]]
    k = rec["calculo"]
    # 10 m de línea + 2.8 m de subida − (1 + 2 + 3) m que ya traen las tres salidas = 6.8 m de exceso (a mano del APU: IHD-01040/01030/01050).
    assert rec["longitud_m"] == pytest.approx(10.0) and k["medido_m"] == pytest.approx(12.8) and k["resta_m"] == pytest.approx(6.0) and k["exceso_m"] == pytest.approx(6.8)
    assert sorted(x["tubo_m"] for x in k["restas"]) == [1.0, 2.0, 3.0] and k["suma"] is True and k["mano_de_obra"]["estado"] == "sin_mano_de_obra"
    [conc] = k["conceptos"]
    assert (conc["concepto"]["clave"], conc["unidad"], conc["cantidad"], conc["concepto"]["estado"]) == ("EJ-871", "ml", pytest.approx(6.8), "propuesto")
    assert c["totales"]["exceso_m"] == pytest.approx(6.8) and c["totales"]["resta_m"] == pytest.approx(6.0)
    esperado = calcular_recorrido(
        EntradaDeRecorrido("REC-HID", largo_m=10.0, diametro="3/4", subida_m=2.8, conectadas=tuple(Conectada(str(i), a, tubo=tuple(tubo_de_salida("SAL-HID", aparato=a))) for i, a in enumerate(("wc", "lavamanos", "regadera"))))
    )
    assert k["exceso_m"] == pytest.approx(esperado["exceso_m"])
    # Medición derivada: al calibrar (2 m por unidad) la línea mide el doble y el exceso con ella, sin tocarla.
    assert (await control.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "8"})).status_code == 200
    [rec] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == nuevo["id"]]
    assert rec["longitud_m"] == pytest.approx(20.0) and rec["calculo"]["exceso_m"] == pytest.approx(16.8)
    # Quitar una conexión (reemplaza las conexiones) devuelve su tubo al exceso; quitar una salida la desconecta sola.
    r = await control.put(_una(nuevo["id"]), json={"elemento_clave": "REC-HID", "trazo_id": linea, "diametro": "3/4", "subida_m": 2.8, "salidas_conectadas": [wc["id"]]})
    assert r.status_code == 200 and r.json()["salidas_conectadas"] == [wc["id"]], r.text
    [rec] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == nuevo["id"]]
    assert rec["calculo"]["exceso_m"] == pytest.approx(20.0 + 2.8 - 1.0)
    assert (await control.delete(_una(wc["id"]))).status_code == 204
    assert (await control.get(_url(z["id"]))).json()[-1]["salidas_conectadas"] == []


async def test_si_lo_medido_no_alcanza_el_tubo_de_las_salidas_el_recorrido_no_suma(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    bol = await _salida(control, z["id"], plano, "SAL-HID", "boiler")  # 6 m de CPVC 3/4 en su APU
    linea = await _trazo(control, plano, "LINESTRING(0 0, 3 0)")
    r = await control.post(_url(z["id"]), json={"elemento_clave": "REC-HID", "trazo_id": linea, "diametro": "3/4", "salidas_conectadas": [bol["id"]]})
    assert r.status_code == 201
    [_, rec] = (await _calculo(control, z["id"]))["instalaciones"]
    assert rec["calculo"]["exceso_m"] == 0.0 and rec["calculo"]["suma"] is False and rec["calculo"]["conceptos"][0]["cantidad"] == 0.0
    assert any("no suma" in a for a in rec["calculo"]["advertencias"])


async def test_lo_que_no_vale_se_rechaza_y_no_se_guarda(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    otro_plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Otro", "archivo_url": "e2e/o.pdf"})).json()["id"]
    punto, linea = await _trazo(control, plano, "POINT(1 1)"), await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    primera = await control.post(_url(z["id"]), json={"elemento_clave": "SAL-HID", "trazo_id": punto, "aparato": "wc"})
    assert primera.status_code == 201
    hid, san = primera.json(), await _salida(control, z["id"], plano, "SAL-SAN", "lavamanos", "POINT(4 4)")
    rec_san = await control.post(_url(z["id"]), json={"elemento_clave": "REC-SAN", "trazo_id": linea, "diametro": "4", "salidas_conectadas": [san["id"]]})
    assert rec_san.status_code == 201, rec_san.text
    segunda = await _trazo(control, plano, "LINESTRING(0 2, 5 2)")
    malos = [
        ({"elemento_clave": "SAL-HID", "trazo_id": punto, "aparato": "wc"}, "ya mide otra"),
        ({"elemento_clave": "SAL-HID", "trazo_id": await _trazo(control, plano, "POINT(5 5)"), "aparato": "bidet"}, "no es un aparato"),
        ({"elemento_clave": "SAL-HID", "trazo_id": await _trazo(control, plano, "POINT(6 6)")}, "aparato"),
        ({"elemento_clave": "SAL-HID", "trazo_id": await _trazo(control, plano, "POINT(7 7)"), "aparato": "wc", "variante": "ISN-01040"}, "no tiene variantes"),
        ({"elemento_clave": "SAL-SAN", "trazo_id": await _trazo(control, plano, "POINT(8 8)"), "aparato": "wc", "variante": "ISN-01030"}, "no es de WC"),
        ({"elemento_clave": "SAL-HID", "trazo_id": await _trazo(control, plano, "POINT(9 9)"), "aparato": "regadera", "con_ranura": True}, "no trae ranura"),
        ({"elemento_clave": "SAL-HID", "trazo_id": segunda, "aparato": "wc"}, "con un punto"),
        ({"elemento_clave": "REC-HID", "trazo_id": await _trazo(control, plano, "POINT(3 3)"), "diametro": "1/2"}, "con una línea"),
        ({"elemento_clave": "REC-HID", "trazo_id": segunda, "diametro": "4"}, "no es de la tubería"),
        ({"elemento_clave": "REC-HID", "trazo_id": segunda, "subida_m": 99}, ""),
        ({"elemento_clave": "REC-SAN", "trazo_id": segunda, "diametro": "4", "servicio_de_agua": "fria"}, "solo de la instalación hidráulica"),
        ({"elemento_clave": "REC-HID", "trazo_id": segunda, "salidas_conectadas": [san["id"]]}, "distintas"),
        ({"elemento_clave": "REC-SAN", "trazo_id": segunda, "diametro": "4", "salidas_conectadas": [san["id"]]}, "otro recorrido"),
        ({"elemento_clave": "REC-HID", "trazo_id": segunda, "salidas_conectadas": [str(uuid.uuid4())]}, "no existe en esta zona"),
        ({"elemento_clave": "REC-HID", "trazo_id": segunda, "salidas_conectadas": [rec_san.json()["id"]]}, ""),
        ({"elemento_clave": "SAL-HID", "trazo_id": await _trazo(control, plano, "POINT(1 5)"), "aparato": "wc", "salidas_conectadas": [hid["id"]]}, "no lleva salidas"),
        ({"elemento_clave": "REC-HID", "trazo_id": await _trazo(control, otro_plano, "LINESTRING(0 0, 4 0)")}, "otro plano"),
        ({"elemento_clave": "REC-HID", "trazo_id": str(uuid.uuid4())}, ""),
        ({"elemento_clave": "SAL-HID", "trazo_id": await _trazo(control, plano, "POINT(2 5)"), "aparato": "wc", "espacio_id": str(uuid.uuid4())}, "espacio no existe"),
        ({"elemento_clave": "SAL-OTRA", "trazo_id": await _trazo(control, plano, "POINT(3 5)"), "aparato": "wc"}, ""),
    ]
    for mal, texto in malos:
        r = await control.post(_url(z["id"]), json=mal)
        assert r.status_code in (404, 422) and texto in r.text, (mal, r.text)
    assert len((await control.get(_url(z["id"]))).json()) == 3  # lo que se rechazó no se guardó
    # Una salida no se vuelve recorrido, y una conectada no cambia de instalación sin desconectarse.
    r = await control.put(_una(hid["id"]), json={"elemento_clave": "REC-HID", "trazo_id": linea, "diametro": "1/2"})
    assert r.status_code == 422 and "no se vuelve recorrido" in r.text
    r = await control.put(_una(san["id"]), json={"elemento_clave": "SAL-HID", "trazo_id": san["trazo_id"], "aparato": "lavamanos"})
    assert r.status_code == 422 and "conectada a un recorrido" in r.text
    assert (await control.post(_url(str(uuid.uuid4())), json={"elemento_clave": "SAL-HID", "trazo_id": punto, "aparato": "wc"})).status_code == 404
    assert (await control.put(_una(str(uuid.uuid4())), json={"elemento_clave": "SAL-HID", "trazo_id": punto, "aparato": "wc"})).status_code == 404


async def test_una_salida_alimenta_a_un_solo_recorrido_y_una_zona_no_conecta_salidas_de_otra(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    _, z2 = await _zona(control, escenario)
    ajena_plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Otro", "archivo_url": "e2e/o2.pdf"})).json()["id"]
    await nivel_de_la_hoja(ajena_plano)
    z3 = (await control.post(f"{API}/planos/{ajena_plano}/zonas-de-losa", json={"nombre": "PA", "altura_libre_m": "0.50", "espesor_m": "0.14", "uso_de_losa": "entrepiso"})).json()
    s = await _salida(control, z["id"], plano, "SAL-HID", "tarja")
    otra = await _salida(control, z3["id"], ajena_plano, "SAL-HID", "tarja")
    uno = await control.post(_url(z["id"]), json={"elemento_clave": "REC-HID", "trazo_id": await _trazo(control, plano, "LINESTRING(0 0, 5 0)"), "salidas_conectadas": [s["id"]]})
    assert uno.status_code == 201
    dos = await control.post(_url(z["id"]), json={"elemento_clave": "REC-HID", "trazo_id": await _trazo(control, plano, "LINESTRING(0 2, 5 2)"), "salidas_conectadas": [s["id"]]})
    assert dos.status_code == 422 and "otro recorrido" in dos.text
    ajena = await control.post(_url(z["id"]), json={"elemento_clave": "REC-HID", "trazo_id": await _trazo(control, plano, "LINESTRING(0 3, 5 3)"), "salidas_conectadas": [otra["id"]]})
    assert ajena.status_code == 422 and "no existe en esta zona" in ajena.text
    assert z2["id"] != z["id"]


async def test_solo_control_de_obra_escribe_y_los_demas_roles_leen(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    wc = await _salida(control, z["id"], plano, "SAL-HID", "wc")
    punto = await _trazo(control, plano, "POINT(5 5)")
    for otro in (costos, residente):
        assert (await otro.post(_url(z["id"]), json={"elemento_clave": "SAL-HID", "trazo_id": punto, "aparato": "wc"})).status_code == 403
        assert (await otro.put(_una(wc["id"]), json={"elemento_clave": "SAL-HID", "trazo_id": wc["trazo_id"], "aparato": "tarja"})).status_code == 403
        assert (await otro.delete(_una(wc["id"]))).status_code == 403
        assert [x["id"] for x in (await otro.get(_url(z["id"]))).json()] == [wc["id"]]
        assert (await otro.get(f"{_url(z['id'])}/calculo")).status_code == 200
    assert (await control.get(_url(z["id"]))).json()[0]["aparato"] == "wc"  # nadie la cambió


async def test_los_conceptos_nuevos_se_proponen_con_clave_provisional_y_el_ciclo_es_idempotente(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    base = f"{API}/biblioteca-de-elementos/instalacion-hidrosanitaria"
    ficha = (await control.get(f"{base}/REC-SAN")).json()
    assert ficha["forma"] == "recorrido" and [c["clave"] for c in ficha["conceptos_nuevos"]] == ["EJ-873", "EJ-874", "EJ-875", "EJ-876"] and ficha["pendientes"]
    sal = (await control.get(f"{base}/SAL-SAN")).json()
    assert sal["forma"] == "salida" and {a["clave"] for a in sal["aparatos"]} >= {"wc", "lavamanos", "regadera"}
    assert (await control.get(f"{base}/OTRA")).status_code == 404
    assert (await costos.post(f"{_url(z['id'])}/proponer-conceptos")).json() == {"creadas": [], "omitidas": []}  # sin recorridos no hay nada que proponer
    await _calibrar(control, plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    assert (await control.post(_url(z["id"]), json={"elemento_clave": "REC-SAN", "trazo_id": linea, "diametro": "4"})).status_code == 201
    primera = await costos.post(f"{_url(z['id'])}/proponer-conceptos")
    assert primera.status_code == 201 and len(primera.json()["creadas"]) == 1, primera.text  # solo el diámetro usado
    todos = await costos.post(f"{base}/REC-SAN/propuestas/concepto")
    assert todos.status_code == 201 and len(todos.json()["creadas"]) == 3 and todos.json()["omitidas"] == ["EJ-875"]
    assert (await costos.post(f"{base}/REC-SAN/propuestas/concepto")).json()["creadas"] == []
    props = (await costos.get(f"{base}/REC-SAN/propuestas")).json()
    assert {(p["concepto_clave"], p["clase"], p["estado"], p["elemento_clave"]) for p in props} == {(f"EJ-87{n}", "concepto_nuevo", "pendiente", "REC-SAN") for n in (3, 4, 5, 6)}
    assert all(p["cambios"] == [] and p["concepto_clave"].startswith("EJ-87") for p in props)
    [rec] = (await _calculo(control, z["id"]))["instalaciones"]
    assert rec["calculo"]["conceptos"][0]["propuesta"]["estado"] == "pendiente"
    assert (await costos.post(f"{base}/SAL-HID/propuestas/concepto")).status_code == 404
    hid = await costos.post(f"{base}/REC-HID/propuestas/concepto")
    assert hid.status_code == 201 and len(hid.json()["creadas"]) == 3
    # El cálculo suelto: salida y recorrido, y lo que no vale.
    suelta = await control.post(f"{base}/SAL-SAN/calcular", json={"aparato": "lavamanos"})
    assert suelta.status_code == 200 and suelta.json()["salida"]["clave"] == "ISN-01030" and suelta.json()["tubo_incluido_m"] == pytest.approx(2.0)
    rec = await control.post(f"{base}/REC-SAN/calcular", json={"largo_m": 8, "diametro": "4", "salidas": [{"aparato": "wc"}, {"aparato": "lavamanos"}, {"aparato": "regadera", "variante": "ISN-01053"}]})
    assert rec.status_code == 200 and rec.json()["exceso_m"] == pytest.approx(1.0) and rec.json()["resta_m"] == pytest.approx(7.0)
    for clave, cuerpo, texto in (("REC-SAN", {"diametro": "4"}, "Falta el largo"), ("SAL-HID", {"aparato": "bidet"}, "no es un aparato"), ("REC-HID", {"largo_m": 5, "diametro": "9"}, "no es de la tubería")):
        r = await control.post(f"{base}/{clave}/calcular", json=cuerpo)
        assert r.status_code == 422 and texto in r.text, r.text
    assert (await control.post(f"{base}/OTRA/calcular", json={"largo_m": 1})).status_code == 404


async def test_cada_concepto_se_escribe_en_la_partida_de_su_espacio_sin_doble_conteo_y_el_recorrido_necesita_escala(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 10 0)")
    await quitar_escala(plano)
    e1, e2 = await _espacio(control, escenario.obra_id, "Baño norte"), await _espacio(control, escenario.obra_id, "Baño sur")
    salida, ranura, ejc = (await _catalogo(escenario, "IHD-01040", "sal"), await _catalogo(escenario, "IHD-02040", "sal"), await _catalogo(escenario, "EJ-870", "ml"))
    ramas = {}
    for espacio, nombre in ((e1, "Baño norte"), (e2, "Baño sur")):
        ramas[nombre] = [await _rama_de_espacio(escenario, arbol, f"{nombre} {n}", c, u) for n, (c, u) in enumerate(((salida, "sal"), (ranura, "sal"), (ejc, "ml")))]
        assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [r["rama"] for r in ramas[nombre]]})).status_code == 200
    a = await _salida(control, z["id"], plano, "SAL-HID", "wc", espacio_id=e1["id"])
    b = await _salida(control, z["id"], plano, "SAL-HID", "wc", "POINT(2 1)", espacio_id=e1["id"])
    c_ = await _salida(control, z["id"], plano, "SAL-HID", "wc", "POINT(3 1)", espacio_id=e2["id"])
    # Las salidas se miden sin escala: dos WC en el baño norte, uno en el sur; cada concepto en su partida.
    assert await _medido(control, escenario, ramas["Baño norte"][0]["actividad"]) == pytest.approx(2.0)
    assert await _medido(control, escenario, ramas["Baño norte"][1]["actividad"]) == pytest.approx(2.0)
    assert await _medido(control, escenario, ramas["Baño sur"][0]["actividad"]) == pytest.approx(1.0)
    # El recorrido no cuenta mientras no haya escala ni autorización del concepto.
    rec = (await control.post(_url(z["id"]), json={"elemento_clave": "REC-HID", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": e1["id"]})).json()
    assert not await _medido(control, escenario, ramas["Baño norte"][2]["actividad"])
    await _calibrar(control, plano)  # 4 unidades = 4 m: la línea de 10 unidades mide 10 m
    assert (await control.put(_una(rec["id"]), json={"elemento_clave": "REC-HID", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": e1["id"]})).status_code == 200
    assert await _medido(control, escenario, ramas["Baño norte"][2]["actividad"]) == pytest.approx(10.0 - 2.0)  # 10 m − 2 × 1 m del tubo de IHD-01040
    c = await _calculo(control, z["id"])
    norte = next(g for g in c["por_espacio"] if g["espacio_nombre"] == "Baño norte")
    assert {x["concepto"]["clave"]: x["cantidad"] for x in norte["conceptos"]} == {"IHD-01040": 2.0, "IHD-02040": 2.0, "EJ-870": pytest.approx(8.0)}
    assert all(x["resolucion"]["estado"] == "cuenta" for x in norte["conceptos"])
    # Sin doble conteo: lo escrito en las partidas es lo que suman los grupos; sin espacio no se escribe; quitar lo deja sin lo suyo.
    assert sum(x["cantidad"] for g in c["por_espacio"] for x in g["conceptos"] if x["concepto"]["clave"] == "IHD-01040") == pytest.approx(3.0)
    assert (await control.put(_una(c_["id"]), json={"elemento_clave": "SAL-HID", "trazo_id": c_["trazo_id"], "aparato": "wc", "espacio_id": None})).status_code == 200
    assert not await _medido(control, escenario, ramas["Baño sur"][0]["actividad"])
    assert (await control.delete(_una(a["id"]))).status_code == 204
    assert await _medido(control, escenario, ramas["Baño norte"][0]["actividad"]) == pytest.approx(1.0)
    assert await _medido(control, escenario, ramas["Baño norte"][2]["actividad"]) == pytest.approx(10.0 - 1.0)
