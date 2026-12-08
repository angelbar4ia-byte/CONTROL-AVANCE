"""Losas inclinadas (fase 1.2c, migración 0162) por HTTP de punta a punta contra Postgres real.

La losa marca la altura de piso a techo y los muros de abajo la toman; una inclinada se captura de tres formas (bordes, pendiente, aguas) y las tres
describen la misma losa. El muro de abajo cuenta con el área del trapecio (o del pentágono, a dos aguas), la losa se mide con su área REAL y los vacíos
se descuentan sobre ella. Una losa plana no cambia nada.

Losa de 10 × 4 m (x de 0 a 10, y de -4 a 0) que sube hacia la derecha de 2.50 a 4.00 m (15 %).
"""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import math
from decimal import Decimal

import httpx
import pytest

from tests.integracion.conftest import Escenario, nivel_de_la_hoja
from tests.integracion.red_de_prueba import a_la_red
from tests.integracion.test_matriz_de_losa_endtoend import _trazo
from tests.integracion.test_zonas_de_losa_tramos_endtoend import (  # noqa: F401
    CONVERSION,
    _actividad_con_concepto,
    _cant,
    _conversion_vigente,
    _muro,
    control,
)

API = "/api/v1"
D = Decimal
LOSA = "POLYGON((0 -4, 10 -4, 10 0, 0 0, 0 -4))"  # 40 m² en planta
CUBO = "POLYGON((1 -4, 3 -4, 3 0, 1 0, 1 -4))"  # 8 m², dentro de la losa (en el borde de arranque)
BORDES = {"modo": "bordes", "direccion_grados": 0, "altura_arranque_m": "2.5", "altura_opuesta_m": "4.0"}
PENDIENTE = {"modo": "pendiente", "direccion_grados": 0, "altura_arranque_m": "2.5", "pendiente_pct": "15"}
AGUAS_PLANAS = {"modo": "aguas", "direccion_grados": 0, "altura_arranque_m": "2.5", "altura_opuesta_m": "4.0", "cumbreras": [{"altura_m": "3.25"}]}
DOS_AGUAS = {"modo": "aguas", "direccion_grados": 0, "altura_arranque_m": "3.0", "cumbreras": [{"altura_m": "4.5"}]}
F = math.sqrt(1 + 0.15**2)  # área real ÷ área en planta de la losa de 15 %


async def _hoja(c: httpx.AsyncClient, esc: Escenario) -> str:
    plano = (await c.post(f"{API}/obras/{esc.obra_id}/planos", json={"nombre": "PB", "archivo_url": "e2e/pb.pdf"})).json()["id"]
    await nivel_de_la_hoja(plano)
    return plano


async def _losa(c: httpx.AsyncClient, plano: str, inclinacion: dict | None, nombre: str = "Losa inclinada") -> dict:
    r = await c.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": nombre, "espesor_m": "0.12", "altura_libre_m": "3.00", "inclinacion": inclinacion})
    assert r.status_code == 201, r.text
    z = r.json()
    trazo = await _trazo(c, plano, LOSA)
    assert (await c.put(f"{API}/trazos/{trazo}/losa", json={"zona_id": z["id"]})).status_code == 200
    return next(x for x in (await c.get(f"{API}/planos/{plano}/zonas-de-losa")).json()["zonas"] if x["id"] == z["id"])  # con la losa ya dibujada, con sus faldones


async def _matriz(c: httpx.AsyncClient, zona: str) -> dict:
    r = await c.get(f"{API}/zonas-de-losa/{zona}/matriz")
    assert r.status_code == 200, r.text
    return r.json()


