"""Fase 0.4 (paso A): la escritura única de cantidades da EXACTAMENTE lo mismo que los dos sumideros de antes.

Corre los 15 escenarios de la prueba de cantidades de referencia (`test_cantidades_de_referencia.py`) con la escritura VIEJA (`tests/referencia/legado_de_escritura.py`:
el orquestador `tomas_completas` y el `aplicar_tomas` de antes de la fase, congelados) y compara, número por número, con el mismo archivo de referencia con que se compara la
escritura NUEVA. Los dos caminos coinciden con el archivo, así que coinciden entre sí. Un escenario cuyo resultado dependa del camino hace fallar una de las dos pruebas.

Esta comparación es del paso A (refactor puro). El paso B cambia números a propósito en tres casos y retira este oráculo.
"""

# ruff: noqa: F403, F405, F811
from __future__ import annotations

from collections.abc import Iterator

import pytest

from obractrl.application.casos_uso.tomas_de_elemento import SincronizarTomas
from tests.integracion.test_cantidades_de_referencia import *  # las pruebas de cada escenario y sus fixtures: aquí corren con la escritura vieja
from tests.referencia import legado_de_escritura as viejo

USOS: dict[str, int] = {"de_la_obra": 0}


@pytest.fixture(autouse=True)
def _con_la_escritura_vieja(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    USOS["de_la_obra"] = 0

    async def de_la_obra(self: SincronizarTomas, obra_id: object) -> None:
        USOS["de_la_obra"] += 1
        await viejo.de_la_obra_viejo(self, obra_id)  # type: ignore[arg-type]

    monkeypatch.setattr(SincronizarTomas, "de_la_obra", de_la_obra)
    yield


async def test_el_oraculo_viejo_es_el_que_corre(control: httpx.AsyncClient, escenario: Escenario, arbol: dict[str, str]) -> None:
    """Guarda de la guarda: con la escritura vieja puesta, un escenario que alimenta una matriz pasa de verdad por el camino viejo."""
    await test_muro_con_cadena_y_castillos_ubicados(control, escenario, arbol)
    assert USOS["de_la_obra"] > 0
