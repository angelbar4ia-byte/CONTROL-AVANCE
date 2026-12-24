"""Cada salida de instalación cuenta una sola vez (D1): al volver salida o recorrido un trazo, deja de contar en la partida donde se había guardado; lo ya guardado se lista
y alguien decide."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest

from tests.integracion.casa_de_capas import API, ok
from tests.integracion.casa_de_partidas import CasaDePartidas
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

# (ruta, salida, el concepto de su salida con ducto o tubo)
SERVICIOS = (
    pytest.param("instalaciones-electricas", {"elemento_clave": "SAL-ELE", "aparato": "contacto", "variante": "IEC-01011"}, "IEC-01011", id="electrica"),
    pytest.param("instalaciones-hidrosanitarias", {"elemento_clave": "SAL-HID", "aparato": "llave_nariz"}, "IHD-01070", id="hidraulica"),
    pytest.param("instalaciones-hidrosanitarias", {"elemento_clave": "SAL-SAN", "aparato": "wc"}, "ISN-01040", id="sanitaria"),
    pytest.param("instalaciones-de-gas", {"elemento_clave": "SAL-GAS", "aparato": "estufa"}, "IGAS-01030", id="gas"),
)
ELECTRICA = ("instalaciones-electricas", {"elemento_clave": "SAL-ELE", "aparato": "contacto", "variante": "IEC-01011"}, "IEC-01011")
AJENA = "CANCELERÍA PB|CAN-01"


async def _casa(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], *claves: str) -> CasaDePartidas:
    casa = CasaDePartidas(control, escenario, presupuesto)
    await casa.preparar_partidas()
    await casa.arbol(tuple(("CIMENTACION", ("INSTALACIONES CIM",), clave, "sal") for clave in claves))
    return casa


def _suya(clave: str) -> str:
    return f"INSTALACIONES CIM|{clave}"


def _enlace(casa: CasaDePartidas, partida: str, medida: str = "conteo", **extra: Any) -> dict[str, Any]:
    return {"actividad_id": casa.actividad[partida], "medida": medida, "factor": "1", **extra}


async def _trazo(casa: CasaDePartidas, wkt: str, *enlaces: dict[str, Any], **extra: Any) -> str:
    """Como lo guarda la pantalla: con sus renglones de «Enlaces a actividades» (o sin ninguno)."""
    r = await casa.c.post(f"{API}/planos/{casa.hoja['pb']}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": list(enlaces), **extra})
    return str((await ok(r, 201))["trazo_id"])


async def _punto(casa: CasaDePartidas, x: float, partida: str | None) -> str:
    return await _trazo(casa, f"POINT({x} -2)", *([] if partida is None else [_enlace(casa, partida)]))


async def _agregar(casa: CasaDePartidas, ruta: str, salida: dict[str, Any], trazo: str) -> dict[str, Any]:
    return await ok(await casa.c.post(f"{API}/zonas-de-losa/{casa.nivel[1]}/{ruta}", json={**salida, "trazo_id": trazo}), 201)


async def _medido(casa: CasaDePartidas, *partidas: str) -> dict[str, float | None]:
    """Lo que dice la obra SIN volver a sincronizar (lo que cambia queda escrito en el mismo gesto). ``None`` es «sin medir», que no es cero: como lo lee la pantalla
    (`arbol.ts`), sin enlaces vigentes y en cero."""
    filas = await ok(await casa.c.get(f"{API}/obras/{casa.e.obra_id}/cuantificacion"))
    q = {n["nodo_id"]: float(n["cantidad_medida"]) for n in filas if n["enlaces_vigentes"] or float(n["cantidad_medida"])}
    return {p: q.get(casa.actividad[p]) for p in partidas}


def _lista(casa: CasaDePartidas) -> str:
    return f"{API}/obras/{casa.e.obra_id}/salidas-en-otra-partida"


@pytest.mark.parametrize(("ruta", "salida", "clave"), SERVICIOS)
async def test_un_punto_guardado_en_una_partida_ajena_deja_de_contar_al_volverse_salida(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], ruta: str, salida: dict[str, Any], clave: str
) -> None:
    casa = await _casa(control, escenario, presupuesto, clave)
    trazo = await _punto(casa, 2, AJENA)
    assert await _medido(casa, AJENA) == {AJENA: 1}
    nueva = await _agregar(casa, ruta, salida, trazo)
    assert await _medido(casa, AJENA, _suya(clave)) == {AJENA: None, _suya(clave): 1}
    assert nueva["dejo_de_contar"] == [{"concepto": "CAN-01 · CAN-01", "partida": "CANCELERÍA PB", "cantidad": 1}]
    # Quitar la salida no revive el enlace.
    r = await casa.c.delete(f"{API}/{ruta}-de-zona/{nueva['id']}")
    assert r.status_code == 204, r.text
    assert await _medido(casa, AJENA) == {AJENA: None}
    assert not (await _medido(casa, _suya(clave)))[_suya(clave)]


@pytest.mark.parametrize(("ruta", "salida", "clave"), SERVICIOS)
async def test_un_punto_guardado_en_su_partida_no_la_deja_medida_a_mano(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], ruta: str, salida: dict[str, Any], clave: str
) -> None:
    casa = await _casa(control, escenario, presupuesto, clave)
    await _agregar(casa, ruta, salida, await _punto(casa, 2, _suya(clave)))
    await _agregar(casa, ruta, salida, await _punto(casa, 3, None))
    assert await _medido(casa, _suya(clave)) == {_suya(clave): 2}


@pytest.mark.parametrize(
    ("ruta", "recorrido"),
    [
        ("instalaciones-electricas", {"elemento_clave": "REC-DUC", "tipo_de_ducto": "poliducto", "diametro": "1/2"}),
        ("instalaciones-hidrosanitarias", {"elemento_clave": "REC-HID"}),
        ("instalaciones-hidrosanitarias", {"elemento_clave": "REC-SAN"}),
        ("instalaciones-de-gas", {"elemento_clave": "REC-GAS"}),
    ],
)
async def test_un_recorrido_que_venia_con_partida_deja_de_contar_ahi(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], ruta: str, recorrido: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    linea = await _trazo(casa, "LINESTRING(1 -2, 5 -2)", _enlace(casa, AJENA))
    nuevo = await _agregar(casa, ruta, recorrido, linea)
    assert await _medido(casa, AJENA) == {AJENA: None}
    assert [d["partida"] for d in nuevo["dejo_de_contar"]] == ["CANCELERÍA PB"]


async def test_cambiar_la_salida_a_otro_punto_quita_la_cuenta_del_punto_nuevo(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    ruta, salida, clave = ELECTRICA
    casa = await _casa(control, escenario, presupuesto, clave)
    nueva = await _agregar(casa, ruta, salida, await _punto(casa, 2, None))
    assert nueva["dejo_de_contar"] == []
    otro = await _punto(casa, 3, AJENA)
    r = await casa.c.put(f"{API}/{ruta}-de-zona/{nueva['id']}", json={**salida, "trazo_id": otro})
    assert (await ok(r))["dejo_de_contar"][0]["partida"] == "CANCELERÍA PB"
    assert await _medido(casa, AJENA) == {AJENA: None}


async def _matriz_en_la_ventana(casa: CasaDePartidas) -> str:
    """CAN-01 con una matriz interna en su receta, como las que ofrece «Qué se mide» al guardar el trazo."""
    org, matriz = str(casa.e.org_id), str(uuid.uuid4())
    await _sql("insert into concepto (id, org_id, clave, descripcion) values (:i, :o, 'MTX-1', 'Marco')", i=matriz, o=org)
    for c in (matriz, casa.ids["CAN-01"]):
        await _sql("insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo, vigente) values (:o, :c, 1, 10, 0, true)", o=org, c=c)
    await _sql(
        "insert into explosion (org_id, concepto_id, tipo_hijo, concepto_hijo_id, categoria, cantidad) values (:o, :p, 'concepto', :h, 'matriz', 1)",
        o=org, p=casa.ids["CAN-01"], h=matriz,
    )
    return matriz


async def test_un_enlace_a_una_matriz_interna_tambien_deja_de_contar(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    ruta, salida, clave = ELECTRICA
    casa = await _casa(control, escenario, presupuesto, clave)
    matriz = await _matriz_en_la_ventana(casa)
    trazo = await _trazo(casa, "POINT(2 -2)", _enlace(casa, AJENA, matriz_concepto_id=matriz))

    async def medida_de_la_matriz() -> Any:
        r = await ok(await casa.c.get(f"{API}/actividades/{casa.actividad[AJENA]}/matrices"))
        return next(m for m in r["matrices"] if m["concepto_id"] == matriz)["cantidad_medida"]

    assert float(await medida_de_la_matriz()) == 1
    nueva = await _agregar(casa, ruta, salida, trazo)
    assert await medida_de_la_matriz() is None
    assert nueva["dejo_de_contar"] == [{"concepto": "MTX-1 · Marco", "partida": "CANCELERÍA PB", "cantidad": 1}]


async def test_un_enlace_a_un_nodo_del_prototipo_no_se_toca_y_se_dice(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    ruta, salida, clave = ELECTRICA
    casa = await _casa(control, escenario, presupuesto, clave)
    nodo = {"prototipo_nodo_id": casa.nodo["CARPINTERÍA PUERTAS|CAR-02020"], "medida": "conteo", "factor": "1"}
    trazo = await _trazo(casa, "POINT(2 -2)", _enlace(casa, AJENA), nodo)
    r = await casa.c.post(f"{API}/zonas-de-losa/{casa.nivel[1]}/{ruta}", json={**salida, "trazo_id": trazo})
    assert r.status_code == 409, r.text
    assert "prototipo" in r.json()["detail"]
    # Todo o nada: ni se quitó el otro enlace ni quedó la salida.
    assert await _medido(casa, AJENA) == {AJENA: 1}
    assert await ok(await casa.c.get(f"{API}/zonas-de-losa/{casa.nivel[1]}/{ruta}")) == []


async def _muro(casa: CasaDePartidas) -> str:
    return await _trazo(casa, "LINESTRING(1 -3, 5 -3)", _enlace(casa, AJENA), grosor_m="0.15", alineacion="centro")


async def test_una_linea_que_es_muro_sigue_midiendo_su_muro(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    nuevo = await _agregar(casa, "instalaciones-hidrosanitarias", {"elemento_clave": "REC-HID"}, await _muro(casa))
    assert nuevo["dejo_de_contar"] == []
    assert await _medido(casa, AJENA) == {AJENA: 1}


async def test_una_linea_que_es_elemento_conserva_su_enlace_al_volverse_recorrido(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    casa = await _casa(control, escenario, presupuesto)
    trabe = await ok(await control.post(f"{API}/elementos-parametricos", json={"clave": "T-1", "nombre": "Trabe T-1", "tipo": "lineal"}), 201)
    linea = await _trazo(casa, "LINESTRING(1 -2, 5 -2)", _enlace(casa, AJENA))
    marca = f"{API}/trazos/{linea}/elemento-parametrico"
    assert (await control.put(marca, json={"elemento_id": trabe["id"]})).status_code == 204

    async def enlaces_vigentes() -> list[str]:
        return [str(f["id"]) for f in await _sql("select id from enlace_cuantificacion where trazo_id = :t and vigente", t=linea)]

    antes, cantidades = await enlaces_vigentes(), await _medido(casa, AJENA)
    nuevo = await _agregar(casa, "instalaciones-electricas", {"elemento_clave": "REC-DUC", "tipo_de_ducto": "poliducto", "diametro": "1/2"}, linea)
    assert nuevo["dejo_de_contar"] == []
    assert len(antes) == 1 and await enlaces_vigentes() == antes
    assert await _medido(casa, AJENA) == cantidades
    # El mismo criterio en la lista: ni sale ni «Dejar de contar ahí» lo alcanza.
    assert (await ok(await control.get(_lista(casa))))["renglones"] == []
    r = await control.post(f"{_lista(casa)}/dejar-de-contar", json={"enlace_ids": antes})
    assert (await ok(r))["dejo_de_contar"] == []
    assert await enlaces_vigentes() == antes
    # Sin la marca de elemento, el enlace vuelve a sumar y entonces sí sale en la lista.
    assert (await control.put(marca, json={"elemento_id": None})).status_code == 204
    assert await _medido(casa, AJENA) == {AJENA: 1}
    assert [x["enlace_id"] for x in (await ok(await control.get(_lista(casa))))["renglones"]] == antes


async def _como_antes(casa: CasaDePartidas, trazo: str, partida: str) -> None:
    """El estado que quedó guardado antes de D1: la salida y, además, su trazo contando en una partida (la API de hoy ya no lo deja así)."""
    await _sql(
        "insert into enlace_cuantificacion (org_id, trazo_id, tipo_nodo, actividad_id, medida, factor) values (:o, :t, 'actividad', :a, 'conteo', 1)",
        o=str(casa.e.org_id), t=trazo, a=casa.actividad[partida],
    )


async def test_las_guardadas_antes_se_listan_y_se_quita_solo_la_elegida(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    ruta, salida, clave = ELECTRICA
    casa = await _casa(control, escenario, presupuesto, clave)
    suya = _suya(clave)
    for x, partida in ((2, AJENA), (3, suya), (4, None)):
        trazo = await _punto(casa, x, None)
        await _agregar(casa, ruta, salida, trazo)
        if partida is not None:
            await _como_antes(casa, trazo, partida)
    await casa.por_partida(clave)  # sincroniza: la partida con su punto a mano no suma las demás
    assert await _medido(casa, AJENA, suya) == {AJENA: 1, suya: 1}

    url = _lista(casa)
    lista = (await ok(await casa.c.get(url)))["renglones"]
    assert sorted((r["que"], r["partida"], r["concepto"], r["cantidad"]) for r in lista) == [
        ("Salida de contacto", "CANCELERÍA PB", "CAN-01 · CAN-01", 1), ("Salida de contacto", "INSTALACIONES CIM", f"{clave} · {clave}", 1),
    ]
    assert len({r["salida_id"] for r in lista}) == 2 and all(r["hoja"] and r["trazo_id"] and r["plano_id"] for r in lista)

    de_la_suya = next(r for r in lista if r["partida"] == "INSTALACIONES CIM")
    quitado = await ok(await casa.c.post(f"{url}/dejar-de-contar", json={"enlace_ids": [de_la_suya["enlace_id"]]}))
    assert quitado["dejo_de_contar"] == [{"concepto": f"{clave} · {clave}", "partida": "INSTALACIONES CIM", "cantidad": 1}]
    # La suya ya no está «medida a mano»: suma las tres salidas. La otra no se tocó.
    assert await _medido(casa, AJENA, suya) == {AJENA: 1, suya: 3}
    quedan = (await ok(await casa.c.get(url)))["renglones"]
    assert [r["partida"] for r in quedan] == ["CANCELERÍA PB"]
    await ok(await casa.c.post(f"{url}/dejar-de-contar", json={"enlace_ids": [r["enlace_id"] for r in quedan]}))
    assert await _medido(casa, AJENA, suya) == {AJENA: None, suya: 3}
    assert (await ok(await casa.c.get(url)))["renglones"] == []


async def test_un_muro_que_tambien_es_recorrido_no_se_lista_ni_se_toca(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    muro = await _muro(casa)
    await _agregar(casa, "instalaciones-hidrosanitarias", {"elemento_clave": "REC-HID"}, muro)
    linea = await _trazo(casa, "LINESTRING(1 -2, 5 -2)")
    await _agregar(casa, "instalaciones-hidrosanitarias", {"elemento_clave": "REC-SAN"}, linea)
    await _como_antes(casa, linea, AJENA)
    lista = (await ok(await casa.c.get(_lista(casa))))["renglones"]
    assert [(r["que"], r["trazo_id"]) for r in lista] == [("Recorrido sanitario", linea)]
    del_muro = (await _sql("select id from enlace_cuantificacion where trazo_id = :t and vigente", t=muro))[0]["id"]
    # «Todas» (y aunque alguien mande el del muro): el muro se queda.
    await ok(await casa.c.post(f"{_lista(casa)}/dejar-de-contar", json={"enlace_ids": [lista[0]["enlace_id"], str(del_muro)]}))
    assert await _medido(casa, AJENA) == {AJENA: 1}


async def test_lo_que_no_es_salida_no_se_lista_ni_se_quita_y_lo_medido_sigue_mandando(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    ruta, salida, clave = ELECTRICA
    casa = await _casa(control, escenario, presupuesto, clave)
    suya = _suya(clave)
    await _punto(casa, 2, suya)  # un conteo a mano, que no es salida
    await _agregar(casa, ruta, salida, await _punto(casa, 3, None))
    await casa.por_partida(clave)
    assert await _medido(casa, suya) == {suya: 1}, "lo medido manda"
    assert (await ok(await casa.c.get(_lista(casa))))["renglones"] == []
    ajeno = (await _sql("select id from enlace_cuantificacion where org_id = :o and vigente", o=str(casa.e.org_id)))[0]["id"]
    assert (await ok(await casa.c.post(f"{_lista(casa)}/dejar-de-contar", json={"enlace_ids": [str(ajeno)]})))["dejo_de_contar"] == []
    assert await _medido(casa, suya) == {suya: 1}


async def test_el_plano_dice_que_puntos_ya_son_salida(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    trazo = await _punto(casa, 2, None)
    url = f"{API}/planos/{casa.hoja['pb']}/salidas"
    assert await ok(await casa.c.get(url)) == []
    await _agregar(casa, "instalaciones-de-gas", {"elemento_clave": "SAL-GAS", "aparato": "estufa"}, trazo)
    assert await ok(await casa.c.get(url)) == [{"trazo_id": trazo, "que": "Salida de gas de estufa", "medicion_id": None}]
