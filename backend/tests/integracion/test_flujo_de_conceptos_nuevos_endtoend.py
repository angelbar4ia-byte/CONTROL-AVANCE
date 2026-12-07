"""El flujo único de conceptos nuevos (fase 1.4), por HTTP contra Postgres real: el Cuantificador propone, Control de obra revisa en la bandeja y
autoriza (alta en el catálogo con la clave DEFINITIVA: la siguiente libre del prefijo de su capítulo, nunca EJ) o rechaza. Atómico bajo concurrencia."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, unidades_canonicas

PROP = "/api/v1/propuestas-de-estructura"


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


async def _usuario(escenario: Escenario, rol: str) -> uuid.UUID:
    usuario = uuid.uuid4()
    motor = create_async_engine(DATABASE_URL_ADMIN)
    async with motor.begin() as c:
        await c.execute(
            text("insert into usuario (id, org_id, nombre, email, rol) values (:i, :o, :n, :e, :r)"),
            {"i": str(usuario), "o": str(escenario.org_id), "n": rol, "e": f"{rol}-{usuario.hex[:8]}@t.mx", "r": rol},
        )
    await motor.dispose()
    return usuario


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    usuario = await _usuario(escenario, "costos")
    async with _cliente(ContextoSesion(org_id=escenario.org_id, usuario_id=usuario, rol="costos")) as c:
        yield c


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


async def _sql(escenario: Escenario, sentencia: str, **params: object) -> list[tuple]:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            r = await c.execute(text(sentencia), {"o": str(escenario.org_id), **params})
            return list(r.fetchall()) if r.returns_rows else []
    finally:
        await motor.dispose()


async def _unidades(escenario: Escenario) -> None:
    await unidades_canonicas(escenario.org_id)


async def _proponer(cliente: httpx.AsyncClient, descripcion: str = "Losa maciza por m2", **extra: object) -> httpx.Response:
    return await cliente.post(f"{PROP}/conceptos-nuevos", json={"descripcion": descripcion, "unidad": "m2", **extra})


async def _claves(escenario: Escenario) -> list[str]:
    return sorted(c for (c,) in await _sql(escenario, "select clave from concepto where org_id = :o and clave not like '%-00000'"))  # sin los anclas de capítulo


# --- El camino -------------------------------------------------------------------------------------------------------------------


async def test_costos_propone_control_lo_ve_en_la_bandeja_y_al_autorizar_recibe_la_siguiente_clave_del_capitulo(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    await _unidades(escenario)
    unidad = (await _sql(escenario, "select id from unidad where org_id = :o and clave = 'm2'"))[0][0]
    await _sql(
        escenario, "insert into concepto (org_id, clave, descripcion, unidad_id) values (:o, 'EST-02310', 'El mayor de EST', :u)", u=str(unidad)
    )
    r = await _proponer(costos, clave_provisional="EJ-800", prefijo="EST")
    assert r.status_code == 201, r.text
    [propuesta_id] = r.json()["creadas"]
    assert await _claves(escenario) == ["EST-02310"]  # proponer NO da de alta nada

    pendientes = (await control.get(f"{PROP}/bandeja")).json()
    [p] = [x for x in pendientes if x["id"] == propuesta_id]
    assert (p["concepto_clave"], p["estado"], p["prefijo"], p["descripcion"], p["unidad"]) == ("EJ-800", "pendiente", "EST", "Losa maciza por m2", "m2")

    capitulos = {c["prefijo"]: c for c in (await control.get(f"{PROP}/capitulos")).json()}
    assert capitulos["EST"]["siguiente_clave"] == "EST-02311" and capitulos["BAP"]["siguiente_clave"] == "BAP-00001"

    a = await control.post(f"{PROP}/{propuesta_id}/autorizar")
    assert a.status_code == 200, a.text
    assert a.json()["clave_definitiva"] == "EST-02311" and a.json()["version"] == 1
    assert await _claves(escenario) == ["EST-02310", "EST-02311"]
    assert not [c for c in await _claves(escenario) if c.startswith(("EJ-", "NUEVO-"))]
    [(descripcion, unidad_de_alta)] = await _sql(
        escenario, "select descripcion, unidad_id from concepto where org_id = :o and clave = 'EST-02311'"
    )
    assert descripcion == "Losa maciza por m2" and unidad_de_alta == unidad
    assert (await control.get(f"{PROP}/bandeja")).json() == [x for x in pendientes if x["id"] != propuesta_id]
    decididas = (await control.get(f"{PROP}/bandeja", params={"estado": "autorizada"})).json()
    assert [(x["id"], x["clave_definitiva"]) for x in decididas] == [(propuesta_id, "EST-02311")]


async def test_el_capitulo_se_elige_al_autorizar_y_nunca_puede_ser_ej(control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario) -> None:
    await _unidades(escenario)
    [pid] = (await _proponer(costos)).json()["creadas"]  # sin clave provisional: el sistema la da (NUEVO-…), sin capítulo sugerido
    sin_capitulo = await control.post(f"{PROP}/{pid}/autorizar")
    assert sin_capitulo.status_code == 422 and "capítulo" in sin_capitulo.text
    for malo in ("EJ", "NUEVO", "x", "ESTRUCTURA1"):
        r = await control.post(f"{PROP}/{pid}/autorizar", json={"prefijo": malo})
        assert r.status_code == 422, (malo, r.text)
    assert await _claves(escenario) == []
    ok = await control.post(f"{PROP}/{pid}/autorizar", json={"prefijo": "BAP"})
    assert ok.json()["clave_definitiva"] == "BAP-00001"
    assert (await _proponer(costos, clave_provisional="EJ-8", prefijo="EJ")).status_code == 422  # tampoco se propone con prefijo EJ


async def test_solo_control_de_obra_autoriza_o_rechaza_y_el_residente_no_propone(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario
) -> None:
    await _unidades(escenario)
    [pid] = (await _proponer(costos, prefijo="EST")).json()["creadas"]
    assert (await costos.post(f"{PROP}/{pid}/autorizar")).status_code == 403
    assert (await costos.post(f"{PROP}/{pid}/rechazar", json={})).status_code == 403
    assert (await residente.post(f"{PROP}/{pid}/autorizar")).status_code == 403
    assert (await _proponer(residente)).status_code == 403
    assert await _claves(escenario) == []
    assert [x["id"] for x in (await costos.get(f"{PROP}/bandeja")).json()] == [pid]  # Costos sí la ve


async def test_rechazar_no_da_de_alta_nada_y_deja_proponer_de_nuevo(control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario) -> None:
    await _unidades(escenario)
    [pid] = (await _proponer(costos, clave_provisional="EJ-810", prefijo="ALB")).json()["creadas"]
    r = await control.post(f"{PROP}/{pid}/rechazar", json={"motivo": "Ya existe ALB-00100"})
    assert r.status_code == 204, r.text
    assert await _claves(escenario) == []
    assert (await control.post(f"{PROP}/{pid}/autorizar")).status_code in (409, 422)  # ya decidida
    [rechazada] = (await control.get(f"{PROP}/bandeja", params={"estado": "rechazada"})).json()
    assert (rechazada["id"], rechazada["motivo"]) == (pid, "Ya existe ALB-00100")
    otra = await _proponer(costos, clave_provisional="EJ-810", prefijo="ALB")
    assert otra.status_code == 201 and len(otra.json()["creadas"]) == 1


async def test_proponer_la_misma_clave_dos_veces_es_idempotente(costos: httpx.AsyncClient, escenario: Escenario) -> None:
    await _unidades(escenario)
    primera = await _proponer(costos, clave_provisional="EJ-830", prefijo="ALB")
    segunda = await _proponer(costos, clave_provisional="EJ-830", prefijo="ALB")
    assert len(primera.json()["creadas"]) == 1 and segunda.json() == {"creadas": [], "omitidas": ["EJ-830"]}


async def test_la_unidad_desconocida_no_se_da_de_alta_y_la_propuesta_sigue_pendiente(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    [pid] = (await _proponer(costos, prefijo="EST")).json()["creadas"]  # el catálogo de esta org no tiene la unidad m2
    r = await control.post(f"{PROP}/{pid}/autorizar")
    assert r.status_code == 422 and "unidad" in r.text
    assert await _claves(escenario) == []
    assert [x["id"] for x in (await control.get(f"{PROP}/bandeja")).json()] == [pid]


# --- Concurrencia ----------------------------------------------------------------------------------------------------------------


async def test_n_propuestas_simultaneas_de_la_misma_clave_dejan_una(escenario: Escenario) -> None:
    await _unidades(escenario)
    usuario = await _usuario(escenario, "costos")
    contexto = ContextoSesion(org_id=escenario.org_id, usuario_id=usuario, rol="costos")
    clientes = [_cliente(contexto) for _ in range(8)]
    try:
        respuestas = await asyncio.gather(*(_proponer(c, clave_provisional="EJ-801", prefijo="EST") for c in clientes))
    finally:
        await asyncio.gather(*(c.aclose() for c in clientes))
    assert [r.status_code for r in respuestas] == [201] * 8
    assert sum(len(r.json()["creadas"]) for r in respuestas) == 1
    assert sum(len(r.json()["omitidas"]) for r in respuestas) == 7
    assert (await _sql(escenario, "select count(*) from propuesta_de_estructura where org_id = :o and upper(concepto_clave) = 'EJ-801'"))[0][0] == 1


async def test_n_autorizaciones_simultaneas_del_mismo_capitulo_dan_claves_distintas_y_consecutivas(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    await _unidades(escenario)
    ids = [(await _proponer(costos, f"Concepto {i}", clave_provisional=f"EJ-9{i:02d}", prefijo="EST")).json()["creadas"][0] for i in range(6)]
    clientes = [_cliente(contexto_control) for _ in ids]
    try:
        respuestas = await asyncio.gather(*(c.post(f"{PROP}/{pid}/autorizar") for c, pid in zip(clientes, ids, strict=True)))
    finally:
        await asyncio.gather(*(c.aclose() for c in clientes))
    assert [r.status_code for r in respuestas] == [200] * 6, [r.text for r in respuestas]
    claves = sorted(r.json()["clave_definitiva"] for r in respuestas)
    assert claves == [f"EST-{n:05d}" for n in range(1, 7)]
    assert await _claves(escenario) == claves


async def test_la_misma_propuesta_autorizada_a_la_vez_da_de_alta_un_solo_concepto(
    costos: httpx.AsyncClient, escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    await _unidades(escenario)
    [pid] = (await _proponer(costos, prefijo="EST")).json()["creadas"]
    clientes = [_cliente(contexto_control) for _ in range(6)]
    try:
        respuestas = await asyncio.gather(*(c.post(f"{PROP}/{pid}/autorizar") for c in clientes))
    finally:
        await asyncio.gather(*(c.aclose() for c in clientes))
    buenas = [r for r in respuestas if r.status_code == 200]
    assert len(buenas) == 1, [(r.status_code, r.text) for r in respuestas]
    assert all(r.status_code in (409, 422) for r in respuestas if r.status_code != 200)
    assert await _claves(escenario) == ["EST-00001"]


async def test_dos_autorizaciones_de_capitulos_distintos_no_se_estorban(
    costos: httpx.AsyncClient, escenario: Escenario, contexto_control: ContextoSesion
) -> None:
    await _unidades(escenario)
    a = (await _proponer(costos, "Uno", clave_provisional="EJ-840", prefijo="BAP")).json()["creadas"][0]
    b = (await _proponer(costos, "Dos", clave_provisional="EJ-850", prefijo="EST")).json()["creadas"][0]
    c1, c2 = _cliente(contexto_control), _cliente(contexto_control)
    try:
        r1, r2 = await asyncio.gather(c1.post(f"{PROP}/{a}/autorizar"), c2.post(f"{PROP}/{b}/autorizar"))
    finally:
        await asyncio.gather(c1.aclose(), c2.aclose())
    assert (r1.json()["clave_definitiva"], r2.json()["clave_definitiva"]) == ("BAP-00001", "EST-00001")


async def test_una_clave_tecleada_sugiere_su_propio_prefijo_pero_el_capitulo_debe_existir_en_el_catalogo(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    await _unidades(escenario)
    [pid] = (await _proponer(costos, clave_provisional="FIR-ESPECIAL")).json()["creadas"]
    [p] = [x for x in (await control.get(f"{PROP}/bandeja")).json() if x["id"] == pid]
    assert p["prefijo"] == "FIR"  # se sugiere el prefijo de lo tecleado; Control de obra lo confirma o lo cambia
    sin = await control.post(f"{PROP}/{pid}/autorizar")
    assert sin.status_code == 422 and "no existe en el catálogo" in sin.text  # FIR no es un capítulo del catálogo
    ok = await control.post(f"{PROP}/{pid}/autorizar", json={"prefijo": "ALB"})
    assert ok.json()["clave_definitiva"] == "ALB-00001"


async def test_el_capitulo_sugerido_sale_del_elemento_cuando_la_clave_no_dice_nada(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, escenario: Escenario
) -> None:
    await _unidades(escenario)
    [pid] = (await _proponer(costos, elemento_clave="EST-02170")).json()["creadas"]  # clave que da el sistema (NUEVO-…): no es un capítulo
    [p] = [x for x in (await control.get(f"{PROP}/bandeja")).json() if x["id"] == pid]
    assert p["prefijo"] == "EST"
    assert (await control.post(f"{PROP}/{pid}/autorizar")).json()["clave_definitiva"] == "EST-00001"


async def test_los_capitulos_salen_solo_del_catalogo(control: httpx.AsyncClient, escenario: Escenario) -> None:
    assert (await control.get(f"{PROP}/capitulos")).json() == []  # un catálogo sin conceptos no tiene capítulos
    await _unidades(escenario)
    prefijos = {c["prefijo"] for c in (await control.get(f"{PROP}/capitulos")).json()}
    assert {"EST", "BAP", "ALB"} <= prefijos and not prefijos & {"EJ", "NUEVO"}
