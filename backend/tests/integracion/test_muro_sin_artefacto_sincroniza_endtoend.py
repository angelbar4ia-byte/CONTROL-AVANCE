"""Un tramo de la red SIN artefacto lleva los castillos de la regla de la hoja y esos suman (metros y acero): trazarlo, moverlo, cambiarle la altura o borrarlo deja lo guardado en
`actividad_matriz` igual a lo que queda al volver a sincronizar la obra (antes quedaba pendiente hasta la siguiente acción que sí sincronizaba)."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

from tests.integracion.conftest import Escenario
from tests.integracion.test_castillos_por_nivel_endtoend import API, _muro, _prepara
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    control,
    presupuesto,
)
from tests.integracion.test_rastro_de_artefactos_endtoend import _sincronizar, _sql


async def _guardado(e: Escenario) -> list[tuple[Any, ...]]:
    filas = await _sql(
        "select origen, actividad_id::text as a, concepto_id::text as c, round(cantidad_medida, 4)::text as q from actividad_matriz where obra_id = :o order by 1, 2, 3, 4",
        o=str(e.obra_id),
    )
    return [(f["origen"], f["a"], f["c"], f["q"]) for f in filas]


async def _igual_a_sincronizar(c, e: Escenario, paso: str) -> list[tuple[Any, ...]]:
    despues_de_la_accion = await _guardado(e)
    await _sincronizar(c, e)
    assert despues_de_la_accion == await _guardado(e), (
        f"Después de {paso} lo guardado no es lo que da sincronizar"
    )
    return despues_de_la_accion


async def test_un_muro_de_la_red_sin_artefacto_deja_lo_guardado_al_dia_al_trazar_mover_cambiar_la_altura_y_borrar(
    control, escenario: Escenario, presupuesto
) -> None:
    c, e = control, escenario
    o, _ = await _prepara(c, e, presupuesto)
    vacio = await _igual_a_sincronizar(c, e, "preparar la obra")
    trazo = await _muro(c, o, "pb", (2, -5), (11, -5), None, red=True, nivel=1)
    trazado = await _igual_a_sincronizar(c, e, "trazar")
    assert trazado != vacio, (
        "el muro sin artefacto debería llevar los castillos de la hoja"
    )
    r = await c.post(
        f"{API}/trazos/transformar", json={"trazo_ids": [trazo], "dx": "20", "dy": "0"}
    )
    assert r.status_code == 200, r.text
    await _igual_a_sincronizar(c, e, "moverlo a la zona del otro nivel")
    r = await c.put(f"{API}/trazos/{trazo}/muro", json={"altura_m": "3.6"})
    assert r.status_code == 200, r.text
    await _igual_a_sincronizar(c, e, "cambiarle la altura")
    assert (await c.delete(f"{API}/trazos/{trazo}")).status_code in (200, 204)
    assert await _igual_a_sincronizar(c, e, "borrarlo") == vacio
