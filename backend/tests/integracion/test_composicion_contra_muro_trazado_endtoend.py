"""La composición del artefacto dice lo mismo que el muro trazado (muro confinado de 6 × 3 m, castillos K-1 cada 3.00 m y cadena CE-1).

Con una línea suelta los castillos salen de la plantilla y la composición coincide concepto por concepto. En un tramo de la red («Trazar muro») los castillos salen de las reglas
de la hoja (tabla `muro_castillo`), no de la plantilla: con sus reglas de partida (solo extremos) **no** coinciden, y se deja escrito con sus números.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx
import pytest

from tests.integracion import test_primer_artefacto_muro_endtoend as primer
from tests.integracion.conftest import Escenario, autorizar_artefacto

PARTES, PLANTILLAS, SEMILLA = primer.PARTES, primer.PLANTILLAS, primer.SEMILLA
_medido, _muro_con_plantilla, _plano = primer._medido, primer._muro_con_plantilla, primer._plano
control, presupuesto = primer.control, primer.presupuesto  # fixtures

COMPOSICION = "/api/v1/muro-artefacto/composicion"
PLANTILLA = {
    "nombre": "Confinado de tabique", "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "partes": PARTES,
    "elementos": [{"ref": "K-1", "regla": "separacion", "sep_m": "3"}, {"ref": "CE-1"}],
}


async def _composicion(control: httpx.AsyncClient, escenario: Escenario, nivel: int = 1) -> dict[str, Any]:
    r = await control.post(COMPOSICION, json={"plantilla": PLANTILLA, "largo_m": "6", "altura_m": "3", "nivel": nivel, "obra_id": str(escenario.obra_id)})
    assert r.status_code == 200, r.text
    return r.json()


def _por_concepto(c: dict[str, Any]) -> dict[str, float]:
    salida = {c["mamposteria"]["concepto_clave"]: float(c["mamposteria"]["cantidad"])}
    for e in c["elementos"]:
        for x in e["conceptos"]:
            salida[x["clave"]] = salida.get(x["clave"], 0.0) + float(x["cantidad"])
    return salida


async def _trazado(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any], claves: list[str], nivel: int = 1) -> dict[str, float]:
    return {k: (await _medido(control, escenario, presupuesto["a"][(nivel, k)]) or 0.0) for k in claves}


async def _preparar(control: httpx.AsyncClient) -> tuple[str, str]:
    assert (await control.post(SEMILLA)).status_code in (200, 201)
    r = await control.post(PLANTILLAS, json=PLANTILLA)
    assert r.status_code == 201, r.text
    await autorizar_artefacto(r.json()["id"])
    return "", str(r.json()["id"])


async def _tramo(control: httpx.AsyncClient, plano: str, plantilla: str, nivel: str) -> str:
    r = await control.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={"version_plano": 1, "desde": {"x": 0, "y": 0}, "hasta": {"x": 6, "y": 0}, "grosor_m": "0.15", "muro_plantilla_id": plantilla, "muro_nivel_id": nivel},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["trazo_id"])


async def test_composicion_igual_a_la_linea_suelta_con_plantilla(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    _, plantilla = await _preparar(control)
    plano = await _plano(control, escenario)
    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][1], wkt="LINESTRING(0 0, 6 0)")
    c = await _composicion(control, escenario)
    esperado = _por_concepto(c)
    medido = await _trazado(control, escenario, presupuesto, list(esperado))
    assert medido == pytest.approx(esperado)
    # 3 castillos K-1 (0.15 × 3.00 m) restan 1.35 m² de la mampostería bruta de 18 m².
    assert esperado == pytest.approx({"EST-02010": 16.65, "EST-10010": 3, "EST-02110": 9, "EST-02310": 6})
    assert Decimal(c["mamposteria"]["descuento_castillos_m2"]) == Decimal("1.35")
    assert c["mamposteria"]["formula"] == "largo 6 m × alto 3 m − castillos 1.35 m² = 16.65 m²"


async def test_la_mamposteria_de_la_composicion_sigue_la_regla_del_nivel(control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]) -> None:
    _, plantilla = await _preparar(control)
    plano = await _plano(control, escenario)
    await _muro_con_plantilla(control, plano, plantilla, nivel=presupuesto["nivel"][3], wkt="LINESTRING(0 0, 6 0)")
    c = await _composicion(control, escenario, nivel=3)
    assert c["mamposteria"]["concepto_clave"] == "EST-02011"
    assert await _medido(control, escenario, presupuesto["a"][(3, "EST-02011")]) == pytest.approx(float(c["mamposteria"]["cantidad"]))


async def test_en_un_tramo_de_la_red_los_castillos_salen_del_artefacto(
    control: httpx.AsyncClient, escenario: Escenario, presupuesto: dict[str, Any]
) -> None:
    """D-661: en la red el tipo y la separación de los castillos son los del artefacto del muro, no los de la regla de la hoja: el tramo lleva los mismos 3 castillos que la
    composición (antes llevaba 2, los extremos de la hoja). Las reglas de la hoja solo dicen en qué tipos de nodo van; cambiarlas no cambia lo que pide el artefacto."""
    _, plantilla = await _preparar(control)
    plano = await _plano(control, escenario)
    await _tramo(control, plano, plantilla, presupuesto["nivel"][1])
    medido = await _trazado(control, escenario, presupuesto, ["EST-02010", "EST-10010", "EST-02110", "EST-02310"])
    assert medido == pytest.approx(_por_concepto(await _composicion(control, escenario)))
    assert medido == pytest.approx({"EST-02010": 16.65, "EST-10010": 3, "EST-02110": 9, "EST-02310": 6})
    r = await control.put(
        f"/api/v1/planos/{plano}/castillos/reglas", params={"version_plano": 1},
        json={"extremos": True, "esquinas": True, "tes": True, "cruces": True, "jambas": False, "separacion_max_m": "5", "elemento_ref": "K-1"},
    )
    assert r.status_code == 200, r.text
    assert await _trazado(control, escenario, presupuesto, ["EST-02010", "EST-10010", "EST-02110", "EST-02310"]) == pytest.approx(medido)
