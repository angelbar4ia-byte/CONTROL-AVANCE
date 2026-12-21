"""Ampliación de construcción (S5 de la solicitud de cambio) de punta a punta contra Postgres real (0209).

Una ampliación es una **extensión de la misma obra**: una etapa o un nivel nuevo en su árbol, con su causa. Lo que solo se
ve cruzando router -> caso de uso -> repositorios -> RLS:

 1. el residente pide la ampliación (nombre, qué se amplía, m² estimados) y **no cambia nada** en la obra;
 2. al autorizar Control de obra, el servidor da de alta el nivel (puesto en la obra como planta) o la etapa, **sin abrir
    control de cambio y sin tocar `cant_base` ni `cant_autorizada`** de nada;
 3. autorizar no duplica: la solicitud ya resuelta no se resuelve otra vez y el nivel o la etapa son una sola;
 4. rechazar no crea nada;
 5. si la causa es la petición nueva del cliente, la línea lleva su **cotización de referencia** al precio por m² (el
    pactado de la obra, o el de la organización, o el de lista) y se fija al autorizar; con otra causa no hay cotización;
 6. solo Control de obra autoriza una ampliación (el Super intendente la puede rechazar);
 7. el precio por m² pactado lo fijan Control de obra y Costos;
 8. la autorización por línea sigue valiendo: una ampliación y un más-cantidad en la misma solicitud.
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

PRECIO_DE_LISTA = Decimal("17000")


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
async def super_intendente(contexto_super_intendente: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_super_intendente) as c:
        yield c


@pytest.fixture
async def costos(escenario: Escenario) -> AsyncIterator[httpx.AsyncClient]:
    usuario = uuid.uuid4()
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("insert into usuario (id, org_id, nombre, email, rol) values (:i, :o, 'Costos Test', :e, 'costos')"),
                {"i": str(usuario), "o": str(escenario.org_id), "e": f"cos-{usuario.hex[:8]}@test.mx"},
            )
    finally:
        await engine.dispose()
    async with _cliente(ContextoSesion(org_id=escenario.org_id, usuario_id=usuario, rol="costos")) as c:
        yield c


@pytest.fixture
async def nivel_base(escenario: Escenario) -> dict[str, uuid.UUID]:
    """Una obra con su planta baja (número 1) y su azotea (número 2), como las deja el alta de niveles de la obra."""
    pb, azotea = uuid.uuid4(), uuid.uuid4()
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            for nivel, clave, numero, orden in ((pb, "PB", 1, 1), (azotea, "AZ", 2, 2)):
                await conn.execute(
                    text(
                        "insert into nivel (id, org_id, clave, descripcion, orden, numero_de_nivel) "
                        "values (:i, :o, :k, :k, :ord, :n)"
                    ),
                    {"i": str(nivel), "o": str(escenario.org_id), "k": f"{clave}-{nivel.hex[:6]}", "ord": orden, "n": numero},
                )
            await conn.execute(
                text(
                    "insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo) values "
                    "(:o, :b, :pb, 'planta'), (:o, :b, :az, 'azotea')"
                ),
                {"o": str(escenario.org_id), "b": str(escenario.obra_id), "pb": str(pb), "az": str(azotea)},
            )
    finally:
        await engine.dispose()
    return {"pb": pb, "azotea": azotea}


def _nivel_nuevo(**cambios: object) -> dict:
    return {
        "tipo": "ampliacion",
        "ampliacion_tipo": "nivel",
        "descripcion": "Planta alta de la ampliación",
        "cantidad": "120",
        "justificacion": "El cliente quiere una recámara más",
        **cambios,
    }


async def _pedir(residente: httpx.AsyncClient, escenario: Escenario, lineas: list[dict], **cambios: object) -> str:
    cuerpo: dict[str, object] = {
        "motivo": "Ampliación pedida por el cliente",
        "causa_propuesta": "peticion_nueva_del_cliente",
        "lineas": lineas,
    }
    cuerpo.update(cambios)
    respuesta = await residente.post(f"/api/v1/obras/{escenario.obra_id}/solicitudes-cambio", json=cuerpo)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()["id"]


AUTORIZAR = {
    "autorizada": True,
    "causa": "peticion_nueva_del_cliente",
    "impacto": "Sube el costo final; lo paga el cliente (D-559)",
    "orden_cambio": "OC-2026-050",
}


async def _resolver(c: httpx.AsyncClient, solicitud_id: str, **cambios: object) -> httpx.Response:
    return await c.post(f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json={**AUTORIZAR, **cambios})


async def _lineas(c: httpx.AsyncClient, solicitud_id: str) -> list[dict]:
    respuesta = await c.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


async def _niveles_de_la_obra(c: httpx.AsyncClient, escenario: Escenario) -> list[dict]:
    respuesta = await c.get(f"/api/v1/obras/{escenario.obra_id}/niveles")
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["niveles"]


async def _contar(escenario: Escenario, tabla: str, donde: str = "true") -> int:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.connect() as conn:
            return int(
                (await conn.execute(text(f"select count(*) from {tabla} where org_id = :o and {donde}"), {"o": str(escenario.org_id)})).scalar_one()
            )
    finally:
        await engine.dispose()


async def test_pedir_una_ampliacion_no_cambia_nada_en_la_obra(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient
) -> None:
    niveles = len(await _niveles_de_la_obra(residente, escenario))
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo()])

    assert len(await _niveles_de_la_obra(residente, escenario)) == niveles
    assert await _contar(escenario, "control_cambio") == 0
    lineas = await _lineas(residente, solicitud_id)
    assert len(lineas) == 1
    linea = lineas[0]
    assert linea["tipo"] == "ampliacion"
    assert linea["ampliacion_tipo"] == "nivel"
    assert linea["descripcion"] == "Planta alta de la ampliación"
    assert Decimal(linea["cantidad"]) == 120
    assert linea["nivel_creado_id"] is None
    # Antes de autorizar la referencia se calcula con el precio de hoy (aquí, el de lista) y la causa que propuso el residente.
    assert Decimal(linea["precio_m2_referencia"]) == PRECIO_DE_LISTA
    assert Decimal(linea["cotizacion_referencia"]) == 120 * PRECIO_DE_LISTA
    # La ampliación no es una diferencia contra el proyecto: la vista de diferencia la deja fuera y no truena.
    diferencia = await residente.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/diferencia")
    assert diferencia.status_code == 200, diferencia.text


async def test_autorizar_da_de_alta_el_nivel_sin_tocar_cantidades_ni_abrir_control_de_cambio(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo()])
    actividades_antes = (await control.get(f"/api/v1/obras/{escenario.obra_id}/actividades")).json()

    respuesta = await _resolver(control, solicitud_id)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json() == {
        "estatus": "autorizada",
        "lineas_autorizadas": 1,
        "lineas_rechazadas": 0,
        "controles_abiertos": 0,  # una ampliación no es un control de cambio
        "actividades_afectadas": 0,
        "actividades_creadas": 0,
        "niveles_creados": 1,
        "etapas_creadas": 0,
    }

    # Las cantidades no se tocan (D-659): ni cant_base ni cant_autorizada de ninguna actividad.
    actividades_despues = (await control.get(f"/api/v1/obras/{escenario.obra_id}/actividades")).json()
    assert actividades_despues == actividades_antes
    base = (await control.get(f"/api/v1/actividades/{escenario.actividad_id}")).json()
    assert Decimal(base["cant_base"]) == 100
    assert base["cant_autorizada"] is None
    assert (await control.get("/api/v1/controles-cambio")).json() == []

    # El nivel nuevo está en la obra como la planta que sigue; la azotea se recorre (siempre es la última planta + 1).
    niveles = await _niveles_de_la_obra(control, escenario)
    nuevo = next(n for n in niveles if n["descripcion"] == "Planta alta de la ampliación")
    assert nuevo["tipo"] == "planta"
    assert nuevo["numero_de_nivel"] == 2
    assert nuevo["clave"] == "AMP-OBRA-01-N1"
    azotea = next(n for n in niveles if n["tipo"] == "azotea")
    assert azotea["numero_de_nivel"] == 3

    # La línea guarda lo que dio de alta y la cotización de referencia, fija desde ahora.
    linea = (await _lineas(control, solicitud_id))[0]
    assert linea["estatus"] == "autorizada"
    assert linea["nivel_creado_id"] == nuevo["nivel_id"]
    assert linea["nivel_creado_de_obra_id"] == nuevo["id"]
    assert linea["nivel_creado_clave"] == "AMP-OBRA-01-N1"
    assert Decimal(linea["cotizacion_referencia"]) == 120 * PRECIO_DE_LISTA


async def test_autorizar_dos_veces_no_duplica_el_nivel(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo()])
    assert (await _resolver(control, solicitud_id)).status_code == 200
    otra = await _resolver(control, solicitud_id)
    assert otra.status_code == 404, otra.text

    assert await _contar(escenario, "nivel", "clave like 'AMP-%'") == 1
    assert await _contar(escenario, "nivel_de_obra", "nivel_id in (select id from nivel where clave like 'AMP-%')") == 1


async def test_dos_ampliaciones_de_nivel_toman_claves_y_numeros_consecutivos(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    primera = await _pedir(residente, escenario, [_nivel_nuevo(descripcion="Planta alta")])
    segunda = await _pedir(residente, escenario, [_nivel_nuevo(descripcion="Planta de servicio")])
    assert (await _resolver(control, primera)).status_code == 200
    assert (await _resolver(control, segunda)).status_code == 200

    niveles = {n["descripcion"]: n for n in await _niveles_de_la_obra(control, escenario)}
    assert niveles["Planta alta"]["clave"] == "AMP-OBRA-01-N1"
    assert niveles["Planta alta"]["numero_de_nivel"] == 2
    assert niveles["Planta de servicio"]["clave"] == "AMP-OBRA-01-N2"
    assert niveles["Planta de servicio"]["numero_de_nivel"] == 3
    azotea = next(n for n in niveles.values() if n["tipo"] == "azotea")
    assert azotea["numero_de_nivel"] == 4


async def test_una_etapa_nueva_cuelga_del_nivel_que_se_pidio(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    linea = {
        "tipo": "ampliacion",
        "ampliacion_tipo": "etapa",
        "ampliacion_nivel_id": str(nivel_base["pb"]),
        "descripcion": "Albañilería del cuarto de servicio",
        "cantidad": "18.5",
        "justificacion": "Se amplía la planta baja",
    }
    solicitud_id = await _pedir(residente, escenario, [linea], causa_propuesta="mejora_de_proyecto")

    respuesta = await _resolver(control, solicitud_id, causa="mejora_de_proyecto")
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["etapas_creadas"] == 1
    assert respuesta.json()["niveles_creados"] == 0

    resultado = (await _lineas(control, solicitud_id))[0]
    assert resultado["etapa_creada_clave"] == "AMP-OBRA-01-E1"
    assert resultado["etapa_creada_descripcion"] == "Albañilería del cuarto de servicio"
    # Con otra causa no hay nada que cotizarle al cliente.
    assert resultado["cotizacion_referencia"] is None
    assert resultado["precio_m2_referencia"] is None
    assert await _contar(escenario, "etapa_constructiva", f"nivel_id = '{nivel_base['pb']}' and clave like 'AMP-%'") == 1
    # Un nivel de la obra no se agregó: la etapa es del catálogo.
    assert len(await _niveles_de_la_obra(control, escenario)) == 2


async def test_rechazar_una_ampliacion_no_crea_nada(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo()])
    respuesta = await control.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver",
        json={"autorizada": False, "nota": "Todavía no hay acuerdo con el cliente"},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["niveles_creados"] == 0
    assert await _contar(escenario, "nivel", "clave like 'AMP-%'") == 0
    assert len(await _niveles_de_la_obra(control, escenario)) == 2
    linea = (await _lineas(control, solicitud_id))[0]
    assert linea["estatus"] == "rechazada"
    assert linea["nivel_creado_id"] is None
    assert linea["cotizacion_referencia"] is None


async def test_la_cotizacion_de_referencia_usa_el_precio_pactado_de_la_obra(
    escenario: Escenario,
    nivel_base: dict,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
    costos: httpx.AsyncClient,
) -> None:
    # Sin pactado manda el de lista; Costos lo fija y manda el de la obra.
    inicial = (await control.get(f"/api/v1/obras/{escenario.obra_id}/precio-m2")).json()
    assert inicial["origen"] == "lista"
    assert Decimal(inicial["precio_m2"]) == PRECIO_DE_LISTA

    fijado = await costos.put(
        f"/api/v1/obras/{escenario.obra_id}/precio-m2", json={"precio_m2": "15500.50", "nota": "Pactado con el cliente"}
    )
    assert fijado.status_code == 200, fijado.text
    assert fijado.json()["origen"] == "pactado"
    assert Decimal(fijado.json()["precio_m2"]) == Decimal("15500.50")
    # Quién lo fijó: el UUID y, aditivo, su nombre; lo ven también quienes solo leen.
    assert fijado.json()["fijado_por_nombre"] == "Costos Test"
    visto_por_el_residente = (await residente.get(f"/api/v1/obras/{escenario.obra_id}/precio-m2")).json()
    assert visto_por_el_residente["fijado_por"] == fijado.json()["fijado_por"]
    assert visto_por_el_residente["fijado_por_nombre"] == "Costos Test"
    assert inicial["fijado_por_nombre"] is None

    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo(cantidad="80")])
    antes = (await _lineas(residente, solicitud_id))[0]
    assert Decimal(antes["cotizacion_referencia"]) == Decimal("1240040.00")

    assert (await _resolver(control, solicitud_id)).status_code == 200
    # Cambiar el precio después no mueve lo ya autorizado.
    assert (await control.put(f"/api/v1/obras/{escenario.obra_id}/precio-m2", json={"precio_m2": "9999"})).status_code == 200
    linea = (await _lineas(control, solicitud_id))[0]
    assert Decimal(linea["precio_m2_referencia"]) == Decimal("15500.50")
    assert Decimal(linea["cotizacion_referencia"]) == Decimal("1240040.00")

    # Quitarlo devuelve la obra al de lista.
    quitado = await costos.delete(f"/api/v1/obras/{escenario.obra_id}/precio-m2")
    assert quitado.status_code == 200, quitado.text
    assert quitado.json()["origen"] == "lista"


async def test_el_precio_por_m2_de_la_organizacion_manda_sobre_el_de_lista(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient
) -> None:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("insert into configuracion (org_id, clave, valor) values (:o, 'cotizacion_precio_m2', cast('16000' as jsonb))"),
                {"o": str(escenario.org_id)},
            )
    finally:
        await engine.dispose()
    precio = (await residente.get(f"/api/v1/obras/{escenario.obra_id}/precio-m2")).json()
    assert precio["origen"] == "organizacion"
    assert Decimal(precio["precio_m2"]) == 16000
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo(cantidad="10")])
    assert Decimal((await _lineas(residente, solicitud_id))[0]["cotizacion_referencia"]) == 160000


async def test_solo_control_y_costos_fijan_el_precio_por_m2(
    escenario: Escenario,
    residente: httpx.AsyncClient,
    super_intendente: httpx.AsyncClient,
    control: httpx.AsyncClient,
) -> None:
    for quien in (residente, super_intendente):
        denegado = await quien.put(f"/api/v1/obras/{escenario.obra_id}/precio-m2", json={"precio_m2": "15000"})
        assert denegado.status_code == 403, denegado.text
    invalido = await control.put(f"/api/v1/obras/{escenario.obra_id}/precio-m2", json={"precio_m2": "0"})
    assert invalido.status_code == 422, invalido.text
    # El residente y el super intendente sí lo leen.
    assert (await residente.get(f"/api/v1/obras/{escenario.obra_id}/precio-m2")).status_code == 200
    assert (await super_intendente.get(f"/api/v1/obras/{escenario.obra_id}/precio-m2")).status_code == 200


async def test_el_precio_por_m2_de_la_organizacion_lo_ven_y_fijan_control_y_costos(
    escenario: Escenario,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
    costos: httpx.AsyncClient,
    super_intendente: httpx.AsyncClient,
) -> None:
    url = "/api/v1/configuracion/precio-m2-de-la-organizacion"
    # Sin configurar rige el de lista y lo dice.
    inicial = (await costos.get(url)).json()
    assert inicial["configurado"] is False
    assert Decimal(inicial["precio_m2"]) == PRECIO_DE_LISTA == Decimal(inicial["precio_de_lista"])

    # Costos lo fija (alta de la fila) y Control lo cambia (RLS de `configuracion`, 0213).
    fijado = await costos.put(url, json={"precio_m2": "16200.50"})
    assert fijado.status_code == 200, fijado.text
    assert fijado.json()["configurado"] is True
    assert Decimal(fijado.json()["precio_m2"]) == Decimal("16200.50")
    cambiado = await control.put(url, json={"precio_m2": "16500"})
    assert cambiado.status_code == 200, cambiado.text
    assert Decimal((await costos.get(url)).json()["precio_m2"]) == 16500
    assert await _contar(escenario, "configuracion", "clave = 'cotizacion_precio_m2'") == 1

    # Y manda en las obras sin precio pactado.
    en_la_obra = (await residente.get(f"/api/v1/obras/{escenario.obra_id}/precio-m2")).json()
    assert en_la_obra["origen"] == "organizacion"
    assert Decimal(en_la_obra["precio_m2"]) == 16500

    # Valores inválidos: cero, negativo, más de dos decimales.
    for malo in ("0", "-5", "15000.555"):
        invalido = await costos.put(url, json={"precio_m2": malo})
        assert invalido.status_code == 422, (malo, invalido.text)
    assert Decimal((await costos.get(url)).json()["precio_m2"]) == 16500

    # El residente y el super intendente ni lo ven ni lo fijan por esta ruta.
    for quien in (residente, super_intendente):
        assert (await quien.get(url)).status_code == 403
        assert (await quien.put(url, json={"precio_m2": "1"})).status_code == 403


async def test_el_super_intendente_rechaza_pero_no_autoriza_una_ampliacion(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, super_intendente: httpx.AsyncClient
) -> None:
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo()])
    autorizar = await _resolver(super_intendente, solicitud_id)
    assert autorizar.status_code == 422, autorizar.text
    assert "Control de obra" in autorizar.text
    # No quedó nada a medias: la solicitud sigue por resolver y no hay niveles nuevos.
    assert await _contar(escenario, "nivel", "clave like 'AMP-%'") == 0
    assert (await super_intendente.get("/api/v1/solicitudes-cambio?estatus=solicitada")).json()[0]["id"] == solicitud_id

    rechazo = await super_intendente.post(
        f"/api/v1/solicitudes-cambio/{solicitud_id}/resolver", json={"autorizada": False, "nota": "Sin presupuesto"}
    )
    assert rechazo.status_code == 200, rechazo.text


@pytest.mark.parametrize(
    "cambios",
    [
        {"ampliacion_tipo": None},
        {"descripcion": "  "},
        {"cantidad": "0"},
        {"ampliacion_tipo": "etapa"},  # una etapa pide su nivel
        {"ampliacion_tipo": "etapa", "ampliacion_nivel_id": str(uuid.uuid4())},  # y ese nivel tiene que existir
        {"ampliacion_nivel_id": str(uuid.uuid4())},  # un nivel nuevo no cuelga de otro
        {"justificacion": ""},
    ],
)
async def test_una_ampliacion_incompleta_no_se_pide(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, cambios: dict
) -> None:
    respuesta = await residente.post(
        f"/api/v1/obras/{escenario.obra_id}/solicitudes-cambio",
        json={"motivo": "Ampliación", "lineas": [_nivel_nuevo(**cambios)]},
    )
    assert respuesta.status_code == 422, respuesta.text


async def test_una_ampliacion_y_mas_cantidad_se_deciden_por_linea(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    extra = {
        "tipo": "extra_catalogo",
        "actividad_id": str(escenario.actividad_id),
        "cantidad": "130",
        "justificacion": "Falta el eje 3",
    }
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo(), extra])
    lineas = await _lineas(residente, solicitud_id)
    ampliacion = next(ln for ln in lineas if ln["tipo"] == "ampliacion")

    # Control rechaza la ampliación y autoriza lo demás: queda parcial, sin nivel y con el techo subido.
    respuesta = await _resolver(
        control,
        solicitud_id,
        lineas=[
            {"linea_id": ampliacion["id"], "autorizada": False, "nota": "La ampliación va en otra solicitud"},
        ]
        + [{"linea_id": ln["id"], "autorizada": True} for ln in lineas if ln["tipo"] != "ampliacion"],
    )
    assert respuesta.status_code == 200, respuesta.text
    efecto = respuesta.json()
    assert efecto["estatus"] == "parcial"
    assert efecto["niveles_creados"] == 0
    assert efecto["controles_abiertos"] == 1
    assert await _contar(escenario, "nivel", "clave like 'AMP-%'") == 0
    actividad = (await control.get(f"/api/v1/actividades/{escenario.actividad_id}")).json()
    assert Decimal(actividad["cant_base"]) == 100
    assert Decimal(actividad["cant_autorizada"]) == 130


async def test_autorizar_todo_con_una_ampliacion_y_un_extra_abre_solo_un_control(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    extra = {
        "tipo": "extra_catalogo",
        "actividad_id": str(escenario.actividad_id),
        "cantidad": "130",
        "justificacion": "Falta el eje 3",
    }
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo(), extra])
    respuesta = await _resolver(control, solicitud_id)
    assert respuesta.status_code == 200, respuesta.text
    efecto = respuesta.json()
    assert (efecto["controles_abiertos"], efecto["niveles_creados"], efecto["lineas_autorizadas"]) == (1, 1, 2)
    controles = (await control.get("/api/v1/controles-cambio")).json()
    assert [c["tipo"] for c in controles] == ["extra_catalogo"]


async def test_otra_organizacion_no_ve_la_ampliacion(
    escenario: Escenario, nivel_base: dict, residente: httpx.AsyncClient, contexto_ajeno: ContextoSesion
) -> None:
    solicitud_id = await _pedir(residente, escenario, [_nivel_nuevo()])
    async with _cliente(contexto_ajeno) as ajeno:
        assert (await ajeno.get("/api/v1/solicitudes-cambio")).json() == []
        assert (await ajeno.get(f"/api/v1/solicitudes-cambio/{solicitud_id}/lineas")).json() == []
        assert (await ajeno.get(f"/api/v1/obras/{escenario.obra_id}/precio-m2")).status_code == 404
