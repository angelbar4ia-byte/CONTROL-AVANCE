"""Recintos detectados y línea divisoria (fase 2.4) contra Postgres real: propuesta desde la red, confirmar con el nombre del texto del plano, recalcular al mover un nodo
conservando nombre y ajustes, línea divisoria, caras del muro, opción a paño, subzonas de piso y que NINGUNA cantidad cambie."""

from __future__ import annotations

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

D = Decimal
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


@pytest.fixture(autouse=True)
async def _actividad_con_concepto(escenario: Escenario) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    concepto = uuid.uuid4()
    try:
        async with motor.begin() as conn:
            await conn.execute(
                text("insert into concepto (id, org_id, clave, descripcion) values (:id, :org, 'REC-1', 'Muro de tabique')"),
                {"id": str(concepto), "org": str(escenario.org_id)},
            )
            await conn.execute(
                text("update actividad set concepto_id = :c, precio_unitario = 10, cant_base = 100, cant_programada = 100 where id = :id"),
                {"c": str(concepto), "id": str(escenario.actividad_id)},
            )
    finally:
        await motor.dispose()


async def _plano(cliente: httpx.AsyncClient, escenario: Escenario) -> str:
    r = await cliente.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def _tramo(cliente: httpx.AsyncClient, plano: str, escenario: Escenario, desde: Any, hasta: Any, grosor: str = G, alineacion: str = "centro") -> httpx.Response:
    def punto(p: Any) -> dict[str, Any]:
        return {"nodo_id": p} if isinstance(p, str) else {"x": p[0], "y": p[1]}

    r = await cliente.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={
            "version_plano": 1, "desde": punto(desde), "hasta": punto(hasta), "grosor_m": grosor, "alineacion": alineacion,
            "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": "largo"}}],
        },
    )
    assert r.status_code == 201, r.text
    return r


async def _cuarto(cliente: httpx.AsyncClient, plano: str, escenario: Escenario, x0: float, y0: float, x1: float, y1: float) -> list[httpx.Response]:
    a = await _tramo(cliente, plano, escenario, (x0, y0), (x1, y0))
    b = await _tramo(cliente, plano, escenario, a.json()["nodo_fin_id"], (x1, y1))
    c = await _tramo(cliente, plano, escenario, b.json()["nodo_fin_id"], (x0, y1))
    d = await _tramo(cliente, plano, escenario, c.json()["nodo_fin_id"], a.json()["nodo_ini_id"])
    return [a, b, c, d]


async def _recintos(cliente: httpx.AsyncClient, plano: str) -> dict[str, Any]:
    r = await cliente.get(f"/api/v1/planos/{plano}/recintos", params={"version_plano": 1})
    assert r.status_code == 200, r.text
    return r.json()


async def _cantidad_total(escenario: Escenario) -> Decimal:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.connect() as conn:
            return Decimal(str((await conn.execute(text("select cant_base from actividad where id = :id"), {"id": str(escenario.actividad_id)})).scalar_one()))
    finally:
        await motor.dispose()


