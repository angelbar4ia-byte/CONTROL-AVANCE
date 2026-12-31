"""La marca «–» del plano: cada fila de «Sin sumar» dice en qué trazos está, también cuando agrupa varios muros."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx

from tests.integracion.casa_de_capas import partida
from tests.integracion.conftest import Escenario
from tests.integracion.test_capas_de_muro_endtoend import _casa
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    control,  # noqa: F401
    presupuesto,  # noqa: F401
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _rastro


async def test_cada_fila_trae_los_trazos_que_comparte(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    casa = await _casa(control, escenario, presupuesto)
    await partida(escenario, presupuesto, 1, "ACABADOS PB", ["ACA-01010"], casa.ids)  # dos partidas: hay que elegir
    await casa.levantar()
    filas = (await _rastro(control, escenario))["sin_sumar"]
    (grupo,) = [f for f in filas if f["motivo"] == "elige_su_partida"]
    assert len(set(grupo["trazo_ids"])) == grupo["muros"] > 1
    assert grupo["trazo_id"] in grupo["trazo_ids"]
    for f in filas:
        if f["muros"] == 1 and f["origen"] == "muro":
            assert f["trazo_ids"] == [f["trazo_id"]], f
