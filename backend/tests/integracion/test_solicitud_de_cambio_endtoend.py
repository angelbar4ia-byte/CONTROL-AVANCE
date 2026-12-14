"""Solicitud de cambio (SOV de obra) de punta a punta contra Postgres real (0198).

Lo que solo se ve cruzando router -> caso de uso -> repositorios -> RLS:

 1. el residente solicita con líneas de tipos mezclados y no cambia nada en la
    obra: `cant_base`, `cant_autorizada` y el árbol siguen igual;
 2. Control de obra autoriza con causa, impacto y orden de cambio: **se abre un
    control de cambio por tipo y se aplica el efecto de siempre** (sube
    `cant_autorizada`, da de alta lo fuera de catálogo y lo del catálogo, sustituye);
    `cant_base` nunca se toca;
 3. rechazar deja el rastro (motivo, quién, cuándo) y no abre controles;
 4. solo el residente solicita y solo Control o el Super intendente resuelven;
 5. una solicitud ya resuelta no se resuelve dos veces (el costo no se duplica);
 6. si un control falla, la solicitud entera se deshace;
 7. `/controles-cambio` sigue viendo los controles que nacieron de la solicitud;
 8. otra organización no ve nada.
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
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    )


@pytest.fixture
async def residente(contexto_residente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_residente) as c:
        yield c


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture
async def super_intendente(
    contexto_super_intendente: ContextoSesion,
) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_super_intendente) as c:
        yield c


@pytest.fixture
async def ajeno(contexto_ajeno: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_ajeno) as c:
        yield c


@pytest.fixture
async def catalogo(escenario: Escenario) -> dict[str, uuid.UUID]:
    """Una unidad, un concepto del catálogo y una segunda actividad (la que una
    sustitución reemplaza), armados con el rol admin."""
    unidad, concepto, vieja = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sufijo = unidad.hex[:6]
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, :k, 'Metro cuadrado')"),
                {"i": str(unidad), "o": str(escenario.org_id), "k": f"m2{sufijo}"},
            )
            await conn.execute(
                text(
                    "insert into concepto (id, org_id, clave, descripcion, unidad_id) "
                    "values (:i, :o, :k, 'Aplanado fino', :u)"
                ),
                {"i": str(concepto), "o": str(escenario.org_id), "k": f"ACA-{sufijo}", "u": str(unidad)},
            )
            await conn.execute(
                text(
                    "insert into actividad (id, org_id, obra_id, descripcion, cant_base, cant_programada, cant_ejecutada) "
                    "values (:i, :o, :b, 'Muro de tabique', 40, 40, 10)"
                ),
                {"i": str(vieja), "o": str(escenario.org_id), "b": str(escenario.obra_id)},
            )
    finally:
        await engine.dispose()
    return {"unidad": unidad, "concepto": concepto, "vieja": vieja}


def _lineas(escenario: Escenario, catalogo: dict[str, uuid.UUID]) -> list[dict]:
    return [
        {
            "tipo": "extra_catalogo",
            "actividad_id": str(escenario.actividad_id),
            "cantidad": "130",
            "justificacion": "Falta el eje 3",
        },
        {
            "tipo": "alta_catalogo",
            "concepto_id": str(catalogo["concepto"]),
            "cantidad": "25",
            "justificacion": "El plano de acabados lo pedía",
        },
        {
            "tipo": "fuera_catalogo",
            "descripcion": "Demoler muro que el proyecto no traía",
            "unidad_id": str(catalogo["unidad"]),
            "cantidad": "12.5",
            "justificacion": "Apareció al descubrir",
        },
        {
            "tipo": "sustitucion",
            "sustituye_a": str(catalogo["vieja"]),
            "descripcion": "Muro de block",
            "cantidad": "40",
            "justificacion": "El cliente cambió el material",
        },
    ]


async def _pedir(
    residente: httpx.AsyncClient,
    escenario: Escenario,
    catalogo: dict[str, uuid.UUID],
    **cambios: object,
) -> str:
    cuerpo: dict[str, object] = {
        "motivo": "Cambios de la semana en la obra",
        "causa_propuesta": "omision_de_proyecto",
        "lineas": _lineas(escenario, catalogo),
    }
    cuerpo.update(cambios)
    respuesta = await residente.post(
        f"/api/v1/obras/{escenario.obra_id}/solicitudes-cambio", json=cuerpo
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()["id"]


AUTORIZAR = {
    "autorizada": True,
    "causa": "omision_de_proyecto",
    "impacto": "Sube el costo final; la paga la empresa (D-559)",
    "orden_cambio": "OC-2026-014",
}


async def _actividad(c: httpx.AsyncClient, actividad_id: uuid.UUID | str) -> dict:
    respuesta = await c.get(f"/api/v1/actividades/{actividad_id}")
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


async def _actividades(c: httpx.AsyncClient, escenario: Escenario) -> list[dict]:
    respuesta = await c.get(f"/api/v1/obras/{escenario.obra_id}/actividades")
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


async def test_el_residente_elige_de_un_catalogo_de_solo_lectura(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient
) -> None:
    """Los endpoints de catálogo no son del residente: él elige de aquí."""
    opciones = (await residente.get("/api/v1/solicitudes-cambio/catalogo")).json()
    assert str(catalogo["concepto"]) in {c["id"] for c in opciones["conceptos"]}
    assert str(catalogo["unidad"]) in {u["id"] for u in opciones["unidades"]}
    concepto = next(c for c in opciones["conceptos"] if c["id"] == str(catalogo["concepto"]))
    assert concepto["unidad_clave"].startswith("m2")


async def test_solicitar_no_cambia_nada_en_la_obra(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient
) -> None:
    antes = await _actividades(residente, escenario)
    solicitud_id = await _pedir(residente, escenario, catalogo)

    despues = await _actividades(residente, escenario)
    assert len(despues) == len(antes)
    base = await _actividad(residente, escenario.actividad_id)
    assert Decimal(base["cant_base"]) == 100
    assert base["cant_autorizada"] is None

    lista = (await residente.get("/api/v1/solicitudes-cambio")).json()
    assert [s["id"] for s in lista] == [solicitud_id]
    assert lista[0]["estatus"] == "solicitada"
    assert lista[0]["renglones"] == 4
    assert lista[0]["causa_propuesta"] == "omision_de_proyecto"
    assert lista[0]["causa"] is None
    # Ningún control de cambio todavía: nacen al autorizar.
    assert (await residente.get("/api/v1/controles-cambio")).json() == []

    lineas = (await residente.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).json()
    # Las líneas vuelven en el orden en que el residente las capturó (todas se
    # insertan en una transacción y comparten `now()`, así que no se ordena por fecha).
    assert [ln["tipo"] for ln in lineas] == [
        "extra_catalogo", "alta_catalogo", "fuera_catalogo", "sustitucion"
    ]
    extra = next(ln for ln in lineas if ln["tipo"] == "extra_catalogo")
    assert Decimal(extra["cant_base"]) == 100
    alta = next(ln for ln in lineas if ln["tipo"] == "alta_catalogo")
    assert alta["concepto_clave"].startswith("ACA-")
    assert alta["unidad_clave"].startswith("m2")


async def test_autorizar_aplica_el_efecto_de_siempre_y_no_toca_la_base(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)

    respuesta = await control.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json=AUTORIZAR
    )
    assert respuesta.status_code == 200, respuesta.text
    efecto = respuesta.json()
    assert efecto == {
        "controles_abiertos": 4,
        "actividades_afectadas": 2,  # sube el techo de una + da de baja la sustituida
        "actividades_creadas": 3,  # alta, fuera de catálogo y la nueva de la sustitución
    }

    # Más cantidad: sube el techo, NUNCA la base.
    subida = await _actividad(control, escenario.actividad_id)
    assert Decimal(subida["cant_base"]) == 100
    assert Decimal(subida["cant_autorizada"]) == 130
    assert subida["orden_cambio"] == "OC-2026-014"

    # La sustituida se da de baja conservando lo ejecutado (el default).
    vieja = await _actividad(control, catalogo["vieja"])
    assert vieja["estatus"] == "concluida"
    assert Decimal(vieja["cant_ejecutada"]) == 10

    # Lo nuevo nace como extra, con la orden de cambio.
    actividades = await _actividades(control, escenario)
    nuevas = [a for a in actividades if a["extra"]]
    assert len(nuevas) == 3
    assert {a["orden_cambio"] for a in nuevas} == {"OC-2026-014"}
    assert any(a["descripcion"] == "Demoler muro que el proyecto no traía" for a in nuevas)

    # La solicitud queda con causa, impacto, orden y quién.
    solicitud = (await control.get("/api/v1/solicitudes-cambio?estatus=autorizada")).json()[0]
    assert solicitud["id"] == solicitud_id
    assert solicitud["estatus"] == "autorizada"
    assert solicitud["causa"] == "omision_de_proyecto"
    assert solicitud["orden_cambio"] == "OC-2026-014"
    assert solicitud["autorizado_por"] == str(escenario.control_id)

    # `/controles-cambio` los ve, uno por tipo, ya autorizados con la misma orden.
    controles = (await control.get("/api/v1/controles-cambio")).json()
    assert sorted(c["tipo"] for c in controles) == [
        "alta_catalogo", "extra_catalogo", "fuera_catalogo", "sustitucion"
    ]
    assert {c["estatus"] for c in controles} == {"autorizado"}
    assert {c["orden_cambio"] for c in controles} == {"OC-2026-014"}


async def test_rechazar_deja_el_rastro_y_no_toca_la_obra(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)

    sin_nota = await control.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json={"autorizada": False}
    )
    assert sin_nota.status_code == 422, sin_nota.text

    rechazo = await control.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver",
        json={"autorizada": False, "nota": "Ya estaba en el alcance del contrato"},
    )
    assert rechazo.status_code == 200, rechazo.text
    assert rechazo.json() == {
        "controles_abiertos": 0, "actividades_afectadas": 0, "actividades_creadas": 0
    }

    # El residente lee el motivo; sus líneas siguen ahí.
    propia = (await residente.get("/api/v1/solicitudes-cambio?estatus=rechazada")).json()
    assert len(propia) == 1
    assert propia[0]["nota_resolucion"] == "Ya estaba en el alcance del contrato"
    assert propia[0]["autorizado_por"] == str(escenario.control_id)
    assert propia[0]["resuelto_en"] is not None
    assert len((await residente.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).json()) == 4

    assert (await control.get("/api/v1/controles-cambio")).json() == []
    assert (await _actividad(control, escenario.actividad_id))["cant_autorizada"] is None
    assert not any(a["extra"] for a in await _actividades(control, escenario))


async def test_autorizar_pide_causa_impacto_y_orden(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    for faltante in ("causa", "impacto", "orden_cambio"):
        cuerpo = {k: v for k, v in AUTORIZAR.items() if k != faltante}
        respuesta = await control.post(
            f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json=cuerpo
        )
        assert respuesta.status_code == 422, (faltante, respuesta.text)
    mala = await control.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver",
        json={**AUTORIZAR, "causa": "porque_si"},
    )
    assert mala.status_code == 422
    # Sigue pendiente: nada se aplicó a medias.
    assert (await control.get("/api/v1/solicitudes-cambio")).json()[0]["estatus"] == "solicitada"


async def test_quien_pide_no_resuelve_y_quien_resuelve_no_pide(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
    super_intendente: httpx.AsyncClient,
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)

    # El residente no autoriza ni lo propio.
    propia = await residente.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json=AUTORIZAR
    )
    assert propia.status_code == 403, propia.text

    # Control no solicita.
    pide = await control.post(
        f"/api/v1/obras/{escenario.obra_id}/solicitudes-cambio",
        json={"motivo": "x", "lineas": _lineas(escenario, catalogo)},
    )
    assert pide.status_code == 403, pide.text

    # El Super intendente sí resuelve.
    ok = await super_intendente.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver",
        json={"autorizada": False, "nota": "No procede"},
    )
    assert ok.status_code == 200, ok.text


async def test_no_se_resuelve_dos_veces(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    primera = await control.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json=AUTORIZAR
    )
    assert primera.status_code == 200, primera.text

    segunda = await control.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json=AUTORIZAR
    )
    assert segunda.status_code == 404, segunda.text
    # El costo no se duplicó: siguen siendo tres extras y cuatro controles.
    assert len([a for a in await _actividades(control, escenario) if a["extra"]]) == 3
    assert len((await control.get("/api/v1/controles-cambio")).json()) == 4


async def test_si_un_control_falla_la_solicitud_se_deshace(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
) -> None:
    """Una sustitución de una actividad que ya no existe revienta al aplicarse:
    ni la solicitud queda autorizada ni quedan los controles anteriores."""
    solicitud_id = await _pedir(residente, escenario, catalogo)
    # Forzar el fallo: un CHECK-trampa que rechaza dar de baja una actividad
    # (`concluida`), que es lo último que hace la sustitución. Se quita al final.
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "alter table actividad add constraint ck_trampa_concluida "
                    "check (estatus <> 'concluida') not valid"
                )
            )
    finally:
        await engine.dispose()
    try:
        respuesta = await control.post(
            f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json=AUTORIZAR
        )
        assert respuesta.status_code >= 400, respuesta.text
    finally:
        engine = create_async_engine(DATABASE_URL_ADMIN)
        try:
            async with engine.begin() as conn:
                await conn.execute(text("alter table actividad drop constraint ck_trampa_concluida"))
        finally:
            await engine.dispose()

    solicitud = (await control.get("/api/v1/solicitudes-cambio")).json()[0]
    assert solicitud["estatus"] == "solicitada"
    assert (await control.get("/api/v1/controles-cambio")).json() == []
    assert (await _actividad(control, escenario.actividad_id))["cant_autorizada"] is None
    assert not any(a["extra"] for a in await _actividades(control, escenario))


async def test_otra_organizacion_no_ve_nada(
    escenario: Escenario,
    catalogo: dict,
    residente: httpx.AsyncClient,
    ajeno: httpx.AsyncClient,
) -> None:
    solicitud_id = await _pedir(residente, escenario, catalogo)
    assert (await ajeno.get("/api/v1/solicitudes-cambio")).json() == []
    assert (await ajeno.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).json() == []
    intento = await ajeno.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json=AUTORIZAR
    )
    assert intento.status_code == 404, intento.text


async def test_la_base_tambien_impone_lo_suyo(
    escenario: Escenario, catalogo: dict, residente: httpx.AsyncClient
) -> None:
    """SQL directo, saltándose el dominio: la última frontera es la base."""
    solicitud_id = await _pedir(residente, escenario, catalogo)
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        with pytest.raises(Exception, match="ck_solicitud_cambio_autorizada_completa"):
            async with engine.begin() as conn:
                await conn.execute(
                    text("update solicitud_cambio set estatus = 'autorizada' where id = :i"),
                    {"i": solicitud_id},
                )
        with pytest.raises(Exception, match="ck_solicitud_cambio_rechazada_con_nota"):
            async with engine.begin() as conn:
                await conn.execute(
                    text("update solicitud_cambio set estatus = 'rechazada' where id = :i"),
                    {"i": solicitud_id},
                )
        with pytest.raises(Exception, match="ck_solicitud_linea_fuera_con_descripcion"):
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "insert into solicitud_cambio_linea (org_id, solicitud_cambio_id, tipo, cantidad, justificacion) "
                        "values (:o, :s, 'fuera_catalogo', 1, 'x')"
                    ),
                    {"o": str(escenario.org_id), "s": solicitud_id},
                )
    finally:
        await engine.dispose()
