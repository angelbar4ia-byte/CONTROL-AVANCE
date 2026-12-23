"""Un nivel sin altura no tiene techo y un nivel sin espesor sí da su altura (D-662, revisión del PR): ninguno de los dos tumba el trazo de un muro ni el rastro.

Antes (con 0214): trazar un muro con artefacto en la hoja de azotea o de cimentación, o en una planta cuyo nivel trae solo su altura, daba 500 (`Decimal(str(None))`), y un muro en la hoja
de cimentación hacía que `GET /obras/{id}/artefactos/rastro` diera 500 para toda la obra.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.integracion.casa_de_niveles import API, TODO, _casa, _obra, _plano
from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    _plantilla_confinada,
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _rastro, _sincronizar

_MURO = {"version_plano": 1, "grosor_m": "0.15", "alineacion": "centro", "enlaces": []}


async def _trazar_muros(c: httpx.AsyncClient, hoja: str, plantilla: str, **extra: Any) -> list[str]:
    """Un muro suelto con artefacto y uno de la red con artefacto; los dos deben dar 201."""
    suelto = await c.post(f"{API}/planos/{hoja}/trazos", json={**_MURO, "fuente": "pdf", "geometria_wkt": "LINESTRING(1 -2, 11 -2)", "muro_plantilla_id": plantilla, **extra})
    assert suelto.status_code == 201, suelto.text
    red = await c.post(f"{API}/planos/{hoja}/red-de-muros/tramos", json={**_MURO, "muro_plantilla_id": plantilla, "desde": {"x": 1, "y": -5}, "hasta": {"x": 11, "y": -5}, **extra})
    assert red.status_code == 201, red.text
    return [str(suelto.json()["trazo_id"]), str(red.json()["trazo_id"])]


@pytest.mark.parametrize("clave,numero", [("az", 5), ("cim", 0)])
async def test_muro_en_un_plano_sin_techo(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], clave: str, numero: int) -> None:
    """Azotea y cimentación sin altura: el muro se traza (suelto y de la red), la losa dibujada es el piso y no da altura, y el rastro de la obra responde."""
    o = await _obra(control, escenario, presupuesto)
    assert (await control.post(f"{API}/semilla-de-confinado")).status_code == 200
    plantilla = await _plantilla_confinada(control, nombre="Confinado")
    hoja = o["hoja"][clave]
    trazos = await _trazar_muros(control, hoja, plantilla, nivel_piso_techo_id=o["n"][numero])
    # Su losa dibujada (el piso del nivel) tampoco se vuelve techo: el muro sigue con su altura de siempre.
    t = (await control.post(f"{API}/planos/{hoja}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": TODO, "enlaces": []})).json()["trazo_id"]
    assert (await control.put(f"{API}/trazos/{t}/losa", json={"zona_id": o["n"][numero]})).status_code == 200
    for trazo in trazos:
        r = await control.get(f"{API}/trazos/{trazo}/muro")
        assert r.status_code == 200, r.text
        assert r.json()["altura_efectiva_m"] is not None
        z = await control.get(f"{API}/trazos/{trazo}/zonas-de-losa")
        assert z.status_code == 200, z.text
        assert all(p["origen"] != "losa" for p in z.json()["tramos"][0]["partes"]) if z.json()["tramos"] and z.json()["tramos"][0].get("partes") else True
    assert (await control.get(f"{API}/planos/{hoja}/zonas-de-losa")).status_code == 200
    await _sincronizar(control, escenario)
    r = await control.get(f"{API}/obras/{escenario.obra_id}/artefactos/rastro")
    assert r.status_code == 200, r.text


async def test_nivel_con_altura_y_sin_espesor_da_su_altura(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    """La planta no trae cotas (lo normal al empezar) y el nivel se da de alta solo con 3.00: el muro nace en 3.00; lo que pide el espesor queda como falta."""
    _, niv = await _casa(escenario, presupuesto)
    pb = (await control.put(f"{API}/obras/{escenario.obra_id}/niveles/{niv[1]}", json={"tipo": "planta"})).json()["id"]
    hoja = await _plano(control, escenario, "PB")
    assert (await control.put(f"{API}/planos/{hoja}/nivel", json={"nivel_de_obra_id": pb})).status_code == 200
    n = await control.post(f"{API}/obras/{escenario.obra_id}/niveles-de-piso-a-techo", json={"planta_id": pb, "plano_id": hoja, "altura_libre_m": "3.00"})
    assert n.status_code == 201, n.text
    assert n.json()["altura_m"] == "3.000"
    assert (await control.post(f"{API}/semilla-de-confinado")).status_code == 200
    plantilla = await _plantilla_confinada(control, nombre="Confinado")
    trazos = await _trazar_muros(control, hoja, plantilla, nivel_piso_techo_id=n.json()["id"])
    for trazo in trazos:
        assert float((await control.get(f"{API}/trazos/{trazo}/muro")).json()["altura_efectiva_m"]) == 3.0
    # Con su losa dibujada, el nivel sin espesor igual da su altura (y no hay 500 al pedir las zonas ni la matriz).
    t = (await control.post(f"{API}/planos/{hoja}/trazos", json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": TODO, "enlaces": []})).json()["trazo_id"]
    assert (await control.put(f"{API}/trazos/{t}/losa", json={"zona_id": n.json()["id"]})).status_code == 200
    assert (await control.get(f"{API}/planos/{hoja}/zonas-de-losa")).status_code == 200
    m = await control.get(f"{API}/zonas-de-losa/{n.json()['id']}/matriz")
    assert m.status_code in (200, 422) and m.status_code != 500, m.text
    for trazo in trazos:
        assert float((await control.get(f"{API}/trazos/{trazo}/muro")).json()["altura_efectiva_m"]) == 3.0
    await _sincronizar(control, escenario)
    assert (await _rastro(control, escenario)) is not None
