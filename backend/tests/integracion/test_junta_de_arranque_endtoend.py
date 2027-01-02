"""La junta de arranque: Control de obra marca la obra `iniciada`
(WORKFLOWS.md §8.1, D-537 `marcar_obra_iniciada`) — por HTTP de punta a punta
contra Postgres real.

`Obra.iniciar` existía en el dominio y nadie lo llamaba: el estatus `iniciada`
era inalcanzable y el cronograma arrancaba el día del alta, no el de la junta.
Lo que se fija aquí es lo que solo se ve cruzando router → caso de uso →
repositorio → trigger de avance → RLS:

 1. Control declara la junta: la obra queda `iniciada` con la fecha de la junta;
 2. esa fecha es el arranque del cronograma: la ruta crítica se recalcula contra
    ella (es lo que dispara las fechas contractuales);
 3. con avance 0 la obra **conserva** `iniciada` (el trigger no la devuelve a
    `pendiente`), y con avance pasa a `en_proceso` como siempre;
 4. solo una obra `pendiente` se inicia; solo Control de obra lo hace; otra
    organización no la ve;
 5. si no es el día planeado, las fechas capturadas se recorren con la obra y quedan en la
    bitácora; las de lo asignado se quedan y se dice cuáles son. La previa lo calcula sin
    escribir nada.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import date, timedelta

import httpx
import pytest

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import Escenario
from tests.integracion.test_edicion_de_programa_endtoend import (
    _asignar,
    _bitacora,
    _con_sucesoras,
    _en_la_base,
    _inicios,
    _quitar,
    _todas_fijas,
)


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


def _iniciar(cliente: httpx.AsyncClient, escenario: Escenario, cuerpo: dict | None = None):
    return cliente.post(
        f"/api/v1/obras/{escenario.obra_id}/iniciar",
        json=cuerpo if cuerpo is not None else {},
        headers={"Idempotency-Key": f"junta-{id(cuerpo)}-{date.today()}-{escenario.obra_id}"},
    )


async def _obra(cliente: httpx.AsyncClient, escenario: Escenario) -> dict:
    respuesta = await cliente.get(f"/api/v1/obras/{escenario.obra_id}")
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


async def test_control_declara_la_junta_y_la_obra_queda_iniciada(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    assert (await _obra(control, escenario))["estatus"] == "pendiente"

    fecha = date.today() + timedelta(days=14)
    respuesta = await _iniciar(control, escenario, {"fecha": fecha.isoformat()})
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["estatus"] == "iniciada"
    assert respuesta.json()["fecha_inicio"] == fecha.isoformat()

    obra = await _obra(control, escenario)
    assert obra["estatus"] == "iniciada"
    assert obra["fecha_inicio"] == fecha.isoformat()


async def test_sin_fecha_la_junta_es_hoy(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    respuesta = await _iniciar(control, escenario)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["fecha_inicio"] == date.today().isoformat()


async def test_la_fecha_de_la_junta_es_el_arranque_del_cronograma(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    fecha = date.today() + timedelta(days=30)
    assert (await _iniciar(control, escenario, {"fecha": fecha.isoformat()})).status_code == 200

    ruta = (await control.get(f"/api/v1/obras/{escenario.obra_id}/ruta-critica")).json()
    assert ruta["fecha_inicio"] == fecha.isoformat()
    # Una actividad sin predecesoras ni fechas propias arranca el día de la junta.
    [actividad] = ruta["actividades"]
    assert actividad["inicio_temprano"] == fecha.isoformat()


async def test_con_avance_cero_conserva_iniciada_y_con_avance_pasa_a_en_proceso(
    escenario: Escenario, control: httpx.AsyncClient, residente: httpx.AsyncClient
) -> None:
    assert (await _iniciar(control, escenario)).status_code == 200

    # Capturar 0 no devuelve la obra a `pendiente`: la junta ya se dio.
    cero = await residente.patch(
        f"/api/v1/actividades/{escenario.actividad_id}/avance", json={"cant_ejecutada": "0"}
    )
    assert cero.status_code == 200, cero.text
    assert (await _obra(control, escenario))["estatus"] == "iniciada"

    avance = await residente.patch(
        f"/api/v1/actividades/{escenario.actividad_id}/avance", json={"cant_ejecutada": "40"}
    )
    assert avance.status_code == 200, avance.text
    assert (await _obra(control, escenario))["estatus"] == "en_proceso"


async def test_solo_una_obra_pendiente_se_inicia(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    assert (await _iniciar(control, escenario, {"fecha": "2031-03-03"})).status_code == 200

    otra_vez = await control.post(
        f"/api/v1/obras/{escenario.obra_id}/iniciar",
        json={"fecha": "2031-03-10"},
        headers={"Idempotency-Key": "junta-segunda-vez"},
    )
    assert otra_vez.status_code == 409, otra_vez.text
    assert otra_vez.json()["type"].endswith("flujo-de-obra")
    # La junta original no se movió.
    assert (await _obra(control, escenario))["fecha_inicio"] == "2031-03-03"


async def test_la_junta_no_puede_ser_despues_del_fin_de_la_obra(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    fin = await control.patch(
        f"/api/v1/obras/{escenario.obra_id}", json={"fecha_fin": "2031-03-01"}
    )
    assert fin.status_code == 200, fin.text

    respuesta = await _iniciar(control, escenario, {"fecha": "2031-04-01"})
    assert respuesta.status_code == 422, respuesta.text
    assert (await _obra(control, escenario))["estatus"] == "pendiente"


async def test_solo_control_de_obra_declara_la_junta(
    escenario: Escenario,
    residente: httpx.AsyncClient,
    supervisor: httpx.AsyncClient,
    super_intendente: httpx.AsyncClient,
    control: httpx.AsyncClient,
) -> None:
    for cliente in (residente, supervisor, super_intendente):
        assert (await _iniciar(cliente, escenario)).status_code == 403
    assert (await _obra(control, escenario))["estatus"] == "pendiente"


async def test_otra_organizacion_no_puede_iniciarla(
    escenario: Escenario, ajeno: httpx.AsyncClient
) -> None:
    # El contexto ajeno es de super intendente: el rol ya lo frena. Se prueba
    # además con el rol correcto en otra organización.
    assert (await _iniciar(ajeno, escenario)).status_code == 403


async def test_control_de_otra_organizacion_recibe_404(
    escenario: Escenario, contexto_ajeno: ContextoSesion
) -> None:
    control_ajeno = ContextoSesion(
        org_id=contexto_ajeno.org_id, usuario_id=contexto_ajeno.usuario_id, rol="control_obra"
    )
    async with _cliente(control_ajeno) as cliente:
        # Sin `Idempotency-Key`: la organización ajena no existe en la base y el
        # registro de la clave toparía con su llave foránea antes de llegar a RLS.
        r = await cliente.post(f"/api/v1/obras/{escenario.obra_id}/iniciar", json={})
        assert r.status_code == 404, r.text


# --- 5. Las fechas capturadas siguen a la obra ---------------------------------------


async def _con_fechas(escenario: Escenario) -> tuple[str, str, str]:
    """Planeada para el lunes 3 de marzo de 2031: la primera, del 3 al 8; la segunda, que la
    sigue, del 10 al 16, y detrás la tercera, sin fecha propia."""
    primera, (segunda, tercera) = str(escenario.actividad_id), await _con_sucesoras(escenario)
    await _en_la_base(
        "update obra set fecha_inicio = '2031-03-03' where id = :o", o=escenario.obra_id
    )
    for actividad, inicio, termino in (
        (primera, "2031-03-03", "2031-03-08"),
        (segunda, "2031-03-10", "2031-03-16"),
    ):
        await _en_la_base(
            "update actividad set fecha_inicio = cast(cast(:i as text) as date), "
            " fecha_termino = cast(cast(:t as text) as date) where id = :id",
            i=inicio,
            t=termino,
            id=actividad,
        )
    return primera, segunda, tercera


async def _previa(cliente: httpx.AsyncClient, escenario: Escenario, fecha: str) -> httpx.Response:
    return await cliente.post(
        f"/api/v1/obras/{escenario.obra_id}/iniciar/previa", json={"fecha": fecha}
    )


async def _capturadas(cliente: httpx.AsyncClient, escenario: Escenario) -> dict[str, tuple]:
    programa = (await cliente.get(f"/api/v1/obras/{escenario.obra_id}/programa")).json()
    return {a["id"]: (a["fecha_inicio"], a["fecha_termino"]) for a in programa["actividades"]}


@pytest.mark.parametrize(
    ("junta", "dias", "primera_", "segunda_", "tercera_"),
    [
        ("2031-03-10", 7, ("2031-03-10", "2031-03-15"), ("2031-03-17", "2031-03-23"), "2031-03-23"),
        ("2031-02-28", -3, ("2031-02-28", "2031-03-05"), ("2031-03-07", "2031-03-13"), "2031-03-13"),
    ],
)
async def test_las_fechas_capturadas_se_recorren_con_la_obra(
    escenario: Escenario,
    control: httpx.AsyncClient,
    junta: str,
    dias: int,
    primera_: tuple[str, str],
    segunda_: tuple[str, str],
    tercera_: str,
) -> None:
    primera, segunda, tercera = await _con_fechas(escenario)
    antes = await _capturadas(control, escenario)

    previa = await _previa(control, escenario, junta)
    assert previa.status_code == 200, previa.text
    assert previa.json() == {
        "arranque_anterior": "2031-03-03",
        "dias": dias,
        "recorridas": 3,
        "conservan": [],
        "esperan": 0,
    }
    assert (await _obra(control, escenario))["estatus"] == "pendiente"
    assert await _capturadas(control, escenario) == antes
    assert await _bitacora(control, escenario) == []

    respuesta = await _iniciar(control, escenario, {"fecha": junta})
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["programa"] == previa.json()
    assert await _capturadas(control, escenario) == {
        primera: primera_,
        segunda: segunda_,
        tercera: (None, None),
    }
    assert await _inicios(control, escenario) == {
        primera: primera_[0],
        segunda: segunda_[0],
        tercera: tercera_,
    }
    bitacora = {e["actividad_id"]: e for e in await _bitacora(control, escenario)}
    assert set(bitacora) == {primera, segunda}
    assert {(e["tipo"], e["rol"], e["usuario_id"]) for e in bitacora.values()} == {
        ("fechas", "control_obra", str(escenario.control_id))
    }
    assert bitacora[segunda]["antes"] == {
        "fecha_inicio": "2031-03-10",
        "fecha_termino": "2031-03-16",
    }
    assert bitacora[segunda]["despues"] == {
        "fecha_inicio": segunda_[0],
        "fecha_termino": segunda_[1],
        "junta_de_arranque": junta,
    }


async def test_el_dia_planeado_el_programa_queda_igual(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    await _con_fechas(escenario)
    antes = await _capturadas(control, escenario)
    respuesta = await _iniciar(control, escenario, {"fecha": "2031-03-03"})
    assert respuesta.json()["programa"] == {
        "arranque_anterior": "2031-03-03",
        "dias": 0,
        "recorridas": 0,
        "conservan": [],
        "esperan": 0,
    }
    assert await _capturadas(control, escenario) == antes
    assert await _bitacora(control, escenario) == []


async def test_las_que_soltaron_su_arranque_fijo_tambien_siguen_a_la_obra(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    primera, segunda, tercera = await _todas_fijas(escenario)
    assert (await _quitar(control, escenario, {})).status_code == 200
    # La primera empuja a la segunda; la tercera conservó su día, ahora como fecha capturada.
    assert await _inicios(control, escenario) == {
        primera: "2026-03-02",
        segunda: "2026-03-07",
        tercera: "2026-03-20",
    }
    await _iniciar(control, escenario, {"fecha": "2026-03-12"})
    assert await _inicios(control, escenario) == {
        primera: "2026-03-12",
        segunda: "2026-03-17",
        tercera: "2026-03-30",
    }


async def test_la_asignada_conserva_su_fecha_y_al_reprogramarla_la_sigue_lo_demas(
    escenario: Escenario,
    control: httpx.AsyncClient,
    residente: httpx.AsyncClient,
    supervisor: httpx.AsyncClient,
) -> None:
    primera, segunda, tercera = await _con_fechas(escenario)
    await _asignar(escenario, segunda)

    programa = (await _iniciar(control, escenario, {"fecha": "2031-03-07"})).json()["programa"]
    assert (programa["dias"], programa["recorridas"], programa["esperan"]) == (4, 1, 1)
    [conserva] = programa["conservan"]
    assert conserva == {
        "actividad_id": segunda,
        "descripcion": "Sigue",
        "nivel_descripcion": None,
        "etapa_descripcion": None,
        "contratista": "Contratista de Prueba",
        "motivo": "asignada",
        "fecha_inicio": "2031-03-10",
        "fecha_termino": "2031-03-16",
        "inicio_con_la_obra": "2031-03-14",
        "termino_con_la_obra": "2031-03-20",
        "antes_de_la_junta": False,
    }
    # La primera termina ahora el 12, encima de la asignada, y aun así la ruta no la mueve.
    assert await _inicios(control, escenario) == {
        primera: "2031-03-07",
        segunda: "2031-03-10",
        tercera: "2031-03-16",
    }
    bitacora = {e["actividad_id"]: e for e in await _bitacora(control, escenario)}
    assert bitacora[segunda]["tipo"] == "estructura"
    assert set(bitacora[segunda]["despues"]) == {"inicio_dias", "junta_de_arranque"}

    # Se reprograma a la que le tocaba, y el programa queda recorrido completo una sola vez.
    propuesta = await residente.post(
        f"/api/v1/actividades/{segunda}/reprogramaciones",
        json={
            "fecha_inicio": conserva["inicio_con_la_obra"],
            "fecha_termino": conserva["termino_con_la_obra"],
            "motivo": "La junta de arranque fue el 7",
        },
    )
    assert propuesta.status_code == 201, propuesta.text
    for cliente, paso in ((supervisor, "revisar"), (control, "validar"), (control, "aplicar")):
        hecho = await cliente.post(
            f"/api/v1/reprogramaciones/{propuesta.json()['id']}/{paso}", json={}
        )
        assert hecho.status_code == 200, hecho.text
    assert await _inicios(control, escenario) == {
        primera: "2031-03-07",
        segunda: "2031-03-14",
        tercera: "2031-03-20",
    }


async def test_la_asignada_que_queda_antes_de_la_junta_se_senala(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    primera, segunda, tercera = await _con_fechas(escenario)
    await _asignar(escenario, primera)
    programa = (await _iniciar(control, escenario, {"fecha": "2031-03-10"})).json()["programa"]
    [conserva] = programa["conservan"]
    assert (conserva["fecha_inicio"], conserva["inicio_con_la_obra"]) == ("2031-03-03", "2031-03-10")
    assert conserva["antes_de_la_junta"] is True
    # La ruta la espera el día de la junta, y lo demás va con la obra.
    assert (programa["recorridas"], programa["esperan"]) == (2, 0)
    assert await _inicios(control, escenario) == {
        primera: "2031-03-10",
        segunda: "2031-03-17",
        tercera: "2031-03-23",
    }


async def test_sin_arranque_planeado_las_fechas_capturadas_se_quedan(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    await _con_fechas(escenario)
    await _en_la_base("update obra set fecha_inicio = null where id = :o", o=escenario.obra_id)
    antes = await _capturadas(control, escenario)
    programa = (await _iniciar(control, escenario, {"fecha": "2031-03-10"})).json()["programa"]
    assert programa == {
        "arranque_anterior": None,
        "dias": 0,
        "recorridas": 0,
        "conservan": [],
        "esperan": 0,
    }
    assert await _capturadas(control, escenario) == antes


async def test_dos_juntas_a_la_vez_recorren_el_programa_una_sola_vez(
    escenario: Escenario, control: httpx.AsyncClient
) -> None:
    primera, _, _ = await _con_fechas(escenario)
    ruta = f"/api/v1/obras/{escenario.obra_id}/iniciar"
    respuestas = await asyncio.gather(
        *(
            control.post(ruta, json={"fecha": "2031-03-10"}, headers={"Idempotency-Key": clave})
            for clave in ("junta-una", "junta-otra")
        )
    )
    assert sorted(r.status_code for r in respuestas) == [200, 409], [r.text for r in respuestas]
    assert (await _capturadas(control, escenario))[primera] == ("2031-03-10", "2031-03-15")
    assert len(await _bitacora(control, escenario)) == 2


async def test_la_previa_falla_por_lo_mismo_que_la_junta(
    escenario: Escenario,
    control: httpx.AsyncClient,
    supervisor: httpx.AsyncClient,
    contexto_ajeno: ContextoSesion,
) -> None:
    assert (await _previa(supervisor, escenario, "2031-03-10")).status_code == 403
    ajeno = ContextoSesion(
        org_id=contexto_ajeno.org_id, usuario_id=contexto_ajeno.usuario_id, rol="control_obra"
    )
    async with _cliente(ajeno) as de_otra_organizacion:
        assert (await _previa(de_otra_organizacion, escenario, "2031-03-10")).status_code == 404

    await _en_la_base(
        "update obra set fecha_fin = '2031-04-01' where id = :o", o=escenario.obra_id
    )
    assert (await _previa(control, escenario, "2031-04-02")).status_code == 422
    assert (await _iniciar(control, escenario, {"fecha": "2031-03-10"})).status_code == 200
    assert (await _previa(control, escenario, "2031-03-12")).status_code == 409