async def test_los_tres_modos_dan_la_misma_losa_el_mismo_area_real_y_el_mismo_muro(escenario: Escenario, control: httpx.AsyncClient) -> None:
    resultados = []
    for modo in (BORDES, PENDIENTE, AGUAS_PLANAS):
        plano = await _hoja(control, escenario)
        z = await _losa(control, plano, modo)
        # La zona guarda la altura libre más baja de las capturadas, no la que se tecleó (3.00).
        assert D(z["altura_libre_m"]) == D("2.500") and z["inclinacion"]["modo"] == modo["modo"]
        assert [round(f["pendiente_pct"], 6) for f in z["faldones"]] == ([15.0] if modo is not AGUAS_PLANAS else [15.0, 15.0])
        m = await _matriz(control, z["id"])
        muro = await _muro(control, escenario, plano, "LINESTRING(0 -2, 10 -2)")
        resultados.append((m["area_m2"], m["concreto"]["geometrico_m3"], m["cimbra"]["m2"], await _cant(control, plano, muro["trazo_id"])))
    esperado = (40 * F, 40 * F * 0.12, 40 * F, D("65.0000"))  # el muro: 10 m × altura media 3.25 × 2 caras
    for r in resultados:
        assert r[0] == pytest.approx(esperado[0]) and r[1] == pytest.approx(esperado[1]) and r[2] == pytest.approx(esperado[2])
        assert r[3] == esperado[3]


