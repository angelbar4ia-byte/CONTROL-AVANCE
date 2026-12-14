"""Solicitud de cambio capturada sobre el plano, de punta a punta contra Postgres real (0199 y 0200; fase S2).

Lo que solo se ve cruzando router -> caso de uso -> repositorios -> RLS:

 1. el residente marca sobre el plano y se arma su BORRADOR con una línea por objetivo; las marcas del mismo objetivo suman en una sola línea;
 2. **marcar no cambia el proyecto**: no hay `trazo` ni `enlace_cuantificacion`, `cant_base` y `cant_autorizada` siguen igual y la cuantificación de la obra no se mueve;
 3. la medida cabe en la unidad (un m² no se marca con un conteo) y sin escala no se mide;
 4. una parte ya autorizada o asignada **avisa**, no se reabre y su estado no cambia;
 5. deshacer una marca recalcula la línea; la última se lleva la línea;
 6. enviar exige motivo y la justificación de cada línea; el borrador no aparece en la bandeja ni se resuelve;
 7. al autorizar, el total de «más cantidad» se calcula sobre el techo de ESE momento (otra solicitud autorizada entre tanto no deja la cifra vieja) y `cant_base` no se toca;
 8. lo del catálogo y lo fuera de catálogo se dan de alta con lo marcado;
 9. solo el residente marca; solo él ve su borrador; otra organización no ve nada.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario, quitar_escala


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def supervisor(contexto_supervisor: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_supervisor) as c:
        yield c


@pytest.fixture
async def ajeno(contexto_ajeno: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_ajeno) as c:
        yield c


async def _admin(sql: str, **params: object) -> list[tuple]:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            resultado = await conn.execute(text(sql), params)
            return [tuple(f) for f in resultado.fetchall()] if resultado.returns_rows else []
    finally:
        await engine.dispose()


@pytest.fixture
async def catalogo(escenario: Escenario) -> dict[str, uuid.UUID]:
    """Unidades m² y pza, un concepto del catálogo en m², y la actividad del escenario con concepto en m² (para que la medida deba caber en su unidad)."""
    m2, pza, concepto, concepto_act = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sufijo = m2.hex[:6]
    org = str(escenario.org_id)
    await _admin("insert into unidad (id, org_id, clave, nombre) values (:i, :o, 'm2', 'Metro cuadrado')", i=str(m2), o=org)
    await _admin("insert into unidad (id, org_id, clave, nombre) values (:i, :o, 'pza', 'Pieza')", i=str(pza), o=org)
    await _admin(
        "insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, 'Aplanado fino', :u)",
        i=str(concepto), o=org, k=f"ACA-{sufijo}", u=str(m2),
    )
    await _admin(
        "insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, 'Muro de tabique', :u)",
        i=str(concepto_act), o=org, k=f"MUR-{sufijo}", u=str(m2),
    )
    await _admin("update actividad set concepto_id = :c where id = :a", c=str(concepto_act), a=str(escenario.actividad_id))
    return {"m2": m2, "pza": pza, "concepto": concepto}


@pytest.fixture
async def plano(escenario: Escenario, residente: httpx.AsyncClient) -> str:
    r = await residente.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "Planta baja", "archivo_url": "planos/pb.dwg"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _rect(x1: float, y1: float, x2: float, y2: float) -> str:
    return f"POLYGON(({x1} {y1},{x2} {y1},{x2} {y2},{x1} {y2},{x1} {y1}))"


def _marca(objetivo: dict, wkt: str, medida: str = "area", factor: str = "1") -> dict:
    return {"objetivo": objetivo, "geometria_wkt": wkt, "medida": medida, "factor": factor}


def _extra(escenario: Escenario) -> dict:
    return {"tipo": "extra_catalogo", "actividad_id": str(escenario.actividad_id)}


async def _marcar(c: httpx.AsyncClient, plano: str, cuerpo: dict) -> dict:
    r = await c.post(f"/api/v1/planos/{plano}/marcas-de-solicitud", json=cuerpo)
    assert r.status_code == 201, r.text
    return r.json()


async def _borrador(c: httpx.AsyncClient, escenario: Escenario) -> dict | None:
    r = await c.get(f"/api/v1/obras/{escenario.obra_id}/solicitud-borrador")
    assert r.status_code == 200, r.text
    return r.json()


async def test_marcar_arma_el_borrador_y_suma_por_objetivo_sin_tocar_el_proyecto(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient
) -> None:
    assert await _borrador(residente, escenario) is None

    primera = await _marcar(residente, plano, _marca(_extra(escenario), _rect(0, 0, 10, 4)))
    assert Decimal(primera["cantidad_de_la_marca"]) == 40
    assert Decimal(primera["cantidad_medida"]) == 40
    # Más cantidad: lo marcado se AGREGA a lo que la actividad ya tiene (base 100): el total que se pide es 140.
    assert Decimal(primera["total_pedido"]) == 140

    segunda = await _marcar(residente, plano, _marca(_extra(escenario), _rect(20, 0, 25, 4)))
    assert segunda["linea_id"] == primera["linea_id"], "el mismo objetivo es la misma línea"
    assert segunda["solicitud_id"] == primera["solicitud_id"]
    assert Decimal(segunda["cantidad_medida"]) == 60
    assert Decimal(segunda["total_pedido"]) == 160

    borrador = await _borrador(residente, escenario)
    assert borrador is not None
    assert borrador["solicitud"]["estatus"] == "borrador"
    [renglon] = borrador["renglones"]
    assert renglon["marcas"] == 2 and renglon["origen"] == "plano" and renglon["nueva"] is False
    assert Decimal(renglon["proyecto"]) == 100
    assert Decimal(renglon["agrega"]) == 60
    assert Decimal(renglon["con_solicitud"]) == 160
    assert borrador["ubicaciones"][0]["plano_id"] == plano

    # EL PROYECTO NO CAMBIA: ni trazo ni enlace de cuantificación, ni la base, ni el techo, ni lo medido de la obra.
    assert (await _admin("select count(*) from trazo where org_id = :o", o=str(escenario.org_id)))[0][0] == 0
    assert (await _admin("select count(*) from enlace_cuantificacion where org_id = :o", o=str(escenario.org_id)))[0][0] == 0
    fila = (await _admin("select cant_base, cant_autorizada from actividad where id = :a", a=str(escenario.actividad_id)))[0]
    assert fila[0] == 100 and fila[1] is None
    nodos = (await residente.get(f"/api/v1/obras/{escenario.obra_id}/cuantificacion")).json()
    assert all(Decimal(str(n["cantidad_medida"])) == 0 for n in nodos if n["nodo_id"] == str(escenario.actividad_id))
    assert (await residente.get(f"/api/v1/planos/{plano}/trazos")).json()["features"] == []

    # Las marcas salen para pintarse en su capa propia.
    marcas = (await residente.get(f"/api/v1/planos/{plano}/marcas-de-solicitud")).json()
    assert len(marcas) == 2 and {Decimal(m["cantidad"]) for m in marcas} == {Decimal(40), Decimal(20)}
    assert marcas[0]["geometry"]["type"] == "Polygon"


async def test_la_medida_tiene_que_caber_en_la_unidad_y_el_plano_estar_a_escala(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient
) -> None:
    # Un concepto en m² no se marca con un conteo.
    r = await residente.post(
        f"/api/v1/planos/{plano}/marcas-de-solicitud", json=_marca(_extra(escenario), "POINT(1 1)", "conteo")
    )
    assert r.status_code == 422 and "m2" in r.text
    # Una marca que no mide nada no se guarda.
    r = await residente.post(
        f"/api/v1/planos/{plano}/marcas-de-solicitud", json=_marca(_extra(escenario), "POLYGON((0 0,1 0,2 0,0 0))")
    )
    assert r.status_code == 422
    assert await _borrador(residente, escenario) is None, "un rechazo no deja ni el borrador"

    # Sin escala no se mide un área; un conteo no la necesita (pero el m² no lo admite: se prueba con una pieza fuera de catálogo).
    await quitar_escala(plano)
    r = await residente.post(f"/api/v1/planos/{plano}/marcas-de-solicitud", json=_marca(_extra(escenario), _rect(0, 0, 3, 3)))
    assert r.status_code == 422 and "escala" in r.text
    fuera = {"tipo": "fuera_catalogo", "descripcion": "Registro pluvial", "unidad_id": str(catalogo["pza"])}
    ok = await _marcar(residente, plano, _marca(fuera, "POINT(5 5)", "conteo"))
    assert Decimal(ok["cantidad_medida"]) == 1


async def test_la_escala_del_plano_y_el_factor_se_aplican_como_en_un_enlace(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient
) -> None:
    await _admin("update plano set escala_m_por_unidad = 0.5 where id = :p", p=plano)
    # 10 × 4 unidades de plano a 0.5 m cada una = 5 × 2 m = 10 m²; con factor 2 (p. ej. dos caras) = 20.
    r = await _marcar(residente, plano, _marca(_extra(escenario), _rect(0, 0, 10, 4), factor="2"))
    assert Decimal(r["cantidad_de_la_marca"]) == 20
    # Una línea en m² sobre un concepto en m²: largo × altura vía el factor (3 m de altura).
    linea = _marca(_extra(escenario), "LINESTRING(0 0,10 0)", "longitud", factor="3")
    r2 = await _marcar(residente, plano, linea)
    assert Decimal(r2["cantidad_de_la_marca"]) == Decimal("15")  # 10 u × 0.5 m = 5 m × 3


async def test_una_parte_ya_autorizada_avisa_y_no_se_reabre(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient
) -> None:
    await _marcar(residente, plano, _marca(_extra(escenario), _rect(0, 0, 5, 5)))
    # Aún se está cuantificando: sin aviso.
    [renglon] = (await _borrador(residente, escenario))["renglones"]  # type: ignore[index]
    assert renglon["aviso_de_parte"] is None

    # La actividad no tiene etapa: su parte es «sin_etapa:-». Se autoriza (y luego se asigna).
    for estado in ("autorizada", "asignada"):
        await _admin("delete from parte_estado where obra_id = :b", b=str(escenario.obra_id))
        await _admin(
            "insert into parte_estado (org_id, obra_id, clave, estado) values (:o, :b, 'sin_etapa:-', cast(:e as estado_parte))",
            o=str(escenario.org_id), b=str(escenario.obra_id), e=estado,
        )
        borrador = await _borrador(residente, escenario)
        [renglon] = borrador["renglones"]  # type: ignore[index]
        assert renglon["aviso_de_parte"]["estado"] == estado
        assert "convive" in renglon["aviso_de_parte"]["texto"]
        assert borrador["n_con_aviso"] == 1  # type: ignore[index]

    # Marcar más NO reabre la parte ni cambia su estado.
    await _marcar(residente, plano, _marca(_extra(escenario), _rect(6, 6, 8, 8)))
    estado = (await _admin("select estado::text from parte_estado where obra_id = :b", b=str(escenario.obra_id)))[0][0]
    assert estado == "asignada"


async def test_deshacer_una_marca_recalcula_y_la_ultima_se_lleva_la_linea(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient
) -> None:
    a = await _marcar(residente, plano, _marca(_extra(escenario), _rect(0, 0, 10, 4)))
    b = await _marcar(residente, plano, _marca(_extra(escenario), _rect(20, 0, 25, 4)))

    assert (await residente.delete(f"/api/v1/marcas-de-solicitud/{b['marca_id']}")).status_code == 204
    [renglon] = (await _borrador(residente, escenario))["renglones"]  # type: ignore[index]
    assert Decimal(renglon["agrega"]) == 40 and Decimal(renglon["con_solicitud"]) == 140 and renglon["marcas"] == 1

    assert (await residente.delete(f"/api/v1/marcas-de-solicitud/{a['marca_id']}")).status_code == 204
    assert (await _borrador(residente, escenario))["renglones"] == []  # type: ignore[index]
    assert (await _admin("select count(*) from solicitud_cambio_linea where org_id = :o", o=str(escenario.org_id)))[0][0] == 0


async def test_enviar_exige_motivo_y_justificacion_y_el_borrador_no_es_de_control(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    marca = await _marcar(residente, plano, _marca(_extra(escenario), _rect(0, 0, 10, 4)))
    sid, lid = marca["solicitud_id"], marca["linea_id"]

    # El borrador no aparece en ninguna bandeja ni se resuelve.
    assert (await control.get("/api/v1/solicitudes-cambio")).json() == []
    assert (await residente.get("/api/v1/solicitudes-cambio")).json() == []
    r = await control.post(f"/api/v1/solicitudes-cambio/{sid}/resolver", json={"autorizada": False, "nota": "no"})
    assert r.status_code == 404 and "borrador" in r.text

    # Sin motivo, sin justificación: no se envía.
    r = await residente.post(f"/api/v1/solicitudes-cambio/{sid}/enviar")
    assert r.status_code == 422 and "motivo" in r.text
    r = await residente.patch(f"/api/v1/solicitudes-cambio/{sid}/borrador", json={"motivo": "Faltó el eje 3"})
    assert r.status_code == 204
    r = await residente.post(f"/api/v1/solicitudes-cambio/{sid}/enviar")
    assert r.status_code == 422 and "justificación" in r.text
    r = await residente.patch(
        f"/api/v1/solicitudes-cambio/{sid}/borrador",
        json={"causa_propuesta": "omision_de_proyecto", "cambia_causa": True, "lineas": [{"linea_id": lid, "justificacion": "Falta el eje 3"}]},
    )
    assert r.status_code == 204
    r = await residente.patch(f"/api/v1/solicitudes-cambio/{sid}/borrador", json={"causa_propuesta": "inventada", "cambia_causa": True})
    assert r.status_code == 422

    assert (await residente.post(f"/api/v1/solicitudes-cambio/{sid}/enviar")).status_code == 204
    assert await _borrador(residente, escenario) is None, "ya no es un borrador"
    lista = (await control.get("/api/v1/solicitudes-cambio")).json()
    assert [s["id"] for s in lista] == [sid] and lista[0]["estatus"] == "solicitada" and lista[0]["causa_propuesta"] == "omision_de_proyecto"

    # Una solicitud enviada ya no se edita, no se descarta y sus marcas no se deshacen: es lo que Control está leyendo.
    assert (await residente.patch(f"/api/v1/solicitudes-cambio/{sid}/borrador", json={"motivo": "otro"})).status_code == 422
    assert (await residente.delete(f"/api/v1/solicitudes-cambio/{sid}/borrador")).status_code == 422
    assert (await residente.delete(f"/api/v1/marcas-de-solicitud/{marca['marca_id']}")).status_code == 422

    # Control la ve contra el proyecto, con el aviso y el costo.
    diferencia = (await control.get(f"/api/v1/solicitudes-cambio/{sid}/diferencia")).json()
    assert Decimal(diferencia["renglones"][0]["agrega"]) == 40
    # Las líneas de S1 traen el origen y lo medido.
    lineas = (await control.get(f"/api/v1/solicitudes-cambio/{sid}/lineas")).json()
    assert lineas[0]["origen"] == "plano" and Decimal(lineas[0]["cantidad_medida"]) == 40


async def test_autorizar_calcula_el_total_sobre_el_techo_de_ese_momento_y_no_toca_la_base(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    extra = await _marcar(residente, plano, _marca(_extra(escenario), _rect(0, 0, 10, 6)))  # +60
    alta = await _marcar(residente, plano, _marca({"tipo": "alta_catalogo", "concepto_id": str(catalogo["concepto"])}, _rect(0, 10, 5, 12)))  # 10 m²
    fuera = await _marcar(
        residente, plano, _marca({"tipo": "fuera_catalogo", "descripcion": "Demoler muro", "unidad_id": str(catalogo["m2"])}, _rect(0, 20, 3, 23))
    )  # 9 m²
    sid = extra["solicitud_id"]
    assert alta["solicitud_id"] == fuera["solicitud_id"] == sid
    lineas = (await _borrador(residente, escenario))["renglones"]  # type: ignore[index]
    assert {ln["tipo"] for ln in lineas} == {"extra_catalogo", "alta_catalogo", "fuera_catalogo"}
    justificar = [{"linea_id": ln["id"], "justificacion": f"Falta: {ln['descripcion']}"} for ln in lineas]
    await residente.patch(f"/api/v1/solicitudes-cambio/{sid}/borrador", json={"motivo": "Eje 3 y un muro nuevo", "lineas": justificar})
    assert (await residente.post(f"/api/v1/solicitudes-cambio/{sid}/enviar")).status_code == 204

    # Otra solicitud ya subió el techo de la actividad a 130 mientras ésta esperaba: el total se calcula sobre ESE techo.
    await _admin("update actividad set cant_autorizada = 130 where id = :a", a=str(escenario.actividad_id))

    r = await control.post(
        f"/api/v1/solicitudes-cambio/{sid}/resolver",
        json={
            "autorizada": True,
            "causa": "omision_de_proyecto",
            "impacto": "Lo paga la empresa",
            "orden_cambio": "OC-S2-1",
            # Lo fuera de catálogo no trae precio: lo fija Control al autorizar la línea.
            "lineas": [
                {"linea_id": ln["id"], "autorizada": True, "precio_unitario": "275"}
                for ln in lineas
                if ln["tipo"] == "fuera_catalogo"
            ],
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["controles_abiertos"] == 3

    act = (await _admin("select cant_base, cant_autorizada from actividad where id = :a", a=str(escenario.actividad_id)))[0]
    assert act[0] == 100, "cant_base nunca se toca"
    assert act[1] == 190, "130 que ya estaban autorizados + 60 marcados"
    nuevas = await _admin("select descripcion, cant_base, extra from actividad where obra_id = :b and extra", b=str(escenario.obra_id))
    cantidades = sorted(Decimal(str(n[1])) for n in nuevas)
    assert cantidades == [Decimal(9), Decimal(10)], "lo del catálogo y lo fuera de catálogo se dan de alta con lo marcado"
    assert any(n[0] == "Demoler muro" for n in nuevas)
    # Lo que se firmó queda en la línea.
    [linea_extra] = [ln for ln in (await control.get(f"/api/v1/solicitudes-cambio/{sid}/lineas")).json() if ln["tipo"] == "extra_catalogo"]
    assert Decimal(linea_extra["cantidad"]) == 190 and Decimal(linea_extra["cantidad_medida"]) == 60
    # Aun autorizada, la solicitud no tocó ni un trazo ni un enlace.
    assert (await _admin("select count(*) from enlace_cuantificacion where org_id = :o", o=str(escenario.org_id)))[0][0] == 0


async def test_solo_el_residente_marca_y_solo_ve_lo_suyo(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient, control: httpx.AsyncClient,
    supervisor: httpx.AsyncClient, ajeno: httpx.AsyncClient,
) -> None:
    cuerpo = _marca(_extra(escenario), _rect(0, 0, 4, 4))
    for otro in (control, supervisor):
        assert (await otro.post(f"/api/v1/planos/{plano}/marcas-de-solicitud", json=cuerpo)).status_code == 403
    assert (await ajeno.post(f"/api/v1/planos/{plano}/marcas-de-solicitud", json=cuerpo)).status_code in (403, 404)

    marca = await _marcar(residente, plano, cuerpo)
    # Control ve la solicitud contra el proyecto aunque sea borrador (su obra); otra organización, nada.
    assert (await control.get(f"/api/v1/solicitudes-cambio/{marca['solicitud_id']}/diferencia")).status_code == 200
    assert (await ajeno.get(f"/api/v1/solicitudes-cambio/{marca['solicitud_id']}/diferencia")).status_code == 404
    assert (await ajeno.get(f"/api/v1/planos/{plano}/marcas-de-solicitud")).json() == []
    assert (await control.get(f"/api/v1/planos/{plano}/marcas-de-solicitud")).json() == [], "sin decir cuál, es tu borrador y Control no tiene"
    # Una actividad de otra organización no se marca.
    fantasma = _marca({"tipo": "extra_catalogo", "actividad_id": str(uuid.uuid4())}, _rect(0, 0, 4, 4))
    assert (await residente.post(f"/api/v1/planos/{plano}/marcas-de-solicitud", json=fantasma)).status_code == 404


async def test_descartar_borra_el_borrador_con_sus_marcas(
    escenario: Escenario, catalogo: dict, plano: str, residente: httpx.AsyncClient
) -> None:
    marca = await _marcar(residente, plano, _marca(_extra(escenario), _rect(0, 0, 4, 4)))
    assert (await residente.delete(f"/api/v1/solicitudes-cambio/{marca['solicitud_id']}/borrador")).status_code == 204
    assert await _borrador(residente, escenario) is None
    assert (await _admin("select count(*) from solicitud_marca where org_id = :o", o=str(escenario.org_id)))[0][0] == 0
    fila = (await _admin("select cant_base, cant_autorizada from actividad where id = :a", a=str(escenario.actividad_id)))[0]
    assert fila[0] == 100 and fila[1] is None
