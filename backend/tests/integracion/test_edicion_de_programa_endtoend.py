"""Quién edita qué del programa, y que cada edición deje rastro (migración 0067).

El cerebro reparte la edición en dos permisos (MODELO.md §5b): Control de obra
edita la **estructura** del programa (duraciones, vínculos, tramos, frente) y el
Residente edita las **fechas**, porque es quien sabe cuándo arrancó de verdad una
partida. Y «cada edición se agrega a una bitácora que no se borra»
(erp-programa.md §6). Por HTTP de punta a punta contra Postgres real:

 1. el residente edita fechas y queda en la bitácora con su rol;
 2. el residente no toca la estructura —ni a medias: una petición con fechas **y**
    duración se rechaza entera, no aplica solo las fechas—;
 3. Control de obra y Supervisor editan todo, y la bitácora distingue
    estructura / fechas / mixta;
 4. el Super intendente no edita el programa;
 5. la bitácora solo trae lo que esa persona pidió (no lo que el recálculo
    reescribió solo), la ve quien ve la obra y otra organización no ve nada;
 6. mover una fecha recorre a las que dependen, salvo las que se refuerzan (0218), y
    cambiar los vínculos, también a la propia actividad;
 7. el ancla `inicio_dias` que el PATCH aceptaba ahora sí se escribe, y mandarla vacía la
    quita: la actividad vuelve a moverse con sus predecesoras;
 8. se le quita de una vez a toda la obra o a un frente, menos a las asignadas y a las que
    ya empezaron.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion, sesion_con_rls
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
async def supervisor(contexto_supervisor: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_supervisor) as c:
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


async def _editar(cliente: httpx.AsyncClient, escenario: Escenario, cuerpo: dict) -> httpx.Response:
    return await cliente.patch(
        f"/api/v1/actividades/{escenario.actividad_id}/programacion", json=cuerpo
    )


async def _bitacora(cliente: httpx.AsyncClient, escenario: Escenario) -> list[dict]:
    respuesta = await cliente.get(f"/api/v1/obras/{escenario.obra_id}/programa/ediciones")
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


async def _fila(contexto: ContextoSesion, escenario: Escenario) -> dict:
    async with sesion_con_rls(contexto) as sesion:
        fila = (
            await sesion.execute(
                text(
                    "select duracion_dias, fecha_inicio, fecha_termino, inicio_dias "
                    "from actividad where id = :id"
                ),
                {"id": str(escenario.actividad_id)},
            )
        ).mappings().one()
    return dict(fila)


async def test_el_residente_edita_fechas_y_queda_en_la_bitacora(
    escenario: Escenario,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
    contexto_residente: ContextoSesion,
) -> None:
    ok = await _editar(
        residente, escenario, {"fecha_inicio": "2026-03-09", "fecha_termino": "2026-03-13"}
    )
    assert ok.status_code == 200, ok.text

    fila = await _fila(contexto_residente, escenario)
    assert str(fila["fecha_inicio"]) == "2026-03-09"
    assert str(fila["fecha_termino"]) == "2026-03-13"

    [edicion] = await _bitacora(control, escenario)
    assert edicion["rol"] == "residente"
    assert edicion["tipo"] == "fechas"
    assert edicion["usuario_id"] == str(escenario.residente_id)
    assert edicion["actividad_id"] == str(escenario.actividad_id)
    # Las fechas y lo que ellas dicen de cuánto dura, que es lo que mueve a las que
    # dependen (0218). Nada de lo que el CPM recalculó solo.
    assert edicion["despues"] == {
        "fecha_inicio": "2026-03-09",
        "fecha_termino": "2026-03-13",
        "duracion_dias": "4.0",
    }
    assert set(edicion["antes"]) == set(edicion["despues"])


async def test_el_residente_no_toca_la_estructura(
    escenario: Escenario,
    residente: httpx.AsyncClient,
    control: httpx.AsyncClient,
    contexto_residente: ContextoSesion,
) -> None:
    antes = await _fila(contexto_residente, escenario)

    for cuerpo in (
        {"duracion_dias": "9"},
        {"dependencias": []},
        {"tramos": []},
        {"inicio_dias": "3"},
        {"inicio_dias": None},
    ):
        respuesta = await _editar(residente, escenario, cuerpo)
        assert respuesta.status_code == 403, (cuerpo, respuesta.text)
        assert respuesta.json()["type"].endswith("edicion-de-programa-no-permitida")

    # Fechas y duración juntas: se rechaza entera, no se aplican solo las fechas.
    mixta = await _editar(
        residente, escenario, {"fecha_inicio": "2026-03-09", "duracion_dias": "9"}
    )
    assert mixta.status_code == 403

    assert await _fila(contexto_residente, escenario) == antes
    assert await _bitacora(control, escenario) == []


async def test_control_y_supervisor_editan_todo_y_la_bitacora_distingue_el_tipo(
    escenario: Escenario,
    control: httpx.AsyncClient,
    supervisor: httpx.AsyncClient,
) -> None:
    estructura = await _editar(control, escenario, {"duracion_dias": "6"})
    assert estructura.status_code == 200, estructura.text
    assert Decimal(estructura.json()["duracion_dias"]) == 6

    fechas = await _editar(supervisor, escenario, {"fecha_inicio": "2026-03-09"})
    assert fechas.status_code == 200, fechas.text

    mixta = await _editar(
        control, escenario, {"duracion_dias": "4", "fecha_termino": "2026-03-20"}
    )
    assert mixta.status_code == 200, mixta.text

    bitacora = await _bitacora(control, escenario)
    # Lo más reciente primero.
    assert [(e["rol"], e["tipo"]) for e in bitacora] == [
        ("control_obra", "mixta"),
        ("supervisor", "fechas"),
        ("control_obra", "estructura"),
    ]
    assert Decimal(bitacora[2]["antes"]["duracion_dias"]) == 1
    assert Decimal(bitacora[2]["despues"]["duracion_dias"]) == 6
    assert Decimal(bitacora[0]["antes"]["duracion_dias"]) == 6
    assert Decimal(bitacora[0]["despues"]["duracion_dias"]) == 4


async def test_el_super_intendente_no_edita_el_programa(
    escenario: Escenario, super_intendente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    respuesta = await _editar(super_intendente, escenario, {"fecha_inicio": "2026-03-09"})
    assert respuesta.status_code == 403
    assert await _bitacora(control, escenario) == []


async def test_una_edicion_rechazada_no_deja_rastro(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    # Fechas invertidas: el dominio lo rechaza antes de escribir nada.
    invalida = await _editar(
        control, escenario, {"fecha_inicio": "2026-03-20", "fecha_termino": "2026-03-10"}
    )
    assert invalida.status_code == 422
    assert await _bitacora(control, escenario) == []


async def test_otra_organizacion_no_ve_la_bitacora_ni_edita(
    escenario: Escenario, control: httpx.AsyncClient, ajeno: httpx.AsyncClient
) -> None:
    await _editar(control, escenario, {"duracion_dias": "5"})
    assert len(await _bitacora(control, escenario)) == 1

    respuesta = await ajeno.get(f"/api/v1/obras/{escenario.obra_id}/programa/ediciones")
    assert respuesta.status_code == 404


async def test_el_ancla_inicio_dias_ahora_se_escribe(
    escenario: Escenario, control: httpx.AsyncClient, contexto_control: ContextoSesion
) -> None:
    assert (await _fila(contexto_control, escenario))["inicio_dias"] is None

    ok = await _editar(control, escenario, {"inicio_dias": "3"})
    assert ok.status_code == 200, ok.text

    assert Decimal(str((await _fila(contexto_control, escenario))["inicio_dias"])) == 3


async def _con_sucesoras(escenario: Escenario) -> tuple[str, str]:
    """La del escenario dura 5; detrás van otra de 6 y otra de 2, sin contratista."""
    segunda, tercera = str(uuid.uuid4()), str(uuid.uuid4())
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(
            text("update obra set fecha_inicio = '2026-03-02' where id = :o"),
            {"o": escenario.obra_id},
        )
        await conn.execute(
            text("update actividad set duracion_dias = 5, dependencias = '[]' where id = :a"),
            {"a": escenario.actividad_id},
        )
        for nueva, dias, previa in (
            (segunda, 6, str(escenario.actividad_id)),
            (tercera, 2, segunda),
        ):
            await conn.execute(
                text(
                    "insert into actividad (id, org_id, obra_id, descripcion, cant_base, "
                    " duracion_dias, dependencias) values (:id, :org, :obra, 'Sigue', 1, :d, "
                    " jsonb_build_array(jsonb_build_object('ref', cast(:p as text), "
                    "   'tipo', 'FS', 'lag_dias', 0)))"
                ),
                {
                    "id": nueva,
                    "org": escenario.org_id,
                    "obra": escenario.obra_id,
                    "d": dias,
                    "p": previa,
                },
            )
    await engine.dispose()
    return segunda, tercera


async def _inicios(cliente: httpx.AsyncClient, escenario: Escenario) -> dict[str, str]:
    ruta = (await cliente.get(f"/api/v1/obras/{escenario.obra_id}/ruta-critica")).json()
    return {a["actividad_id"]: a["inicio_temprano"] for a in ruta["actividades"]}


async def test_mover_una_fecha_a_mano_recorre_las_que_dependen(
    escenario: Escenario, residente: httpx.AsyncClient
) -> None:
    """También cuando la mueve el residente, que no edita la estructura."""
    segunda, tercera = await _con_sucesoras(escenario)

    respuesta = await _editar(
        residente, escenario, {"fecha_inicio": "2026-03-05", "fecha_termino": "2026-03-10"}
    )
    assert respuesta.status_code == 200, respuesta.text
    assert [s["actividad_id"] for s in respuesta.json()["sucesoras"]] == [segunda, tercera]
    assert await _inicios(residente, escenario) == {
        str(escenario.actividad_id): "2026-03-05",
        segunda: "2026-03-10",
        tercera: "2026-03-16",
    }


async def test_cambiar_solo_la_duracion_recorre_las_que_dependen(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    segunda, tercera = await _con_sucesoras(escenario)
    fechas = {"fecha_inicio": "2026-03-02", "fecha_termino": "2026-03-07"}
    assert (await _editar(control, escenario, fechas)).status_code == 200
    ruta = f"/api/v1/actividades/{segunda}/programacion"
    fechas = {"fecha_inicio": "2026-03-07", "fecha_termino": "2026-03-13"}
    assert (await control.patch(ruta, json=fechas)).status_code == 200
    ya_estaban = len(await _bitacora(control, escenario))

    # La previa dice a cuáles mueve y no escribe nada.
    cuerpo = {"duracion_dias": "8"}
    ruta = f"/api/v1/actividades/{escenario.actividad_id}/programacion/previa"
    previa = (await control.post(ruta, json=cuerpo)).json()
    assert [(s["actividad_id"], s["inicio_anterior"], s["inicio_nuevo"]) for s in previa] == [
        (segunda, "2026-03-07", "2026-03-10"),
        (tercera, "2026-03-13", "2026-03-16"),
    ]
    assert len(await _bitacora(control, escenario)) == ya_estaban

    respuesta = await _editar(control, escenario, cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["sucesoras"] == previa
    assert respuesta.json()["fecha_inicio"] == "2026-03-02"
    assert respuesta.json()["fecha_termino"] == "2026-03-10"
    obra = (await control.get(f"/api/v1/obras/{escenario.obra_id}/ruta-critica")).json()
    por_id = {a["actividad_id"]: a for a in obra["actividades"]}
    # La pantalla dibuja la capturada: ya no se queda atrás de la ruta.
    assert por_id[segunda]["fecha_inicio"] == por_id[segunda]["inicio_temprano"] == "2026-03-10"
    assert por_id[segunda]["fecha_termino"] == por_id[segunda]["fin_temprano"] == "2026-03-16"
    assert por_id[tercera]["inicio_temprano"] == "2026-03-16"

    nuevas = (await _bitacora(control, escenario))[: -ya_estaban or None]
    assert {e["actividad_id"]: (e["tipo"], set(e["despues"])) for e in nuevas} == {
        str(escenario.actividad_id): ("estructura", {"duracion_dias", "fecha_termino"}),
        segunda: ("fechas", {"fecha_inicio", "fecha_termino"}),
    }


async def test_cambiar_los_vinculos_recorre_a_la_actividad_y_a_las_que_dependen(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    segunda, tercera = await _con_sucesoras(escenario)
    ruta = f"/api/v1/actividades/{segunda}/programacion"
    fechas = {"fecha_inicio": "2026-03-07", "fecha_termino": "2026-03-13"}
    assert (await control.patch(ruta, json=fechas)).status_code == 200
    ya_estaban = len(await _bitacora(control, escenario))

    # Ahora espera tres días a que termine la primera.
    espera = {"ref": str(escenario.actividad_id), "tipo": "FS", "lag_dias": 3}
    cuerpo = {"dependencias": [espera]}
    previa = (await control.post(f"{ruta}/previa", json=cuerpo)).json()
    assert [(s["actividad_id"], s["inicio_anterior"], s["inicio_nuevo"]) for s in previa] == [
        (segunda, "2026-03-07", "2026-03-10"),
        (tercera, "2026-03-13", "2026-03-16"),
    ]
    assert len(await _bitacora(control, escenario)) == ya_estaban

    respuesta = await control.patch(ruta, json=cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    guardada = respuesta.json()
    assert guardada["sucesoras"] == previa
    assert guardada["fecha_inicio"] == guardada["inicio_temprano"] == "2026-03-10"
    assert guardada["fecha_termino"] == guardada["fin_temprano"] == "2026-03-16"
    assert (await _inicios(control, escenario))[tercera] == "2026-03-16"

    [edicion] = (await _bitacora(control, escenario))[:-ya_estaban]
    assert edicion["tipo"] == "estructura"
    assert set(edicion["despues"]) == {"dependencias", "fecha_inicio", "fecha_termino"}


async def test_sin_arranque_fijo_vuelve_a_moverse_con_sus_predecesoras(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    segunda, tercera = await _con_sucesoras(escenario)
    ruta = f"/api/v1/actividades/{segunda}/programacion"
    # Empieza antes de que termine la primera: para eso queda con arranque fijo.
    fechas = {"fecha_inicio": "2026-03-04", "fecha_termino": "2026-03-10"}
    assert Decimal((await control.patch(ruta, json=fechas)).json()["inicio_dias"]) == 2
    ya_estaban = len(await _bitacora(control, escenario))

    cuerpo = {"inicio_dias": None}
    previa = (await control.post(f"{ruta}/previa", json=cuerpo)).json()
    assert [(s["actividad_id"], s["inicio_anterior"], s["inicio_nuevo"]) for s in previa] == [
        (segunda, "2026-03-04", "2026-03-07"),
        (tercera, "2026-03-10", "2026-03-13"),
    ]
    assert len(await _bitacora(control, escenario)) == ya_estaban

    respuesta = await control.patch(ruta, json=cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    guardada = respuesta.json()
    assert guardada["sucesoras"] == previa
    assert guardada["inicio_dias"] is None
    assert guardada["fecha_inicio"] == guardada["inicio_temprano"] == "2026-03-07"
    assert guardada["fecha_termino"] == guardada["fin_temprano"] == "2026-03-13"
    [edicion] = (await _bitacora(control, escenario))[:-ya_estaban]
    assert edicion["tipo"] == "estructura"
    assert set(edicion["despues"]) == {"inicio_dias", "fecha_inicio", "fecha_termino"}
    assert edicion["antes"]["inicio_dias"] is not None
    assert edicion["despues"]["inicio_dias"] is None

    # Ahora la primera dura tres días más y la empuja, con la que le sigue.
    assert (await _editar(control, escenario, {"duracion_dias": "8"})).status_code == 200
    inicios = await _inicios(control, escenario)
    assert (inicios[segunda], inicios[tercera]) == ("2026-03-10", "2026-03-16")


async def test_al_soltarla_se_guarda_el_dia_en_que_la_dejan_y_no_el_que_se_pidio(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    segunda, _ = await _con_sucesoras(escenario)
    ruta = f"/api/v1/actividades/{segunda}/programacion"
    fechas = {"fecha_inicio": "2026-03-07", "fecha_termino": "2026-03-13"}
    assert (await control.patch(ruta, json={**fechas, "inicio_dias": "5"})).status_code == 200

    antes = {"fecha_inicio": "2026-03-05", "fecha_termino": "2026-03-11", "inicio_dias": None}
    respuesta = await control.patch(ruta, json=antes)
    assert respuesta.status_code == 200, respuesta.text
    guardada = respuesta.json()
    assert {campo: guardada[campo] for campo in fechas} == fechas
    assert guardada["inicio_temprano"] == "2026-03-07"
    assert [s["actividad_id"] for s in guardada["sucesoras"]] == [segunda]


async def _asignar(escenario: Escenario, actividad_id: str) -> None:
    contratista = str(uuid.uuid4())
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "insert into contratista (id, org_id, clave, razon_social) "
                "values (:id, :org, 'CONT-V', 'Contratista de Prueba')"
            ),
            {"id": contratista, "org": escenario.org_id},
        )
        await conn.execute(
            text("update actividad set contratista_id = :c where id = :id"),
            {"c": contratista, "id": actividad_id},
        )
    await engine.dispose()


async def test_a_la_asignada_y_a_la_que_ya_empezo_no_se_les_quita(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    segunda, tercera = await _con_sucesoras(escenario)
    await _asignar(escenario, segunda)
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(
            text("update actividad set avance_pct = 40 where id = :id"), {"id": tercera}
        )
    await engine.dispose()
    ruta = "/api/v1/actividades/{}/programacion".format

    # Donde no hay arranque fijo no hay nada que quitar, y lo demás sí se guarda. Primero la
    # tercera: al cambiar la segunda, como ya empezó, queda fija donde está.
    for actividad in (tercera, segunda):
        cuerpo = {"inicio_dias": None, "duracion_dias": "4"}
        respuesta = await control.patch(ruta(actividad), json=cuerpo)
        assert respuesta.status_code == 200, respuesta.text
        assert respuesta.json()["inicio_dias"] is None

    for actividad, status, motivo in (
        (segunda, 409, "asignada a un contratista"),
        (tercera, 422, "ya empezó"),
    ):
        fija = await control.patch(ruta(actividad), json={"inicio_dias": "20"})
        assert fija.status_code == 200, fija.text
        respuesta = await control.patch(ruta(actividad), json={"inicio_dias": None})
        assert respuesta.status_code == status, respuesta.text
        assert motivo in respuesta.json()["detail"]
    programa = (await control.get(f"/api/v1/obras/{escenario.obra_id}/programa")).json()
    fijos = {a["id"]: a["inicio_dias"] for a in programa["actividades"]}
    assert Decimal(fijos[segunda]) == Decimal(fijos[tercera]) == 20


async def _en_la_base(sql: str, **params: object) -> None:
    engine = create_async_engine(DATABASE_URL_ADMIN)
    async with engine.begin() as conn:
        await conn.execute(text(sql), params)
    await engine.dispose()


async def _todas_fijas(escenario: Escenario) -> tuple[str, str, str]:
    """Como nace con las semanas del presupuesto, y ya vinculadas: 5 días desde el 2, 6 desde
    el 4 y 2 desde el 20."""
    primera, (segunda, tercera) = str(escenario.actividad_id), await _con_sucesoras(escenario)
    for actividad, dias in ((primera, 0), (segunda, 2), (tercera, 18)):
        await _en_la_base(
            "update actividad set inicio_dias = :dias where id = :id", dias=dias, id=actividad
        )
    return primera, segunda, tercera


async def _quitar(
    cliente: httpx.AsyncClient, escenario: Escenario, cuerpo: dict, que: str = "quitar"
) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/obras/{escenario.obra_id}/programa/arranques-fijos/{que}", json=cuerpo
    )


async def _fijos(cliente: httpx.AsyncClient, escenario: Escenario) -> set[str]:
    programa = (await cliente.get(f"/api/v1/obras/{escenario.obra_id}/programa")).json()
    return {a["id"] for a in programa["actividades"] if a["inicio_dias"] is not None}


async def test_se_le_quita_a_toda_la_obra_de_una_vez(
    escenario: Escenario, supervisor: httpx.AsyncClient
) -> None:
    primera, segunda, tercera = await _todas_fijas(escenario)

    previa = await _quitar(supervisor, escenario, {}, "previa")
    assert previa.status_code == 200, previa.text
    assert await _fijos(supervisor, escenario) == {primera, segunda, tercera}
    assert await _bitacora(supervisor, escenario) == []

    respuesta = await _quitar(supervisor, escenario, {})
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json() == previa.json()
    assert set(respuesta.json()["sueltas"]) == {primera, segunda, tercera}
    assert respuesta.json()["conservan"] == []
    # Solo se recorre la que empezaba antes de que terminara la primera.
    [movida] = respuesta.json()["afectadas"]
    assert (movida["actividad_id"], movida["inicio_anterior"], movida["inicio_nuevo"]) == (
        segunda,
        "2026-03-04",
        "2026-03-07",
    )
    assert await _fijos(supervisor, escenario) == set()
    assert await _inicios(supervisor, escenario) == {
        primera: "2026-03-02",
        segunda: "2026-03-07",
        tercera: "2026-03-20",
    }
    bitacora = {e["actividad_id"]: e for e in await _bitacora(supervisor, escenario)}
    assert {ref: (e["tipo"], set(e["despues"])) for ref, e in bitacora.items()} == {
        primera: ("estructura", {"inicio_dias"}),
        segunda: ("estructura", {"inicio_dias"}),
        # Le sobra lugar: la detiene su día, ahora como fecha capturada.
        tercera: ("estructura", {"inicio_dias", "fecha_inicio"}),
    }
    assert Decimal(bitacora[tercera]["antes"]["inicio_dias"]) == 18

    # Ya no hay qué quitar: no escribe nada.
    otra = (await _quitar(supervisor, escenario, {})).json()
    assert otra == {"sueltas": [], "conservan": [], "afectadas": []}
    assert len(await _bitacora(supervisor, escenario)) == 3


async def test_se_le_quita_solo_a_un_frente(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    primera, segunda, tercera = await _todas_fijas(escenario)
    frente = str(uuid.uuid4())
    await _en_la_base(
        "insert into frente (id, org_id, clave, nombre) values (:id, :org, 'F-1', 'F-1')",
        id=frente,
        org=escenario.org_id,
    )
    await _en_la_base("update actividad set frente_id = null where obra_id = :o", o=escenario.obra_id)
    await _en_la_base("update actividad set frente_id = :f where id = :a", f=frente, a=segunda)

    respuesta = await _quitar(control, escenario, {"frente_id": frente})
    assert respuesta.json()["sueltas"] == [segunda]
    assert await _fijos(control, escenario) == {primera, tercera}

    respuesta = await _quitar(control, escenario, {"sin_frente": True})
    assert set(respuesta.json()["sueltas"]) == {primera, tercera}
    assert await _fijos(control, escenario) == set()

    ambos = await _quitar(control, escenario, {"frente_id": frente, "sin_frente": True})
    assert ambos.status_code == 422


async def test_la_asignada_y_la_que_ya_empezo_conservan_su_arranque_fijo(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    primera, segunda, tercera = await _todas_fijas(escenario)
    await _asignar(escenario, segunda)
    await _en_la_base("update actividad set avance_pct = 40 where id = :id", id=tercera)

    respuesta = (await _quitar(control, escenario, {})).json()
    assert respuesta["sueltas"] == [primera]
    assert {c["actividad_id"]: c["motivo"] for c in respuesta["conservan"]} == {
        segunda: "asignada",
        tercera: "iniciada",
    }
    assert await _fijos(control, escenario) == {segunda, tercera}


async def test_en_una_obra_sin_fecha_de_arranque_no_se_amontonan_en_el_primer_dia(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    primera, segunda, tercera = await _todas_fijas(escenario)
    await _en_la_base("update obra set fecha_inicio = null where id = :o", o=escenario.obra_id)

    respuesta = (await _quitar(control, escenario, {})).json()
    assert set(respuesta["sueltas"]) == {primera, segunda}
    assert respuesta["conservan"] == [
        {"actividad_id": tercera, "motivo": "sin_fecha_de_arranque"}
    ]
    assert await _fijos(control, escenario) == {tercera}


async def test_quien_no_edita_la_estructura_no_quita_arranques_fijos(
    escenario: Escenario,
    residente: httpx.AsyncClient,
    super_intendente: httpx.AsyncClient,
    control: httpx.AsyncClient,
    contexto_ajeno: ContextoSesion,
) -> None:
    fijas = set(await _todas_fijas(escenario))
    async with _cliente(replace(contexto_ajeno, rol="control_obra")) as de_otra_organizacion:
        for que in ("previa", "quitar"):
            for cliente, status in (
                (residente, 403),
                (super_intendente, 403),
                (de_otra_organizacion, 404),
            ):
                respuesta = await _quitar(cliente, escenario, {}, que)
                assert respuesta.status_code == status, respuesta.text
    assert await _fijos(control, escenario) == fijas


async def test_la_asignada_no_se_mueve_por_sus_vinculos_y_se_avisa(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    segunda, _ = await _con_sucesoras(escenario)
    await _asignar(escenario, segunda)
    antes = await _inicios(control, escenario)

    # Sin predecesoras podría empezar con la obra, pero su fecha no se mueve sola (P-4).
    respuesta = await control.patch(
        f"/api/v1/actividades/{segunda}/programacion", json={"dependencias": []}
    )
    assert respuesta.status_code == 200, respuesta.text
    [aviso] = respuesta.json()["sucesoras"]
    assert aviso["actividad_id"] == segunda
    assert aviso["motivo"] == "asignada"
    assert aviso["inicio_nuevo"] == "2026-03-02"
    assert await _inicios(control, escenario) == antes


async def test_con_mas_cuadrillas_lo_que_sigue_no_se_recorre(
    escenario: Escenario, residente: httpx.AsyncClient, control: httpx.AsyncClient
) -> None:
    segunda, tercera = await _con_sucesoras(escenario)
    fechas = {"fecha_inicio": "2026-03-05", "fecha_termino": "2026-03-10"}
    ruta = f"/api/v1/actividades/{escenario.actividad_id}/programacion/previa"

    # La previa dice con cuántas alcanza y no escribe nada.
    antes = await _inicios(control, escenario)
    previa = (await control.post(ruta, json=fechas)).json()
    assert previa[0]["cuadrillas_sugeridas"] == 2
    assert await _inicios(control, escenario) == antes
    assert await _bitacora(control, escenario) == []

    cuerpo = {**fechas, "refuerzos": [{"actividad_id": segunda, "cuadrillas": 2}]}
    assert (await _editar(residente, escenario, cuerpo)).status_code == 403
    respuesta = await _editar(control, escenario, cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    assert await _inicios(control, escenario) == {
        str(escenario.actividad_id): "2026-03-05",
        segunda: "2026-03-10",
        tercera: antes[tercera],
    }
    del_refuerzo = next(
        e for e in await _bitacora(control, escenario) if e["actividad_id"] == segunda
    )
    assert del_refuerzo["despues"]["cuadrillas"] == 2
    assert del_refuerzo["antes"]["cuadrillas"] == 1
