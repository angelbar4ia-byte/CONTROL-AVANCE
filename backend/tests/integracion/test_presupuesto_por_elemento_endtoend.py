"""Presupuesto como catálogo guía, fase P2 (migración 0205), por HTTP contra Postgres real.

1. Cada cambio de parámetro de un elemento crea una versión nueva de cada concepto que toma de él (sin precios inventados).
2. Manera 3 «por elemento»: el trazo queda ligado al elemento y, además, a la partida y al concepto con que se eligió trazar;
   el concepto tiene que ser uno de los que toman del elemento; la partida, de la obra del plano; y las cantidades siguen
   saliendo solo del aporte del dominio (el concepto de la actividad mide lo que toma, `cant_base` no se toca).
"""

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
from tests.integracion.conftest import DATABASE_URL_ADMIN

ELEMENTOS = "/api/v1/elementos-parametricos"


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


async def _sql(consulta: str, **parametros: Any) -> list[dict[str, Any]]:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            r = await c.execute(text(consulta), parametros)
            return [dict(f) for f in r.mappings().all()] if r.returns_rows else []
    finally:
        await motor.dispose()


async def _concepto(escenario, clave: str, *, pu: str | None = None) -> str:
    cid = str(uuid.uuid4())
    await _sql("insert into concepto (id, org_id, clave, descripcion) values (:i, :o, :k, :k)", i=cid, o=str(escenario.org_id), k=clave)
    if pu is not None:
        await _sql(
            "insert into cpu (org_id, concepto_id, version, precio_unitario, precio_destajo, vigente) values (:o, :c, 1, :pu, 0, true)",
            o=str(escenario.org_id), c=cid, pu=pu,
        )
    return cid


async def _castillo_con_concepto(control: httpx.AsyncClient, escenario, clave: str, concepto_id: str) -> str:
    elemento = (await control.post(ELEMENTOS, json={"clave": clave, "nombre": f"Castillo {clave}", "tipo": "castillo"})).json()["id"]
    r = await control.put(f"{ELEMENTOS}/{elemento}/conceptos/{concepto_id}", json={"unidad": "pza", "toma": {"concreto": True, "acero": True}})
    assert r.status_code == 204, r.text
    return elemento


async def _versiones(control: httpx.AsyncClient, concepto_id: str) -> list[dict[str, Any]]:
    r = await control.get(f"/api/v1/conceptos/{concepto_id}/versiones-por-parametro")
    assert r.status_code == 200, r.text
    return r.json()


async def test_cada_cambio_de_parametro_crea_una_version_nueva_del_concepto(control: httpx.AsyncClient, escenario) -> None:
    concepto = await _concepto(escenario, "VP-001", pu="80.5")
    elemento = await _castillo_con_concepto(control, escenario, "K-V1", concepto)
    assert await _versiones(control, concepto) == []

    assert (await control.patch(f"{ELEMENTOS}/{elemento}", json={"parametros": {"alto": 2.8}})).status_code == 204
    v = await _versiones(control, concepto)
    # La 1 es la receta de antes del primer cambio; la 2, la nueva con su motivo y el elemento que la originó.
    assert [x["version"] for x in v] == [1, 2]
    assert v[0]["elemento_id"] == elemento and "antes del primer cambio" in v[0]["motivo"]
    assert v[0]["parametros"]["parametros"]["alto"] == 2.6
    assert v[1]["elemento_clave"] == "K-V1" and "alto" in v[1]["motivo"] and "2.8" in v[1]["motivo"]
    assert v[1]["parametros"]["parametros"]["alto"] == 2.8
    assert "pu" not in v[1]  # el Cuantificador mide: no expone precios

    # El mismo valor no crea versión; otro cambio crea la 3.
    assert (await control.patch(f"{ELEMENTOS}/{elemento}", json={"parametros": {"alto": 2.8}})).status_code == 204
    assert len(await _versiones(control, concepto)) == 2
    assert (await control.patch(f"{ELEMENTOS}/{elemento}", json={"parametros": {"alto": 3.0}})).status_code == 204
    assert [x["version"] for x in await _versiones(control, concepto)] == [1, 2, 3]
    # Volver a un valor anterior crea otra versión; el historial solo crece.
    assert (await control.patch(f"{ELEMENTOS}/{elemento}", json={"parametros": {"alto": 2.8}})).status_code == 204
    assert [x["version"] for x in await _versiones(control, concepto)] == [1, 2, 3, 4]

    # Sin inventar precios: todas parten del PU del CPU vigente y lo heredan.
    pus = await _sql("select version, pu from version_concepto where concepto_id = :c order by version", c=concepto)
    assert [float(f["pu"]) for f in pus] == [80.5, 80.5, 80.5, 80.5]


