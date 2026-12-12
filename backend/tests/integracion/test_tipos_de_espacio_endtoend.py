"""Catálogo de tipos de espacio (fase 3.2, migración 0177) contra Postgres real: los 13 base siembran solos, un tipo propio se usa en un espacio, el ajuste de una obra
hereda lo que deja vacío, los base no se borran, un tipo en uso tampoco, y solo Control de obra escribe. Ninguna cantidad cambia."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import Escenario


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
async def ajeno(contexto_ajeno: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_ajeno) as c:
        yield c


async def test_el_catalogo_trae_los_trece_tipos_base(control: httpx.AsyncClient) -> None:
    r = await control.get("/api/v1/tipos-de-espacio")
    assert r.status_code == 200, r.text
    claves = [t["clave"] for t in r.json()]
    assert len(claves) == 13 and claves[0] == "recamara" and "otro" in claves
    assert all(t["base"] for t in r.json())
    bano = next(t for t in r.json() if t["clave"] == "bano")
    assert float(bano["azulejo_altura_m"]) == 2.1


async def test_un_tipo_propio_se_usa_en_un_espacio_y_no_se_borra_mientras_lo_use(control: httpx.AsyncClient, escenario: Escenario) -> None:
    r = await control.post("/api/v1/tipos-de-espacio", json={"nombre": "Cuarto de lavado", "azulejo_altura_m": "1.50", "piso": "Loseta"})
    assert r.status_code == 201, r.text
    tipo = r.json()
    assert tipo["clave"] == "cuarto_de_lavado" and tipo["base"] is False and float(tipo["azulejo_altura_m"]) == 1.5
    e = await control.post(f"/api/v1/obras/{escenario.obra_id}/espacios", json={"nombre": "Lavado 1", "tipo": "cuarto_de_lavado"})
    assert e.status_code == 201, e.text
    assert e.json()["tipo"] == "cuarto_de_lavado"
    malo = await control.post(f"/api/v1/obras/{escenario.obra_id}/espacios", json={"nombre": "X", "tipo": "no_existe"})
    assert malo.status_code == 422
    en_uso = await control.delete(f"/api/v1/tipos-de-espacio/{tipo['id']}")
    assert en_uso.status_code == 422 and "Hay espacios" in en_uso.text
    assert (await control.delete(f"/api/v1/espacios/{e.json()['id']}")).status_code == 204
    assert (await control.delete(f"/api/v1/tipos-de-espacio/{tipo['id']}")).status_code == 204


async def test_los_tipos_base_no_se_borran_ni_se_repite_el_nombre(control: httpx.AsyncClient) -> None:
    base = next(t for t in (await control.get("/api/v1/tipos-de-espacio")).json() if t["clave"] == "cocina")
    r = await control.delete(f"/api/v1/tipos-de-espacio/{base['id']}")
    assert r.status_code == 422 and "base" in r.text
    r = await control.post("/api/v1/tipos-de-espacio", json={"nombre": "cocina"})
    assert r.status_code == 422
    r = await control.put(f"/api/v1/tipos-de-espacio/{base['id']}", json={"nombre": "Cocina integral", "piso": "Porcelanato"})
    assert r.status_code == 200 and r.json()["clave"] == "cocina" and r.json()["piso"] == "Porcelanato"


async def test_el_ajuste_de_la_obra_hereda_lo_que_deja_vacio(control: httpx.AsyncClient, escenario: Escenario) -> None:
    r = await control.put(f"/api/v1/obras/{escenario.obra_id}/tipos-de-espacio/bano", json={"azulejo_altura_m": "2.40"})
    assert r.status_code == 200, r.text
    bano = next(t for t in r.json() if t["clave"] == "bano")
    assert float(bano["azulejo_altura_m"]) == 2.4 and bano["ajustado"] is True and float(bano["altura_libre_m"]) == 2.4
    # El catálogo de la organización no se movió.
    cat = next(t for t in (await control.get("/api/v1/tipos-de-espacio")).json() if t["clave"] == "bano")
    assert float(cat["azulejo_altura_m"]) == 2.1
    # Todo vacío quita el ajuste.
    r = await control.put(f"/api/v1/obras/{escenario.obra_id}/tipos-de-espacio/bano", json={})
    bano = next(t for t in r.json() if t["clave"] == "bano")
    assert float(bano["azulejo_altura_m"]) == 2.1 and bano["ajustado"] is False
    assert (await control.put(f"/api/v1/obras/{escenario.obra_id}/tipos-de-espacio/nada", json={"piso": "x"})).status_code == 404
    assert (await control.put(f"/api/v1/obras/{escenario.obra_id}/tipos-de-espacio/bano", json={"azulejo_altura_m": "12"})).status_code == 422


async def test_quien_no_es_control_de_obra_lee_pero_no_escribe(residente: httpx.AsyncClient, escenario: Escenario) -> None:
    assert (await residente.get("/api/v1/tipos-de-espacio")).status_code == 200
    assert (await residente.post("/api/v1/tipos-de-espacio", json={"nombre": "Nuevo"})).status_code == 403
    assert (await residente.put(f"/api/v1/obras/{escenario.obra_id}/tipos-de-espacio/bano", json={"piso": "x"})).status_code == 403


async def test_otra_organizacion_tiene_su_propio_catalogo(control: httpx.AsyncClient, ajeno: httpx.AsyncClient) -> None:
    assert (await control.post("/api/v1/tipos-de-espacio", json={"nombre": "Solo de Alfa"})).status_code == 201
    claves = [t["clave"] for t in (await ajeno.get("/api/v1/tipos-de-espacio")).json()]
    assert "solo_de_alfa" not in claves


async def test_el_reinicio_de_la_organizacion_borra_el_catalogo_y_se_resiembra_al_primer_uso(
    control: httpx.AsyncClient, contexto_control: ContextoSesion
) -> None:
    from tests.integracion.test_reiniciar_organizacion import _reiniciar

    assert (await control.post("/api/v1/tipos-de-espacio", json={"nombre": "Propio antes del reinicio"})).status_code == 201
    await _reiniciar(contexto_control)
    # La API vuelve a sembrar los 13 base; el tipo propio no regresa.
    r = await control.get("/api/v1/tipos-de-espacio")
    assert r.status_code == 200, r.text
    claves = [t["clave"] for t in r.json()]
    assert len(claves) == 13 and "propio_antes_del_reinicio" not in claves
