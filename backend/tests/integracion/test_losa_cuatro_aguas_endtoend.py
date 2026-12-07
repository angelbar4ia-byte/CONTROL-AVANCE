"""Losa a cuatro aguas (fase 1.2d, migración 0164) por HTTP de punta a punta contra Postgres real.

Losa de 10 × 4 m (x de 0 a 10, y de -4 a 0) con el alero a 3.00 m y 50 % de pendiente: sube 2 m hacia adentro, la cumbrera queda a 4.00 m y mide 10 − 4 = 6 m (de x = 2 a
x = 8, sobre y = -2). Faldones largos: trapecios de (10 + 6)/2 × 2 = 16 m²; testeros: triángulos de 4 × 2 / 2 = 4 m². Todos con factor √1.25 sobre el área en planta.
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import math
from decimal import Decimal

import httpx
import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_losa_inclinada_endtoend import (
    CUBO,
    _hoja,
    _losa,
    _matriz,
)
from tests.integracion.test_matriz_de_losa_endtoend import _trazo
from tests.integracion.test_zonas_de_losa_tramos_endtoend import (  # noqa: F401
    CONVERSION,
    _cant,
    _conversion_vigente,
    _muro,
    control,
)

API = "/api/v1"
D = Decimal
F = math.sqrt(1.25)
CUATRO_AGUAS = {"modo": "cuatro_aguas", "altura_alero_m": "3.0", "pendiente_pct": "50"}
POR_CUMBRERA = {"modo": "cuatro_aguas", "altura_alero_m": "3.0", "altura_cumbrera_m": "4.0"}
EN_L = "POLYGON((0 -10, 10 -10, 10 -6, 4 -6, 4 0, 0 0, 0 -10))"


@pytest.mark.parametrize("captura", [CUATRO_AGUAS, POR_CUMBRERA])
async def test_la_cubierta_a_cuatro_aguas_da_sus_faldones_su_area_real_su_concreto_y_su_cimbra(
    escenario: Escenario, control: httpx.AsyncClient, captura: dict
) -> None:
    plano = await _hoja(control, escenario)
    z = await _losa(control, plano, captura)
    assert D(z["altura_libre_m"]) == D("3.000") and z["inclinacion"]["modo"] == "cuatro_aguas" and z["aviso_de_inclinacion"] is None
    formas = sorted((f["forma"], round(f["area_en_planta_m2"], 6), round(f["pendiente_pct"], 6)) for f in z["faldones"])
    assert formas == [("trapezoidal", 16.0, 50.0), ("trapezoidal", 16.0, 50.0), ("triangular", 4.0, 50.0), ("triangular", 4.0, 50.0)]
    assert all(f["altura_desde_m"] == 3.0 and f["altura_hasta_m"] == pytest.approx(4.0) for f in z["faldones"])
    m = await _matriz(control, z["id"])
    assert m["area_m2"] == pytest.approx(40 * F)
    assert m["concreto"]["geometrico_m3"] == pytest.approx(40 * F * 0.12) and m["cimbra"]["m2"] == pytest.approx(40 * F)
    assert m["losas"][0]["area_en_planta_m2"] == pytest.approx(40) and len(m["faldones"]) == 4


async def test_los_muros_de_alero_son_parejos_y_los_de_dentro_toman_la_altura_variable(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    await _losa(control, plano, CUATRO_AGUAS)
    # Sobre la cumbrera (y = -2): sube de 3.00 a 4.00 en 2 m, 6 m a 4.00 y baja: (2 × 3.5 + 6 × 4 + 2 × 3.5) × 2 caras = 76.
    cumbrera = await _muro(control, escenario, plano, "LINESTRING(0 -2, 10 -2)")
    assert await _cant(control, plano, cumbrera["trazo_id"]) == D("76.0000")
    conv = await _conversion_vigente(control, plano, cumbrera["trazo_id"])
    assert [(t["desde_m"], t["hasta_m"], t["alt"], t.get("alt_fin")) for t in conv["tramos"]] == [(0, 2, 3, 4), (2, 8, 4, None), (8, 10, 4, 3)]
    # A 1 m del alero largo (y = -3): sube 3.00 → 3.50 en el primer metro, 8 m a 3.50 y baja: (1 × 3.25 + 8 × 3.5 + 1 × 3.25) × 2 = 69.
    cerca = await _muro(control, escenario, plano, "LINESTRING(0 -3, 10 -3)")
    assert await _cant(control, plano, cerca["trazo_id"]) == D("69.0000")
    # Cruzando el ancho (x = 5, de y = -3.5 a -0.5): dos trapecios de 1.5 m (3.25 → 4.00 → 3.25), (2 × 1.5 × 3.625) × 2 caras = 21.75.
    ancho = await _muro(control, escenario, plano, "LINESTRING(5 -3.5, 5 -0.5)")
    assert await _cant(control, plano, ancho["trazo_id"]) == D("21.7500")
    # Con la altura que trae el trazo manda la del trazo: un rectángulo, como siempre.
    explicito = await _muro(control, escenario, plano, "LINESTRING(0 -2, 10 -2)", {**CONVERSION, "alt": 3.0})
    assert await _cant(control, plano, explicito["trazo_id"]) == D("60.0000")


async def test_el_muro_de_alero_es_de_altura_constante(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    await _losa(control, plano, CUATRO_AGUAS)
    # Sobre el alero largo y sobre el testero (alero uniforme): 3.00 en todo el muro, sin partirlo en tramos.
    for wkt, largo in (("LINESTRING(0 -4, 10 -4)", 10), ("LINESTRING(10 -4, 10 0)", 4), ("LINESTRING(10 0, 0 0)", 10), ("LINESTRING(0 0, 0 -4)", 4)):
        muro = await _muro(control, escenario, plano, wkt)
        res = (await control.get(f"{API}/trazos/{muro['trazo_id']}/zonas-de-losa")).json()
        assert [(D(t["altura_m"]), t["altura_fin_m"]) for t in res["tramos"]] == [(D("3.000"), None)], wkt
        assert D(res["tramos"][0]["area_m2"]) == D("3.0") * largo, wkt


async def test_un_vacio_se_descuenta_sobre_el_area_real(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    z = await _losa(control, plano, CUATRO_AGUAS)
    vacio = (await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Cubo", "sin_losa": True})).json()
    cubo = await _trazo(control, plano, CUBO)  # 8 m², x de 1 a 3: cruza el testero del oeste y el faldón largo
    assert (await control.put(f"{API}/trazos/{cubo}/losa", json={"zona_id": vacio["id"]})).status_code == 200
    m = await _matriz(control, z["id"])
    assert m["area_m2"] == pytest.approx((40 - 8) * F)  # la pendiente es la misma en todos los faldones
    assert m["losas"][0]["area_en_planta_m2"] == pytest.approx(32) and m["losas"][0]["area_descontada_m2"] == pytest.approx(8 * F)
    assert m["cimbra"]["m2"] == pytest.approx((40 - 8) * F)


async def test_una_losa_en_l_se_rechaza_con_un_mensaje_claro_y_las_otras_siguen_igual(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    z = (await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Ele", "espesor_m": "0.12", "altura_libre_m": "3.00"})).json()
    trazo = await _trazo(control, plano, EN_L)
    assert (await control.put(f"{API}/trazos/{trazo}/losa", json={"zona_id": z["id"]})).status_code == 200
    r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={"nombre": "Ele", "espesor_m": "0.12", "inclinacion": CUATRO_AGUAS})
    assert r.status_code == 422 and "convexo" in r.text and "limahoyas" in r.text
    # La misma L se inclina bien a dos aguas (la cubierta paralela de siempre).
    dos = {"modo": "aguas", "direccion_grados": 0, "altura_arranque_m": "3.0", "cumbreras": [{"altura_m": "4.5"}]}
    r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={"nombre": "Ele", "espesor_m": "0.12", "inclinacion": dos})
    assert r.status_code == 200, r.text


async def test_lo_que_no_vale_se_rechaza_y_la_losa_plana_no_cambia(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    z = await _losa(control, plano, None)
    cuerpo = {"nombre": "Losa inclinada", "espesor_m": "0.12", "altura_libre_m": "3.00"}
    for malo in (
        {"modo": "cuatro_aguas", "altura_alero_m": "3.0"},  # sin pendiente ni cumbrera
        {**CUATRO_AGUAS, "altura_cumbrera_m": "4.0"},  # las dos
        {"modo": "cuatro_aguas", "altura_alero_m": "3.0", "altura_cumbrera_m": "3.0"},  # cumbrera no más alta
        {**CUATRO_AGUAS, "pendiente_pct": "0"},
        {**CUATRO_AGUAS, "pendiente_pct": None, "pendientes_pct": ["50", "50", "50"]},  # 3 pendientes y 4 lados
    ):
        r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={**cuerpo, "inclinacion": malo})
        assert r.status_code == 422, (malo, r.text)
    assert z["inclinacion"] is None and (await _matriz(control, z["id"]))["area_m2"] == pytest.approx(40)
    r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={**cuerpo, "inclinacion": CUATRO_AGUAS})
    assert r.status_code == 200 and D(r.json()["altura_libre_m"]) == D("3.000")
    # Vuelve a plana y todo queda como antes.
    r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={**cuerpo, "inclinacion": None})
    assert r.status_code == 200 and r.json()["inclinacion"] is None
    assert (await _matriz(control, z["id"]))["area_m2"] == pytest.approx(40)
