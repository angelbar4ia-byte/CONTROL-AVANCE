"""El catálogo global contra Postgres real (0222 y 0223).

La cadena completa: cambia un parámetro → la versión queda con el precio por actualizar → Costos lo prepara → Control de obra lo
autoriza → es el precio que toma lo que se genere después, y la versión anterior sigue ahí con su matriz.
"""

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

API = "/api/v1/catalogo-global"


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


async def _sql(consulta: str, **parametros: Any) -> list[dict[str, Any]]:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            r = await conn.execute(text(consulta), parametros)
            return [dict(f) for f in r.mappings()] if r.returns_rows else []
    finally:
        await engine.dispose()


async def _con_rol(escenario: Escenario, rol: str) -> httpx.AsyncClient:
    usuario = uuid.uuid4()
    await _sql(
        "insert into usuario (id, org_id, nombre, email, rol) values (:i, :o, :n, :e, cast(:r as rol_usuario))",
        i=str(usuario), o=str(escenario.org_id), n=f"{rol} Test", e=f"{rol}-{usuario.hex[:8]}@test.mx", r=rol,
    )
    return _cliente(ContextoSesion(org_id=escenario.org_id, usuario_id=usuario, rol=rol))


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    async with await _con_rol(escenario, "costos") as c:
        yield c


@pytest.fixture
async def proyectos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    async with await _con_rol(escenario, "proyectos") as c:
        yield c


@pytest.fixture
async def muro(escenario: Escenario) -> dict[str, str]:
    """MURO = 10 BLOCK × $8 + 1 MO × $20 = $100 (destajo $20), con sus renglones ligados al CPU como los deja la carga."""
    org = str(escenario.org_id)
    ids = {k: str(uuid.uuid4()) for k in ("concepto", "block", "mo", "acero", "sin_costo", "cpu")}
    await _sql("insert into concepto (id, org_id, tipo, clave, descripcion) values (:c, :o, 'concepto', 'MURO', 'Muro de block')", c=ids["concepto"], o=org)
    for clave, costo in (("block", 8), ("mo", 20), ("acero", 5), ("sin_costo", 0)):
        await _sql(
            "insert into insumo (id, org_id, tipo, clave, descripcion, costo_base) values (:i, :o, 'material', :c, :c, :p)",
            i=ids[clave], o=org, c=clave.upper(), p=costo,
        )
    await _sql(
        "insert into cpu (id, org_id, concepto_id, version, precio_unitario, precio_destajo) values (:k, :o, :c, 1, 100, 20)",
        k=ids["cpu"], o=org, c=ids["concepto"],
    )
    for clave, categoria, cantidad, costo, orden in (("block", "material", 10, 8, 0), ("mo", "mano_obra", 1, 20, 1)):
        await _sql(
            "insert into explosion (org_id, concepto_id, cpu_id, tipo_hijo, insumo_id, categoria, cantidad, costo_unitario, importe, orden) "
            "values (:o, :c, :k, 'insumo', :i, cast(:cat as categoria_explosion), :q, :p, cast(:q as numeric) * cast(:p as numeric), :n)",
            o=org, c=ids["concepto"], k=ids["cpu"], i=ids[clave], cat=categoria, q=cantidad, p=costo, n=orden,
        )
    return ids


def _renglon(clave: str, cantidad: str, costo: str | None = None, categoria: str = "material", tipo: str = "insumo") -> dict[str, Any]:
    return {"tipo_hijo": tipo, "clave": clave, "categoria": categoria, "cantidad": cantidad, "costo_unitario": costo}


async def _detalle(cliente: httpx.AsyncClient, concepto: str) -> dict[str, Any]:
    r = await cliente.get(f"{API}/{concepto}")
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


async def _fila(cliente: httpx.AsyncClient, clave: str = "MURO") -> dict[str, Any]:
    r = await cliente.get(API)
    assert r.status_code == 200, r.text
    return next(f for f in r.json() if f["clave"] == clave)


