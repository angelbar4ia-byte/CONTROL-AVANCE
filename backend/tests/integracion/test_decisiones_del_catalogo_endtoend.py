"""Presupuesto como catálogo guía, fase P4: las decisiones del usuario sobre el catálogo, contra Postgres real.

1. La clave de un artefacto la fija o la cambia SOLO Control de obra (403 claro para los demás, que proponen la suya en `clave_propuesta`).
2. La unidad y la familia del artefacto salen de catálogos propios por organización; Control de obra y Costos dan de alta y editan; el artefacto los referencia.
3. (Versiones de concepto: sin cambios; las cubre `test_versiones_de_concepto_por_parametro_endtoend`.)
4. La partida de una solicitud de concepto rechazada queda «por reasignar»; el residente (o Control de obra, al rechazar) le pone el concepto correcto y
   lo medido se conserva.
5. «Poner un concepto del catálogo en la obra» es de Control de obra y Costos; los demás roles reciben un 403 que lo explica.
6. El supervisor y el super intendente solicitan conceptos igual que los residentes; la revisión sigue siendo de Control de obra.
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

PLANTILLAS = "/api/v1/muro-plantillas"
UNIDADES = "/api/v1/artefacto-catalogos/unidades"
FAMILIAS = "/api/v1/artefacto-catalogos/familias"
SOLICITAR = "/api/v1/cuantificador/solicitudes-de-concepto"
PROPUESTAS = "/api/v1/propuestas-de-estructura"
PARTES = [{"nombre": "Cuerpo", "desde_m": "0", "hasta_m": "3", "rol": "cuerpo"}]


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
async def supervisor(contexto_supervisor: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_supervisor) as c:
        yield c


@pytest.fixture
async def super_intendente(contexto_super_intendente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_super_intendente) as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    usuario = uuid.uuid4()
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("insert into usuario (id, org_id, nombre, email, rol) values (:i, :o, 'Costos', :e, 'costos')"),
                {"i": str(usuario), "o": str(escenario.org_id), "e": f"costos-{usuario}@p4.mx"},
            )
    finally:
        await motor.dispose()
    async with _cliente(ContextoSesion(org_id=escenario.org_id, usuario_id=usuario, rol="costos")) as c:
        yield c


@pytest.fixture
async def catalogo(escenario: Escenario) -> dict[str, str]:
    """Un concepto medible (m²) que la obra no tiene, otro en m³ y la unidad m² para pedir uno nuevo."""
    await unidades_canonicas(escenario.org_id)
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            org = {"o": str(escenario.org_id)}
            m2 = (await c.execute(text("select id from unidad where org_id = :o and clave = 'm2'"), org)).scalar_one()
            m3 = (await c.execute(text("select id from unidad where org_id = :o and clave = 'm3'"), org)).scalar_one()
            ids = {"m2": str(m2), "m3": str(m3)}
            for clave, descripcion, unidad in (("MUR-9", "Muro de tabique rojo recocido", m2), ("MUR-8", "Muro de block", m2), ("CON-3", "Concreto", m3)):
                ident = uuid.uuid4()
                ids[clave] = str(ident)
                await c.execute(
                    text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :d, :u)"),
                    {"i": str(ident), "o": str(escenario.org_id), "k": clave, "d": descripcion, "u": str(unidad)},
                )
    finally:
        await motor.dispose()
    return ids


async def _contar(sql: str, **params: Any) -> int:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            return int((await c.execute(text(sql), params)).scalar_one())
    finally:
        await motor.dispose()


async def _plantilla(cliente: httpx.AsyncClient, **cambios: Any) -> httpx.Response:
    cuerpo = {
        "nombre": "Muro confinado tipo I", "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "partes": PARTES,
        "elementos": [{"ref": "K-1", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}],
    } | cambios
    return await cliente.post(PLANTILLAS, json=cuerpo)


# --- 1 · La clave del artefacto es solo de Control de obra -----------------------------------------------------------------------------


async def test_solo_control_de_obra_fija_la_clave_y_los_demas_la_proponen(control: httpx.AsyncClient, costos: httpx.AsyncClient) -> None:
    await control.post("/api/v1/semilla-de-confinado")
    # Costos no fija la clave al crear: 403 que dice a quién le toca y cómo proponer la suya.
    r = await _plantilla(costos, clave="MURO-CONF-01")
    assert r.status_code == 403 and "Control de obra" in r.json()["detail"] and "propuesta" in r.json()["detail"], r.text
    assert await _contar("select count(*) from muro_plantilla where clave = 'MURO-CONF-01'") == 0

    # Sí la propone: el artefacto nace sin clave definitiva y con la propuesta a la vista.
    propuesta = await _plantilla(costos, clave_propuesta="MURO-CONF-01")
    assert propuesta.status_code == 201, propuesta.text
    cuerpo = propuesta.json()
    assert (cuerpo["clave"], cuerpo["clave_propuesta"]) == (None, "MURO-CONF-01")

    # Costos tampoco la cambia después (aunque edite el artefacto): 403; y editar sin tocar la clave sí se puede.
    mismo = {k: cuerpo[k] for k in ("nombre", "tipo", "material", "ubicacion", "altura_m", "partes", "elementos", "acabado")}
    assert (await costos.put(f"{PLANTILLAS}/{cuerpo['id']}", json={**mismo, "clave": "OTRA-01"})).status_code == 403
    assert (await costos.put(f"{PLANTILLAS}/{cuerpo['id']}", json={**mismo, "notas": "Del Excel"})).status_code == 200

    # Control de obra fija la definitiva: la propuesta cumplió, la validación no se pierde y no nace versión.
    validada = await control.post(f"{PLANTILLAS}/{cuerpo['id']}/validar", json={"aceptar_alertas": True})
    assert validada.status_code == 200, validada.text
    fija = await control.put(f"{PLANTILLAS}/{cuerpo['id']}", json={**mismo, "notas": "Del Excel", "clave": "MUR-00010"})
    assert fija.status_code == 200, fija.text
    assert (fija.json()["clave"], fija.json()["clave_propuesta"], fija.json()["version_nueva"], fija.json()["validacion"]) == ("MUR-00010", None, False, "validada")

    # Costos edita la receta de la plantilla validada: nace la versión 2 y HEREDA la clave de Control (no la fija: la conserva).
    receta = await costos.put(f"{PLANTILLAS}/{cuerpo['id']}", json={**mismo, "notas": "Del Excel", "altura_m": "2.8"})
    assert receta.status_code == 200, receta.text
    assert (receta.json()["version"], receta.json()["version_nueva"], receta.json()["clave"]) == (2, True, "MUR-00010")
    # Pero no puede quitársela ni cambiársela en el mismo golpe.
    assert (await costos.put(f"{PLANTILLAS}/{receta.json()['id']}", json={**mismo, "altura_m": "2.8", "clave": None})).status_code == 403


async def test_control_de_obra_crea_con_clave_y_la_clave_sigue_siendo_unica(control: httpx.AsyncClient) -> None:
    await control.post("/api/v1/semilla-de-confinado")
    assert (await _plantilla(control, clave="MURO-CONF-01")).status_code == 201
    repetida = await _plantilla(control, nombre="Otro", clave="muro-conf-01")
    assert repetida.status_code == 422 and "clave" in repetida.text


async def test_la_base_tampoco_deja_fijar_la_clave_sin_ser_control_de_obra(escenario: Escenario) -> None:
    """El disparador de la 0207 es la red de seguridad de la regla: una escritura directa con el rol de Costos no la salta."""
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            ident = uuid.uuid4()
            await c.execute(
                text(
                    "insert into muro_plantilla (id, org_id, raiz_id, nombre, tipo, material, ubicacion) "
                    "values (:i, :o, :i, 'Directa', 'tabique', 'tabique_rojo', 'interior')"
                ),
                {"i": str(ident), "o": str(escenario.org_id)},
            )
            await c.execute(text("select set_config('app.org_id', :o, true), set_config('app.rol', 'costos', true)"), {"o": str(escenario.org_id)})
            with pytest.raises(Exception, match="Solo Control de obra fija"):
                async with c.begin_nested():
                    await c.execute(text("update muro_plantilla set clave = 'X-1' where id = :i"), {"i": str(ident)})
            await c.execute(text("select set_config('app.rol', 'control_obra', true)"))
            await c.execute(text("update muro_plantilla set clave = 'X-1' where id = :i"), {"i": str(ident)})
    finally:
        await motor.dispose()


# --- 2 · Catálogos de unidad y de familia ---------------------------------------------------------------------------------------------


async def test_los_catalogos_traen_lo_de_siempre_y_dan_de_alta_control_y_costos(
    control: httpx.AsyncClient, costos: httpx.AsyncClient, residente: httpx.AsyncClient
) -> None:
    await control.post("/api/v1/semilla-de-confinado")
    # Una organización nueva no trae semillas: la primera plantilla sin unidad ni familia da de alta m² y Muros sola.
    assert (await _plantilla(control)).status_code == 201
    assert [u["clave"] for u in (await residente.get(UNIDADES)).json()] == ["m²"]
    assert [f["nombre"] for f in (await residente.get(FAMILIAS)).json()] == ["Muros"]

    # Quién da de alta: Control de obra y Costos; el residente solo lee, con el motivo.
    sin_permiso = await residente.post(UNIDADES, json={"clave": "ml"})
    assert sin_permiso.status_code == 403 and "Control de obra y Costos" in sin_permiso.json()["detail"]
    assert (await residente.post(FAMILIAS, json={"nombre": "Bardas"})).status_code == 403
    ml = await control.post(UNIDADES, json={"clave": "ml", "nombre": "Metro lineal"})
    assert ml.status_code == 201 and ml.json()["nombre"] == "Metro lineal", ml.text
    bardas = await costos.post(FAMILIAS, json={"nombre": "Bardas"})
    assert bardas.status_code == 201, bardas.text

    # Sin duplicados (sin distinguir mayúsculas) y con datos válidos.
    assert (await costos.post(UNIDADES, json={"clave": "ML"})).status_code == 409
    assert (await control.post(FAMILIAS, json={"nombre": "bardas"})).status_code == 409
    assert (await control.post(UNIDADES, json={"clave": "m 2"})).status_code == 422
    assert (await control.post(FAMILIAS, json={"nombre": "   "})).status_code == 422

    # Editar: el artefacto sigue a la fila del catálogo.
    artefacto = await _plantilla(control, nombre="Barda de block", unidad_id=ml.json()["id"], familia_id=bardas.json()["id"])
    assert artefacto.status_code == 201, artefacto.text
    assert (artefacto.json()["unidad"], artefacto.json()["familia"]) == ("ml", "Bardas")
    renombrada = await control.put(f"{FAMILIAS}/{bardas.json()['id']}", json={"nombre": "Bardas y cercos"})
    assert renombrada.status_code == 200 and renombrada.json()["artefactos"] == 1, renombrada.text
    assert (await control.get(f"{PLANTILLAS}/{artefacto.json()['id']}")).json()["familia"] == "Bardas y cercos"
    assert (await residente.put(f"{UNIDADES}/{ml.json()['id']}", json={"clave": "mlin"})).status_code == 403
    assert (await control.put(f"{UNIDADES}/{uuid.uuid4()}", json={"clave": "mlin"})).status_code == 404


async def test_el_artefacto_solo_acepta_unidades_y_familias_del_catalogo(control: httpx.AsyncClient, costos: httpx.AsyncClient) -> None:
    await control.post("/api/v1/semilla-de-confinado")
    sin_alta = await _plantilla(control, unidad="pza")
    assert sin_alta.status_code == 422 and "catálogo" in sin_alta.text and "alta" in sin_alta.text, sin_alta.text
    assert (await _plantilla(control, familia="Techos")).status_code == 422
    assert (await _plantilla(control, unidad_id=str(uuid.uuid4()))).status_code == 422

    await costos.post(UNIDADES, json={"clave": "pza"})
    await costos.post(FAMILIAS, json={"nombre": "Techos"})
    ok = await _plantilla(control, unidad="PZA", familia="techos")
    assert ok.status_code == 201, ok.text
    assert (ok.json()["unidad"], ok.json()["familia"]) == ("pza", "Techos")  # por texto, sin distinguir mayúsculas: queda la del catálogo


async def test_editar_sin_mencionar_unidad_ni_familia_las_conserva(control: httpx.AsyncClient) -> None:
    await control.post("/api/v1/semilla-de-confinado")
    await control.post(UNIDADES, json={"clave": "ml"})
    creada = (await _plantilla(control, unidad="ml")).json()
    cuerpo = {k: creada[k] for k in ("nombre", "tipo", "material", "ubicacion", "altura_m", "partes", "elementos", "acabado")}
    editada = await control.put(f"{PLANTILLAS}/{creada['id']}", json={**cuerpo, "notas": "x"})
    assert editada.status_code == 200 and (editada.json()["unidad"], editada.json()["familia"]) == ("ml", "Muros")
    # Cambiar solo la unidad es de catálogo: no crea versión aunque esté validada.
    await control.post(f"{PLANTILLAS}/{creada['id']}/validar", json={"aceptar_alertas": True})
    sola = await control.put(f"{PLANTILLAS}/{creada['id']}", json={**cuerpo, "notas": "x", "unidad": "m²"})
    assert sola.status_code == 200, sola.text
    assert (sola.json()["unidad"], sola.json()["version_nueva"], sola.json()["validacion"]) == ("m²", False, "validada")


# --- 4 · La partida de una solicitud rechazada queda «por reasignar» ----------------------------------------------------------------------


async def _medir(control: httpx.AsyncClient, obra_id: uuid.UUID, actividad: str) -> None:
    plano = await control.post(f"/api/v1/obras/{obra_id}/planos", json={"nombre": "Planta", "archivo_url": "planos/p.dwg"})
    assert plano.status_code == 201, plano.text
    traza = await control.post(
        f"/api/v1/planos/{plano.json()['id']}/trazos",
        json={
            "version_plano": 1, "fuente": "dwg", "geometria_wkt": "POLYGON((0 0, 4 0, 4 3, 0 3, 0 0))",
            "enlaces": [{"actividad_id": actividad, "medida": "area", "factor": "1"}],
        },
    )
    assert traza.status_code == 201, traza.text


async def _partida(control: httpx.AsyncClient, escenario: Escenario, actividad: str) -> dict[str, Any]:
    visibles = await control.get(f"/api/v1/obras/{escenario.obra_id}/actividades")
    return next(a for a in visibles.json() if a["id"] == actividad)  # type: ignore[no-any-return]


async def _medida(control: httpx.AsyncClient, escenario: Escenario, actividad: str) -> float:
    estado = (await control.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")).json()
    return float(next(n for n in estado if n["nodo_id"] == actividad)["cantidad_medida"])


async def test_la_partida_rechazada_queda_por_reasignar_y_el_residente_le_pone_el_concepto_correcto_sin_perder_lo_medido(
    residente: httpx.AsyncClient, control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]
) -> None:
    ruta = f"/api/v1/obras/{escenario.obra_id}/cuantificador/actividades"
    s = await residente.post(SOLICITAR, json={"clave": "JAR-002", "descripcion": "Jardinera", "unidad_id": catalogo["m2"], "obra_id": str(escenario.obra_id)})
    assert s.status_code == 201, s.text
    actividad = s.json()["actividad_id"]
    await _medir(control, escenario.obra_id, actividad)
    medida = await _medida(control, escenario, actividad)
    assert medida > 0
    # Mientras la solicitud está pendiente no se reasigna: no hay nada rechazado.
    pendiente = await residente.post(f"{ruta}/{actividad}/reasignar-concepto", json={"concepto_id": catalogo["MUR-9"]})
    assert pendiente.status_code == 409 and "por reasignar" in pendiente.json()["detail"]

    assert (await control.post(f"{PROPUESTAS}/{s.json()['solicitud_id']}/rechazar", json={"motivo": "Ya existe"})).status_code in (200, 204)
    partida = await _partida(control, escenario, actividad)
    assert partida["por_reasignar"] is True and partida["solicitud_de_concepto_estado"] == "rechazada"

    # Un concepto en otra unidad no sirve (lo medido está en m²) y el que no existe da 404.
    assert (await residente.post(f"{ruta}/{actividad}/reasignar-concepto", json={"concepto_id": catalogo["CON-3"]})).status_code == 409
    assert (await residente.post(f"{ruta}/{actividad}/reasignar-concepto", json={"concepto_id": str(uuid.uuid4())})).status_code == 404

    ok = await residente.post(f"{ruta}/{actividad}/reasignar-concepto", json={"concepto_id": catalogo["MUR-9"]})
    assert ok.status_code == 200, ok.text
    assert (ok.json()["actividad_id"], ok.json()["clave"]) == (actividad, "MUR-9")
    partida = await _partida(control, escenario, actividad)
    assert (partida["por_reasignar"], partida["concepto_clave"], partida["concepto_id"]) == (False, "MUR-9", catalogo["MUR-9"])
    # Es la misma partida: lo medido (trazos y enlaces) sigue ahí, y queda quién y cuándo reasignó.
    assert await _medida(control, escenario, actividad) == pytest.approx(medida)
    assert await _contar("select count(*) from actividad where id = :a and reasignada_por is not null and reasignada_en is not null", a=actividad) == 1
    # Ya no está por reasignar: no se reasigna dos veces.
    assert (await residente.post(f"{ruta}/{actividad}/reasignar-concepto", json={"concepto_id": catalogo["MUR-8"]})).status_code == 409


async def test_la_obra_que_ya_mide_el_concepto_no_lo_duplica_en_la_reasignacion(
    residente: httpx.AsyncClient, control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]
) -> None:
    ya = await control.post(f"/api/v1/obras/{escenario.obra_id}/cuantificador/conceptos/{catalogo['MUR-9']}/actividad")
    s = await residente.post(SOLICITAR, json={"clave": "JAR-003", "descripcion": "Otra", "unidad_id": catalogo["m2"], "obra_id": str(escenario.obra_id)})
    await control.post(f"{PROPUESTAS}/{s.json()['solicitud_id']}/rechazar", json={})
    r = await residente.post(
        f"/api/v1/obras/{escenario.obra_id}/cuantificador/actividades/{s.json()['actividad_id']}/reasignar-concepto", json={"concepto_id": catalogo["MUR-9"]}
    )
    assert r.status_code == 409 and "MUR-9" in r.json()["detail"], r.text
    assert ya.status_code == 200


async def test_control_de_obra_pone_el_concepto_correcto_al_rechazar(
    residente: httpx.AsyncClient, control: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str]
) -> None:
    s = await residente.post(SOLICITAR, json={"clave": "JAR-004", "descripcion": "Mal pedida", "unidad_id": catalogo["m2"], "obra_id": str(escenario.obra_id)})
    actividad = s.json()["actividad_id"]
    await _medir(control, escenario.obra_id, actividad)
    medida = await _medida(control, escenario, actividad)

    # Un concepto que no sirve (otra unidad) no rechaza nada: todo o nada.
    mal = await control.post(f"{PROPUESTAS}/{s.json()['solicitud_id']}/rechazar", json={"motivo": "x", "concepto_correcto_id": catalogo["CON-3"]})
    assert mal.status_code == 409, mal.text
    assert await _contar("select count(*) from propuesta_de_estructura where id = :p and estado = 'pendiente'", p=s.json()["solicitud_id"]) == 1

    bien = await control.post(f"{PROPUESTAS}/{s.json()['solicitud_id']}/rechazar", json={"motivo": "Es el MUR-9", "concepto_correcto_id": catalogo["MUR-9"]})
    assert bien.status_code in (200, 204), bien.text
    partida = await _partida(control, escenario, actividad)
    assert (partida["por_reasignar"], partida["concepto_clave"], partida["solicitud_de_concepto_estado"]) == (False, "MUR-9", "rechazada")
    assert await _medida(control, escenario, actividad) == pytest.approx(medida)


# --- 5 y 6 · Quién pone un concepto en la obra y quién solicita ------------------------------------------------------------------------------


async def test_poner_un_concepto_del_catalogo_en_la_obra_es_de_control_y_costos(
    residente: httpx.AsyncClient, supervisor: httpx.AsyncClient, super_intendente: httpx.AsyncClient, control: httpx.AsyncClient,
    costos: httpx.AsyncClient, escenario: Escenario, catalogo: dict[str, str],
) -> None:
    ruta = f"/api/v1/obras/{escenario.obra_id}/cuantificador/conceptos/{catalogo['MUR-9']}/actividad"
    for cliente in (residente, supervisor, super_intendente):
        r = await cliente.post(ruta)
        assert r.status_code == 403, r.text
        assert "Control de obra y Costos" in r.json()["detail"] and "Crear concepto" in r.json()["detail"]
    assert await _contar("select count(*) from actividad where concepto_id = :c", c=catalogo["MUR-9"]) == 0
    por_costos = await costos.post(ruta)
    assert por_costos.status_code == 200 and por_costos.json()["creada"] is True, por_costos.text
    por_control = await control.post(ruta)
    assert por_control.status_code == 200 and por_control.json()["creada"] is False  # idempotente: la misma partida


async def test_supervisor_y_super_intendente_solicitan_conceptos_y_control_de_obra_los_revisa(
    supervisor: httpx.AsyncClient, super_intendente: httpx.AsyncClient, control: httpx.AsyncClient, catalogo: dict[str, str]
) -> None:
    uno = await supervisor.post(SOLICITAR, json={"clave": "SUP-1", "descripcion": "Pedido del supervisor", "unidad_id": catalogo["m2"]})
    otro = await super_intendente.post(SOLICITAR, json={"clave": "SI-1", "descripcion": "Pedido del super intendente", "unidad_id": catalogo["m2"]})
    assert uno.status_code == 201 and otro.status_code == 201, (uno.text, otro.text)
    bandeja = {p["concepto_clave"]: p for p in (await control.get(f"{PROPUESTAS}/bandeja")).json()}
    assert bandeja["SUP-1"]["propuso_rol"] == "supervisor" and bandeja["SI-1"]["propuso_rol"] == "super_intendente"
    # La revisión sigue siendo de Control de obra: quien pidió no autoriza ni rechaza.
    assert (await supervisor.post(f"{PROPUESTAS}/{bandeja['SUP-1']['id']}/autorizar", json={"prefijo": "EST"})).status_code == 403
    assert (await super_intendente.post(f"{PROPUESTAS}/{bandeja['SI-1']['id']}/rechazar", json={})).status_code == 403
