"""La hoja de apoyo (0244) por HTTP contra Postgres: copiar la red de planta baja la deja sola, se declara y se quita a mano, se invalida al recalibrar y se hereda por la alineación."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import httpx
import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_alineacion_de_hojas_endtoend import _admin
from tests.integracion.test_cimentacion_de_red_endtoend import (  # noqa: F401
    _calibrar,
    _hoja,
    _obra_con_losa,
    ajeno,
    control,
    residente,
)

API = "/api/v1"


async def _apoyo(c: httpx.AsyncClient, plano: str) -> dict:
    r = await c.get(f"{API}/planos/{plano}/apoyo")
    assert r.status_code == 200, r.text
    return r.json()


async def test_copiar_la_red_deja_la_cimentacion_como_apoyo_de_la_planta_baja_y_se_hereda_por_la_alineacion(
    control: httpx.AsyncClient, residente: httpx.AsyncClient, ajeno: httpx.AsyncClient, escenario: Escenario
) -> None:
    pb, cim, _ = await _obra_con_losa(control, escenario)
    antes = await _apoyo(control, pb)
    assert antes["alineacion"] is None and antes["heredada"] is None and antes["hoja_base_sugerida"] == cim
    assert (await control.post(f"{API}/planos/{cim}/cimentacion/copiar-planta-baja", json={"origen_plano_id": pb})).status_code == 201
    a = (await _apoyo(control, pb))["alineacion"]
    assert a["vigente"] and a["plano_base_id"] == cim and a["escala"] == pytest.approx(1.0) and a["tx"] == pytest.approx(0.0, abs=1e-6) and a["residuo_m"] == pytest.approx(0.0, abs=1e-6)

    # Una hoja de instalaciones de la planta baja alineada con la de arquitectura hereda el apoyo de esa.
    inst = await _hoja(control, escenario, "Instalaciones PB")
    await _admin("update plano set nivel_de_obra_id = (select nivel_de_obra_id from plano where id = :a) where id = :b", a=pb, b=inst)
    await _calibrar(control, inst)
    cuerpo = {"plano_base_id": pb, "puntos_hoja": [[10, 0], [16, 0]], "puntos_base": [[0, 0], [6, 0]], "confirmar": True}
    r = await control.post(f"{API}/planos/{inst}/alineacion", json=cuerpo)
    assert r.status_code == 200, r.text
    heredado = await _apoyo(control, inst)
    assert heredado["alineacion"] is None and heredado["heredada"] == {"plano_base_id": cim, "plano_base_nombre": "CIM"}

    # El residente lee, no declara; otra organización no ve nada.
    assert (await _apoyo(residente, pb))["alineacion"]["plano_base_id"] == cim
    assert (await residente.post(f"{API}/planos/{pb}/apoyo", json=cuerpo)).status_code == 403
    assert (await residente.delete(f"{API}/planos/{pb}/apoyo")).status_code == 403
    assert (await ajeno.get(f"{API}/planos/{pb}/apoyo")).status_code == 404

    # Recalibrar la de cimentación la invalida, y con ella la heredada.
    assert (await control.put(f"{API}/planos/{cim}/escala", json={"punto_a": [0, 0], "punto_b": [4, 0], "distancia_m": "5"})).status_code == 200
    despues = await _apoyo(control, pb)
    assert not despues["alineacion"]["vigente"] and despues["alineacion"]["motivo_de_invalidez"] == "escala_de_la_hoja_base"
    assert (await _apoyo(control, inst))["heredada"] is None


async def test_la_hoja_de_apoyo_se_declara_a_mano_debe_ser_de_otro_nivel_y_se_quita(control: httpx.AsyncClient, escenario: Escenario) -> None:
    pb, cim, _ = await _obra_con_losa(control, escenario)
    otra = await _hoja(control, escenario, "Arquitectura PB")
    await _admin("update plano set nivel_de_obra_id = (select nivel_de_obra_id from plano where id = :a) where id = :b", a=pb, b=otra)
    await _calibrar(control, otra)
    cuerpo = {"puntos_hoja": [[0, 0], [6, 0]], "puntos_base": [[1, 1], [7, 1]], "confirmar": True}
    r = await control.post(f"{API}/planos/{pb}/apoyo", json={**cuerpo, "plano_base_id": otra})
    assert r.status_code == 422 and "otro nivel" in r.text
    r = await control.post(f"{API}/planos/{pb}/apoyo", json=cuerpo)  # sin elegir: la de cimentación
    assert r.status_code == 200, r.text
    assert r.json()["confirmada"] and r.json()["plano_base_id"] == cim and r.json()["alineacion"]["tx"] == pytest.approx(-1.0)
    assert (await control.delete(f"{API}/planos/{pb}/apoyo")).status_code == 204
    assert (await _apoyo(control, pb))["alineacion"] is None
    r = await control.delete(f"{API}/planos/{pb}/apoyo")
    assert r.status_code == 404 and "hoja de apoyo" in r.text
