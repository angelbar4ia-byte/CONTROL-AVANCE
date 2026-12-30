"""Con dos partidas del mismo concepto en la planta del muro, lo mide la primera del presupuesto: la que está más arriba en el árbol, tenga el `id` que tenga.

Al generar una obra todas las actividades nacen en la misma transacción, con el mismo `created_at`: el `id`, que es al azar, no puede decidir."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_primer_artefacto_muro_endtoend import (
    SEMILLA,
    _medido,
    _muro_con_plantilla,
    _plano,
    _plantilla_confinada,
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sql

__all__ = ["control", "presupuesto"]


@pytest.mark.parametrize("primera_con_el_id_menor", [True, False], ids=["la de arriba con el id menor", "la de arriba con el id mayor"])
async def test_el_muro_mide_en_la_partida_de_la_rama_de_arriba(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], primera_con_el_id_menor: bool
) -> None:
    org, proto = str(escenario.org_id), str(escenario.prototipo_id)
    arriba = presupuesto["a"][(1, "EST-02010")]
    fila = (await _sql("select a.concepto_id, n.parent_id from actividad a join prototipo_nodo n on n.id = a.prototipo_nodo_id where a.id = :i", i=arriba))[0]
    # Una subrama después de la partida, en la misma etapa, con su propia partida del mismo concepto.
    rama, nodo = str(uuid.uuid4()), str(uuid.uuid4())
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, orden) values (:i, :o, :p, :pa, 'agrupador', 'FORJADO', 'FORJADO', 1)",
        i=rama, o=org, p=proto, pa=str(fila["parent_id"]),
    )
    await _sql(
        "insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, orden) values (:i, :o, :p, :pa, 'concepto', 'AA', 'AA', :c, 0)",
        i=nodo, o=org, p=proto, pa=rama, c=str(fila["concepto_id"]),
    )
    ids = sorted(str(uuid.uuid4()) for _ in range(2))
    id_arriba, id_abajo = (ids[0], ids[1]) if primera_con_el_id_menor else (ids[1], ids[0])
    # Las dos en una sola sentencia: mismo `created_at`, como al generar la obra.
    await _sql(
        "with vieja as (delete from actividad where id = :v returning *) "
        "insert into actividad (id, org_id, obra_id, concepto_id, nivel_id, etapa_id, prototipo_nodo_id, cant_base, cant_programada, precio_unitario) "
        "select x.id, v.org_id, v.obra_id, v.concepto_id, v.nivel_id, v.etapa_id, coalesce(x.nodo, v.prototipo_nodo_id), 100, 100, 10 "
        "from vieja v cross join (values (cast(:a as uuid), cast(null as uuid)), (cast(:b as uuid), cast(:n as uuid))) as x(id, nodo)",
        v=arriba, a=id_arriba, b=id_abajo, n=nodo,
    )
    assert (await control.post(SEMILLA)).status_code == 200
    plano, plantilla = await _plano(control, escenario), await _plantilla_confinada(control)

    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1])

    assert await _medido(control, escenario, id_arriba)
    assert not await _medido(control, escenario, id_abajo)
