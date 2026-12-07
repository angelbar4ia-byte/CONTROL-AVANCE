"""El concepto nuevo propuesto de la cantera rosa (EJ-840) por HTTP contra Postgres real: Costos o Control de obra proponen, solo Control de obra autoriza,
sin precios ni destajo, idempotente; el sillar amarillo (BAP-01010) ya está en el catálogo y no lleva concepto nuevo."""

from __future__ import annotations

import httpx

from tests.integracion.conftest import Escenario, unidades_canonicas
from tests.integracion.test_propuestas_de_tabique_endtoend import (  # noqa: F401
    PROPUESTAS,
    control,
    costos,
    residente,
)

RUTA = "/api/v1/biblioteca-de-elementos/sillar"


async def test_costos_propone_el_concepto_de_la_cantera_y_control_de_obra_lo_autoriza(
    costos: httpx.AsyncClient, control: httpx.AsyncClient, escenario: Escenario  # noqa: F811
) -> None:  # noqa: F811
    r = await costos.post(f"{RUTA}/EJ-840/propuestas/concepto-nuevo")
    assert r.status_code == 201, r.text
    (creada,) = r.json()["creadas"]
    (p,) = (await costos.get(f"{RUTA}/EJ-840/propuestas")).json()
    assert (p["estado"], p["clase"], p["concepto_clave"], p["version"], p["propuso_rol"]) == ("pendiente", "concepto_nuevo", "EJ-840", None, "costos")
    assert p["destajo_por_definir"] is None
    assert (await costos.post(f"{PROPUESTAS}/{creada}/autorizar")).status_code == 403
    await unidades_canonicas(escenario.org_id)
    assert (await control.post(f"{PROPUESTAS}/{creada}/autorizar")).json()["version"] == 1
    # Idempotente: con una propuesta vigente no se repite.
    assert (await costos.post(f"{RUTA}/EJ-840/propuestas/concepto-nuevo")).json() == {"creadas": [], "omitidas": ["EJ-840"]}


async def test_el_sillar_amarillo_no_lleva_concepto_nuevo_y_un_residente_no_propone(costos: httpx.AsyncClient, residente: httpx.AsyncClient) -> None:  # noqa: F811
    assert (await costos.post(f"{RUTA}/BAP-01010/propuestas/concepto-nuevo")).status_code == 422
    assert (await costos.post(f"{RUTA}/EJ-999/propuestas/concepto-nuevo")).status_code == 404
    assert (await residente.post(f"{RUTA}/EJ-840/propuestas/concepto-nuevo")).status_code == 403
