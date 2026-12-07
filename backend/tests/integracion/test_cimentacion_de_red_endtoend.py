"""Cimentación como red por nodos (fase 2.5) contra Postgres real: copiar la red de planta baja, tipos con su concepto, ediciones por separado, la altura del nivel 0 y RLS."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, nivel_de_la_hoja

API = "/api/v1"
G = "0.15"


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture
async def ajeno(contexto_ajeno: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_ajeno) as c:
        yield c


async def _hoja(c: httpx.AsyncClient, escenario: Escenario, nombre: str, **nivel: Any) -> str:
    plano = (await c.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": nombre, "archivo_url": f"e2e/{nombre}.pdf"})).json()["id"]
    if nivel:
        await nivel_de_la_hoja(plano, **nivel)
    return str(plano)


async def _tramo(c: httpx.AsyncClient, plano: str, desde: Any, hasta: Any, grosor: str = G) -> dict[str, Any]:
    def punto(p: Any) -> dict[str, Any]:
        return {"nodo_id": p} if isinstance(p, str) else {"x": p[0], "y": p[1]}

    r = await c.post(f"{API}/planos/{plano}/red-de-muros/tramos", json={"version_plano": 1, "desde": punto(desde), "hasta": punto(hasta), "grosor_m": grosor})
    assert r.status_code == 201, r.text
    return r.json()


async def _planta_baja(c: httpx.AsyncClient, escenario: Escenario) -> tuple[str, dict[str, Any]]:
    """Una L con una T: tres tramos que comparten nodos (la esquina y el cruce con el tercero)."""
    pb = await _hoja(c, escenario, "PB", tipo="planta", cota_piso_m="0")
    a = await _tramo(c, pb, (0, 0), (6, 0))
    b = await _tramo(c, pb, a["nodo_fin_id"], (6, 4))
    t = await _tramo(c, pb, (3, 0), (3, 4))  # engancha en (3, 0)? no: cae sobre el tramo A sin nodo; queda libre
    return pb, {"a": a, "b": b, "t": t}


async def test_copiar_la_red_de_planta_baja_a_la_cimentacion_y_editar_cada_red_por_separado(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, _ = await _planta_baja(control, escenario)
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    antes = (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()
    r = await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    assert r.status_code == 201, r.text
    assert r.json()["nodos"] == len(antes["nodos"]) and len(r.json()["tramos"]) == len(antes["tramos"])

    c = (await control.get(f"{API}/planos/{cim}/cimentacion")).json()
    assert c["es_cimentacion"] is True
    # La altura va del desplante del nivel 0 (-0.60) al piso de PB (0) menos la cadena de desplante (0.20): 0.40 m.
    assert c["verticales"]["cota_desplante_m"] == -0.6 and c["verticales"]["cota_piso_planta_baja_m"] == 0 and c["verticales"]["altura_m"] == pytest.approx(0.4)
    assert {t["tipo"] for t in c["tramos"]} == {"cimiento_mamposteria"}
    assert all(t["concepto"]["clave"] == "MCT-01011" for t in c["tramos"])
    # Mismos largos y mismos recortes que la red de planta baja (las reglas de nodos son las mismas).
    mide = lambda red: sorted((round(t["largo_m"], 4), float(t["recorte_ini_m"]), float(t["recorte_fin_m"])) for t in red["tramos"])  # noqa: E731
    assert mide(c) == mide(antes)

    # Cada red se edita por separado: mover un nodo de la cimentación no mueve el de planta baja.
    nodo = c["nodos"][0]
    assert (await control.patch(f"{API}/red-de-muros/nodos/{nodo['id']}", json={"x": nodo["x"] + 1, "y": nodo["y"] + 1})).status_code == 200
    despues = (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()
    assert sorted((n["x"], n["y"]) for n in despues["nodos"]) == sorted((n["x"], n["y"]) for n in antes["nodos"])

    # No se copia dos veces encima.
    r = await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    assert r.status_code == 422 and "ya tiene red" in r.text


async def test_el_tipo_del_tramo_trae_su_concepto_del_elemento_y_lo_que_no_vale_se_rechaza(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, _ = await _planta_baja(control, escenario)
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    [t1, t2, t3] = [t["trazo_id"] for t in (await control.get(f"{API}/planos/{cim}/cimentacion")).json()["tramos"]]
    r = await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "zapata_corrida"})
    assert r.status_code == 200 and r.json()["concepto"]["clave"] == "EJ-860" and r.json()["concepto"]["provisional"] is True
    r = await control.put(f"{API}/cimentacion/tramos/{t2}/tipo", json={"tipo": "contratrabe", "elemento_clave": "CT1-15x25"})
    assert r.status_code == 200 and r.json()["concepto"]["clave"] == "EJ-725"
    assert (await control.put(f"{API}/cimentacion/tramos/{t3}/tipo", json={"tipo": "cadena_desplante"})).json()["elemento_clave"] == "BAP-03010"
    malos = [
        ({"tipo": "contratrabe"}, "contratrabe"),
        ({"tipo": "contratrabe", "elemento_clave": "T-1-15x25"}, "contratrabe"),
        ({"tipo": "zapata_corrida", "elemento_clave": "CIM-01010"}, "usa el elemento"),
    ]
    for cuerpo, texto in malos:
        r = await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json=cuerpo)
        assert r.status_code == 422 and texto in r.text, (cuerpo, r.text)
    assert (await control.put(f"{API}/cimentacion/tramos/{t1}/tipo", json={"tipo": "columpio"})).status_code == 422
    assert (await control.put(f"{API}/cimentacion/tramos/{uuid.uuid4()}/tipo", json={"tipo": "zapata_corrida"})).status_code == 404
    # Un tramo de planta baja no es de cimentación.
    [tpb, *_] = (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()["tramos"]
    r = await control.put(f"{API}/cimentacion/tramos/{tpb['trazo_id']}/tipo", json={"tipo": "zapata_corrida"})
    assert r.status_code == 422 and "nivel de cimentación" in r.text


async def test_la_copia_exige_hoja_de_cimentacion_hoja_de_planta_y_red_con_tramos(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, _ = await _planta_baja(control, escenario)
    sin_nivel = await _hoja(control, escenario, "SN")
    otra_planta = await _hoja(control, escenario, "P2", tipo="planta", cota_piso_m="3")
    vacia = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    assert (await control.post(f"{API}/planos/{sin_nivel}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 422
    assert (await control.post(f"{API}/planos/{otra_planta}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 422
    assert (await control.post(f"{API}/planos/{vacia}/cimentacion/copiar-planta-baja", json={"origen_plano_id": sin_nivel})).status_code == 422
    r = await control.post(f"{API}/planos/{vacia}/cimentacion/copiar-planta-baja", json={"origen_plano_id": otra_planta})
    assert r.status_code == 422 and "no tiene tramos" in r.text
    assert (await control.post(f"{API}/planos/{uuid.uuid4()}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 404
    assert (await control.get(f"{API}/planos/{sin_nivel}/cimentacion")).json()["es_cimentacion"] is False


async def test_la_escala_distinta_conserva_los_metros(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, _ = await _planta_baja(control, escenario)
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    assert (await control.put(f"{API}/planos/{pb}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200  # 1 m por unidad
    assert (await control.put(f"{API}/planos/{cim}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "2"})).status_code == 200  # 0.5 m por unidad
    assert (await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 201
    a = (await control.get(f"{API}/planos/{pb}/red-de-muros")).json()
    b = (await control.get(f"{API}/planos/{cim}/cimentacion")).json()
    assert sorted(round(t["largo_m"], 4) for t in b["tramos"]) == sorted(round(t["largo_m"], 4) for t in a["tramos"])


async def test_rls_solo_control_de_obra_copia_y_tipa_y_el_ajeno_no_ve(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, ajeno: httpx.AsyncClient, escenario: Escenario
) -> None:
    pb, _ = await _planta_baja(control, escenario)
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    assert (await residente.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 403
    assert (await ajeno.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code in (403, 404)
    await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    tramos = (await control.get(f"{API}/planos/{cim}/cimentacion")).json()["tramos"]
    assert (await residente.get(f"{API}/planos/{cim}/cimentacion")).status_code == 200
    assert (await residente.put(f"{API}/cimentacion/tramos/{tramos[0]['trazo_id']}/tipo", json={"tipo": "zapata_corrida"})).status_code == 403
    assert (await ajeno.get(f"{API}/planos/{cim}/cimentacion")).status_code == 404
    assert (await ajeno.put(f"{API}/cimentacion/tramos/{tramos[0]['trazo_id']}/tipo", json={"tipo": "zapata_corrida"})).status_code in (403, 404)


async def test_un_tramo_de_cimentacion_solo_vive_en_una_hoja_del_nivel_0(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, _ = await _planta_baja(control, escenario)
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})
    [t, *_] = (await control.get(f"{API}/planos/{cim}/cimentacion")).json()["tramos"]
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as conn:
            n_pb = (await conn.execute(text("select nivel_de_obra_id from plano where id = :p"), {"p": pb})).scalar_one()
            with pytest.raises(Exception, match="nivel de cimentación"):
                await conn.execute(text("update cimentacion_tramo set nivel_de_obra_id = :n where trazo_id = :t"), {"n": str(n_pb), "t": t["trazo_id"]})
    finally:
        await motor.dispose()
    # Borrar el trazo borra el tramo y su tipo (cascada); el nodo se queda sin tramo y se quita con la red.
    assert (await control.delete(f"{API}/trazos/{t['trazo_id']}")).status_code in (200, 204)
    quedan = (await control.get(f"{API}/planos/{cim}/cimentacion")).json()["tramos"]
    assert t["trazo_id"] not in {x["trazo_id"] for x in quedan}


async def test_la_altura_del_elemento_en_el_nivel_0_va_del_desplante_al_piso_de_planta_baja(control: httpx.AsyncClient, escenario: Escenario) -> None:
    """El muro de cimentación de una zona del nivel 0 sin cota propia toma el desplante del nivel y la corona del piso de PB (no del piso de su zona)."""
    await nivel_de_la_hoja(await _hoja(control, escenario, "PB"), tipo="planta", cota_piso_m="0")
    cim = await _hoja(control, escenario, "CIM", tipo="cimentacion", cota_piso_m="-0.60")
    assert (await control.put(f"{API}/planos/{cim}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "4"})).status_code == 200
    z = (await control.post(f"{API}/planos/{cim}/zonas-de-losa", json={"nombre": "Cim", "altura_libre_m": "0.50", "espesor_m": "0.14", "uso_de_losa": "cimentacion"})).json()
    linea = (await control.post(f"{API}/planos/{cim}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 0, 5 0)"})).json()["trazo_id"]
    r = await control.post(f"{API}/zonas-de-losa/{z['id']}/cimientos", json={"trazo_id": linea})  # sin cota de desplante: la del nivel 0
    assert r.status_code == 201, r.text
    [e] = (await control.get(f"{API}/zonas-de-losa/{z['id']}/cimientos/calculo")).json()["cimientos"]
    assert e["origen_de_cotas"]["desplante"] == "nivel_de_cimentacion"
    assert e["calculo"]["cotas"]["desplante_m"] == -0.6 and e["calculo"]["cotas"]["altura_m"] == pytest.approx(0.4)