async def test_costos_prepara_control_autoriza_y_la_anterior_conserva_su_matriz(
    muro: dict[str, str], control: httpx.AsyncClient, costos: httpx.AsyncClient
) -> None:
    antes = await _detalle(costos, muro["concepto"])
    assert [(v["version"], v["estado"], v["es_principal"]) for v in antes["versiones"]] == [(1, "activa", True)]
    assert [(r["clave"], float(r["importe"])) for r in antes["versiones"][0]["renglones"]] == [("BLOCK", 80.0), ("MO", 20.0)]
    assert float(antes["calculado_hoy"]) == 100

    cuerpo = {
        "motivo": "Muro reforzado",
        "enviar": True,
        # El acero sin costo toma el del catálogo ($5).
        "renglones": [_renglon("BLOCK", "12", "9"), _renglon("MO", "1", "20", "mano_obra"), _renglon("ACERO", "2")],
    }
    r = await costos.post(f"{API}/{muro['concepto']}/versiones", json=cuerpo)
    assert r.status_code == 201, r.text
    propuesta = r.json()["id"]

    # Mientras no se autoriza, rige lo de antes.
    fila = await _fila(costos)
    assert (float(fila["precio_unitario"]), fila["version"], fila["por_autorizar"]) == (100.0, 1, 1)
    [nueva, _] = (await _detalle(control, muro["concepto"]))["versiones"]
    assert (nueva["estado"], float(nueva["precio_unitario"]), float(nueva["precio_destajo"])) == ("por_autorizar", 138.0, 20.0)
    assert nueva["propuesta_por"] == "costos Test" and nueva["motivo_precio"] == "Muro reforzado"
    assert [(c["clave"], c["accion"]) for c in nueva["cambios"]] == [("BLOCK", "cambiado"), ("ACERO", "agregado")]

    assert (await costos.post(f"{API}/versiones/{propuesta}/autorizar")).status_code == 403
    assert (await control.post(f"{API}/versiones/{propuesta}/autorizar")).status_code == 204

    despues = await _detalle(costos, muro["concepto"])
    assert [(v["version"], v["estado"], v["es_principal"]) for v in despues["versiones"]] == [(2, "activa", True), (1, "retirada", False)]
    assert despues["versiones"][0]["autorizada_por"] is not None
    assert [(r["clave"], float(r["cantidad"])) for r in despues["versiones"][1]["renglones"]] == [("BLOCK", 10.0), ("MO", 1.0)]
    # Lo que consume el resto del sistema: el CPU vigente y su composición.
    cpu = (await control.get(f"/api/v1/conceptos/{muro['concepto']}/cpu")).json()
    assert float(cpu["vigente"]["precio"]["total"]) == float(cpu["calculado"]["total"]) == 138.0
    assert (await control.post(f"{API}/versiones/{propuesta}/autorizar")).status_code == 409


async def test_devolver_regresa_a_borrador_con_nota_y_se_corrige_la_misma_version(
    muro: dict[str, str], control: httpx.AsyncClient, costos: httpx.AsyncClient
) -> None:
    url = f"{API}/{muro['concepto']}/versiones"
    v = (await costos.post(url, json={"motivo": "Sube el block", "enviar": True, "renglones": [_renglon("BLOCK", "10", "50")]})).json()["id"]
    assert (await control.post(f"{API}/versiones/{v}/devolver", json={"nota": "El block no cuesta 50"})).status_code == 204
    [devuelta, _] = (await _detalle(costos, muro["concepto"]))["versiones"]
    assert (devuelta["estado"], devuelta["nota"]) == ("borrador", "El block no cuesta 50")
    otra = await costos.post(url, json={"version_id": v, "motivo": "Corregido", "enviar": True, "renglones": [_renglon("BLOCK", "10", "9")]})
    assert otra.json()["id"] == v
    [corregida, _] = (await _detalle(costos, muro["concepto"]))["versiones"]
    assert (corregida["estado"], corregida["nota"], float(corregida["precio_unitario"])) == ("por_autorizar", None, 90.0)


async def test_un_insumo_sin_costo_se_dice_y_no_se_manda_pero_si_se_guarda(muro: dict[str, str], costos: httpx.AsyncClient) -> None:
    url = f"{API}/{muro['concepto']}/versiones"
    cuerpo = {"motivo": "Con uno nuevo", "enviar": True, "renglones": [_renglon("SIN_COSTO", "1")]}
    r = await costos.post(url, json=cuerpo)
    assert r.status_code == 422 and "Sin precio: SIN_COSTO" in r.json()["detail"]
    assert (await costos.post(url, json={**cuerpo, "enviar": False})).status_code == 201
    [borrador, _] = (await _detalle(costos, muro["concepto"]))["versiones"]
    assert borrador["renglones"][0]["costo_unitario"] is None and borrador["renglones"][0]["importe"] is None
    r = await costos.post(url, json={**cuerpo, "renglones": [_renglon("NO-EXISTE", "1")]})
    assert r.status_code == 422 and "NO-EXISTE" in r.json()["detail"]


