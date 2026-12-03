"""La semilla del muro confinado (primer artefacto muro, F1) por HTTP contra Postgres real: carga K-1 a K-8, los aparentes y las cadenas con sus
conceptos por contexto y escalón; es idempotente; enlaza los conceptos que el catálogo de la organización ya trae y deja propuestos los que no
(y los enlaza en la corrida siguiente cuando el catálogo los trae)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

SEMILLA = "/api/v1/semilla-de-confinado"
ELEMENTOS = "/api/v1/elementos-parametricos"
CLAVES = ["K-1", "K-2", "K-3", "K-4", "K-5", "K-6", "K-7", "K-8", "CDA-1", "CEA-1", "KA-1", "CE-1", "CE-2", "CD-1"]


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


async def _concepto_del_catalogo(escenario: Escenario, clave: str, unidad: str) -> str:
    """El concepto en el catálogo de la organización (lo carga el catálogo OPUS en producción)."""
    ident = uuid.uuid4()
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            u = (await c.execute(text("select id from unidad where org_id = :o and clave = :u"), {"o": str(escenario.org_id), "u": unidad})).scalar()
            if u is None:
                u = uuid.uuid4()
                await c.execute(text("insert into unidad (id, org_id, clave, nombre) values (:i, :o, :c, :c)"), {"i": str(u), "o": str(escenario.org_id), "c": unidad})
            await c.execute(
                text("insert into concepto (id, org_id, clave, descripcion, unidad_id) values (:i, :o, :k, :k, :u)"),
                {"i": str(ident), "o": str(escenario.org_id), "k": clave, "u": str(u)},
            )
    finally:
        await motor.dispose()
    return str(ident)


async def _conceptos(control: httpx.AsyncClient, clave: str) -> list[dict[str, object]]:
    elementos = (await control.get(ELEMENTOS)).json()
    ident = next(e["id"] for e in elementos if e["clave"] == clave)
    r = await control.get(f"{ELEMENTOS}/{ident}/conceptos-por-contexto")
    assert r.status_code == 200, r.text
    return list(r.json()["conceptos"])


async def test_la_semilla_se_carga_sola_una_vez_y_dice_que_cadena_paga_que_concepto(control: httpx.AsyncClient) -> None:
    antes = (await control.get(SEMILLA)).json()
    assert [e["clave"] for e in antes["elementos"]] == CLAVES and not any(e["existe"] for e in antes["elementos"])
    assert {c["elemento"]: (c["concepto"], c["posicion"]) for c in antes["cadenas"]} == {
        "CE-1": ("EST-02310", "cerramiento"), "CE-2": ("EST-02320", "cerramiento"), "CD-1": ("BAP-01100", "desplante"),
    }
    assert all(c["fuente"] and c["pregunta"] for c in antes["cadenas"])

    r = await control.post(SEMILLA)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["creados"] == CLAVES and cuerpo["ya_estaban"] == [] and cuerpo["avisos"]
    # El catálogo de la organización de la prueba está vacío: todos los conceptos quedan propuestos (sin precio), ninguno enlazado.
    assert cuerpo["conceptos"]["agregados"] == 0 and len(cuerpo["conceptos"]["propuestos"]) == 28

    k1 = {(c["clave"], c["alto_hasta_m"]): c for c in await _conceptos(control, "K-1")}
    assert set(k1) == {("EST-10013", 1.0), ("EST-10012", 1.5), ("EST-10010", 4.0), ("EST-10011", 6.0), ("EST-02110", None)}
    assert all(c["estado"] == "propuesto" and c["nuevo"] for c in k1.values())
    assert (k1["EST-10010", 4.0]["unidad"], k1["EST-10010", 4.0]["ranura"]) == ("pza", "acero")
    assert (k1["EST-02110", None]["unidad"], k1["EST-02110", None]["ranura"]) == ("ml", "colado")
    cd = (await _conceptos(control, "CD-1"))[0]
    assert (cd["clave"], cd["unidad"], cd["ranura"]) == ("BAP-01100", "ml", "completo")
    assert [c["clave"] for c in await _conceptos(control, "CE-1")] == ["EST-02310"]

    # Idempotente: otra corrida no crea ni agrega nada.
    r2 = (await control.post(SEMILLA)).json()
    assert r2["creados"] == [] and r2["ya_estaban"] == CLAVES
    assert r2["conceptos"]["agregados"] == 0 and r2["conceptos"]["propuestos"] == [] and r2["conceptos"]["existentes"] == 28
    assert len((await control.get(ELEMENTOS)).json()) == 14
    despues = (await control.get(SEMILLA)).json()
    assert all(e["existe"] and all(c["esta"] for c in e["conceptos"]) for e in despues["elementos"])


async def test_enlaza_los_conceptos_del_catalogo_y_enlaza_despues_los_que_se_propusieron(control: httpx.AsyncClient, escenario: Escenario) -> None:
    await _concepto_del_catalogo(escenario, "EST-02110", "ml")
    await _concepto_del_catalogo(escenario, "EST-10010", "pza")
    r = (await control.post(SEMILLA)).json()
    assert r["conceptos"]["agregados"] == 2 and "K-1:EST-10010" not in r["conceptos"]["propuestos"]
    k1 = {c["clave"]: c for c in await _conceptos(control, "K-1")}
    assert (k1["EST-02110"]["estado"], k1["EST-10010"]["estado"], k1["EST-10012"]["estado"]) == ("autorizado", "autorizado", "propuesto")
    assert k1["EST-02110"]["descripcion_catalogo"] == "EST-02110"  # no pisa la descripción del catálogo

    # El catálogo trae después la cadena CE-1: la corrida siguiente la enlaza (pasa de propuesta a autorizada) sin duplicar nada.
    await _concepto_del_catalogo(escenario, "EST-02310", "m")
    r2 = (await control.post(SEMILLA)).json()
    assert r2["conceptos"]["autorizados"] == 1 and r2["creados"] == []
    ce = await _conceptos(control, "CE-1")
    assert [(c["clave"], c["estado"]) for c in ce] == [("EST-02310", "autorizado")]


async def test_solo_costos_y_control_cargan_y_cualquiera_ve(residente: httpx.AsyncClient) -> None:
    assert (await residente.post(SEMILLA)).status_code == 403
    assert (await residente.get(SEMILLA)).status_code == 200


async def test_las_ranuras_de_cadena_salen_en_el_parametrico_por_confirmar(control: httpx.AsyncClient, escenario: Escenario) -> None:
    r = await control.get(f"/api/v1/obras/{escenario.obra_id}/enlaces-de-ranura")
    assert r.status_code == 200, r.text
    cadenas = {x["ranura"]: x for x in r.json()["ranuras_de_cadena"]}
    assert {k: (v["sugerido_clave"], v["por_confirmar"], v["grupo"]) for k, v in cadenas.items()} == {
        "elemento:CE-1:completo": ("EST-02310", True, "cadena"),
        "elemento:CE-2:completo": ("EST-02320", True, "cadena"),
        "elemento:CD-1:completo": ("BAP-01100", True, "cadena"),
    }
    assert all(v["fuente"] for v in cadenas.values())


async def test_la_semilla_de_una_organizacion_no_la_ve_otra(control: httpx.AsyncClient, contexto_ajeno: ContextoSesion) -> None:
    """RLS: los elementos y conceptos que carga la semilla son de la organización que la cargó."""
    assert (await control.post(SEMILLA)).status_code == 200
    async with _cliente(contexto_ajeno) as ajeno:
        vista = await ajeno.get(SEMILLA)
        assert vista.status_code == 200
        assert not any(e["existe"] for e in vista.json()["elementos"])
        assert (await ajeno.get(ELEMENTOS)).json() == []
