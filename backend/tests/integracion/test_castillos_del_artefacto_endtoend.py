"""Los castillos de la red salen del artefacto del muro (D-661), contra Postgres real: su tipo y su separación son los del artefacto (sin él, los de la hoja; un tabique no lleva);
cada castillo ocupa el ancho de SU tipo; en planta se cambia el tipo, se mueve, se quita y se agrega, y eso sobrevive al recalcular, al cambiar el artefacto y al rehacer la red."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx

from tests.integracion.conftest import Escenario, autorizar_artefacto
from tests.integracion.test_castillos_de_la_red_endtoend import (  # noqa: F401
    _cantidad,
    _castillos,
    _concepto_y_castillo,
    _plano,
    _vigentes,
    control,
)

D = Decimal
ELEMENTOS = "/api/v1/elementos-parametricos"
PLANTILLAS = "/api/v1/muro-plantillas"
PARTES = [{"nombre": "Cuerpo", "desde_m": "0", "hasta_m": "3", "rol": "cuerpo"}]


async def _k2(control: httpx.AsyncClient) -> None:
    """K-2 mide 30 cm a lo largo del muro (K-1, 15): el ancho de cada castillo es el de su tipo."""
    r = await control.post(ELEMENTOS, json={"clave": "K-2", "nombre": "Castillo K-2", "tipo": "castillo", "parametros": {"largo": 0.30}})
    assert r.status_code == 201, r.text


async def _ce1(control: httpx.AsyncClient) -> None:
    r = await control.post(
        ELEMENTOS, json={"clave": "CE-1", "nombre": "Cadena CE-1", "tipo": "lineal", "categoria": "cadenas", "subcategoria": "cerramiento", "parametros": {"ancho": 0.15, "alto": 0.2}}
    )
    assert r.status_code == 201, r.text


async def _artefacto(control: httpx.AsyncClient, elementos: list[dict[str, Any]], nombre: str, *, autorizar: bool = True) -> str:
    r = await control.post(PLANTILLAS, json={"nombre": nombre, "tipo": "confinado", "material": "tabique_rojo", "ubicacion": "interior", "partes": PARTES, "elementos": elementos})
    assert r.status_code == 201, r.text
    if autorizar:
        await autorizar_artefacto(r.json()["id"])
    return str(r.json()["id"])


async def _muro(control: httpx.AsyncClient, escenario: Escenario, plano: str, largo: int, plantilla: str | None, y: int = 0) -> dict[str, Any]:
    cuerpo: dict[str, Any] = {
        "version_plano": 1, "desde": {"x": 0, "y": y}, "hasta": {"x": largo, "y": y}, "grosor_m": "0.15",
        "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": "largo"}}],
    }
    if plantilla:
        cuerpo["muro_plantilla_id"] = plantilla
    r = await control.post(f"/api/v1/planos/{plano}/red-de-muros/tramos", json=cuerpo)
    assert r.status_code == 201, r.text
    return r.json()


def _tipos(d: dict[str, Any]) -> list[str]:
    return sorted(c["elemento_ref"] for c in _vigentes(d))


async def test_un_muro_con_artefacto_k2_cada_3_m_pone_cuatro_k2_y_no_los_k1_de_la_hoja(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    pid = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "Confinado K-2 cada 3 m")
    plano = await _plano(control, escenario)
    await _muro(control, escenario, plano, 9, pid)
    d = await _castillos(control, plano)
    assert _tipos(d) == ["K-2"] * 4, d["castillos"]
    assert all(D(c["ancho_m"]) == D("0.30") and c["fuente"] == "artefacto" for c in _vigentes(d))
    # 9 m menos 4 castillos de 30 cm (con K-1 de la hoja serían 2 de 15 cm: 8.70).
    assert await _cantidad(escenario) == D("7.8000")


async def test_un_tabique_no_lleva_castillos_y_un_muro_sin_artefacto_sigue_a_la_hoja(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _ce1(control)
    pid = await _artefacto(control, [{"ref": "CE-1"}], "Tabique")
    plano = await _plano(control, escenario)
    await _muro(control, escenario, plano, 9, pid)
    assert _vigentes(await _castillos(control, plano)) == []
    assert await _cantidad(escenario) == D("9.0000")
    otro = await _plano(control, escenario)
    await _muro(control, escenario, otro, 9, None)
    d = await _castillos(control, otro)
    assert _tipos(d) == ["K-1", "K-1"] and all(c["fuente"] == "hoja" for c in _vigentes(d))


async def test_cambiar_el_tipo_a_mano_sobrevive_al_recalcular_y_se_restaura(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    pid = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "Confinado K-2 cada 3 m")
    plano = await _plano(control, escenario)
    m = await _muro(control, escenario, plano, 9, pid)
    elegido = sorted(_vigentes(await _castillos(control, plano)), key=lambda c: (c["x"] or 0, c["y"] or 0))[1]
    r = await control.patch(f"/api/v1/castillos/{elegido['id']}", json={"elemento_ref": "K-1"})
    assert r.status_code == 200, r.text
    d = await _castillos(control, plano)
    assert _tipos(d) == ["K-1", "K-2", "K-2", "K-2"]
    assert next(c for c in d["castillos"] if c["id"] == elegido["id"])["tipo_a_mano"] is True
    assert await _cantidad(escenario) == D("7.9500")  # 9 − 3 × 0.30 − 0.15
    # Cambiar las reglas de la hoja rehace los castillos y NO devuelve el tipo cambiado a mano.
    r = await control.put(f"/api/v1/planos/{plano}/castillos/reglas", params={"version_plano": 1}, json={"jambas": False, "elemento_ref": "K-1"})
    assert r.status_code == 200, r.text
    assert _tipos(await _castillos(control, plano)) == ["K-1", "K-2", "K-2", "K-2"]
    # Restaurar le devuelve el tipo del artefacto.
    r = await control.post(f"/api/v1/castillos/{elegido['id']}/restaurar")
    assert r.status_code == 200, r.text
    assert _tipos(await _castillos(control, plano)) == ["K-2"] * 4
    assert await _cantidad(escenario) == D("7.8000")
    # «Restaurar los del artefacto»: devuelve el del muro entero (el movido y el quitado también).
    d = await _castillos(control, plano)
    a, b = _vigentes(d)[:2]
    assert (await control.patch(f"/api/v1/castillos/{a['id']}", json={"elemento_ref": "K-1"})).status_code == 200
    assert (await control.delete(f"/api/v1/castillos/{b['id']}")).status_code == 200
    assert len(_vigentes(await _castillos(control, plano))) == 3
    r = await control.post(f"/api/v1/trazos/{m['trazo_id']}/castillos/restaurar")
    assert r.status_code == 200, r.text
    assert _tipos(await _castillos(control, plano)) == ["K-2"] * 4


async def test_cambiar_el_artefacto_rehace_los_castillos_y_lo_puesto_a_mano_se_queda(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    k2 = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "Confinado K-2 cada 3 m")
    await _ce1(control)
    tabique = await _artefacto(control, [{"ref": "CE-1"}], "Tabique")
    plano = await _plano(control, escenario)
    m = await _muro(control, escenario, plano, 9, k2)
    nuevo = await control.post(f"/api/v1/planos/{plano}/castillos", json={"version_plano": 1, "tramo_id": m["trazo_id"], "distancia_m": "1.2"})
    assert nuevo.status_code == 201, nuevo.text
    creado = next(c for c in (await _castillos(control, plano))["castillos"] if c["origen"] == "manual")
    assert creado["elemento_ref"] == "K-2"  # sin elegir, el del artefacto del tramo
    r = await control.put(f"/api/v1/trazos/{m['trazo_id']}/muro/plantilla", json={"plantilla_id": tabique})
    assert r.status_code == 200, r.text
    d = await _castillos(control, plano)
    assert [c["origen"] for c in _vigentes(d)] == ["manual"]  # los del artefacto salen con el artefacto; el agregado a mano se queda
    r = await control.put(f"/api/v1/trazos/{m['trazo_id']}/muro/plantilla", json={"plantilla_id": k2})
    assert r.status_code == 200, r.text
    assert _tipos(await _castillos(control, plano)) == ["K-2"] * 5


async def test_un_artefacto_sin_autorizar_no_se_traza(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _ce1(control)
    pid = await _artefacto(control, [{"ref": "CE-1"}], "Sin autorizar", autorizar=False)
    plano = await _plano(control, escenario)
    r = await control.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={"version_plano": 1, "desde": {"x": 0, "y": 0}, "hasta": {"x": 4, "y": 0}, "grosor_m": "0.15", "enlaces": [], "muro_plantilla_id": pid},
    )
    assert r.status_code == 422, r.text
    assert "Falta que Control de obra" in r.text


async def test_el_tipo_cambiado_a_mano_se_queda_aunque_el_artefacto_ya_no_pida_castillos(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    await _ce1(control)
    k2 = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "Confinado K-2 cada 3 m")
    tabique = await _artefacto(control, [{"ref": "CE-1"}], "Tabique")
    plano = await _plano(control, escenario)
    m = await _muro(control, escenario, plano, 9, k2)
    elegido = _vigentes(await _castillos(control, plano))[0]
    assert (await control.patch(f"/api/v1/castillos/{elegido['id']}", json={"elemento_ref": "K-1"})).status_code == 200
    r = await control.put(f"/api/v1/trazos/{m['trazo_id']}/muro/plantilla", json={"plantilla_id": tabique})
    assert r.status_code == 200, r.text
    # Los que pedía el artefacto se van con él; el que se eligió a mano se queda.
    d = await _castillos(control, plano)
    assert [(c["id"], c["elemento_ref"], c["tipo_a_mano"]) for c in _vigentes(d)] == [(elegido["id"], "K-1", True)]
    # Restaurar los del artefacto lo suelta: ya nadie lo pide.
    assert (await control.post(f"/api/v1/trazos/{m['trazo_id']}/castillos/restaurar")).status_code == 200
    assert _vigentes(await _castillos(control, plano)) == []