async def test_un_cuarto_cerrado_se_propone_y_se_confirma_con_el_nombre_del_plano(escenario: Escenario, control: httpx.AsyncClient, residente: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    assert (await _recintos(control, plano))["recintos"] == []
    await _cuarto(control, plano, escenario, 0, 0, 4, 3)
    nota = await residente.post(f"/api/v1/planos/{plano}/notas", json={"version_plano": 1, "ubicacion_wkt": "POINT(2 1.5)", "texto": "RECÁMARA 1"})
    assert nota.status_code == 201, nota.text

    vista = await _recintos(control, plano)
    assert len(vista["recintos"]) == 1
    r = vista["recintos"][0]
    assert r["estado"] == "propuesto" and r["espacio_id"] is None
    assert r["area_ejes_m2"] == pytest.approx(12.0) and r["area_pano_m2"] == pytest.approx(3.85 * 2.85)
    assert (r["nombre_propuesto"], r["tipo_propuesto"]) == ("RECÁMARA 1", "recamara")
    # Cada tramo da, por un lado, al recinto; por el otro, a nada.
    assert len(vista["caras"]) == 4 and all((c["recinto_izq"] is None) != (c["recinto_der"] is None) for c in vista["caras"])

    # Solo Control de obra confirma.
    assert (await residente.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": r["firma"]})).status_code == 403
    c = await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": r["firma"]})
    assert c.status_code == 201, c.text
    assert c.json()["estado"] == "confirmado" and c.json()["espacio_nombre"] == "RECÁMARA 1"
    # Ya confirmado: no se confirma otra vez, y una firma que no existe es 404.
    assert (await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": r["firma"]})).status_code == 422
    assert (await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": "nada"})).status_code == 404

    espacios = (await control.get(f"/api/v1/obras/{escenario.obra_id}/espacios")).json()
    esp = next(e for e in espacios if e["nombre"] == "RECÁMARA 1")
    assert esp["tipo"] == "recamara" and D(str(esp["area_m2"])) == D("10.97")  # a paño, 2 decimales
    # Las caras del muro saben a qué espacio dan.
    caras = (await _recintos(control, plano))["caras"]
    assert {x for c in caras for x in (c["espacio_izq_id"], c["espacio_der_id"]) if x} == {esp["id"]}


async def test_confirmar_con_tipo_a_mano_o_ligando_un_espacio_existente(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    await _cuarto(control, plano, escenario, 0, 0, 4, 3)
    await _cuarto(control, plano, escenario, 10, 0, 14, 3)
    firmas = [r["firma"] for r in (await _recintos(control, plano))["recintos"]]
    assert len(firmas) == 2
    a = await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": firmas[0], "tipo": "bano"})
    assert a.status_code == 201 and a.json()["espacio_nombre"] == "Baño"
    # Un espacio que ya existía (p. ej. el del prototipo) se liga al recinto sin cambiar su nombre.
    existente = (await control.post(f"/api/v1/obras/{escenario.obra_id}/espacios", json={"nombre": "Cocina de ejemplo", "tipo": "cocina"})).json()
    b = await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": firmas[1], "espacio_id": existente["id"]})
    assert b.status_code == 201 and b.json()["espacio_id"] == existente["id"] and b.json()["espacio_nombre"] == "Cocina de ejemplo"
    assert (await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": firmas[1], "tipo": "tipo-que-no-existe"})).status_code == 422


async def test_mover_un_nodo_recalcula_el_recinto_y_conserva_nombre_tipo_y_ajustes_sin_cambiar_cantidades(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    tramos = await _cuarto(control, plano, escenario, 0, 0, 4, 3)
    r = (await _recintos(control, plano))["recintos"][0]
    esp = (await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": r["firma"], "nombre": "Sala", "tipo": "sala"})).json()["espacio_id"]
    # Un ajuste a mano de los m²: la red ya no lo pisa.
    ajuste = await control.put(f"/api/v1/espacios/{esp}", json={"nombre": "Sala", "tipo": "sala", "area_m2": "20.00"})
    assert ajuste.status_code == 200, ajuste.text

    nodo = tramos[1].json()["nodo_fin_id"]  # la esquina (4, 3)
    mover = await control.patch(f"/api/v1/red-de-muros/nodos/{nodo}", json={"x": 6.0, "y": 3.0})
    assert mover.status_code == 200, mover.text

    vista = await _recintos(control, plano)
    assert len(vista["recintos"]) == 1 and vista["recintos"][0]["estado"] == "confirmado" and vista["recintos"][0]["firma"] == r["firma"]
    assert vista["recintos"][0]["area_ejes_m2"] == pytest.approx(15.0)
    actual = next(e for e in (await control.get(f"/api/v1/obras/{escenario.obra_id}/espacios")).json() if e["id"] == esp)
    assert (actual["nombre"], actual["tipo"]) == ("Sala", "sala") and D(str(actual["area_m2"])) == D("20.00")
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.connect() as conn:
            fila = (await conn.execute(text("select area_ejes_m2, area_pano_m2, area_ajustada, recinto_cerrado from espacio where id = :e"), {"e": esp})).one()
    finally:
        await motor.dispose()
    assert fila.area_ejes_m2 == D("15.00") and fila.area_ajustada is True and fila.recinto_cerrado is True and fila.area_pano_m2 > D("12")


async def test_quitar_un_muro_abre_el_recinto_y_el_espacio_conserva_nombre_y_se_avisa(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    tramos = await _cuarto(control, plano, escenario, 0, 0, 4, 3)
    firma = (await _recintos(control, plano))["recintos"][0]["firma"]
    esp = (await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": firma, "nombre": "Estudio"})).json()["espacio_id"]
    assert (await control.delete(f"/api/v1/trazos/{tramos[3].json()['trazo_id']}")).status_code == 200
    vista = await _recintos(control, plano)
    assert vista["recintos"] == [] and [a["espacio_id"] for a in vista["abiertos"]] == [esp]
    assert all(c["espacio_izq_id"] is None and c["espacio_der_id"] is None for c in vista["caras"])
    # Cerrarlo otra vez lo reconoce (por su punto) y el espacio vuelve a estar cerrado.
    await _tramo(control, plano, escenario, tramos[2].json()["nodo_fin_id"], tramos[0].json()["nodo_ini_id"])
    vista = await _recintos(control, plano)
    assert vista["abiertos"] == [] and vista["recintos"][0]["espacio_id"] == esp and vista["recintos"][0]["espacio_nombre"] == "Estudio"


async def test_la_linea_divisoria_parte_el_recinto_y_no_genera_cantidad(escenario: Escenario, control: httpx.AsyncClient, residente: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    await _cuarto(control, plano, escenario, 0, 0, 8, 4)
    antes = await _cantidad_total(escenario)
    r = await control.post(f"/api/v1/planos/{plano}/lineas-divisorias", json={"version_plano": 1, "desde": {"x": 4, "y": 0.02}, "hasta": {"x": 4, "y": 3.98}})
    assert r.status_code == 201, r.text
    # Los extremos se pegaron al eje de los muros de arriba y de abajo.
    assert (r.json()["y1"], r.json()["y2"]) == (0.0, 4.0)
    vista = await _recintos(control, plano)
    assert len(vista["recintos"]) == 2
    assert sum(x["area_ejes_m2"] for x in vista["recintos"]) == pytest.approx(32.0)
    assert all(r.json()["id"] in x["segmentos"] for x in vista["recintos"])
    # No es un trazo: ninguna cantidad cambia y no aparece entre los trazos de la hoja.
    assert await _cantidad_total(escenario) == antes
    trazos = (await control.get(f"/api/v1/planos/{plano}/trazos")).json()["features"]
    assert len(trazos) == 4
    # Quitarla vuelve a unir el recinto.
    assert (await control.delete(f"/api/v1/lineas-divisorias/{r.json()['id']}")).status_code == 204
    assert len((await _recintos(control, plano))["recintos"]) == 1
    assert (await control.delete(f"/api/v1/lineas-divisorias/{r.json()['id']}")).status_code == 404
    # Una línea de menos de 5 cm no vale.
    assert (await control.post(f"/api/v1/planos/{plano}/lineas-divisorias", json={"desde": {"x": 1, "y": 1}, "hasta": {"x": 1.01, "y": 1}})).status_code == 422


async def test_la_divisoria_sigue_al_nodo_cuando_se_mueve(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    tramos = await _cuarto(control, plano, escenario, 0, 0, 8, 4)
    nodo = tramos[0].json()["nodo_fin_id"]  # (8, 0)
    d = await control.post(f"/api/v1/planos/{plano}/lineas-divisorias", json={"desde": {"nodo_id": nodo}, "hasta": {"x": 0, "y": 4}})
    assert d.status_code == 201 and d.json()["nodo_ini_id"] == nodo
    assert (await control.patch(f"/api/v1/red-de-muros/nodos/{nodo}", json={"x": 9.0, "y": 0.0})).status_code == 200
    mia = next(x for x in (await control.get(f"/api/v1/planos/{plano}/lineas-divisorias")).json() if x["id"] == d.json()["id"])
    assert (mia["x1"], mia["y1"]) == (9.0, 0.0)


async def test_descartar_la_propuesta_de_un_recinto_y_recuperarla(escenario: Escenario, control: httpx.AsyncClient, residente: httpx.AsyncClient, ajeno: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    await _cuarto(control, plano, escenario, 0, 0, 8, 4)
    firma = (await _recintos(control, plano))["recintos"][0]["firma"]
    cuerpo = {"version_plano": 1, "firma": firma}
    # Solo Control de obra descarta.
    assert (await residente.post(f"/api/v1/planos/{plano}/recintos/descartar", json=cuerpo)).status_code == 403
    assert (await ajeno.post(f"/api/v1/planos/{plano}/recintos/descartar", json=cuerpo)).status_code in (403, 404)
    vista = (await control.post(f"/api/v1/planos/{plano}/recintos/descartar", json=cuerpo)).json()
    assert vista["recintos"] == [] and [d["firma"] for d in vista["descartados"]] == [firma]
    # Es idempotente y sigue descartado al volver a pedir las propuestas.
    assert (await control.post(f"/api/v1/planos/{plano}/recintos/descartar", json=cuerpo)).status_code == 200
    assert (await _recintos(control, plano))["recintos"] == []
    # Una firma que no existe no se descarta.
    assert (await control.post(f"/api/v1/planos/{plano}/recintos/descartar", json={"version_plano": 1, "firma": "no-existe"})).status_code == 404
    # Recuperarlo lo vuelve a proponer; recuperar lo que no estaba descartado avisa.
    vista = (await control.post(f"/api/v1/planos/{plano}/recintos/recuperar", json=cuerpo)).json()
    assert [r["firma"] for r in vista["recintos"]] == [firma] and vista["descartados"] == []
    assert (await control.post(f"/api/v1/planos/{plano}/recintos/recuperar", json=cuerpo)).status_code == 404
    # Un recinto confirmado no se descarta.
    assert (await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={**cuerpo, "nombre": "Sala"})).status_code == 201
    assert (await control.post(f"/api/v1/planos/{plano}/recintos/descartar", json=cuerpo)).status_code == 422


async def test_una_divisoria_que_pierde_su_muro_avisa_el_extremo_suelto(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    tramos = await _cuarto(control, plano, escenario, 0, 0, 8, 4)
    d = await control.post(f"/api/v1/planos/{plano}/lineas-divisorias", json={"version_plano": 1, "desde": {"x": 4, "y": 0.02}, "hasta": {"x": 4, "y": 3.98}})
    assert (d.json()["extremo_ini_suelto"], d.json()["extremo_fin_suelto"]) == (False, False)
    # Un extremo que no toca ningún muro está suelto.
    suelta = await control.post(f"/api/v1/planos/{plano}/lineas-divisorias", json={"version_plano": 1, "desde": {"x": 4, "y": 1}, "hasta": {"x": 4, "y": 2}})
    assert suelta.status_code == 201
    lista = {x["id"]: x for x in (await control.get(f"/api/v1/planos/{plano}/lineas-divisorias")).json()}
    assert (lista[suelta.json()["id"]]["extremo_ini_suelto"], lista[suelta.json()["id"]]["extremo_fin_suelto"]) == (True, True)
    assert lista[d.json()["id"]]["extremo_ini_suelto"] is False
    # Se quita el muro de abajo: el extremo pegado a él queda suelto.
    assert (await control.delete(f"/api/v1/trazos/{tramos[0].json()['trazo_id']}")).status_code == 200
    despues = {x["id"]: x for x in (await control.get(f"/api/v1/planos/{plano}/lineas-divisorias")).json()}[d.json()["id"]]
    assert (despues["extremo_ini_suelto"], despues["extremo_fin_suelto"]) == (True, False)


async def test_opcion_a_paño_dibujar_el_contorno_y_las_subzonas_de_piso(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    esp = (await control.post(f"/api/v1/obras/{escenario.obra_id}/espacios", json={"nombre": "Baño 1", "tipo": "bano"})).json()
    # Sin contorno no hay subzonas.
    sin = await control.post(f"/api/v1/espacios/{esp['id']}/subzonas", json={"nombre": "Charola", "vertices": [[1, 1], [2, 1], [2, 2]]})
    assert sin.status_code == 422
    c = await control.put(f"/api/v1/espacios/{esp['id']}/contorno", json={"plano_id": plano, "vertices": [[0, 0], [3, 0], [3, 2], [0, 2]]})
    assert c.status_code == 200, c.text
    assert c.json()["contorno_origen"] == "dibujado" and D(str(c.json()["area_pano_m2"])) == D("6.00") and D(str(c.json()["area_m2"])) == D("6.00")

    s = await control.post(f"/api/v1/espacios/{esp['id']}/subzonas", json={"nombre": "Charola", "acabado": "Azulejo antiderrapante", "vertices": [[1, 0.5], [2, 0.5], [2, 1.5], [1, 1.5]]})
    assert s.status_code == 201, s.text
    assert D(str(s.json()["area_m2"])) == D("1.00") and s.json()["dentro_del_espacio"] is True
    pisos = (await control.get(f"/api/v1/espacios/{esp['id']}/pisos")).json()
    assert D(str(pisos["area_piso_base_m2"])) == D("5.00") and len(pisos["subzonas"]) == 1
    # Fuera del espacio, encimada con otra y con el nombre repetido: no valen.
    assert (await control.post(f"/api/v1/espacios/{esp['id']}/subzonas", json={"nombre": "Fuera", "vertices": [[2.5, 1], [4, 1], [4, 1.5]]})).status_code == 422
    assert (await control.post(f"/api/v1/espacios/{esp['id']}/subzonas", json={"nombre": "Encima", "vertices": [[1.5, 1], [2.5, 1], [2.5, 1.8], [1.5, 1.8]]})).status_code == 422
    assert (await control.post(f"/api/v1/espacios/{esp['id']}/subzonas", json={"nombre": "charola", "vertices": [[0.1, 0.1], [0.6, 0.1], [0.6, 0.6]]})).status_code == 422
    # Cambiar y borrar.
    ok = await control.put(f"/api/v1/subzonas/{s.json()['id']}", json={"nombre": "Charola", "vertices": [[1, 0.5], [3, 0.5], [3, 1.5], [1, 1.5]]})
    assert ok.status_code == 200 and D(str(ok.json()["area_m2"])) == D("2.00")
    assert (await control.delete(f"/api/v1/subzonas/{s.json()['id']}")).status_code == 204
    assert (await control.delete(f"/api/v1/subzonas/{s.json()['id']}")).status_code == 404
    # Quitar el contorno vuelve el espacio a manual.
    q = await control.delete(f"/api/v1/espacios/{esp['id']}/contorno")
    assert q.status_code == 200 and q.json()["contorno_origen"] == "manual"


async def test_otra_organizacion_no_ve_ni_confirma_y_un_rol_de_lectura_no_traza_divisorias(
    escenario: Escenario, control: httpx.AsyncClient, ajeno: httpx.AsyncClient, contexto_supervisor: ContextoSesion
) -> None:
    plano = await _plano(control, escenario)
    await _cuarto(control, plano, escenario, 0, 0, 4, 3)
    firma = (await _recintos(control, plano))["recintos"][0]["firma"]
    assert (await ajeno.get(f"/api/v1/planos/{plano}/recintos")).status_code == 404
    assert (await ajeno.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": firma})).status_code in (403, 404)
    assert (await ajeno.post(f"/api/v1/planos/{plano}/lineas-divisorias", json={"desde": {"x": 0, "y": 0}, "hasta": {"x": 1, "y": 1}})).status_code in (403, 404)
    async with _cliente(contexto_supervisor) as sup:
        assert (await sup.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": firma})).status_code == 403
