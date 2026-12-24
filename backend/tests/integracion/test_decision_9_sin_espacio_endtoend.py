"""Decisión 9 (Ola 3, fase 3.3): un elemento sin espacio cuenta en el nivel si su concepto tiene UNA sola actividad ahí; con varias avisa y no cuenta.

Prueba de aceptación con el cimiento (cualquier elemento de zona funciona igual: pasa por `aportes.py`): antes de la 3.3 lo que no tenía espacio no se escribía en ninguna partida.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from obractrl.domain.cuantificacion.muro_cimentacion import (
    EntradaMuroDeCimentacion,
    calcular_muro_de_cimentacion,
)
from tests.integracion.conftest import DATABASE_URL_ADMIN, Escenario
from tests.integracion.test_cimiento_endtoend import (
    _calculo,
    _catalogo_del_muro,
    _cimientos,
    _zona_de_cimentacion,
)
from tests.integracion.test_espacios_endtoend import (  # noqa: F401
    _espacio,
    _rama_de_espacio,
)
from tests.integracion.test_matriz_de_losa_endtoend import (  # noqa: F401
    _trazo,
    control,
    costos,
    residente,
)
from tests.integracion.test_plantillas_de_prototipo_endtoend import (  # noqa: F401
    _medido,
    arbol,
)
from tests.integracion.test_zapata_corrida_endtoend import _calibrar

API = "/api/v1"


async def _en_el_nivel_de_la_hoja(plano: str, actividad: str) -> None:
    """La actividad del árbol de la prueba cuelga del nivel de la hoja de la zona (es donde «cuenta en el nivel» la busca)."""
    motor = create_async_engine(DATABASE_URL_ADMIN)
    try:
        async with motor.begin() as c:
            await c.execute(
                text("update actividad set nivel_id = (select n.nivel_id from plano p join nivel_de_obra n on n.id = p.nivel_de_obra_id where p.id = :p) where id = :a"),
                {"p": plano, "a": actividad},
            )
    finally:
        await motor.dispose()


async def test_un_elemento_sin_espacio_cuenta_en_su_nivel_con_una_sola_actividad_y_con_varias_no_cuenta(
    control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]
) -> None:
    plano, z = await _zona_de_cimentacion(control, escenario)
    await _calibrar(control, plano)
    mct = await _catalogo_del_muro(escenario)
    por_metro = calcular_muro_de_cimentacion(EntradaMuroDeCimentacion(alto_m=0.6))["volumen"]["total_m3_ml"]
    linea = await _trazo(control, plano, "LINESTRING(0 0, 4 0)")
    r = await control.post(_cimientos(z["id"]), json={"trazo_id": linea, "cota_desplante_m": -0.8})
    assert r.status_code == 201, r.text
    cimiento = r.json()
    una = await _rama_de_espacio(escenario, arbol, "Cimiento norte", mct, "m3")
    await _en_el_nivel_de_la_hoja(plano, una["actividad"])
    # Una sola actividad con ese concepto en el nivel: el cimiento SIN espacio cuenta ahí (antes no se escribía en ninguna partida).
    resincronizar = {"trazo_id": linea, "cota_desplante_m": -0.8}
    assert (await control.put(f"{API}/cimientos-de-zona/{cimiento['id']}", json=resincronizar)).status_code == 200
    assert (await _calculo(control, z["id"]))["por_espacio"][0]["conceptos"][0]["resolucion"]["estado"] == "cuenta"  # A1f: con una sola partida ya se dice en cuál cuenta
    assert await _medido(control, escenario, una["actividad"]) == pytest.approx(por_metro * 4)
    # Con una segunda actividad del mismo concepto en el nivel es ambiguo: no cuenta en ninguna (y la persona lo ve en el reporte de lo colocado).
    otra = await _rama_de_espacio(escenario, arbol, "Cimiento sur", mct, "m3")
    await _en_el_nivel_de_la_hoja(plano, otra["actividad"])
    assert (await control.put(f"{API}/cimientos-de-zona/{cimiento['id']}", json=resincronizar)).status_code == 200
    assert not await _medido(control, escenario, una["actividad"]) and not await _medido(control, escenario, otra["actividad"])
    # Al darle espacio cuenta solo en la partida de ese espacio, como siempre.
    sur = await _espacio(control, escenario.obra_id, "Cimiento sur")
    assert (await control.put(f"{API}/espacios/{sur['id']}/nodos", json={"nodo_ids": [otra["rama"]]})).status_code == 200
    assert (await control.put(f"{API}/cimientos-de-zona/{cimiento['id']}", json={**resincronizar, "espacio_id": sur["id"]})).status_code == 200
    assert await _medido(control, escenario, otra["actividad"]) == pytest.approx(por_metro * 4)
    assert not await _medido(control, escenario, una["actividad"])
