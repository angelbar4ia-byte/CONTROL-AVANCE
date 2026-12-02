"""El endpoint de la mampostería del artefacto: mismos números que el elemento, driver de desperdicio y bloqueos (sin base de datos)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from obractrl.adapters.api.casos_uso import obtener_drivers_de_obra
from obractrl.adapters.api.v1.muros_de_sillar import router as router_sillar
from obractrl.adapters.api.v1.plantillas_de_muro import router
from tests.api.test_drivers_conectados import _DriversDeObra

RUTA = "/muro-artefacto/mamposteria/calcular"
OBRA = uuid4()


@pytest.fixture
def cliente() -> TestClient:
    app = FastAPI()
    app.include_router(router_sillar)
    app.include_router(router)
    app.dependency_overrides[obtener_drivers_de_obra] = lambda: _DriversDeObra({"desperdicio_mamposteria": "10"})
    return TestClient(app)


@pytest.mark.parametrize(("material", "clave"), [("sillar_amarillo", "BAP-01010"), ("cantera_rosa", "EJ-840")])
def test_el_artefacto_da_lo_mismo_que_el_elemento_y_lee_el_driver_de_la_obra(cliente: TestClient, material: str, clave: str) -> None:
    for obra in (None, str(OBRA)):
        a = cliente.post(RUTA, json={"material": material, "cantidad": 100, "obra_id": obra}).json()
        e = cliente.post(f"/biblioteca-de-elementos/sillar/{clave}/calcular", json={"cantidad": 100, "obra_id": obra}).json()
        a.pop("artefacto")
        assert a == e
    con_obra = cliente.post(RUTA, json={"material": material, "obra_id": str(OBRA)}).json()
    assert [(u["clave"], u["valor"], u["fuente"]) for u in con_obra["drivers_usados"]] == [("desperdicio_mamposteria", 10.0, "obra")]
    assert con_obra["artefacto"]["desperdicio_pct"] == 10.0 and con_obra["artefacto"]["junta_fuente"] == "defecto"


def test_la_junta_propia_y_la_peticion_mandan(cliente: TestClient) -> None:
    r = cliente.post(RUTA, json={"material": "cantera_rosa", "junta_cm": 1, "desperdicio_pct": 5, "obra_id": str(OBRA)}).json()
    assert r["artefacto"]["junta_cm"] == 1 and r["artefacto"]["junta_fuente"] == "artefacto"
    assert r["drivers_usados"][0]["fuente"] == "peticion"


def test_block_hueco_y_tabique_rojo_dan_422_y_lo_que_no_vale_tambien(cliente: TestClient) -> None:
    assert cliente.post(RUTA, json={"material": "block_hueco"}).status_code == 422
    assert cliente.post(RUTA, json={"material": "tabique_rojo"}).status_code == 422
    assert cliente.post(RUTA, json={"material": "adobe"}).status_code == 422
    assert cliente.post(RUTA, json={"material": "sillar_amarillo", "junta_cm": 11}).status_code == 422
    assert cliente.post(RUTA, json={"material": "sillar_amarillo", "cantidad": 0}).status_code == 422