async def test_cambiar_solo_el_nombre_no_crea_version(control: httpx.AsyncClient, escenario) -> None:
    concepto = await _concepto(escenario, "VP-002")
    elemento = await _castillo_con_concepto(control, escenario, "K-V2", concepto)
    assert (await control.patch(f"{ELEMENTOS}/{elemento}", json={"nombre": "Otro nombre"})).status_code == 204
    assert await _versiones(control, concepto) == []


async def test_un_elemento_sin_concepto_o_un_concepto_ajeno_no_se_toca(control: httpx.AsyncClient, escenario) -> None:
    propio = await _concepto(escenario, "VP-003")
    ajeno = await _concepto(escenario, "VP-004")
    elemento = await _castillo_con_concepto(control, escenario, "K-V3", propio)
    assert (await control.patch(f"{ELEMENTOS}/{elemento}", json={"parametros": {"alto": 3.1}})).status_code == 204
    assert len(await _versiones(control, propio)) == 2
    assert await _versiones(control, ajeno) == []


async def test_con_una_obra_asignada_la_version_del_concepto_nace_del_elemento_nuevo(control: httpx.AsyncClient, escenario) -> None:
    concepto = await _concepto(escenario, "VP-005")
    elemento = await _castillo_con_concepto(control, escenario, "K-V5", concepto)
    plano = (await control.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"]
    trazo = (
        await control.post(f"/api/v1/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(1 1)", "enlaces": []})
    ).json()["trazo_id"]
    assert (await control.put(f"/api/v1/trazos/{trazo}/elemento-parametrico", json={"elemento_id": elemento})).status_code == 204
    await _sql("insert into parte_estado (org_id, obra_id, clave, estado) values (:o, :ob, 'sin_etapa', 'asignada')", o=str(escenario.org_id), ob=str(escenario.obra_id))
    assert (await control.patch(f"{ELEMENTOS}/{elemento}", json={"parametros": {"alto": 3.0}})).status_code == 204
    nueva = next(e for e in (await control.get(ELEMENTOS)).json() if e["clave"] == "K-V5")
    assert nueva["id"] != elemento and nueva["version"] == 2
    v = await _versiones(control, concepto)
    assert [x["version"] for x in v] == [1, 2] and v[1]["elemento_id"] == nueva["id"]