async def test_el_muro_bajo_la_pendiente_es_un_trapecio_y_nace_con_sus_tramos(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    await _losa(control, plano, BORDES)
    muro = await _muro(control, escenario, plano, "LINESTRING(0 -2, 10 -2)")
    conv = await _conversion_vigente(control, plano, muro["trazo_id"])
    assert [(t["desde_m"], t["hasta_m"], t["alt"], t.get("alt_fin")) for t in conv["tramos"]] == [(0, 10, 2.5, 4.0)]
    res = (await control.get(f"{API}/trazos/{muro['trazo_id']}/zonas-de-losa")).json()
    t = res["tramos"][0]
    assert (D(t["altura_m"]), D(t["altura_fin_m"]), D(t["altura_media_m"]), D(t["area_m2"])) == (D("2.5"), D("4.0"), D("3.25"), D("32.5"))
    # Un muro cruzado a la pendiente tiene altura pareja (la de ese punto): 4 m × 3.10 (a la mitad, x = 4) × 2 caras.
    cruzado = await _muro(control, escenario, plano, "LINESTRING(4 -3.5, 4 -0.5)")
    assert await _cant(control, plano, cruzado["trazo_id"]) == D("18.6000")
    # Con la altura que trae el trazo manda la del trazo: un rectángulo, como siempre.
    explicito = await _muro(control, escenario, plano, "LINESTRING(0 -2, 10 -2)", {**CONVERSION, "alt": 3.0})
    assert await _cant(control, plano, explicito["trazo_id"]) == D("60.0000")


async def test_el_muro_bajo_dos_aguas_es_un_pentagono_y_un_vano_cae_en_su_faldon(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    z = await _losa(control, plano, DOS_AGUAS)
    assert D(z["altura_libre_m"]) == D("3.000") and len(z["faldones"]) == 2
    muro = await _muro(control, escenario, plano, "LINESTRING(0 -2, 10 -2)")
    # (5 × 3.75 + 5 × 3.75) × 2 caras = 75.00: el pentágono de 10 × 3.00 + el triángulo de 10 × 1.50 ÷ 2, por dos caras.
    assert await _cant(control, plano, muro["trazo_id"]) == D("75.0000")
    conv = await _conversion_vigente(control, plano, muro["trazo_id"])
    assert [(t["desde_m"], t["hasta_m"], t["alt"], t["alt_fin"]) for t in conv["tramos"]] == [(0, 5, 3, 4.5), (5, 10, 4.5, 3)]
    # Una puerta de 0.9 × 2.1 en el segundo faldón descuenta 1.89 m² por cara.
    await a_la_red(control, plano)
    assert (await control.post(f"{API}/trazos/{muro['trazo_id']}/vanos", json={"clave": "P-1", "tipo": "puerta", "ancho_m": "0.9", "alto_m": "2.1", "posicion_m": "7"})).status_code == 201
    assert await _cant(control, plano, muro["trazo_id"]) == D("71.2200")


async def test_los_vacios_se_descuentan_sobre_el_area_real(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    z = await _losa(control, plano, BORDES)
    vacio = (await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Cubo", "sin_losa": True})).json()
    cubo = await _trazo(control, plano, CUBO)
    assert (await control.put(f"{API}/trazos/{cubo}/losa", json={"zona_id": vacio["id"]})).status_code == 200
    m = await _matriz(control, z["id"])
    assert m["area_m2"] == pytest.approx((40 - 8) * F)
    assert m["losas"][0]["area_en_planta_m2"] == pytest.approx(32) and m["losas"][0]["area_descontada_m2"] == pytest.approx(8 * F)
    assert m["concreto"]["geometrico_m3"] == pytest.approx((40 - 8) * F * 0.12) and m["cimbra"]["m2"] == pytest.approx((40 - 8) * F)
    assert any("inclinada" in a for a in m["advertencias"])


async def test_la_losa_plana_no_cambia_nada_y_se_puede_inclinar_y_volver_a_plana(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    z = await _losa(control, plano, None)
    assert z["inclinacion"] is None and z["faldones"] == [] and D(z["altura_libre_m"]) == D("3.000")
    m = await _matriz(control, z["id"])
    assert m["area_m2"] == pytest.approx(40) and m["faldones"] == [] and m["losas"][0]["area_en_planta_m2"] == pytest.approx(40)
    muro = await _muro(control, escenario, plano, "LINESTRING(0 -2, 10 -2)")
    assert await _cant(control, plano, muro["trazo_id"]) == D("60.0000")  # 10 × 3.00 × 2: como siempre
    # Se inclina: la losa se mide con su área real; el muro ya guardado conserva lo suyo (Q1) y uno nuevo toma el trapecio.
    cuerpo = {"nombre": "Losa inclinada", "espesor_m": "0.12"}
    r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={**cuerpo, "inclinacion": BORDES})
    assert r.status_code == 200, r.text
    assert (await _matriz(control, z["id"]))["area_m2"] == pytest.approx(40 * F)
    assert await _cant(control, plano, muro["trazo_id"]) == D("60.0000")
    nuevo = await _muro(control, escenario, plano, "LINESTRING(0 -1, 10 -1)")
    assert await _cant(control, plano, nuevo["trazo_id"]) == D("65.0000")
    # Un PUT que no trae la inclinación la conserva (un cliente viejo no aplana la losa).
    r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={**cuerpo, "nombre": "Renombrada"})
    assert r.status_code == 200 and r.json()["inclinacion"]["modo"] == "bordes" and D(r.json()["altura_libre_m"]) == D("2.500")
    cuerpo["nombre"] = "Renombrada"
    # Vuelve a plana (null): la altura libre queda en la que se guardó (la más baja) y se puede ajustar.
    r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={**cuerpo, "altura_libre_m": "3.00", "inclinacion": None})
    assert r.status_code == 200 and r.json()["inclinacion"] is None and D(r.json()["altura_libre_m"]) == D("3.000")
    assert (await _matriz(control, z["id"]))["area_m2"] == pytest.approx(40)


async def test_lo_que_no_vale_se_rechaza(escenario: Escenario, control: httpx.AsyncClient) -> None:
    plano = await _hoja(control, escenario)
    z = await _losa(control, plano, None)
    cuerpo = {"nombre": "Losa inclinada", "espesor_m": "0.12", "altura_libre_m": "3.00"}
    for malo in (
        {**BORDES, "altura_opuesta_m": "2.5"},  # sin desnivel
        {**BORDES, "altura_opuesta_m": None},
        {**PENDIENTE, "pendiente_pct": "0"},
        {**DOS_AGUAS, "cumbreras": []},
        {**DOS_AGUAS, "cumbreras": [{"altura_m": "4.5", "posicion_m": "12"}]},  # fuera de la losa (mide 10 m)
        {**BORDES, "direccion_grados": 400},
    ):
        r = await control.put(f"{API}/zonas-de-losa/{z['id']}", json={**cuerpo, "inclinacion": malo})
        assert r.status_code == 422, (malo, r.text)
    # Un vacío no se inclina.
    r = await control.post(f"{API}/planos/{plano}/zonas-de-losa", json={"nombre": "Cubo", "sin_losa": True, "inclinacion": BORDES})
    assert r.status_code == 422
