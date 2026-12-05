"""La instalación eléctrica (SAL-ELE, REC-DUC, REC-CAB, migración 0156) por HTTP de punta a punta contra Postgres real."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.domain.cuantificacion.instalacion_electrica import (
    Conectada,
    EntradaDeRecorrido,
    calcular_recorrido,
    tubo_de_salida,
)
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, quitar_escala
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
BASE = f"{API}/biblioteca-de-elementos/instalacion-electrica"


def _url(zona: str) -> str:
    return f"{API}/zonas-de-losa/{zona}/instalaciones-electricas"


def _una(id_: str) -> str:
    return f"{API}/instalaciones-electricas-de-zona/{id_}"


async def _calculo(c: httpx.AsyncClient, zona: str) -> dict:
    r = await c.get(f"{_url(zona)}/calculo")
    assert r.status_code == 200, r.text
    return r.json()


async def _salida(c: httpx.AsyncClient, zona: str, plano: str, aparato: str, punto: str = "POINT(1 1)", **extra: object) -> dict:
    trazo = await _trazo(c, plano, punto)
    r = await c.post(_url(zona), json={"elemento_clave": "SAL-ELE", "trazo_id": trazo, "aparato": aparato, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def _cuarto(c: httpx.AsyncClient, zona: str, plano: str) -> dict[str, dict]:
    """El cuarto tipo: un apagador, dos contactos y un spot de plafón (ducto 4 + 4 + 4 + 3 = 15 m; cable cal. 14: 12 + 7 + 7 + 4 = 30 m, a mano del APU)."""
    return {
        "ap": await _salida(c, zona, plano, "apagador"),
        "c1": await _salida(c, zona, plano, "contacto", "POINT(2 1)"),
        "c2": await _salida(c, zona, plano, "contacto", "POINT(3 1)"),
        "sp": await _salida(c, zona, plano, "spot_plafon", "POINT(4 1)"),
    }


async def test_la_salida_toma_sus_cuatro_conceptos_del_catalogo_y_no_depende_de_la_escala(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await quitar_escala(plano)
    ap = await _salida(control, z["id"], plano, "apagador")
    assert (ap["variante"], ap["tipo"], ap["con_ranura"], ap["con_cableado"], ap["con_mecanismo"], ap["diametro"], ap["salidas_conectadas"]) == ("IEC-01050", "sencillo", True, True, True, None, [])
    sp = await _salida(control, z["id"], plano, "spot_plafon", "POINT(2 1)")
    assert (sp["con_ranura"], sp["con_cableado"], sp["con_mecanismo"]) == (False, False, True)  # el catálogo solo trae la luminaria
    c = await _calculo(control, z["id"])
    assert c["escala_definida"] is False and c["totales"]["salidas"] == 2 and c["totales"]["recorridos"] == 0
    por_id = {i["id"]: i["calculo"] for i in c["instalaciones"]}
    assert [(x["parte"], x["concepto"]["clave"]) for x in por_id[ap["id"]]["conceptos"]] == [("salida", "IEC-01050"), ("ranura", "IEC-02050"), ("cableado", "IEC-10010"), ("mecanismo", "IEC-11010")]
    assert por_id[ap["id"]]["tubo_incluido_m"] == pytest.approx(4.0) and por_id[ap["id"]]["cable_incluido_m"] == pytest.approx(12.0)
    assert [(x["parte"], x["concepto"]["clave"]) for x in por_id[sp["id"]]["conceptos"]] == [("salida", "IEC-01260"), ("mecanismo", "IEC-20040")]
    # Cambiar el aparato (tipo escalera, sin placa ni ranura); sin `espacio_id` conserva su espacio.
    r = await control.put(_una(ap["id"]), json={"elemento_clave": "SAL-ELE", "trazo_id": ap["trazo_id"], "aparato": "apagador", "tipo": "escalera", "con_ranura": False, "con_mecanismo": False})
    assert r.status_code == 200 and r.json()["tipo"] == "escalera" and r.json()["con_ranura"] is False, r.text
    [e] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == ap["id"]]
    assert [(x["parte"], x["concepto"]["clave"], x["unidad"]) for x in e["calculo"]["conceptos"]] == [("salida", "IEC-01050", "sal"), ("cableado", "IEC-10080", "pza")]
    assert (await control.delete(_una(ap["id"]))).status_code == 204
    assert (await control.delete(_una(ap["id"]))).status_code == 404
    assert [x["id"] for x in (await control.get(_url(z["id"]))).json()] == [sp["id"]]


async def test_el_recorrido_de_ducto_del_cuarto_resta_el_ducto_de_las_salidas_y_sigue_a_la_escala(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)  # 4 unidades = 4 m
    s = await _cuarto(control, z["id"], plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 12 0)")
    # Las cuatro salidas ya traen 15 m de ducto y se midieron 12: no suma.
    r = await control.post(_url(z["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": linea, "salidas_conectadas": [s["ap"]["id"], s["c1"]["id"], s["c2"]["id"], s["sp"]["id"]]})
    assert r.status_code == 201, r.text
    rec = r.json()
    assert (rec["tipo_de_ducto"], rec["diametro"], rec["calibre"], rec["conductores"], rec["subida_m"]) == ("poliducto", "1/2", None, None, 0.0)
    [k] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == rec["id"]]
    assert k["longitud_m"] == pytest.approx(12.0) and k["calculo"]["resta_m"] == pytest.approx(15.0) and k["calculo"]["exceso_m"] == 0.0 and k["calculo"]["suma"] is False
    assert any("no suma" in a for a in k["calculo"]["advertencias"])
    # Solo el apagador y un contacto (4 + 4 m): 12 − 8 = 4 ml de poliducto 1/2 (EJ-890, propuesto).
    r = await control.put(_una(rec["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": linea, "salidas_conectadas": [s["ap"]["id"], s["c1"]["id"]]})
    assert r.status_code == 200, r.text
    c = await _calculo(control, z["id"])
    [k] = [i for i in c["instalaciones"] if i["id"] == rec["id"]]
    assert k["calculo"]["medido_m"] == pytest.approx(12.0) and k["calculo"]["resta_m"] == pytest.approx(8.0) and k["calculo"]["exceso_m"] == pytest.approx(4.0)
    [conc] = k["calculo"]["conceptos"]
    assert (conc["concepto"]["clave"], conc["unidad"], conc["cantidad"], conc["concepto"]["estado"]) == ("EJ-890", "ml", pytest.approx(4.0), "propuesto")
    assert sorted(x["tubo_m"] for x in k["calculo"]["restas"]) == [4.0, 4.0] and k["calculo"]["mano_de_obra"]["estado"] == "sin_mano_de_obra"
    assert c["totales"]["ducto"] == {"medido_m": pytest.approx(12.0), "resta_m": pytest.approx(8.0), "exceso_m": pytest.approx(4.0)} and c["totales"]["recorridos"] == 1
    esperado = calcular_recorrido(
        EntradaDeRecorrido("REC-DUC", largo_m=12.0, conectadas=tuple(Conectada(str(i), a, tubo=tuple(tubo_de_salida(a))) for i, a in enumerate(("apagador", "contacto"))))
    )
    assert k["calculo"]["exceso_m"] == pytest.approx(esperado["exceso_m"])
    # Medición derivada: al calibrar (2 m por unidad) la línea mide el doble y el exceso con ella, sin tocarla.
    assert (await control.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "8"})).status_code == 200
    [k] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == rec["id"]]
    assert k["longitud_m"] == pytest.approx(24.0) and k["calculo"]["exceso_m"] == pytest.approx(16.0)
    # Quitar una salida la desconecta sola y su ducto vuelve al exceso.
    assert (await control.delete(_una(s["c1"]["id"]))).status_code == 204
    [k] = [i for i in (await _calculo(control, z["id"]))["instalaciones"] if i["id"] == rec["id"]]
    assert k["calculo"]["exceso_m"] == pytest.approx(24.0 - 4.0)


async def test_el_recorrido_de_cableado_resta_el_cable_del_mismo_calibre_y_una_salida_va_a_un_ducto_y_a_un_cableado(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    s = await _cuarto(control, z["id"], plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 15 0)")
    r = await control.post(
        _url(z["id"]), json={"elemento_clave": "REC-CAB", "trazo_id": linea, "calibre": "14", "salidas_conectadas": [s["ap"]["id"], s["sp"]["id"]]}
    )
    assert r.status_code == 201, r.text
    rec = r.json()
    assert (rec["calibre"], rec["conductores"], rec["tipo_de_ducto"], rec["diametro"]) == ("14", 2, None, None)
    # 15 m × 2 conductores = 30 m de cal. 14; el apagador (12) y el spot (4) ya traen 16 → 14 ml de cable (EJ-895).
    c = await _calculo(control, z["id"])
    [k] = [i["calculo"] for i in c["instalaciones"] if i["id"] == rec["id"]]
    assert (k["medido_m"], k["resta_m"], k["exceso_m"], k["conductores"]) == (pytest.approx(30.0), pytest.approx(16.0), pytest.approx(14.0), 2)
    assert k["conceptos"][0]["concepto"]["clave"] == "EJ-895" and k["conceptos"][0]["cantidad"] == pytest.approx(14.0) and c["totales"]["cable"]["exceso_m"] == pytest.approx(14.0)
    # La misma salida también alimenta un recorrido de ducto (otra familia), pero no dos de cableado.
    ducto = await control.post(_url(z["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": await _trazo(control, plano, "LINESTRING(0 2, 9 2)"), "salidas_conectadas": [s["ap"]["id"]]})
    assert ducto.status_code == 201, ducto.text
    otro = await control.post(_url(z["id"]), json={"elemento_clave": "REC-CAB", "trazo_id": await _trazo(control, plano, "LINESTRING(0 3, 9 3)"), "salidas_conectadas": [s["ap"]["id"]]})
    assert otro.status_code == 422 and "otro recorrido de cable" in otro.text
    otro_ducto = await control.post(_url(z["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": await _trazo(control, plano, "LINESTRING(0 4, 9 4)"), "salidas_conectadas": [s["ap"]["id"]]})
    assert otro_ducto.status_code == 422 and "otro recorrido de ducto" in otro_ducto.text
    # Cambiar un recorrido de cableado a ducto vuelve a calcular la familia de sus conexiones (la base la pone).
    r = await control.put(_una(rec["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": linea, "salidas_conectadas": [s["sp"]["id"]]})
    assert r.status_code == 200 and r.json()["calibre"] is None and r.json()["tipo_de_ducto"] == "poliducto", r.text


async def test_lo_que_no_vale_se_rechaza_y_no_se_guarda(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano, z = await _zona(control, escenario)
    otro_plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "Otro", "archivo_url": "e2e/o.pdf"})).json()["id"]
    punto, linea = await _trazo(control, plano, "POINT(1 1)"), await _trazo(control, plano, "LINESTRING(0 0, 5 0)")
    primera = await control.post(_url(z["id"]), json={"elemento_clave": "SAL-ELE", "trazo_id": punto, "aparato": "contacto"})
    assert primera.status_code == 201
    con = primera.json()
    segunda = await _trazo(control, plano, "LINESTRING(0 2, 5 2)")
    malos = [
        ({"elemento_clave": "SAL-ELE", "trazo_id": punto, "aparato": "contacto"}, "ya mide otra"),
        ({"elemento_clave": "SAL-ELE", "trazo_id": await _trazo(control, plano, "POINT(5 5)"), "aparato": "bidet"}, "no es una salida eléctrica"),
        ({"elemento_clave": "SAL-ELE", "trazo_id": await _trazo(control, plano, "POINT(6 6)")}, "aparato"),
        ({"elemento_clave": "SAL-ELE", "trazo_id": await _trazo(control, plano, "POINT(7 7)"), "aparato": "contacto", "variante": "IEC-01050"}, "no es de Contacto"),
        ({"elemento_clave": "SAL-ELE", "trazo_id": await _trazo(control, plano, "POINT(8 8)"), "aparato": "contacto", "tipo": "sencillo"}, "no es de Contacto"),
        ({"elemento_clave": "SAL-ELE", "trazo_id": await _trazo(control, plano, "POINT(9 9)"), "aparato": "spot_plafon", "con_ranura": True}, "no trae ranura"),
        ({"elemento_clave": "SAL-ELE", "trazo_id": await _trazo(control, plano, "POINT(9 8)"), "aparato": "contacto", "calibre": "14"}, "solo de los recorridos"),
        ({"elemento_clave": "SAL-ELE", "trazo_id": segunda, "aparato": "contacto"}, "con un punto"),
        ({"elemento_clave": "REC-DUC", "trazo_id": await _trazo(control, plano, "POINT(3 3)")}, "con una línea"),
        ({"elemento_clave": "REC-DUC", "trazo_id": segunda, "diametro": "1"}, "no es de poliducto"),
        ({"elemento_clave": "REC-DUC", "trazo_id": segunda, "calibre": "14"}, "solo del recorrido de cableado"),
        ({"elemento_clave": "REC-CAB", "trazo_id": segunda, "conductores": 7}, ""),
        ({"elemento_clave": "REC-CAB", "trazo_id": segunda, "diametro": "1/2"}, "solo del recorrido de ducto"),
        ({"elemento_clave": "REC-DUC", "trazo_id": segunda, "subida_m": 99}, ""),
        ({"elemento_clave": "REC-DUC", "trazo_id": segunda, "aparato": "contacto"}, "solo de las salidas"),
        ({"elemento_clave": "REC-DUC", "trazo_id": segunda, "salidas_conectadas": [str(uuid.uuid4())]}, "no existe en esta zona"),
        ({"elemento_clave": "SAL-ELE", "trazo_id": await _trazo(control, plano, "POINT(1 5)"), "aparato": "contacto", "salidas_conectadas": [con["id"]]}, "no lleva salidas"),
        ({"elemento_clave": "REC-DUC", "trazo_id": await _trazo(control, otro_plano, "LINESTRING(0 0, 4 0)")}, "otro plano"),
        ({"elemento_clave": "REC-DUC", "trazo_id": str(uuid.uuid4())}, ""),
        ({"elemento_clave": "SAL-ELE", "trazo_id": await _trazo(control, plano, "POINT(2 5)"), "aparato": "contacto", "espacio_id": str(uuid.uuid4())}, "espacio no existe"),
        ({"elemento_clave": "SAL-HID", "trazo_id": await _trazo(control, plano, "POINT(3 5)"), "aparato": "contacto"}, ""),
    ]
    for mal, texto in malos:
        r = await control.post(_url(z["id"]), json=mal)
        assert r.status_code in (404, 422) and texto in r.text, (mal, r.text)
    assert len((await control.get(_url(z["id"]))).json()) == 1  # lo que se rechazó no se guardó
    rec = (await control.post(_url(z["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": linea, "salidas_conectadas": [con["id"]]})).json()
    # Una salida no se vuelve recorrido ni al revés.
    r = await control.put(_una(con["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": con["trazo_id"]})
    assert r.status_code == 422 and "no se vuelve recorrido" in r.text
    r = await control.put(_una(rec["id"]), json={"elemento_clave": "SAL-ELE", "trazo_id": linea, "aparato": "contacto"})
    assert r.status_code == 422 and "no se vuelve recorrido" in r.text
    assert (await control.post(_url(str(uuid.uuid4())), json={"elemento_clave": "SAL-ELE", "trazo_id": punto, "aparato": "contacto"})).status_code == 404
    assert (await control.put(_una(str(uuid.uuid4())), json={"elemento_clave": "SAL-ELE", "trazo_id": punto, "aparato": "contacto"})).status_code == 404


async def test_solo_control_de_obra_escribe_y_los_demas_roles_leen(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    con = await _salida(control, z["id"], plano, "contacto")
    punto = await _trazo(control, plano, "POINT(5 5)")
    for otro in (costos, residente):
        assert (await otro.post(_url(z["id"]), json={"elemento_clave": "SAL-ELE", "trazo_id": punto, "aparato": "contacto"})).status_code == 403
        assert (await otro.put(_una(con["id"]), json={"elemento_clave": "SAL-ELE", "trazo_id": con["trazo_id"], "aparato": "timbre"})).status_code == 403
        assert (await otro.delete(_una(con["id"]))).status_code == 403
        assert [x["id"] for x in (await otro.get(_url(z["id"]))).json()] == [con["id"]]
        assert (await otro.get(f"{_url(z['id'])}/calculo")).status_code == 200
    assert (await control.get(_url(z["id"]))).json()[0]["aparato"] == "contacto"  # nadie la cambió


async def test_los_conceptos_nuevos_se_proponen_con_clave_provisional_y_el_ciclo_es_idempotente(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    plano, z = await _zona(control, escenario)
    duc = (await control.get(f"{BASE}/REC-DUC")).json()
    assert duc["forma"] == "recorrido" and duc["familia"] == "ducto" and [c["clave"] for c in duc["conceptos_nuevos"]] == ["EJ-890", "EJ-891", "EJ-892", "EJ-893", "EJ-894"] and duc["pendientes"]
    cab = (await control.get(f"{BASE}/REC-CAB")).json()
    assert cab["calibres"] == ["14", "12", "10", "8"] and [c["clave"] for c in cab["conceptos_nuevos"]] == ["EJ-895", "EJ-896", "EJ-897", "EJ-898"]
    sal = (await control.get(f"{BASE}/SAL-ELE")).json()
    assert sal["forma"] == "salida" and {a["clave"] for a in sal["aparatos"]} >= {"contacto", "apagador", "spot_plafon", "centro_de_carga"} and sal["anomalias"] and sal["pendientes"][0]["clave"] == "E1"
    assert (await control.get(f"{BASE}/OTRA")).status_code == 404
    assert (await costos.post(f"{_url(z['id'])}/proponer-conceptos")).json() == {"creadas": [], "omitidas": []}  # sin recorridos no hay nada que proponer
    await _calibrar(control, plano)
    assert (await control.post(_url(z["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": await _trazo(control, plano, "LINESTRING(0 0, 5 0)"), "tipo_de_ducto": "poliflex", "diametro": "1"})).status_code == 201
    assert (await control.post(_url(z["id"]), json={"elemento_clave": "REC-CAB", "trazo_id": await _trazo(control, plano, "LINESTRING(0 1, 5 1)"), "calibre": "10"})).status_code == 201
    primera = await costos.post(f"{_url(z['id'])}/proponer-conceptos")
    assert primera.status_code == 201 and len(primera.json()["creadas"]) == 2, primera.text  # solo lo usado: poliflex de 1" y cable cal. 10
    todos = await costos.post(f"{BASE}/REC-DUC/propuestas/concepto")
    assert todos.status_code == 201 and len(todos.json()["creadas"]) == 4 and todos.json()["omitidas"] == ["EJ-894"]  # el de poliflex 1" ya estaba
    assert (await costos.post(f"{BASE}/REC-DUC/propuestas/concepto")).json()["creadas"] == []
    props = (await costos.get(f"{BASE}/REC-DUC/propuestas")).json()
    assert {(p["concepto_clave"], p["clase"], p["estado"], p["elemento_clave"]) for p in props} == {(f"EJ-89{n}", "concepto_nuevo", "pendiente", "REC-DUC") for n in range(5)}
    assert all(p["cambios"] == [] for p in props)
    assert (await costos.post(f"{BASE}/SAL-ELE/propuestas/concepto")).status_code == 404
    assert (await costos.get(f"{BASE}/OTRA/propuestas")).status_code == 404
    por_clave = {i["elemento_clave"]: i for i in (await _calculo(control, z["id"]))["instalaciones"]}
    assert por_clave["REC-DUC"]["calculo"]["conceptos"][0]["propuesta"]["estado"] == "pendiente"
    assert por_clave["REC-CAB"]["calculo"]["conceptos"][0]["propuesta"]["estado"] == "pendiente"
    # El cálculo suelto: salida y recorrido (con el cuarto tipo a mano) y lo que no vale.
    suelta = await control.post(f"{BASE}/SAL-ELE/calcular", json={"aparato": "contacto", "tipo": "fuerza", "variante": "IEC-01012"})
    assert suelta.status_code == 200 and suelta.json()["salida"]["clave"] == "IEC-01012" and suelta.json()["tubo_incluido_m"] == pytest.approx(10.0)
    rec = await control.post(f"{BASE}/REC-DUC/calcular", json={"largo_m": 12, "salidas": [{"aparato": "apagador"}, {"aparato": "contacto"}]})
    assert rec.status_code == 200 and rec.json()["exceso_m"] == pytest.approx(4.0) and rec.json()["resta_m"] == pytest.approx(8.0)
    cab = await control.post(
        f"{BASE}/REC-CAB/calcular", json={"largo_m": 15, "calibre": "14", "salidas": [{"aparato": "apagador"}, {"aparato": "spot_plafon"}]}
    )
    assert cab.status_code == 200 and cab.json()["medido_m"] == pytest.approx(30.0) and cab.json()["exceso_m"] == pytest.approx(14.0)
    for clave, cuerpo, texto in (("REC-DUC", {"diametro": "1/2"}, "Falta el largo"), ("SAL-ELE", {"aparato": "bidet"}, "no es una salida eléctrica"), ("REC-DUC", {"largo_m": 5, "diametro": "9"}, "no es de poliducto")):
        r = await control.post(f"{BASE}/{clave}/calcular", json=cuerpo)
        assert r.status_code == 422 and texto in r.text, r.text
    assert (await control.post(f"{BASE}/OTRA/calcular", json={"largo_m": 1})).status_code == 404


async def test_cada_concepto_se_escribe_en_la_partida_de_su_espacio_sin_doble_conteo_y_el_recorrido_necesita_escala(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    plano, z = await _zona(control, escenario)
    await _calibrar(control, plano)
    linea = await _trazo(control, plano, "LINESTRING(0 0, 10 0)")
    await quitar_escala(plano)
    e1, e2 = await _espacio(control, escenario.obra_id, "Sala"), await _espacio(control, escenario.obra_id, "Cocina")
    claves = (("IEC-01011", "sal"), ("IEC-02010", "sal"), ("IEC-10040", "pza"), ("IEC-11040", "pza"), ("EJ-890", "ml"))
    conceptos = [(await _catalogo(escenario, clave, unidad), unidad) for clave, unidad in claves]
    ramas: dict[str, list[dict[str, str]]] = {}
    for espacio, nombre in ((e1, "Sala"), (e2, "Cocina")):
        ramas[nombre] = [await _rama_de_espacio(escenario, arbol, f"{nombre} {n}", c, u) for n, (c, u) in enumerate(conceptos)]
        assert (await control.put(f"{API}/espacios/{espacio['id']}/nodos", json={"nodo_ids": [r["rama"] for r in ramas[nombre]]})).status_code == 200
    a = await _salida(control, z["id"], plano, "contacto", espacio_id=e1["id"])
    b = await _salida(control, z["id"], plano, "contacto", "POINT(2 1)", espacio_id=e1["id"])
    await _salida(control, z["id"], plano, "contacto", "POINT(3 1)", espacio_id=e2["id"])
    # Las salidas se miden sin escala: dos contactos en la sala y uno en la cocina; cada concepto en su partida.
    for n in range(4):
        assert await _medido(control, escenario, ramas["Sala"][n]["actividad"]) == pytest.approx(2.0), n
        assert await _medido(control, escenario, ramas["Cocina"][n]["actividad"]) == pytest.approx(1.0), n
    # El recorrido no cuenta mientras no haya escala ni autorización del concepto (aquí EJ-890 ya es del catálogo: falta la escala).
    rec = (await control.post(_url(z["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": e1["id"]})).json()
    assert not await _medido(control, escenario, ramas["Sala"][4]["actividad"])
    await _calibrar(control, plano)  # 4 unidades = 4 m: la línea de 10 unidades mide 10 m
    assert (await control.put(_una(rec["id"]), json={"elemento_clave": "REC-DUC", "trazo_id": linea, "salidas_conectadas": [a["id"], b["id"]], "espacio_id": e1["id"]})).status_code == 200
    assert await _medido(control, escenario, ramas["Sala"][4]["actividad"]) == pytest.approx(10.0 - 8.0)  # 10 m − 2 × 4 m del ducto de IEC-01011
    c = await _calculo(control, z["id"])
    sala = next(g for g in c["por_espacio"] if g["espacio_nombre"] == "Sala")
    assert {x["concepto"]["clave"]: x["cantidad"] for x in sala["conceptos"]} == {"IEC-01011": 2.0, "IEC-02010": 2.0, "IEC-10040": 2.0, "IEC-11040": 2.0, "EJ-890": pytest.approx(2.0)}
    assert all(x["resolucion"]["estado"] == "cuenta" for x in sala["conceptos"]) and c["precedencias"] == []
    # Sin doble conteo: lo escrito en las partidas es lo que suman los grupos; quitar una salida deja lo de la otra.
    assert sum(x["cantidad"] for g in c["por_espacio"] for x in g["conceptos"] if x["concepto"]["clave"] == "IEC-01011") == pytest.approx(3.0)
    assert (await control.delete(_una(a["id"]))).status_code == 204
    assert await _medido(control, escenario, ramas["Sala"][0]["actividad"]) == pytest.approx(1.0)
    assert await _medido(control, escenario, ramas["Sala"][4]["actividad"]) == pytest.approx(10.0 - 4.0)
    # Sin espacio no se escribe.
    assert (await control.put(_una(b["id"]), json={"elemento_clave": "SAL-ELE", "trazo_id": b["trazo_id"], "aparato": "contacto", "espacio_id": None})).status_code == 200
    assert not await _medido(control, escenario, ramas["Sala"][0]["actividad"])


async def _rama_en_etapa(escenario: Escenario, arbol: dict[str, str], nombre: str, concepto: str, unidad: str, orden_de_etapa: int) -> dict[str, str]:
    """Una rama con una partida del concepto en una etapa nueva (con su `orden`) de planta baja, para probar qué va antes."""
    ids = {k: str(uuid.uuid4()) for k in ("etapa_id", "nodo_etapa", "rama", "partida", "actividad")}
    org, proto, obra = str(escenario.org_id), str(escenario.prototipo_id), str(escenario.obra_id)
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            nivel = (await c.execute(text("select parent_id from prototipo_nodo where prototipo_id = :p and tipo = 'etapa' limit 1"), {"p": proto})).scalar_one()
            await c.execute(
                text("insert into etapa_constructiva (id, org_id, clave, descripcion, orden) values (:i, :o, :c, :d, :r)"),
                {"i": ids["etapa_id"], "o": org, "c": f"ECO-{orden_de_etapa}-{ids['etapa_id'][:4]}", "d": nombre, "r": orden_de_etapa},
            )
            for ident, tipo, padre_id, concepto_id, etapa in (
                (ids["nodo_etapa"], "etapa", str(nivel), None, ids["etapa_id"]), (ids["rama"], "agrupador", ids["nodo_etapa"], None, None), (ids["partida"], "concepto", ids["rama"], concepto, None),
            ):
                await c.execute(
                    text(
                        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, etapa_id, orden) "
                        "values (:i, :o, :p, :pa, cast(:t as tipo_prototipo_nodo), :n, :n, cast(:c as uuid), cast(:e as uuid), 0)"
                    ),
                    {"i": ident, "o": org, "p": proto, "pa": padre_id, "t": tipo, "n": nombre, "c": concepto_id, "e": etapa},
                )
            await c.execute(
                text(
                    "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
                    "select :i, :o, :ob, :c, nivel_id, :e, :pn, 100, 100, 10 from actividad where id = :a"
                ),
                {"i": ids["actividad"], "o": org, "ob": obra, "c": concepto, "pn": ids["partida"], "e": ids["etapa_id"], "a": arbol["a_cadena"]},
            )
    finally:
        await motor.dispose()
    return ids


@pytest.mark.parametrize(("orden_de_la_instalacion", "avisa"), [(2, True), (0, False)])
async def test_avisa_si_la_cadena_de_cerramiento_esta_en_una_etapa_anterior_a_la_ranura_electrica_en_muro(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str], orden_de_la_instalacion: int, avisa: bool
) -> None:
    """D-387/D-388: la ranura eléctrica en muro va antes de la cadena de cerramiento. La cadena (EST-02310) cae en la etapa «Estructura» (orden 1) del árbol de la prueba."""
    plano, z = await _zona(control, escenario)
    sala = await _espacio(control, escenario.obra_id, "Sala")
    ranura = await _catalogo(escenario, "IEC-02010", "sal")
    cadena = await _catalogo(escenario, "EST-02310", "ml")
    r_cadena = await _rama_de_espacio(escenario, arbol, "Cadena de cerramiento", cadena, "ml")  # antes de crear la segunda etapa: busca la única del árbol
    r_ranura = await _rama_en_etapa(escenario, arbol, "Instalaciones eléctricas PB", ranura, "sal", orden_de_la_instalacion)
    assert (await control.put(f"{API}/espacios/{sala['id']}/nodos", json={"nodo_ids": [r_ranura["rama"], r_cadena["rama"]]})).status_code == 200
    await _salida(control, z["id"], plano, "contacto", espacio_id=sala["id"])
    c = await _calculo(control, z["id"])
    if avisa:
        [p] = c["precedencias"]
        assert (p["ranura"], p["cadena"], p["espacio_nombre"], p["nivel"], p["etapa_de_la_cadena"], p["etapa_de_la_ranura"]) == (
            "IEC-02010", "EST-02310", "Sala", "Planta baja", "Estructura", "Instalaciones eléctricas PB",
        )
        assert "D-387/D-388" in p["texto"] and p["texto"] in c["advertencias"]
    else:
        assert c["precedencias"] == [] and not [a for a in c["advertencias"] if "D-387" in a]
    # Sin ranura en el muro (se quita) no hay nada que avisar.
    [con] = (await control.get(_url(z["id"]))).json()
    assert (await control.put(_una(con["id"]), json={"elemento_clave": "SAL-ELE", "trazo_id": con["trazo_id"], "aparato": "contacto", "con_ranura": False, "espacio_id": sala["id"]})).status_code == 200
    assert (await _calculo(control, z["id"]))["precedencias"] == []


async def test_proponer_a_la_vez_los_conceptos_del_ducto_no_duplica_las_propuestas(costos: httpx.AsyncClient) -> None:
    """Causa raíz de un E2E intermitente (10 propuestas en vez de 5): «ver si ya hay una vigente y registrar» no era atómico y dos peticiones simultáneas la creaban dos veces."""
    import asyncio

    respuestas = await asyncio.gather(*[costos.post(f"{BASE}/REC-DUC/propuestas/concepto") for _ in range(6)])
    assert all(r.status_code == 201 for r in respuestas), [r.text for r in respuestas]
    assert sum(len(r.json()["creadas"]) for r in respuestas) == 5
    props = (await costos.get(f"{BASE}/REC-DUC/propuestas")).json()
    assert sorted(p["concepto_clave"] for p in props) == [f"EJ-89{n}" for n in range(5)]