async def test_manera_3_el_trazo_queda_ligado_al_elemento_a_la_partida_y_al_concepto(control: httpx.AsyncClient, escenario) -> None:
    concepto = await _concepto(escenario, "VP-010")
    elemento = await _castillo_con_concepto(control, escenario, "K-M3", concepto)
    plano = (await control.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"]
    trazo = (
        await control.post(f"/api/v1/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(2 2)", "enlaces": []})
    ).json()["trazo_id"]
    ruta = f"/api/v1/trazos/{trazo}/elemento-parametrico"
    actividad = str(escenario.actividad_id)

    r = await control.put(ruta, json={"elemento_id": elemento, "concepto_id": concepto, "actividad_id": actividad})
    assert r.status_code == 204, r.text
    ligado = (await control.get(f"/api/v1/planos/{plano}/elementos-parametricos")).json()["trazos"][0]
    assert (ligado["elemento_id"], ligado["concepto_guia_id"], ligado["actividad_guia_id"]) == (elemento, concepto, actividad)

    # El concepto debe tomar del elemento: un concepto que no es suyo se rechaza (relacionar uno nuevo es otra cosa).
    ajeno = await _concepto(escenario, "VP-011")
    r = await control.put(ruta, json={"elemento_id": elemento, "concepto_id": ajeno, "actividad_id": actividad})
    assert r.status_code == 422 and "no toma nada" in r.text
    # La partida debe ser de la obra del plano.
    r = await control.put(ruta, json={"elemento_id": elemento, "concepto_id": concepto, "actividad_id": str(uuid.uuid4())})
    assert r.status_code == 422
    # Lo rechazado no deshizo lo ligado.
    ligado = (await control.get(f"/api/v1/planos/{plano}/elementos-parametricos")).json()["trazos"][0]
    assert ligado["concepto_guia_id"] == concepto

    # Quitar el elemento quita también la guía.
    assert (await control.put(ruta, json={"elemento_id": None})).status_code == 204
    fila = (await _sql("select actividad_guia_id, concepto_guia_id, elemento_parametrico_id from trazo where id = :t", t=trazo))[0]
    assert fila == {"actividad_guia_id": None, "concepto_guia_id": None, "elemento_parametrico_id": None}


async def test_manera_3_no_falsifica_cantidades_y_su_nivel_decide_donde_cuenta(control: httpx.AsyncClient, escenario) -> None:
    """La guía no escribe cantidad: el concepto de la actividad mide lo que toma del elemento, y `cant_base` queda como estaba."""
    unidad = str(uuid.uuid4())
    await _sql("insert into unidad (id, org_id, clave, nombre) values (:i, :o, 'pza', 'Pieza')", i=unidad, o=str(escenario.org_id))
    concepto = await _concepto(escenario, "VP-020")
    await _sql("update concepto set unidad_id = :u where id = :c", u=unidad, c=concepto)
    await _sql(
        "update actividad set concepto_id = :c, cant_base = 10, cant_programada = 10, precio_unitario = 100 where id = :a",
        c=concepto, a=str(escenario.actividad_id),
    )
    elemento = await _castillo_con_concepto(control, escenario, "K-M4", concepto)
    plano = (await control.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"]
    for wkt in ("POINT(1 1)", "POINT(5 5)"):
        t = (
            await control.post(f"/api/v1/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": wkt, "enlaces": []})
        ).json()["trazo_id"]
        r = await control.put(
            f"/api/v1/trazos/{t}/elemento-parametrico",
            json={"elemento_id": elemento, "concepto_id": concepto, "actividad_id": str(escenario.actividad_id)},
        )
        assert r.status_code == 204, r.text
    estado = (await control.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")).json()
    nodo = next(n for n in estado if n["nodo_id"] == str(escenario.actividad_id))
    assert float(nodo["cantidad_medida"]) == pytest.approx(2)
    base = (await _sql("select cant_base from actividad where id = :a", a=str(escenario.actividad_id)))[0]["cant_base"]
    assert float(base) == 10


async def test_el_residente_traza_por_elemento_pero_no_cambia_parametros(control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario) -> None:
    concepto = await _concepto(escenario, "VP-030")
    elemento = await _castillo_con_concepto(control, escenario, "K-M5", concepto)
    plano = (await control.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})).json()["id"]
    trazo = (
        await control.post(f"/api/v1/planos/{plano}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "POINT(2 2)", "enlaces": []})
    ).json()["trazo_id"]
    r = await residente.put(
        f"/api/v1/trazos/{trazo}/elemento-parametrico",
        json={"elemento_id": elemento, "concepto_id": concepto, "actividad_id": str(escenario.actividad_id)},
    )
    assert r.status_code == 204, r.text
    assert (await residente.patch(f"{ELEMENTOS}/{elemento}", json={"parametros": {"alto": 3.4}})).status_code == 403
    assert await _versiones(residente, concepto) == []
