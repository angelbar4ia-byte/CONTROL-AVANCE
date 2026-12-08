"""Ventanas, ventanales, canceles y domos (fase 2.6) contra Postgres real: el juego inicial de conceptos se propone por la bandeja (sin claves definitivas); cada pieza cuenta POR PIEZA en el
concepto de su tipo y sus m² (ancho × alto) en la matriz de subcontrato, las dos por la función de aportes; el cancel de acceso nace con la altura de la cadena intermedia; el cancel de baño solo
vive en un baño; el domo deja su hueco en la losa (azotea o entrepiso) y se va con él."""

# ruff: noqa: F811  (las fixtures `control` y `base` se importan de la prueba de vanos y se usan como parámetro)
from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integracion.conftest import (
    DATABASE_URL_ADMIN,
    Escenario,
    nivel_de_la_hoja,
    quitar_escala,
)
from tests.integracion.test_vanos_sobre_tramo_endtoend import (  # noqa: F401
    API,
    _medido,
    _plano,
    _reglas,
    _tramo,
    _vano,
    _version,
    base,
    control,
)


@pytest.fixture
async def pago(escenario: Escenario, base: dict[str, str]) -> dict[str, str]:
    """Los conceptos con que se pagan las piezas ya autorizados (uno por pieza, en pza, y su matriz de subcontrato, en m²), cada uno con su actividad en la obra."""
    org, obra = str(escenario.org_id), str(escenario.obra_id)
    claves = ("vent", "ventanal", "acceso", "bano", "domo")
    ids = {f"{k}{s}": str(uuid.uuid4()) for k in claves for s in ("", "_sub", "_a", "_sub_a")}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            m2 = (await c.execute(text("insert into unidad (id, org_id, clave, nombre) values (gen_random_uuid(), :o, 'm2', 'm2') returning id"), {"o": org})).scalar_one()
            for k in claves:
                for sub, unidad in (("", base["pza"]), ("_sub", str(m2))):
                    await c.execute(
                        text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :k, :u)"),
                        {"i": ids[f"{k}{sub}"], "o": org, "k": f"PAGO-{k.upper()}{sub.upper()}", "u": unidad},
                    )
                    await c.execute(
                        text("insert into actividad (id, org_id, obra_id, concepto_id, cant_base, cant_programada, precio_unitario) values (:a, :o, :ob, :c, 100, 100, 10)"),
                        {"a": ids[f"{k}{sub}_a"], "o": org, "ob": obra, "c": ids[f"{k}{sub}"]},
                    )
    finally:
        await motor.dispose()
    return {**base, **ids}


async def _autorizar_tipo(c: httpx.AsyncClient, clave: str, concepto: str, subcontrato: str) -> dict[str, Any]:
    """Lo que hace Control de obra al autorizar: el tipo toma su concepto por pieza y su matriz de subcontrato."""
    v = await _version(c, clave)
    r = await c.patch(f"{API}/vanos-version/{v['id']}", json={"concepto_id": concepto, "concepto_subcontrato_id": subcontrato})
    assert r.status_code == 200, r.text
    return dict(r.json())