async def test_no_se_autoriza_a_ciegas_si_la_matriz_cambio_despues(
    muro: dict[str, str], escenario: Escenario, control: httpx.AsyncClient, costos: httpx.AsyncClient
) -> None:
    v = (
        await costos.post(f"{API}/{muro['concepto']}/versiones", json={"motivo": "Sube", "enviar": True, "renglones": [_renglon("BLOCK", "11", "8")]})
    ).json()["id"]
    await _sql("update explosion set cantidad = 7 where concepto_id = :c and orden = 0", c=muro["concepto"])
    r = await control.post(f"{API}/versiones/{v}/autorizar")
    assert r.status_code == 409 and "cambió después" in r.json()["detail"]


async def test_un_cambio_de_parametros_deja_dos_activas_y_control_elige_la_principal(
    muro: dict[str, str], control: httpx.AsyncClient, costos: httpx.AsyncClient
) -> None:
    elemento = (
        await control.post("/api/v1/elementos-parametricos", json={"clave": "K-CG", "nombre": "Castillo", "tipo": "castillo"})
    ).json()["id"]
    url = f"/api/v1/elementos-parametricos/{elemento}"
    r = await control.put(f"{url}/conceptos/{muro['concepto']}", json={"unidad": "pza", "toma": {"concreto": True, "acero": True}})
    assert r.status_code == 204, r.text
    assert (await control.patch(url, json={"parametros": {"alto": 2.8}})).status_code == 204

    [pendiente, primera] = (await _detalle(costos, muro["concepto"]))["versiones"]
    assert (pendiente["estado"], primera["estado"], primera["es_principal"]) == ("precio_por_actualizar", "activa", True)
    assert pendiente["parametros"]["parametros"]["alto"] == 2.8 and "alto" in pendiente["motivo"]
    assert (await _fila(costos))["por_actualizar"] == 1

    # Un precio publicado por otro lado no da por revisado el de los parámetros nuevos.
    assert (await control.post(f"/api/v1/conceptos/{muro['concepto']}/cpu", json={"precio_unitario": "105", "precio_destajo": "20"})).status_code == 201
    assert (await _fila(costos))["por_actualizar"] == 1

    # Costos parte de la matriz que rige, aunque esa versión no tenga la suya.
    r = await costos.post(
        f"{API}/{muro['concepto']}/versiones",
        json={"version_id": pendiente["id"], "motivo": "Más alto", "enviar": True, "precio_unitario": "130", "precio_destajo": "25"},
    )
    assert r.status_code == 201 and r.json()["id"] == pendiente["id"], r.text
    assert (await control.post(f"{API}/versiones/{pendiente['id']}/autorizar")).status_code == 204
    fila = await _fila(costos)
    assert (fila["activas"], float(fila["precio_unitario"]), fila["por_actualizar"], fila["elemento_clave"]) == (2, 130.0, 0, "K-CG")

    # Control vuelve a la de antes: cambia el precio que rige sin perder ninguna.
    anterior = next(v for v in (await _detalle(control, muro["concepto"]))["versiones"] if v["estado"] == "activa" and not v["es_principal"])
    assert (await control.post(f"{API}/versiones/{pendiente['id']}/retirar")).status_code == 409  # es la principal
    assert (await control.post(f"{API}/versiones/{anterior['id']}/principal")).status_code == 204
    fila = await _fila(costos)
    assert (fila["activas"], float(fila["precio_unitario"])) == (2, 105.0)
    assert (await control.post(f"{API}/versiones/{pendiente['id']}/retirar")).status_code == 204
    assert (await _fila(costos))["activas"] == 1


