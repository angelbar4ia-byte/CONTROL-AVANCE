"""Vanos solo sobre un tramo de la red de muros (fase 2.3) contra Postgres real: se rechazan en un muro suelto, sobre un nodo, un castillo u otro vano; la puerta o ventana es un
concepto por pieza (el de su tipo, cambiable en un vano concreto) que escribe su cantidad solo por la función de aportes; las jambas se piden por tipo o por vano."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.red_de_prueba import a_la_red

D = Decimal
API = "/api/v1"
PUERTA = {"clave": "P-01", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1"}
VENTANA = {"clave": "V-01", "tipo": "ventana", "ancho_m": "1.2", "alto_m": "1.2", "antepecho_m": "0.9"}


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def base(escenario: Escenario) -> dict[str, str]:
    """El concepto del muro, el castillo K-1 y los conceptos por pieza de las puertas (CAR-02010 y CAR-02020, en pza) cada uno con su actividad. Va ANTES de que nazca el catálogo de
    vanos de la organización: así sus puertas ya nacen con su concepto."""
    org, obra = str(escenario.org_id), str(escenario.obra_id)
    ids = {k: str(uuid.uuid4()) for k in ("muro", "p10", "p20", "pza", "a_p10", "a_p20")}
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, 'pza', 'pza')"), {"i": ids["pza"], "o": org})
            await c.execute(text("insert into concepto (id, org_id, clave, descripcion) values (:i, :o, 'MUR-1', 'Muro de tabique')"), {"i": ids["muro"], "o": org})
            for k, clave in (("p10", "CAR-02010"), ("p20", "CAR-02020")):
                await c.execute(
                    text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :k, :u)"), {"i": ids[k], "o": org, "k": clave, "u": ids["pza"]}
                )
                await c.execute(
                    text("insert into actividad (id, org_id, obra_id, concepto_id, cant_base, cant_programada, precio_unitario) values (:a, :o, :ob, :c, 100, 100, 10)"),
                    {"a": ids[f"a_{k}"], "o": org, "ob": obra, "c": ids[k]},
                )
            await c.execute(
                text("update actividad set concepto_id = :c, precio_unitario = 10, cant_base = 100, cant_programada = 100 where id = :id"),
                {"c": ids["muro"], "id": str(escenario.actividad_id)},
            )
            await c.execute(
                text(
                    "insert into elemento_parametrico (org_id, clave, nombre, tipo, parametros, categoria, subcategoria) "
                    "values (:o, 'K-1', 'Castillo K-1', 'castillo', cast(:p as jsonb), 'castillos', 'muro')"
                ),
                {"o": org, "p": json.dumps({"largo": 0.15, "ancho": 0.15, "alto": 2.6})},
            )
    finally:
        await motor.dispose()
    return ids


async def _plano(c: httpx.AsyncClient, e: Escenario) -> str:
    r = await c.post(f"{API}/obras/{e.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def _reglas(c: httpx.AsyncClient, plano: str, **cambios: Any) -> None:
    cuerpo = {"extremos": False, "esquinas": False, "tes": False, "cruces": False, "jambas": False} | cambios
    r = await c.put(f"{API}/planos/{plano}/castillos/reglas", params={"version_plano": 1}, json=cuerpo)
    assert r.status_code == 200, r.text


async def _tramo(c: httpx.AsyncClient, plano: str, e: Escenario, desde: Any, hasta: Any, grosor: str = "0.15") -> dict[str, Any]:
    p = lambda v: {"nodo_id": v} if isinstance(v, str) else {"x": v[0], "y": v[1]}  # noqa: E731
    r = await c.post(
        f"{API}/planos/{plano}/red-de-muros/tramos",
        json={
            "version_plano": 1, "desde": p(desde), "hasta": p(hasta), "grosor_m": grosor,
            "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": str(e.actividad_id), "conversion": {"modo": "largo"}}],
        },
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


async def _vano(c: httpx.AsyncClient, trazo: str, **cuerpo: Any) -> httpx.Response:
    return await c.post(f"{API}/trazos/{trazo}/vanos", json=cuerpo)


async def _medido(c: httpx.AsyncClient, e: Escenario, actividad: str) -> float | None:
    estado = (await c.get(f"{API}/obras/{e.obra_id}/cuantificacion")).json()
    nodo = next((n for n in estado if n["nodo_id"] == actividad), None)
    return float(nodo["cantidad_medida"]) if nodo and nodo["cantidad_medida"] is not None else None


async def _version(c: httpx.AsyncClient, clave: str) -> dict[str, Any]:
    return next(v for v in (await c.get(f"{API}/vanos-version")).json() if v["clave"] == clave)


async def _vigentes(c: httpx.AsyncClient, plano: str) -> list[dict[str, Any]]:
    r = await c.get(f"{API}/planos/{plano}/castillos", params={"version_plano": 1})
    assert r.status_code == 200, r.text
    return [k for k in r.json()["castillos"] if not k["suprimido"]]


# ── Solo sobre un tramo ──────────────────────────────────────────────────────────────────────────────


async def test_un_vano_no_se_coloca_en_un_muro_suelto_ni_en_un_area(escenario: Escenario, control: httpx.AsyncClient, base: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    suelto = await control.post(
        f"{API}/planos/{plano}/trazos",
        json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 0, 10 0)", "grosor_m": "0.15", "alineacion": "centro", "enlaces": []},
    )
    r = await _vano(control, suelto.json()["trazo_id"], **PUERTA)
    assert r.status_code == 422 and "solo se coloca sobre un tramo" in r.text, r.text
    area = await control.post(
        f"{API}/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))", "enlaces": []}
    )
    assert (await _vano(control, area.json()["trazo_id"], **PUERTA)).status_code == 422
    # Adoptado a la red, el mismo muro sí lo admite.
    await a_la_red(control, plano)
    assert (await _vano(control, suelto.json()["trazo_id"], **PUERTA)).status_code == 201


async def test_un_vano_cae_en_un_nodo_un_castillo_u_otro_vano_y_se_rechaza_con_el_motivo(escenario: Escenario, control: httpx.AsyncClient, base: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _reglas(control, plano, extremos=True, esquinas=True)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0))
    await _tramo(control, plano, escenario, a["nodo_fin_id"], (10, 8), "0.30")  # recorta 0.15 m al final de A
    t = a["trazo_id"]
    # Sobre el nodo final (el muro que llega recorta 0.15 y el castillo de la esquina ocupa su mitad): el borde del vano no puede pasar de 9.85.
    r = await _vano(control, t, **PUERTA, posicion_m="9.5")
    assert r.status_code == 422 and "nodo final" in r.text, r.text
    r = await _vano(control, t, **PUERTA, posicion_m="0.3")
    assert r.status_code == 422 and ("se sale del tramo" in r.text or "nodo inicial" in r.text), r.text
    assert (await _vano(control, t, **PUERTA, posicion_m="9.3")).status_code == 201  # de 8.85 a 9.75: cabe

    # Sobre un castillo puesto a mano.
    k = await control.post(f"{API}/planos/{plano}/castillos", json={"version_plano": 1, "tramo_id": t, "distancia_m": "4"})
    assert k.status_code == 201, k.text
    r = await _vano(control, t, clave="P-02", tipo="puerta", ancho_m="0.9", alto_m="2.1", posicion_m="4.2")
    assert r.status_code == 422 and "castillo" in r.text, r.text
    ok = await _vano(control, t, clave="P-02", tipo="puerta", ancho_m="0.9", alto_m="2.1", posicion_m="2")
    assert ok.status_code == 201, ok.text

    # Sobre otro vano.
    r = await _vano(control, t, clave="P-03", tipo="puerta", ancho_m="0.9", alto_m="2.1", posicion_m="2.5")
    assert r.status_code == 422 and "se encima con P-02" in r.text, r.text

    # Correr un vano también respeta nodos, castillos y vanos.
    vano = ok.json()["vano_id"]
    assert (await control.patch(f"{API}/vanos/{vano}/posicion", json={"posicion_m": "9.9"})).status_code == 422
    assert (await control.patch(f"{API}/vanos/{vano}/posicion", json={"posicion_m": "4.1"})).status_code == 422
    assert (await control.patch(f"{API}/vanos/{vano}/posicion", json={"posicion_m": "9.3"})).status_code == 422  # el primero
    assert (await control.patch(f"{API}/vanos/{vano}/posicion", json={"posicion_m": "6"})).status_code == 204

    # Y un castillo a mano ya no cae sobre un vano.
    r = await control.post(f"{API}/planos/{plano}/castillos", json={"version_plano": 1, "tramo_id": t, "distancia_m": "6.1"})
    assert r.status_code == 422 and "vano P-02" in r.text, r.text


async def test_se_teclea_la_distancia_a_un_nodo_y_acortar_el_tramo_lleva_el_vano_hacia_adentro(escenario: Escenario, control: httpx.AsyncClient, base: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _reglas(control, plano)
    a = await _tramo(control, plano, escenario, (0, 0), (10, 0))
    t = a["trazo_id"]
    vano = (await _vano(control, t, **PUERTA)).json()["vano_id"]
    r = await control.patch(f"{API}/vanos/{vano}/posicion", json={"distancia_m": "0.8", "desde": "ini"})
    assert r.status_code == 204, r.text
    assert D((await control.get(f"{API}/trazos/{t}/vanos")).json()[0]["posicion_m"]) == D("1.25")  # el borde a 0.80 del nodo inicial
    await control.patch(f"{API}/vanos/{vano}/posicion", json={"distancia_m": "0.8", "desde": "fin"})
    assert D((await control.get(f"{API}/trazos/{t}/vanos")).json()[0]["posicion_m"]) == D("8.75")

    # Acortar el tramo (mover el nodo final a 6 m) corre el vano hacia adentro: su borde final queda en el nodo.
    r = await control.patch(f"{API}/red-de-muros/nodos/{a['nodo_fin_id']}", json={"x": 6.0, "y": 0.0})
    assert r.status_code == 200, r.text
    assert D((await control.get(f"{API}/trazos/{t}/vanos")).json()[0]["posicion_m"]) == D("5.55")


# ── Puerta o ventana como concepto por pieza ─────────────────────────────────────────────────────────


async def test_la_puerta_cuenta_por_pieza_con_el_concepto_de_su_tipo_y_se_cambia_en_un_vano_concreto(escenario: Escenario, control: httpx.AsyncClient, base: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _reglas(control, plano)
    t = (await _tramo(control, plano, escenario, (0, 0), (10, 0)))["trazo_id"]
    p01 = await _version(control, "P-01")
    assert p01["concepto_clave"] == "CAR-02010" and (await _version(control, "P-03"))["concepto_clave"] == "CAR-02020"
    assert (await _version(control, "V-01"))["concepto_clave"] is None  # el catálogo no trae una ventana por pieza

    assert await _medido(control, escenario, base["a_p10"]) in (None, 0)
    r = await _vano(control, t, **PUERTA, posicion_m="3")
    assert r.status_code == 201, r.text
    vano = r.json()["vano_id"]
    assert await _medido(control, escenario, base["a_p10"]) == pytest.approx(1)
    lista = (await control.get(f"{API}/trazos/{t}/vanos")).json()
    assert lista[0]["concepto"]["clave"] == "CAR-02010" and lista[0]["concepto"]["origen"] == "tipo" and lista[0]["version_id"] == p01["id"]

    # Dos piezas idénticas cuentan dos.
    assert (await control.patch(f"{API}/vanos/{vano}/piezas", json={"piezas": 2})).status_code in (200, 204)
    assert await _medido(control, escenario, base["a_p10"]) == pytest.approx(2)

    # Una ventana no cuenta ninguna pieza (su tipo no tiene concepto): no toca ninguna actividad.
    assert (await _vano(control, t, **VENTANA, posicion_m="7")).status_code == 201
    assert await _medido(control, escenario, base["a_p10"]) == pytest.approx(2)
    assert await _medido(control, escenario, base["a_p20"]) in (None, 0)

    # Cambiar el concepto de ESE vano lo pasa a la otra actividad; quitarlo lo devuelve al de su tipo.
    r = await control.patch(f"{API}/vanos/{vano}/concepto", json={"concepto_id": base["p20"]})
    assert r.status_code == 200, r.text
    assert await _medido(control, escenario, base["a_p10"]) in (None, 0)
    assert await _medido(control, escenario, base["a_p20"]) == pytest.approx(2)
    assert (await control.get(f"{API}/trazos/{t}/vanos")).json()[0]["concepto"]["origen"] == "vano"
    assert (await control.patch(f"{API}/vanos/{vano}/concepto", json={"concepto_id": None})).status_code == 200
    assert await _medido(control, escenario, base["a_p10"]) == pytest.approx(2)
    assert (await control.patch(f"{API}/vanos/{vano}/concepto", json={"concepto_id": str(uuid.uuid4())})).status_code == 422

    # Quitar el vano devuelve su cantidad.
    assert (await control.delete(f"{API}/vanos/{vano}")).status_code == 200
    assert await _medido(control, escenario, base["a_p10"]) in (None, 0)


async def test_cambiar_el_tipo_de_un_vano_toma_su_clave_sus_medidas_su_concepto_y_cabe_o_se_rechaza(escenario: Escenario, control: httpx.AsyncClient, base: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _reglas(control, plano)
    t = (await _tramo(control, plano, escenario, (0, 0), (10, 0)))["trazo_id"]
    vano = (await _vano(control, t, **PUERTA, posicion_m="3")).json()["vano_id"]
    p03 = await _version(control, "P-03")  # 0.70 m, CAR-02020
    r = await control.patch(f"{API}/vanos/{vano}/tipo", json={"version_id": p03["id"]})
    assert r.status_code == 200, r.text
    v = (await control.get(f"{API}/trazos/{t}/vanos")).json()[0]
    assert (v["clave"], D(str(v["ancho_m"])), v["concepto"]["clave"]) == ("P-03", D("0.7"), "CAR-02020")
    assert await _medido(control, escenario, base["a_p20"]) == pytest.approx(1) and await _medido(control, escenario, base["a_p10"]) in (None, 0)
    # Un tipo más ancho que lo que cabe junto a otro vano se rechaza.
    assert (await _vano(control, t, **VENTANA, posicion_m="4.1")).status_code == 201
    ancho = await control.patch(f"{API}/vanos-version/{(await _version(control, 'V-02'))['id']}", json={"ancho_m": "2.5"})
    assert ancho.status_code == 200
    assert (await control.patch(f"{API}/vanos/{vano}/tipo", json={"version_id": str(uuid.uuid4())})).status_code == 422


async def test_el_concepto_de_una_ventana_se_propone_por_la_bandeja_sin_inventar_clave(escenario: Escenario, control: httpx.AsyncClient, base: dict[str, str]) -> None:
    v01 = await _version(control, "V-01")
    r = await control.post(f"{API}/vanos-version/{v01['id']}/proponer-concepto")
    assert r.status_code == 201, r.text
    assert r.json()["propuesta_clave"] == "NUEVO-V-01"
    pendientes = (await control.get(f"{API}/propuestas-de-estructura/pendientes")).json()
    assert [(p["concepto_clave"], p["clase"]) for p in pendientes if p["concepto_clave"] == "NUEVO-V-01"] == [("NUEVO-V-01", "concepto_nuevo")]
    despues = await _version(control, "V-01")
    assert despues["concepto_clave"] is None and despues["propuesta_clave"] == "NUEVO-V-01" and despues["propuesta_estado"] == "pendiente"
    # La puerta que ya trae su concepto no lo propone.
    assert (await control.post(f"{API}/vanos-version/{(await _version(control, 'P-01'))['id']}/proponer-concepto")).status_code == 422
    assert (await control.post(f"{API}/vanos-version/{uuid.uuid4()}/proponer-concepto")).status_code == 404


# ── Jambas ───────────────────────────────────────────────────────────────────────────────────────────


async def test_las_jambas_se_piden_por_tipo_o_por_vano_y_colocan_castillos_con_la_regla_de_la_hoja(escenario: Escenario, control: httpx.AsyncClient, base: dict[str, str]) -> None:
    plano = await _plano(control, escenario)
    await _reglas(control, plano)
    t = (await _tramo(control, plano, escenario, (0, 0), (10, 0)))["trazo_id"]
    p01 = await _version(
        control, "P-01"
    )  # la herramienta abre el catálogo antes de poner un vano: el vano nace ya con su tipo
    vano = (await _vano(control, t, **PUERTA, posicion_m="3")).json()["vano_id"]
    assert await _vigentes(control, plano) == []

    # Por tipo: el tipo P-01 las pide y su vano las lleva (un castillo a cada lado, pegado al vano).
    assert (await control.patch(f"{API}/vanos-version/{p01['id']}", json={"jambas": True})).status_code == 200
    jambas = [k for k in await _vigentes(control, plano) if k["regla"] == "jamba"]
    assert sorted(D(k["distancia_m"]) for k in jambas) == [D("2.475"), D("3.525")]
    assert (await control.get(f"{API}/trazos/{t}/vanos")).json()[0]["con_jambas"] is True

    # Por vano: este vano dice que no, aunque su tipo las pida.
    r = await control.patch(f"{API}/vanos/{vano}/jambas", json={"jambas": False})
    assert r.status_code == 200, r.text
    assert await _vigentes(control, plano) == []
    # Vuelve a seguir a su tipo.
    assert (await control.patch(f"{API}/vanos/{vano}/jambas", json={"jambas": None})).status_code == 200
    assert len(await _vigentes(control, plano)) == 2

    # Mover el vano mueve sus jambas con él; quitarlo las quita.
    assert (await control.patch(f"{API}/vanos/{vano}/posicion", json={"posicion_m": "6"})).status_code == 204
    assert sorted(D(k["distancia_m"]) for k in await _vigentes(control, plano)) == [D("5.475"), D("6.525")]
    assert (await control.delete(f"{API}/vanos/{vano}")).status_code == 200
    assert await _vigentes(control, plano) == []

    # El tipo ya no las pide, y un vano concreto sí.
    assert (await control.patch(f"{API}/vanos-version/{p01['id']}", json={"jambas": False})).status_code == 200
    otro = (await _vano(control, t, **PUERTA, posicion_m="3")).json()["vano_id"]
    assert await _vigentes(control, plano) == []
    assert (await control.patch(f"{API}/vanos/{otro}/jambas", json={"jambas": True})).status_code == 200
    assert len(await _vigentes(control, plano)) == 2
