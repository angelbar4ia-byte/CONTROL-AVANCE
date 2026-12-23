"""Solo se traza con un artefacto autorizado (D-661), contra Postgres real. Cada camino que pone un artefacto a un muro (registrar un trazo, un tramo de la red, elegirlo en un
trazo, cambiar de plantilla) lo rechaza ANTES de escribir si el artefacto no está validado y con clave definitiva; lo que el muro ya tiene se conserva y se puede seguir
trabajando (partir, mover, clasificar, quitarlo); la ficha dice si está autorizado y qué le falta."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from typing import Any

import httpx

from tests.integracion.conftest import (
    Escenario,
    autorizar_artefacto,
    desautorizar_artefacto,
)
from tests.integracion.test_castillos_de_la_red_endtoend import (  # noqa: F401
    _concepto_y_castillo,
    _plano,
    control,
)
from tests.integracion.test_castillos_del_artefacto_endtoend import (
    _artefacto,
    _ce1,
    _muro,
)

PLANTILLAS = "/api/v1/muro-plantillas"
FALTA = "Falta que Control de obra"


async def _linea(control: httpx.AsyncClient, plano: str, **extra: Any) -> httpx.Response:
    return await control.post(
        f"/api/v1/planos/{plano}/trazos",
        json={"version_plano": 1, "fuente": "pdf", "geometria_wkt": "LINESTRING(0 20, 4 20)", "grosor_m": "0.15", "alineacion": "centro", "enlaces": [], **extra},
    )


async def test_ningun_camino_traza_con_un_artefacto_sin_autorizar_y_no_escribe_nada(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _ce1(control)
    pendiente = await _artefacto(control, [{"ref": "CE-1"}], "Pendiente", autorizar=False)
    propuesta = await control.post(
        PLANTILLAS, json={"nombre": "Con clave propuesta", "clave_propuesta": "PROP-9", "tipo": "tabique", "material": "tabique_rojo", "ubicacion": "interior"}
    )
    assert propuesta.status_code == 201, propuesta.text
    plano = await _plano(control, escenario)

    # 1 · Registrar un trazo.
    r = await _linea(control, plano, muro_plantilla_id=pendiente)
    assert r.status_code == 422 and FALTA in r.text, r.text
    # 2 · Un tramo de la red.
    r = await control.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={"version_plano": 1, "desde": {"x": 0, "y": 0}, "hasta": {"x": 4, "y": 0}, "grosor_m": "0.15", "enlaces": [], "muro_plantilla_id": pendiente},
    )
    assert r.status_code == 422 and FALTA in r.text, r.text
    # Nada se escribió: ni trazo ni nodos.
    assert (await control.get(f"/api/v1/planos/{plano}/trazos")).json()["features"] == []
    assert (await control.get(f"/api/v1/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()["tramos"] == []

    # 3 · Elegirlo en un trazo que ya existe, y 4 · cambiar de plantilla.
    libre = (await _linea(control, plano)).json()["trazo_id"]
    r = await control.put(f"/api/v1/trazos/{libre}/muro/plantilla", json={"plantilla_id": pendiente})
    assert r.status_code == 422 and FALTA in r.text, r.text
    assert (await control.get(f"/api/v1/trazos/{libre}/muro/clasificacion")).json()["plantilla_id"] is None
    r = await control.put(f"/api/v1/trazos/{libre}/muro/plantilla", json={"plantilla_id": propuesta.json()["id"]})
    assert r.status_code == 422 and "le ponga clave" in r.text, r.text  # una clave propuesta no es la definitiva

    buena = await _artefacto(control, [{"ref": "CE-1"}], "Autorizado")
    assert (await control.put(f"/api/v1/trazos/{libre}/muro/plantilla", json={"plantilla_id": buena})).status_code == 200
    r = await control.post(f"/api/v1/trazos/{libre}/muro/plantilla/cambio", json={"plantilla_id": pendiente, "retirar_castillos": False})
    assert r.status_code == 422 and FALTA in r.text, r.text
    assert (await control.get(f"/api/v1/trazos/{libre}/muro/clasificacion")).json()["plantilla_id"] == buena


async def test_la_ficha_dice_si_esta_autorizado_y_que_le_falta(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _ce1(control)
    pid = await _artefacto(control, [{"ref": "CE-1"}], "Ficha", autorizar=False)
    ficha = (await control.get(f"{PLANTILLAS}/{pid}")).json()
    assert ficha["autorizacion"]["autorizado"] is False and ficha["autorizacion"]["falta"] == ["validarlo", "ponerle clave"]
    assert ficha["autorizacion"]["aviso"] == "Falta que Control de obra lo valide y le ponga clave."
    await autorizar_artefacto(pid)
    ficha = (await control.get(f"{PLANTILLAS}/{pid}")).json()
    assert ficha["autorizacion"]["autorizado"] is True and ficha["autorizacion"]["falta"] == [] and ficha["autorizacion"]["se_traza_con_id"] == pid
    assert [p["autorizacion"]["autorizado"] for p in (await control.get(PLANTILLAS)).json() if p["id"] == pid] == [True]


async def test_un_muro_que_ya_lleva_el_artefacto_se_sigue_trabajando_aunque_deje_de_estar_autorizado(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _ce1(control)
    pid = await _artefacto(control, [{"ref": "CE-1"}], "Se desautoriza")
    plano = await _plano(control, escenario)
    m = await _muro(control, escenario, plano, 9, pid)
    await desautorizar_artefacto(pid)

    # Se conserva y sigue midiendo; partirlo, moverlo, clasificarlo y quitarle el artefacto no se bloquean.
    assert (await control.get(f"/api/v1/trazos/{m['trazo_id']}/muro/clasificacion")).json()["plantilla_id"] == pid
    partido = await control.post(f"/api/v1/red-de-muros/tramos/{m['trazo_id']}/partir", json={"distancia_m": "4"})
    assert partido.status_code in (200, 201), partido.text
    nodo_fin = (await control.get(f"/api/v1/planos/{plano}/red-de-muros", params={"version_plano": 1})).json()["nodos"][1]["id"]
    assert (await control.patch(f"/api/v1/red-de-muros/nodos/{nodo_fin}", json={"x": 4.5, "y": 0})).status_code == 200
    assert (await control.put(f"/api/v1/trazos/{m['trazo_id']}/muro/clasificacion", json={"tipo": "tabique", "material": "tabique_rojo", "ubicacion": "interior", "acabado": None})).status_code == 200
    assert (await control.put(f"/api/v1/trazos/{m['trazo_id']}/muro/plantilla", json={"plantilla_id": None})).status_code == 200
