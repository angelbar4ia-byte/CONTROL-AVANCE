"""El catálogo guía del Cuantificador (fase P1) por HTTP contra Postgres real.

- Buscar en el catálogo completo, diciendo cuáles ya están en la obra.
- Poner un concepto del catálogo en la obra para medirlo: idempotente, sin cantidad de presupuesto.
- Solicitar un concepto nuevo: NO entra al catálogo, queda pendiente en la bandeja de Control de obra con la clave que capturó quien lo pide; se mide con
  la clave provisional y, al autorizar, la partida toma el concepto dado de alta (con la medida intacta); al rechazar, queda ligada a la solicitud rechazada.
- Medir lo que se acaba de poner en la obra suma por el camino de siempre (`aportes.py`): la cantidad medida del nodo cambia, la base sigue en cero.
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
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, unidades_canonicas

BUSCAR = "/api/v1/cuantificador/catalogo-de-conceptos"
SOLICITAR = "/api/v1/cuantificador/solicitudes-de-concepto"
PROPUESTAS = "/api/v1/propuestas-de-estructura"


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
async def catalogo(escenario: Escenario) -> dict[str, str]:
    """Unidades canónicas, un concepto medible (en m²) que la obra no tiene y la unidad m² para crear uno nuevo."""
    await unidades_canonicas(escenario.org_id)
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            m2 = (await c.execute(text("select id from unidad where org_id = :o and clave = 'm2'"), {"o": str(escenario.org_id)})).scalar_one()
            familia = uuid.uuid4()
            await c.execute(
                text("insert into familia (id, org_id, clave, nombre, aplica_a) values (:i, :o, 'FAM-C', 'Muros', 'concepto')"),
                {"i": str(familia), "o": str(escenario.org_id)},
            )
            concepto = uuid.uuid4()
            await c.execute(
                text("insert into concepto (id, org_id, clave, descripcion, unidad_id, familia_id) values (:i, :o, 'MUR-9', 'Muro de tabique rojo recocido', :u, :f)"),
                {"i": str(concepto), "o": str(escenario.org_id), "u": str(m2), "f": str(familia)},
            )
    finally:
        await motor.dispose()
    return {"m2": str(m2), "familia": str(familia), "concepto": str(concepto)}


async def _contar(sql: str, **params: Any) -> int:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            return int((await c.execute(text(sql), params)).scalar_one())
    finally:
        await motor.dispose()


async def test_buscar_trae_el_catalogo_completo_y_marca_lo_que_la_obra_ya_tiene(control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]) -> None:
    r = await control.get(BUSCAR, params={"q": "tabique", "obra_id": str(escenario.obra_id)})
    assert r.status_code == 200, r.text
    [fila] = r.json()
    assert fila["clave"] == "MUR-9" and fila["unidad"] == "m2" and fila["familia_clave"] == "FAM-C"
    assert fila["actividad_id"] is None  # la obra aún no lo tiene

    puesto = await control.post(f"/api/v1/obras/{escenario.obra_id}/cuantificador/conceptos/{catalogo['concepto']}/actividad")
    assert puesto.status_code == 200, puesto.text
    de_nuevo = await control.get(BUSCAR, params={"q": "mur-9", "obra_id": str(escenario.obra_id)})
    assert de_nuevo.json()[0]["actividad_id"] == puesto.json()["actividad_id"]
    sin_acentos = await control.get(BUSCAR, params={"q": "RECOCIDO"})
    assert [f["clave"] for f in sin_acentos.json()] == ["MUR-9"]


async def test_poner_en_la_obra_es_idempotente_y_nace_sin_cantidad(control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]) -> None:
    ruta = f"/api/v1/obras/{escenario.obra_id}/cuantificador/conceptos/{catalogo['concepto']}/actividad"
    primera = await control.post(ruta)
    segunda = await control.post(ruta)
    assert primera.json()["creada"] is True and segunda.json()["creada"] is False
    assert primera.json()["actividad_id"] == segunda.json()["actividad_id"]
    base = await _contar("select cant_base from actividad where id = :a", a=primera.json()["actividad_id"])
    assert base == 0
    visibles = await control.get(f"/api/v1/obras/{escenario.obra_id}/actividades")
    nueva = next(a for a in visibles.json() if a["id"] == primera.json()["actividad_id"])
    assert nueva["concepto_clave"] == "MUR-9" and nueva["unidad"] == "m2"


async def test_medir_lo_que_se_puso_en_la_obra_suma_por_el_camino_de_siempre(control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]) -> None:
    puesto = await control.post(f"/api/v1/obras/{escenario.obra_id}/cuantificador/conceptos/{catalogo['concepto']}/actividad")
    actividad = puesto.json()["actividad_id"]
    plano = await control.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "Planta", "archivo_url": "planos/p.dwg"})
    assert plano.status_code == 201, plano.text
    traza = await control.post(
        f"/api/v1/planos/{plano.json()['id']}/trazos",
        json={
            "version_plano": 1,
            "fuente": "dwg",
            "geometria_wkt": "POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))",
            "enlaces": [{"actividad_id": actividad, "medida": "area", "factor": "1"}],
        },
    )
    assert traza.status_code == 201, traza.text
    estado = await control.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")
    fila = next(n for n in estado.json() if n["nodo_id"] == actividad)
    assert float(fila["cantidad_medida"]) > 0 and float(fila["cant_base"]) == 0


async def _medir(control: httpx.AsyncClient, obra_id: uuid.UUID, actividad: str) -> None:
    plano = await control.post(f"/api/v1/obras/{obra_id}/planos", json={"nombre": "Planta", "archivo_url": "planos/p.dwg"})
    assert plano.status_code == 201, plano.text
    traza = await control.post(
        f"/api/v1/planos/{plano.json()['id']}/trazos",
        json={"version_plano": 1, "fuente": "dwg", "geometria_wkt": "POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))", "enlaces": [{"actividad_id": actividad, "medida": "area", "factor": "1"}]},
    )
    assert traza.status_code == 201, traza.text


async def test_solicitar_concepto_no_escribe_en_el_catalogo_y_se_mide_con_la_clave_provisional(
    residente: httpx.AsyncClient, control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]
) -> None:
    antes = await _contar("select count(*) from concepto")
    r = await residente.post(
        SOLICITAR,
        json={"clave": " jar-001 ", "descripcion": "Jardinera de block   con aplanado", "unidad_id": catalogo["m2"], "familia_id": catalogo["familia"], "obra_id": str(escenario.obra_id)},
    )
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert cuerpo["clave_provisional"] == "JAR-001" and cuerpo["actividad_id"]
    assert await _contar("select count(*) from concepto") == antes  # el catálogo oficial no se toca
    assert await _contar("select count(*) from propuesta_de_estructura where concepto_clave = 'JAR-001' and estado = 'pendiente' and clase = 'concepto_nuevo'") == 1

    # La partida se ve en la obra con la clave provisional, la unidad y el estado de la solicitud.
    visibles = await control.get(f"/api/v1/obras/{escenario.obra_id}/actividades")
    partida = next(a for a in visibles.json() if a["id"] == cuerpo["actividad_id"])
    assert partida["concepto_clave"] == "JAR-001" and partida["unidad"] == "m2"
    assert partida["solicitud_de_concepto_id"] == cuerpo["solicitud_id"] and partida["solicitud_de_concepto_estado"] == "pendiente"

    # Se mide con la clave provisional por el camino de siempre.
    await _medir(control, escenario.obra_id, cuerpo["actividad_id"])
    estado = (await control.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")).json()
    medida = next(n for n in estado if n["nodo_id"] == cuerpo["actividad_id"])["cantidad_medida"]
    assert float(medida) > 0

    # Control de obra la ve en su bandeja y la autoriza: la partida toma el concepto dado de alta y conserva lo medido.
    bandeja = (await control.get(f"{PROPUESTAS}/bandeja")).json()
    pendiente = next(p for p in bandeja if p["concepto_clave"] == "JAR-001")
    assert "familia Muros" in pendiente["resumen"] and pendiente["propuso_rol"] == "residente"
    autorizada = await control.post(f"{PROPUESTAS}/{pendiente['id']}/autorizar", json={"prefijo": "EST"})
    assert autorizada.status_code == 200, autorizada.text
    definitiva = autorizada.json()["clave_definitiva"]
    assert await _contar("select count(*) from concepto where clave = :k and familia_id = :f", k=definitiva, f=catalogo["familia"]) == 1
    visibles = await control.get(f"/api/v1/obras/{escenario.obra_id}/actividades")
    partida = next(a for a in visibles.json() if a["id"] == cuerpo["actividad_id"])
    assert partida["concepto_clave"] == definitiva and partida["solicitud_de_concepto_estado"] == "autorizada"
    estado = (await control.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")).json()
    assert next(n for n in estado if n["nodo_id"] == cuerpo["actividad_id"])["cantidad_medida"] == medida


async def test_rechazar_la_solicitud_deja_la_partida_ligada_con_su_estado(
    residente: httpx.AsyncClient, control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]
) -> None:
    r = await residente.post(SOLICITAR, json={"clave": "JAR-002", "descripcion": "Otra jardinera", "unidad_id": catalogo["m2"], "obra_id": str(escenario.obra_id)})
    assert r.status_code == 201, r.text
    rechazo = await control.post(f"{PROPUESTAS}/{r.json()['solicitud_id']}/rechazar", json={"motivo": "Ya existe algo parecido"})
    assert rechazo.status_code in (200, 204), rechazo.text
    visibles = await control.get(f"/api/v1/obras/{escenario.obra_id}/actividades")
    partida = next(a for a in visibles.json() if a["id"] == r.json()["actividad_id"])
    assert partida["solicitud_de_concepto_estado"] == "rechazada" and partida["concepto_clave"] == "JAR-002"
    assert await _contar("select count(*) from concepto where clave like 'EST-%' and descripcion = 'Otra jardinera'") == 0


async def test_solicitar_sin_obra_no_crea_partida_y_poner_uno_existente_no_pide_nada(
    control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]
) -> None:
    antes = await _contar("select count(*) from propuesta_de_estructura")
    r = await control.post(SOLICITAR, json={"clave": "JAR-003", "descripcion": "Una más", "unidad_id": catalogo["m2"]})
    assert r.status_code == 201 and r.json()["actividad_id"] is None
    assert await _contar("select count(*) from propuesta_de_estructura") == antes + 1
    await control.post(f"/api/v1/obras/{escenario.obra_id}/cuantificador/conceptos/{catalogo['concepto']}/actividad")
    assert await _contar("select count(*) from propuesta_de_estructura") == antes + 1  # medir uno que ya existe no pide nada


async def test_solicitar_valida_duplicados_y_datos(control: httpx.AsyncClient, residente: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]) -> None:
    misma_clave = await control.post(SOLICITAR, json={"clave": "mur-9", "descripcion": "Algo distinto", "unidad_id": catalogo["m2"]})
    assert misma_clave.status_code == 409 and "MUR-9" in misma_clave.json()["detail"]
    misma_descripcion = await control.post(SOLICITAR, json={"clave": "MUR-10", "descripcion": "muro de TABIQUE  rojo recocido", "unidad_id": catalogo["m2"]})
    assert misma_descripcion.status_code == 409 and "MUR-9" in misma_descripcion.json()["detail"]
    primera = await residente.post(SOLICITAR, json={"clave": "NUE-1", "descripcion": "Algo nuevo", "unidad_id": catalogo["m2"]})
    assert primera.status_code == 201
    repetida = await control.post(SOLICITAR, json={"clave": "nue-1", "descripcion": "Otra cosa", "unidad_id": catalogo["m2"]})
    assert repetida.status_code == 409
    assert (await control.post(SOLICITAR, json={"clave": "   ", "descripcion": "Algo", "unidad_id": catalogo["m2"]})).status_code == 422
    assert (await control.post(SOLICITAR, json={"clave": "X-1", "descripcion": "Algo", "unidad_id": str(uuid.uuid4())})).status_code == 404
    assert await _contar("select count(*) from propuesta_de_estructura where concepto_clave in ('MUR-10', 'X-1')") == 0


async def test_roles(escenario: Escenario, contexto_supervisor: ContextoSesion, catalogo: dict[str, str]) -> None:
    async with _cliente(contexto_supervisor) as supervisor:
        # P4: el supervisor solicita conceptos igual que el residente; buscar es lectura.
        assert (await supervisor.post(SOLICITAR, json={"clave": "SUP-1", "descripcion": "Algo", "unidad_id": catalogo["m2"]})).status_code == 201
        assert (await supervisor.get(BUSCAR, params={"q": "MUR"})).status_code == 200
        # P4: poner un concepto del catálogo en la obra es solo de Control de obra y Costos.
        puesto = await supervisor.post(f"/api/v1/obras/{escenario.obra_id}/cuantificador/conceptos/{catalogo['concepto']}/actividad")
        assert puesto.status_code == 403 and "Control de obra y Costos" in puesto.json()["detail"]