async def _calibrar(c: httpx.AsyncClient, plano: str) -> None:
    assert (await c.put(f"{API}/planos/{plano}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200  # 1 m por unidad


# ── El juego inicial de conceptos ────────────────────────────────────────────────────────────────────────


async def test_el_juego_inicial_se_propone_por_la_bandeja_sin_inventar_claves_y_es_idempotente(escenario: Escenario, control: httpx.AsyncClient, base: dict[str, str]) -> None:
    r = await control.post(f"{API}/vanos-version/proponer-conceptos")
    assert r.status_code == 201, r.text
    j = r.json()
    assert {"NUEVO-V-01", "NUEVO-V-02", "NUEVO-V-03", "NUEVO-VT-01", "NUEVO-VT-02", "NUEVO-CA-01", "NUEVO-CA-02", "NUEVO-CB-01", "NUEVO-CB-02", "NUEVO-D-01", "NUEVO-D-02"} == set(j["piezas"])
    assert set(j["subcontratos"]) == {"NUEVO-SUB-VENTANA", "NUEVO-SUB-VENTANAL", "NUEVO-SUB-CAN-ACCESO", "NUEVO-SUB-CAN-BANO", "NUEVO-SUB-DOMO"}
    assert j["nuevas"] == 16
    pendientes = {p["concepto_clave"]: p for p in (await control.get(f"{API}/propuestas-de-estructura/pendientes")).json() if p["clase"] == "concepto_nuevo"}
    assert {"NUEVO-VT-01", "NUEVO-SUB-DOMO"} <= set(pendientes)
    # Cada tipo apunta a su propuesta (la pieza y la matriz de su tipo de pieza); las puertas no se proponen.
    vt = await _version(control, "VT-02")
    assert vt["propuesta_clave"] == "NUEVO-VT-02" and vt["propuesta_subcontrato_clave"] == "NUEVO-SUB-VENTANAL" and vt["concepto_clave"] is None
    assert (await _version(control, "P-01"))["propuesta_clave"] is None
    # La descripción lleva las medidas del tipo (un concepto por tipo y medida).
    assert "3.00 × 1.50" in pendientes["NUEVO-VT-02"]["descripcion"]
    # Idempotente: otra vez no deja nada nuevo.
    otra = (await control.post(f"{API}/vanos-version/proponer-conceptos")).json()
    assert otra["nuevas"] == 0 and otra["piezas"] == [] and otra["subcontratos"] == []


# ── Ventana y ventanal sobre un tramo ────────────────────────────────────────────────────────────────────


async def test_la_ventana_cuenta_una_pieza_y_sus_metros_cuadrados_en_la_matriz_de_subcontrato(escenario: Escenario, control: httpx.AsyncClient, pago: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _reglas(control, plano)
    t = (await _tramo(control, plano, escenario, (0, 0), (10, 0)))["trazo_id"]
    await _autorizar_tipo(control, "V-01", pago["vent"], pago["vent_sub"])
    await _autorizar_tipo(control, "VT-01", pago["ventanal"], pago["ventanal_sub"])

    r = await _vano(control, t, clave="V-01", tipo="ventana", ancho_m="1.2", alto_m="1.2", antepecho_m="0.9", posicion_m="2")
    assert r.status_code == 201, r.text
    ventana = r.json()["vano_id"]
    assert await _medido(control, escenario, pago["vent_a"]) == pytest.approx(1)
    assert await _medido(control, escenario, pago["vent_sub_a"]) == pytest.approx(1.44)  # 1.2 × 1.2 m²
    lista = (await control.get(f"{API}/trazos/{t}/vanos")).json()
    assert lista[0]["subcontrato"]["clave"] == "PAGO-VENT_SUB" and lista[0]["subcontrato"]["unidad"] == "m2"

    # Dos piezas idénticas: 2 piezas y 2.88 m².
    assert (await control.patch(f"{API}/vanos/{ventana}/piezas", json={"piezas": 2})).status_code in (200, 204)
    assert await _medido(control, escenario, pago["vent_a"]) == pytest.approx(2)
    assert await _medido(control, escenario, pago["vent_sub_a"]) == pytest.approx(2.88)

    # El ventanal es un vano grande con su propio tipo y su propia matriz; el sumado es por tipo.
    assert (await _vano(control, t, clave="VT-01", tipo="ventanal", ancho_m="2.4", alto_m="1.5", antepecho_m="0.9", posicion_m="6")).status_code == 201
    assert await _medido(control, escenario, pago["ventanal_a"]) == pytest.approx(1)
    assert await _medido(control, escenario, pago["ventanal_sub_a"]) == pytest.approx(3.6)
    assert await _medido(control, escenario, pago["vent_sub_a"]) == pytest.approx(2.88)

    # Quitar la ventana devuelve lo suyo; el ventanal sigue.
    assert (await control.delete(f"{API}/vanos/{ventana}")).status_code == 200
    assert await _medido(control, escenario, pago["vent_a"]) in (None, 0)
    assert await _medido(control, escenario, pago["vent_sub_a"]) in (None, 0)
    assert await _medido(control, escenario, pago["ventanal_sub_a"]) == pytest.approx(3.6)


async def test_cambiar_las_medidas_de_una_pieza_cambia_su_tipo_y_sus_metros_cuadrados(escenario: Escenario, control: httpx.AsyncClient, pago: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _reglas(control, plano)
    t = (await _tramo(control, plano, escenario, (0, 0), (10, 0)))["trazo_id"]
    await _autorizar_tipo(control, "V-01", pago["vent"], pago["vent_sub"])
    vano = (await _vano(control, t, clave="V-01", tipo="ventana", ancho_m="1.2", alto_m="1.2", antepecho_m="0.9", posicion_m="3")).json()["vano_id"]
    r = await control.patch(f"{API}/vanos/{vano}/medidas", json={"alto_m": "1.5"})
    assert r.status_code == 200, r.text
    assert r.json()["version_nueva"] is True
    nuevo = (await control.get(f"{API}/trazos/{t}/vanos")).json()[0]
    assert float(nuevo["alto_m"]) == 1.5 and nuevo["clave"] not in ("V-01", "V-02", "V-03")
    # El tipo nuevo nace con el concepto y la matriz del que la pieza deja: la pieza cuenta lo mismo, con sus m² nuevos (1.2 × 1.5).
    assert await _medido(control, escenario, pago["vent_a"]) == pytest.approx(1)
    assert await _medido(control, escenario, pago["vent_sub_a"]) == pytest.approx(1.8)
    # Un cancel sin alto válido se rechaza.
    assert (await control.patch(f"{API}/vanos/{vano}/medidas", json={"alto_m": "0"})).status_code == 422


# ── Cancel de acceso ─────────────────────────────────────────────────────────────────────────────────────


async def test_el_cancel_de_acceso_nace_de_piso_a_la_cadena_intermedia_y_su_alto_se_edita(escenario: Escenario, control: httpx.AsyncClient, pago: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _reglas(control, plano)
    t = (await _tramo(control, plano, escenario, (0, 0), (10, 0)))["trazo_id"]
    await _autorizar_tipo(control, "CA-02", pago["acceso"], pago["acceso_sub"])
    # Sin alto: toma 2.30 m (la cadena intermedia por defecto); no lleva antepecho.
    r = await _vano(control, t, clave="CA-02", tipo="cancel_acceso", ancho_m="2.4", posicion_m="5")
    assert r.status_code == 201, r.text
    v = (await control.get(f"{API}/trazos/{t}/vanos")).json()[0]
    assert float(v["alto_m"]) == 2.3 and float(v["antepecho_m"]) == 0 and v["llega_al_piso"] is True and v["clave"] == "CA-02"
    assert await _medido(control, escenario, pago["acceso_a"]) == pytest.approx(1)
    assert await _medido(control, escenario, pago["acceso_sub_a"]) == pytest.approx(5.52)  # 2.4 × 2.3
    # Con antepecho no es un cancel de acceso.
    assert (await _vano(control, t, clave="CA-01", tipo="cancel_acceso", ancho_m="1.8", antepecho_m="0.5", posicion_m="8")).status_code == 422
    # Editar el alto de ESA pieza (2.10) cambia su tipo y sus m².
    assert (await control.patch(f"{API}/vanos/{v['id']}/medidas", json={"alto_m": "2.1"})).status_code == 200
    assert await _medido(control, escenario, pago["acceso_sub_a"]) == pytest.approx(5.04)


# ── Cancel de baño ───────────────────────────────────────────────────────────────────────────────────────


async def _bano(c: httpx.AsyncClient, escenario: Escenario, nombre: str = "Baño 1", tipo: str = "bano") -> dict[str, Any]:
    r = await c.post(f"{API}/obras/{escenario.obra_id}/espacios", json={"nombre": nombre, "tipo": tipo})
    assert r.status_code == 201, r.text
    return dict(r.json())


async def test_el_cancel_de_bano_solo_vive_en_un_bano_y_cuenta_su_pieza_y_sus_metros_cuadrados(escenario: Escenario, control: httpx.AsyncClient, pago: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _calibrar(control, plano)
    bano, cocina = await _bano(control, escenario), await _bano(control, escenario, "Cocina", "cocina")
    await _autorizar_tipo(control, "CB-02", pago["bano"], pago["bano_sub"])
    linea = {"desde": {"x": 1, "y": 1}, "hasta": {"x": 2, "y": 1}}  # 1.00 m de ancho

    # En una cocina no.
    r = await control.post(f"{API}/planos/{plano}/canceles-de-bano", json={"espacio_id": cocina["id"], **linea})
    assert r.status_code == 422 and "espacio de tipo baño" in r.text, r.text
    # Más de 3 m no es un cancel de regadera.
    r = await control.post(f"{API}/planos/{plano}/canceles-de-bano", json={"espacio_id": bano["id"], "desde": {"x": 0, "y": 0}, "hasta": {"x": 3.5, "y": 0}})
    assert r.status_code == 422, r.text

    r = await control.post(f"{API}/planos/{plano}/canceles-de-bano", json={"espacio_id": bano["id"], **linea})
    assert r.status_code == 201, r.text
    c = r.json()
    # El ancho es el largo de la línea por la escala; el alto, el del tipo más cercano (1.00 × 1.90 es CB-02).
    assert float(c["ancho_m"]) == 1.0 and float(c["alto_m"]) == 1.9 and c["clave"] == "CB-02"
    assert float(c["area_m2"]) == pytest.approx(1.9)
    assert await _medido(control, escenario, pago["bano_a"]) == pytest.approx(1)
    assert await _medido(control, escenario, pago["bano_sub_a"]) == pytest.approx(1.9)
    assert [x["id"] for x in (await control.get(f"{API}/espacios/{bano['id']}/canceles-de-bano")).json()] == [c["id"]]

    # No descuenta muro: ninguna de las actividades del muro cambia (la del escenario sigue sin cantidad).
    assert await _medido(control, escenario, str(escenario.actividad_id)) in (None, 0)

    # Cambiar su alto cambia sus m² y su tipo.
    r = await control.patch(f"{API}/canceles-de-bano/{c['id']}", json={"alto_m": "2.0"})
    assert r.status_code == 200, r.text
    assert float(r.json()["alto_m"]) == 2.0 and r.json()["clave"] not in ("CB-01", "CB-02")
    assert await _medido(control, escenario, pago["bano_sub_a"]) == pytest.approx(2.0)

    assert (await control.delete(f"{API}/canceles-de-bano/{c['id']}")).status_code == 204
    assert await _medido(control, escenario, pago["bano_a"]) in (None, 0)
    assert await _medido(control, escenario, pago["bano_sub_a"]) in (None, 0)
    assert (await control.delete(f"{API}/canceles-de-bano/{c['id']}")).status_code == 404


async def test_sin_escala_el_cancel_de_bano_se_rechaza(escenario: Escenario, control: httpx.AsyncClient, pago: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await quitar_escala(plano)
    bano = await _bano(control, escenario)
    r = await control.post(f"{API}/planos/{plano}/canceles-de-bano", json={"espacio_id": bano["id"], "desde": {"x": 0, "y": 0}, "hasta": {"x": 1, "y": 0}})
    assert r.status_code == 422 and "escala" in r.text, r.text


# ── Domo ─────────────────────────────────────────────────────────────────────────────────────────────────


async def _losa(c: httpx.AsyncClient, plano: str, uso: str) -> dict[str, Any]:
    z = await c.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": f"Losa {uso}", "altura_libre_m": "2.5", "espesor_m": "0.12", "uso_de_losa": uso})
    assert z.status_code == 201, z.text
    trazo = (await c.post(f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))", "enlaces": []})).json()["trazo_id"]
    assert (await c.put(f"{API}/trazos/{trazo}/losa", json={"zona_id": z.json()["id"]})).status_code == 200
    return {**z.json(), "poligono": trazo}


async def _area_efectiva(trazo: str) -> float:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            return float((await c.execute(text("select ST_Area(app.geometria_efectiva(t.id, t.geometria)) from trazo t where t.id = :t"), {"t": trazo})).scalar_one())
    finally:
        await motor.dispose()


async def _huecos_de_domo(domo: str) -> int:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            return int((await c.execute(text("select count(*) from trazo where domo_id = :d"), {"d": domo})).scalar_one())
    finally:
        await motor.dispose()


async def test_el_domo_deja_su_hueco_en_la_losa_de_la_azotea_y_cuenta_su_pieza_y_sus_metros_cuadrados(escenario: Escenario, control: httpx.AsyncClient, pago: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    nivel_de_obra = await nivel_de_la_hoja(plano, tipo="azotea", cota_piso_m="2.5")
    await _calibrar(control, plano)
    losa = await _losa(control, plano, "azotea")
    # Las actividades de la azotea (el árbol de la obra las cuelga de su nivel): lo que mide el domo se escribe en ellas.
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("update actividad set nivel_id = (select nivel_id from nivel_de_obra where id = :n) where id in (:a, :b)"),
                {"n": nivel_de_obra, "a": pago["domo_a"], "b": pago["domo_sub_a"]},
            )
    finally:
        await motor.dispose()
    await _autorizar_tipo(control, "D-01", pago["domo"], pago["domo_sub"])
    assert await _area_efectiva(losa["poligono"]) == pytest.approx(100)

    r = await control.post(f"{API}/planos/{plano}/domos", json={"x": 5, "y": 5})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["clave"] == "D-01" and float(d["area_m2"]) == pytest.approx(0.81) and d["losa_trazo_id"] == losa["poligono"]
    # Su hueco sale de la losa por el mecanismo de huecos de siempre: la losa se mide sobre el área real.
    assert await _huecos_de_domo(d["id"]) == 1
    assert await _area_efectiva(losa["poligono"]) == pytest.approx(100 - 0.81)
    assert await _medido(control, escenario, pago["domo_a"]) == pytest.approx(1)
    assert await _medido(control, escenario, pago["domo_sub_a"]) == pytest.approx(0.81)

    # Mover y girar lo rehace; cambiar su medida cambia su tipo, su hueco y sus m².
    r = await control.patch(f"{API}/domos/{d['id']}", json={"x": 3, "y": 3, "ancho_m": "1.2", "largo_m": "1.2"})
    assert r.status_code == 200, r.text
    assert r.json()["clave"] == "D-02" and await _huecos_de_domo(d["id"]) == 1
    assert await _area_efectiva(losa["poligono"]) == pytest.approx(100 - 1.44)
    # El tipo D-02 (1.20 × 1.20) es OTRO concepto por pieza: mientras no se autorice, la pieza no cuenta; con el concepto del tipo, cuenta sus 1.44 m².
    assert await _medido(control, escenario, pago["domo_a"]) in (None, 0) and await _medido(control, escenario, pago["domo_sub_a"]) in (None, 0)
    await _autorizar_tipo(control, "D-02", pago["domo"], pago["domo_sub"])
    assert await _medido(control, escenario, pago["domo_a"]) == pytest.approx(1)
    assert await _medido(control, escenario, pago["domo_sub_a"]) == pytest.approx(1.44)
    assert [x["id"] for x in (await control.get(f"{API}/planos/{plano}/domos")).json()] == [d["id"]]

    # Quitar el domo devuelve la losa entera y sus cantidades.
    assert (await control.delete(f"{API}/domos/{d['id']}")).status_code == 204
    assert await _huecos_de_domo(d["id"]) == 0
    assert await _area_efectiva(losa["poligono"]) == pytest.approx(100)
    assert await _medido(control, escenario, pago["domo_a"]) in (None, 0)


async def test_el_domo_no_va_sobre_un_vacio_ni_sobre_la_losa_de_cimentacion_ni_sin_escala(escenario: Escenario, control: httpx.AsyncClient, pago: dict[str, str]) -> None:
    cim = await _plano(control, escenario)
    await nivel_de_la_hoja(cim, tipo="cimentacion", cota_piso_m="-0.25")
    await _calibrar(control, cim)
    await _losa(control, cim, "cimentacion")
    r = await control.post(f"{API}/planos/{cim}/domos", json={"x": 5, "y": 5})
    assert r.status_code == 422 and "entrepiso" in r.text, r.text
    # Fuera de toda losa.
    r = await control.post(f"{API}/planos/{cim}/domos", json={"x": 50, "y": 50})
    assert r.status_code == 422, r.text
    # Sin escala no se sabe el área del hueco.
    otra = await _plano(control, escenario)
    await nivel_de_la_hoja(otra, tipo="azotea", cota_piso_m="2.5")
    await _calibrar(control, otra)
    await _losa(control, otra, "azotea")
    await quitar_escala(otra)
    r = await control.post(f"{API}/planos/{otra}/domos", json={"x": 5, "y": 5})
    assert r.status_code == 422 and "escala" in r.text, r.text


async def test_un_domo_en_un_entrepiso_tambien_vale_y_otra_organizacion_no_lo_ve(
    escenario: Escenario, control: httpx.AsyncClient, pago: dict[str, str], contexto_ajeno: Any
) -> None:
    from tests.integracion.test_vanos_sobre_tramo_endtoend import _cliente

    plano = await _plano(control, escenario)
    await nivel_de_la_hoja(plano, tipo="planta", cota_piso_m="2.5")
    await _calibrar(control, plano)
    await _losa(control, plano, "entrepiso")
    r = await control.post(f"{API}/planos/{plano}/domos", json={"x": 5, "y": 5})
    assert r.status_code == 201, r.text
    async with _cliente(contexto_ajeno) as ajeno:
        assert (await ajeno.get(f"{API}/planos/{plano}/domos")).status_code == 404
        assert (await ajeno.patch(f"{API}/domos/{r.json()['id']}", json={"x": 1, "y": 1})).status_code == 404
        assert (await ajeno.delete(f"{API}/domos/{r.json()['id']}")).status_code == 404