async def test_lo_que_prepara_control_entra_en_vigor_y_estrena_precio(
    muro: dict[str, str], escenario: Escenario, control: httpx.AsyncClient
) -> None:
    """Un concepto sin precio, con una matriz anidada: la matriz se costea explotándola."""
    concepto = str(uuid.uuid4())
    await _sql("insert into concepto (id, org_id, tipo, clave, descripcion) values (:c, :o, 'concepto', 'BARDA', 'Barda')", c=concepto, o=str(escenario.org_id))
    fila = await _fila(control, "BARDA")
    assert (fila["precio_unitario"], fila["activas"]) == (None, 0)
    r = await control.post(
        f"{API}/{concepto}/versiones",
        json={"motivo": "Primer precio", "enviar": True, "renglones": [_renglon("MURO", "2", categoria="matriz", tipo="concepto"), _renglon("ACERO", "3")]},
    )
    assert r.status_code == 201, r.text
    fila = await _fila(control, "BARDA")
    assert (float(fila["precio_unitario"]), float(fila["precio_destajo"]), fila["version"]) == (215.0, 40.0, 1)
    # Un concepto no se contiene a sí mismo, ni a través de otro.
    r = await control.post(
        f"{API}/{muro['concepto']}/versiones",
        json={"motivo": "Ciclo", "enviar": True, "renglones": [_renglon("BARDA", "1", categoria="matriz", tipo="concepto")]},
    )
    assert r.status_code == 422, r.text


async def test_calculado_hoy_dice_cuando_subio_un_insumo(muro: dict[str, str], costos: httpx.AsyncClient) -> None:
    await _sql("update insumo set costo_base_actualizado = 10 where id = :i", i=muro["block"])
    d = await _detalle(costos, muro["concepto"])
    assert float(d["calculado_hoy"]) == 120.0 and float(d["versiones"][0]["precio_unitario"]) == 100.0
    block = d["versiones"][0]["renglones"][0]
    assert float(block["costo_de_catalogo"]) == 10.0 and block["insumo_id"] == muro["block"]


async def test_proyectos_consulta_y_no_escribe(
    muro: dict[str, str], proyectos: httpx.AsyncClient, contexto_residente: ContextoSesion
) -> None:
    assert (await _fila(proyectos))["version"] == 1
    r = await proyectos.post(f"{API}/{muro['concepto']}/versiones", json={"motivo": "No debo", "enviar": True, "precio_unitario": "1", "precio_destajo": "0"})
    assert r.status_code == 403
    assert (await proyectos.get("/api/v1/obras")).json() == []
    async with _cliente(contexto_residente) as residente:
        assert (await residente.get(API)).status_code == 403


async def test_borrar_un_concepto_se_lleva_sus_versiones(muro: dict[str, str]) -> None:
    await _sql("delete from concepto where id = :c", c=muro["concepto"])
    assert await _sql("select 1 from version_concepto where concepto_id = :c", c=muro["concepto"]) == []


async def test_el_primer_precio_parte_de_la_composicion_que_ya_tiene(muro: dict[str, str], costos: httpx.AsyncClient, control: httpx.AsyncClient) -> None:
    await _sql("delete from cpu where concepto_id = :c", c=muro["concepto"])
    await _sql("delete from version_concepto where concepto_id = :c", c=muro["concepto"])
    await _sql("delete from explosion where concepto_id = :c", c=muro["concepto"])
    await _sql(
        "insert into explosion (org_id, concepto_id, tipo_hijo, insumo_id, categoria, cantidad) "
        "select org_id, :c, 'insumo', id, 'material', 3 from insumo where clave = 'BLOCK' "
        "and org_id = (select org_id from concepto where id = :c)",
        c=muro["concepto"],
    )
    detalle = await _detalle(costos, muro["concepto"])
    assert detalle["versiones"] == []
    [renglon] = detalle["composicion_sin_precio"]
    assert (renglon["clave"], Decimal(renglon["cantidad"])) == ("BLOCK", 3)
    r = await control.post(f"{API}/{muro['concepto']}/versiones", json={"motivo": "Primer precio", "enviar": True})
    assert r.status_code == 201, r.text
    detalle = await _detalle(costos, muro["concepto"])
    [primera] = detalle["versiones"]
    assert primera["es_principal"] and [x["clave"] for x in primera["renglones"]] == ["BLOCK"] and detalle["composicion_sin_precio"] == []
