"""La zona de losa como subdivisión del nivel (fase 1.2, migración 0159) por HTTP de punta a punta contra Postgres real.

La zona hereda las cotas del nivel y puede ajustarlas (desnivel); sin nivel en la hoja no se crea; y lo que cuelga de la zona (una escalera) no se borra en
cascada: al quitar la zona queda sin zona y al quitar el nivel queda sin nivel."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from decimal import Decimal

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    control,
    residente,
)
from tests.integracion.test_niveles_de_obra_endtoend import _catalogo, _poner

API = "/api/v1"
D = Decimal


async def _plano_en_nivel(control: httpx.AsyncClient, escenario: Escenario, nivel_de_obra: str | None) -> str:
    plano = (await control.post(f"{API}/obras/{escenario.obra_id}/planos", json={"nombre": "PA", "archivo_url": "e2e/pa.pdf"})).json()["id"]
    if nivel_de_obra:
        r = await control.put(f"{API}/planos/{plano}/nivel", json={"nivel_de_obra_id": nivel_de_obra})
        assert r.status_code == 200, r.text
    return plano


async def _fila(sql: str, **params: str) -> list:
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            return list((await c.execute(text(sql), params)).all())
    finally:
        await motor.dispose()


async def test_la_zona_hereda_las_cotas_del_nivel_y_las_puede_ajustar(control: httpx.AsyncClient, escenario: Escenario) -> None:
    catalogo = await _catalogo(escenario)
    r = await _poner(control, escenario, catalogo["pb"], tipo="planta", cota_piso_m="3.00", altura_entrepiso_m="2.70", espesor_losa_m="0.12")
    assert r.status_code == 200, r.text
    plano = await _plano_en_nivel(control, escenario, r.json()["id"])
    hereda = await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Sala"})
    assert hereda.status_code == 201, hereda.text
    z = hereda.json()
    assert (D(z["cota_piso_m"]), D(z["altura_libre_m"]), D(z["espesor_m"])) == (D("3.00"), D("2.58"), D("0.12"))
    assert (z["ajusta_cota_piso"], z["ajusta_altura_libre"], z["ajusta_espesor"]) == (False, False, False)
    desnivel = await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Baño", "cota_piso_m": "2.90"})
    assert desnivel.status_code == 201, desnivel.text
    z2 = desnivel.json()
    assert (D(z2["cota_piso_m"]), D(z2["altura_libre_m"]), z2["ajusta_cota_piso"], z2["ajusta_altura_libre"]) == (D("2.90"), D("2.58"), True, False)
    # Dos zonas del mismo nivel no repiten nombre.
    repetida = await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": " sala "})
    assert repetida.status_code == 422 and "en este nivel" in repetida.text


async def test_una_hoja_sin_nivel_no_crea_zonas(control: httpx.AsyncClient, escenario: Escenario) -> None:
    plano = await _plano_en_nivel(control, escenario, None)
    r = await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Sala", "altura_libre_m": "3", "espesor_m": "0.12"})
    assert r.status_code == 422
    assert "no tiene nivel" in r.text
    assert (await control.get(f"{API}/planos/{plano}/zonas-de-losa")).json()["nivel_de_obra_id"] is None


async def test_lo_que_cuelga_de_la_zona_no_se_borra_con_ella_ni_con_su_nivel(control: httpx.AsyncClient, escenario: Escenario) -> None:
    catalogo = await _catalogo(escenario)
    nivel = (await _poner(control, escenario, catalogo["pb"], tipo="planta", cota_piso_m="0", altura_entrepiso_m="3.00", espesor_losa_m="0.12")).json()["id"]
    plano = await _plano_en_nivel(control, escenario, nivel)
    zona = (await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Escalera"})).json()["id"]
    esc = await control.post(f"{API}/zonas-de-losa/{zona}/escaleras", json={})
    assert esc.status_code == 201, esc.text
    escalera = esc.json()["id"]
    # La escalera nace con el nivel y la obra de su zona.
    [(n, z)] = await _fila("select nivel_de_obra_id::text, zona_id::text from escalera_zona where id = :i", i=escalera)
    assert (n, z) == (nivel, zona)
    # Quitar la zona: la escalera sigue, sin zona y con su nivel.
    assert (await control.delete(f"{API}/zonas-de-losa/{zona}")).status_code == 204
    [(n, z)] = await _fila("select nivel_de_obra_id::text, zona_id::text from escalera_zona where id = :i", i=escalera)
    assert (n, z) == (nivel, None)
    # Quitar el nivel: la escalera sigue, sin nivel.
    assert (await control.delete(f"{API}/obras/{escenario.obra_id}/niveles/{catalogo['pb']}")).status_code == 204
    [(n, z)] = await _fila("select nivel_de_obra_id::text, zona_id::text from escalera_zona where id = :i", i=escalera)
    assert (n, z) == (None, None)
    assert uuid.UUID(escalera)
