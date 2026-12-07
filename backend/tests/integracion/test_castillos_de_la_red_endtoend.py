"""Castillos de la red de muros (fase 2.2) contra Postgres real: las reglas los colocan en extremos, esquinas y T; lo manual sobrevive al recalcular; cada castillo se carga a UN
solo tramo (no se descuenta dos veces con el recorte de la 2.1); partir un tramo crea un nodo donde se forma una T y deja coherente lo que cuelga del tramo."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.adapters.api.dependencias import contexto_actual
from obractrl.infrastructure.db.sesion import ContextoSesion
from obractrl.main import crear_app
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario

D = Decimal


def _cliente(contexto: ContextoSesion) -> httpx.AsyncClient:
    app = crear_app()
    app.dependency_overrides[contexto_actual] = lambda: contexto
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest.fixture
async def control(contexto_control: ContextoSesion) -> AsyncIterator[httpx.AsyncClient]:
    async with _cliente(contexto_control) as c:
        yield c


@pytest.fixture(autouse=True)
async def _concepto_y_castillo(escenario: Escenario) -> None:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    concepto = uuid.uuid4()
    try:
        async with motor.begin() as conn:
            await conn.execute(
                text("insert into concepto (id, org_id, clave, descripcion) values (:id, :org, 'RED-1', 'Muro de tabique')"), {"id": str(concepto), "org": str(escenario.org_id)}
            )
            await conn.execute(
                text("update actividad set concepto_id = :c, precio_unitario = 10, cant_base = 100, cant_programada = 100 where id = :id"),
                {"c": str(concepto), "id": str(escenario.actividad_id)},
            )
            await conn.execute(
                text(
                    "insert into elemento_parametrico (org_id, clave, nombre, tipo, parametros, categoria, subcategoria) "
                    "values (:o, 'K-1', 'Castillo K-1', 'castillo', cast(:p as jsonb), 'castillos', 'muro')"
                ),
                {"o": str(escenario.org_id), "p": json.dumps({"largo": 0.15, "ancho": 0.15, "alto": 2.6})},
            )
    finally:
        await motor.dispose()


async def _plano(cliente: httpx.AsyncClient, escenario: Escenario) -> str:
    r = await cliente.post(f"/api/v1/obras/{escenario.obra_id}/planos", json={"nombre": "P", "archivo_url": "e2e/p.pdf"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _punto(p: Any) -> dict[str, Any]:
    return {"nodo_id": p} if isinstance(p, str) else {"x": p[0], "y": p[1]}


async def _tramo(cliente: httpx.AsyncClient, plano: str, escenario: Escenario, desde: Any, hasta: Any, grosor: str = "0.15") -> httpx.Response:
    return await cliente.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={
            "version_plano": 1, "desde": _punto(desde), "hasta": _punto(hasta), "grosor_m": grosor,
            "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": "largo"}}],
        },
    )


async def _cantidad(escenario: Escenario) -> Decimal:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.connect() as conn:
            v = (
                await conn.execute(
                    text(
                        "select coalesce(sum((app.cantidad_conversion(e.trazo_id, e.conversion)->>'valor')::numeric * e.factor), 0) "
                        "from enlace_cuantificacion e where e.actividad_id = :i and e.vigente"
                    ),
                    {"i": str(escenario.actividad_id)},
                )
            ).scalar_one()
    finally:
        await motor.dispose()
    return Decimal(str(v)).quantize(Decimal("0.0001"))


async def _castillos(cliente: httpx.AsyncClient, plano: str) -> dict[str, Any]:
    r = await cliente.get(f"/api/v1/planos/{plano}/castillos", params={"version_plano": 1})
    assert r.status_code == 200, r.text
    return r.json()


def _vigentes(d: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in d["castillos"] if not c["suprimido"]]


async def _ele(cliente: httpx.AsyncClient, plano: str, escenario: Escenario) -> tuple[dict[str, Any], dict[str, Any]]:
    """Una L: A de (0,0) a (10,0) de 15 cm y B de la esquina a (10,8) de 30 cm (la que pasa)."""
    a = await _tramo(cliente, plano, escenario, (0, 0), (10, 0), "0.15")
    assert a.status_code == 201, a.text
    b = await _tramo(cliente, plano, escenario, a.json()["nodo_fin_id"], (10, 8), "0.30")
    assert b.status_code == 201, b.text
    return a.json(), b.json()


async def test_las_reglas_ponen_castillos_en_extremos_y_esquina_y_cada_uno_descuenta_una_sola_vez(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    await _ele(control, plano, escenario)
    d = await _castillos(control, plano)
    assert d["elemento"]["clave"] == "K-1" and D(d["elemento"]["ancho_m"]) == D("0.15")
    vivos = _vigentes(d)
    assert sorted(c["regla"] for c in vivos) == ["esquina", "extremo", "extremo"], vivos
    assert all(c["origen"] == "regla" and c["cargo_tramo_id"] for c in vivos)
    # Sin castillos A medía 10 − 0.15 (recorte de la esquina) y B 8: 17.85. Con ellos: −0.15 por cada uno de los 3, cada uno en UN tramo (el de la esquina, en el que pasa).
    assert await _cantidad(escenario) == D("17.4000")


async def test_lo_manual_sobrevive_al_cambiar_las_reglas_y_se_mueve_y_se_quita(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    a, _ = await _ele(control, plano, escenario)
    base = await _cantidad(escenario)
    r = await control.post(f"/api/v1/planos/{plano}/castillos", json={"version_plano": 1, "tramo_id": a["trazo_id"], "distancia_m": "4"})
    assert r.status_code == 201, r.text
    manual = r.json()["castillo_id"]
    assert await _cantidad(escenario) == base - D("0.15")

    mv = await control.patch(f"/api/v1/castillos/{manual}", json={"tramo_id": a["trazo_id"], "distancia_m": "6"})
    assert mv.status_code == 200, mv.text
    assert await _cantidad(escenario) == base - D("0.15")

    # Apagar todas las reglas quita los de regla pero no el manual.
    reglas = await control.put(
        f"/api/v1/planos/{plano}/castillos/reglas", params={"version_plano": 1}, json={"extremos": False, "esquinas": False, "tes": False, "cruces": False}
    )
    assert reglas.status_code == 200, reglas.text
    vivos = _vigentes(await _castillos(control, plano))
    assert [c["id"] for c in vivos] == [manual] and D(vivos[0]["distancia_m"]) == D("6")
    assert await _cantidad(escenario) == D("17.85") - D("0.15")

    q = await control.delete(f"/api/v1/castillos/{manual}")
    assert q.status_code == 200, q.text
    assert _vigentes(await _castillos(control, plano)) == []
    assert await _cantidad(escenario) == D("17.8500")


async def test_quitar_uno_de_regla_no_reaparece_y_se_restaura(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    await _ele(control, plano, escenario)
    uno = next(c for c in _vigentes(await _castillos(control, plano)) if c["regla"] == "extremo")
    assert (await control.delete(f"/api/v1/castillos/{uno['id']}")).status_code == 200
    assert await _cantidad(escenario) == D("17.5500")
    # Recalcular con las mismas reglas no lo trae de vuelta.
    await control.put(f"/api/v1/planos/{plano}/castillos/reglas", params={"version_plano": 1}, json={})
    assert len(_vigentes(await _castillos(control, plano))) == 2
    assert (await control.post(f"/api/v1/castillos/{uno['id']}/restaurar")).status_code == 200
    assert len(_vigentes(await _castillos(control, plano))) == 3 and await _cantidad(escenario) == D("17.4000")


async def test_partir_un_tramo_crea_un_nodo_donde_se_forma_una_te(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    r = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15")
    assert r.status_code == 201, r.text
    trazo = r.json()["trazo_id"]
    antes = await _cantidad(escenario)  # 10 − 2 castillos de extremo
    assert antes == D("9.7000")

    p = await control.post(f"/api/v1/red-de-muros/tramos/{trazo}/partir", json={"distancia_m": "4"})
    assert p.status_code == 200, p.text
    cuerpo = p.json()
    assert cuerpo["nuevo_trazo_id"] and cuerpo["nodo_id"]
    # La suma de los dos tramos es la misma: partir no cambia lo que mide el muro (el nodo de paso no recorta ni lleva castillo).
    assert await _cantidad(escenario) == antes

    red = (await control.get(f"/api/v1/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()
    assert len(red["tramos"]) == 2 and len(red["nodos"]) == 3
    nodo = next(n for n in red["nodos"] if n["id"] == cuerpo["nodo_id"])
    assert nodo["tipo"] == "paso"

    # Con el nodo ya se puede hacer una T: un muro que sale de él.
    t = await _tramo(control, plano, escenario, cuerpo["nodo_id"], (4, 6), "0.15")
    assert t.status_code == 201, t.text
    red = (await control.get(f"/api/v1/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()
    assert next(n for n in red["nodos"] if n["id"] == cuerpo["nodo_id"])["tipo"] == "te"
    assert "te" in [c["regla"] for c in _vigentes(await _castillos(control, plano))]


async def test_colocar_un_castillo_con_partir_deja_el_castillo_en_el_nodo_nuevo(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    r = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15")
    trazo = r.json()["trazo_id"]
    antes = await _cantidad(escenario)
    c = await control.post(f"/api/v1/planos/{plano}/castillos", json={"version_plano": 1, "tramo_id": trazo, "distancia_m": "5", "partir": True})
    assert c.status_code == 201, c.text
    d = await _castillos(control, plano)
    manual = next(x for x in d["castillos"] if x["origen"] == "manual")
    assert manual["nodo_id"] and manual["tramo_id"] is None
    assert await _cantidad(escenario) == antes - D("0.15")
    red = (await control.get(f"/api/v1/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()
    assert len(red["tramos"]) == 2


async def test_no_se_parte_un_tramo_dentro_de_un_vano_ni_fuera_de_su_largo(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    r = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15")
    trazo = r.json()["trazo_id"]
    v = await control.post(f"/api/v1/trazos/{trazo}/vanos", json={"tipo": "puerta", "clave": "P-1", "ancho_m": "1", "alto_m": "2.1", "posicion_m": "5"})
    assert v.status_code in (200, 201), v.text
    dentro = await control.post(f"/api/v1/red-de-muros/tramos/{trazo}/partir", json={"distancia_m": "5.2"})
    assert dentro.status_code == 422, dentro.text
    ok = await control.post(f"/api/v1/red-de-muros/tramos/{trazo}/partir", json={"distancia_m": "2"})
    assert ok.status_code == 200, ok.text
    # El vano quedó en el tramo que lo contiene, medido desde el inicio de ese tramo (5 − 2 = 3).
    nuevo = ok.json()["nuevo_trazo_id"]
    lista = await control.get(f"/api/v1/trazos/{nuevo}/vanos")
    assert lista.status_code == 200, lista.text
    assert [D(str(x["posicion_m"])) for x in lista.json()] == [D("3")]
    lejos = await control.post(f"/api/v1/red-de-muros/tramos/{trazo}/partir", json={"distancia_m": "50"})
    assert lejos.status_code == 422, lejos.text


async def test_un_residente_no_ajusta_las_reglas_de_la_hoja(escenario: Escenario, contexto_residente: ContextoSesion) -> None:
    async with _cliente(contexto_residente) as residente:
        r = await residente.put(f"/api/v1/planos/{uuid.uuid4()}/castillos/reglas", json={})
        assert r.status_code == 403, r.text


async def test_un_tramo_de_la_red_no_admite_castillos_como_vano(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _plano(control, escenario)
    r = await _tramo(control, plano, escenario, (0, 0), (10, 0), "0.15")
    v = await control.post(f"/api/v1/trazos/{r.json()['trazo_id']}/vanos", json={"tipo": "castillo", "clave": "K-9", "ancho_m": "0.15", "alto_m": "2.6", "posicion_m": "3"})
    assert v.status_code == 422, v.text


async def test_partir_un_tramo_de_un_recinto_confirmado_lo_deja_cerrado_con_las_caras_en_las_dos_mitades(escenario: Escenario, control: httpx.AsyncClient) -> None:
    """Fase 2.4: el recinto confirmado sigue cerrado y sus caras (espacio a cada lado) quedan en el tramo partido y en su mitad nueva."""
    plano = await _plano(control, escenario)
    a = await _tramo(control, plano, escenario, (0, 0), (4, 0))
    b = await _tramo(control, plano, escenario, a.json()["nodo_fin_id"], (4, 3))
    c = await _tramo(control, plano, escenario, b.json()["nodo_fin_id"], (0, 3))
    d = await _tramo(control, plano, escenario, c.json()["nodo_fin_id"], a.json()["nodo_ini_id"])
    assert d.status_code == 201, d.text
    vista = (await control.get(f"/api/v1/planos/{plano}/recintos", params={"version_plano": 1})).json()
    assert len(vista["recintos"]) == 1
    esp = (await control.post(f"/api/v1/planos/{plano}/recintos/confirmar", json={"firma": vista["recintos"][0]["firma"], "nombre": "Sala"})).json()["espacio_id"]

    p = await control.post(f"/api/v1/red-de-muros/tramos/{a.json()['trazo_id']}/partir", json={"distancia_m": "1.5"})
    assert p.status_code == 200, p.text
    nuevo = p.json()["nuevo_trazo_id"]

    vista = (await control.get(f"/api/v1/planos/{plano}/recintos", params={"version_plano": 1})).json()
    assert len(vista["recintos"]) == 1 and vista["recintos"][0]["estado"] == "confirmado"
    assert len(vista["caras"]) == 5
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.connect() as conn:
            cerrado = (await conn.execute(text("select recinto_cerrado from espacio where id = :e"), {"e": esp})).scalar_one()
            caras = {
                str(f.trazo_id): (f.izq, f.der)
                for f in (await conn.execute(text("select trazo_id, espacio_izq_id as izq, espacio_der_id as der from muro_tramo where trazo_id in (:a, :n)"), {"a": a.json()["trazo_id"], "n": nuevo})).all()
            }
    finally:
        await motor.dispose()
    assert cerrado is True
    assert caras[a.json()["trazo_id"]] == caras[nuevo] and uuid.UUID(str(esp)) in {x for x in caras[nuevo] if x}
