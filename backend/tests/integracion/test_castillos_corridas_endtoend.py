"""La separación de los castillos se reparte sobre el muro recto completo (D-661), contra Postgres real: el mismo muro en uno, dos o tres trazos da los mismos castillos y las
mismas cantidades; partir no cambia nada; un castillo por lugar; el tipo por defecto; y «Colocar» no duplica en la red."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx

from tests.integracion.conftest import Escenario
from tests.integracion.test_castillos_de_la_red_endtoend import (  # noqa: F401
    _cantidad,
    _castillos,
    _concepto_y_castillo,
    _plano,
    _vigentes,
    control,
)
from tests.integracion.test_castillos_del_artefacto_endtoend import _artefacto, _k2

D = Decimal


async def _tramo(control: httpx.AsyncClient, escenario: Escenario, plano: str, x0: int, x1: int, plantilla: str | None) -> dict[str, Any]:
    cuerpo: dict[str, Any] = {
        "version_plano": 1, "desde": {"x": x0, "y": 0}, "hasta": {"x": x1, "y": 0}, "grosor_m": "0.15",
        "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": "largo"}}],
    }
    if plantilla:
        cuerpo["muro_plantilla_id"] = plantilla
    r = await control.post(f"/api/v1/planos/{plano}/red-de-muros/tramos", json=cuerpo)
    assert r.status_code == 201, r.text
    return r.json()


def _lugares(d: dict[str, Any]) -> list[tuple[D, str]]:
    return sorted((D(str(round(c["x"], 3))), c["elemento_ref"]) for c in _vigentes(d))


async def _muro_en(control: httpx.AsyncClient, escenario: Escenario, largos: list[int], plantilla: str) -> tuple[str, list[dict[str, Any]]]:
    plano = await _plano(control, escenario)
    x, tramos = 0, []
    for largo in largos:
        tramos.append(await _tramo(control, escenario, plano, x, x + largo, plantilla))
        x += largo
    return plano, tramos


async def test_el_mismo_muro_en_uno_dos_o_tres_trazos_da_los_mismos_castillos_y_metros(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    pid = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "K-2 cada 3 m")
    por_forma: dict[tuple[int, ...], tuple[list[tuple[D, str]], D]] = {}
    for largos in ([12], [6, 6], [4, 4, 4]):
        antes = await _cantidad(escenario)
        plano, _ = await _muro_en(control, escenario, largos, pid)
        por_forma[tuple(largos)] = (_lugares(await _castillos(control, plano)), await _cantidad(escenario) - antes)
    una = por_forma[(12,)]
    assert [x for x, _ in una[0]] == [D(0), D(3), D(6), D(9), D(12)]
    assert una[1] == D("12") - 5 * D("0.30")
    assert all(v == una for v in por_forma.values())


async def test_partir_no_cambia_ni_los_castillos_ni_la_cantidad_y_recalcular_dos_veces_tampoco(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    pid = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "K-2 cada 3 m")
    plano, (m,) = await _muro_en(control, escenario, [9], pid)
    antes = _lugares(await _castillos(control, plano))
    cantidad = await _cantidad(escenario)
    assert [x for x, _ in antes] == [D(0), D(3), D(6), D(9)]
    # Quita el de 3 y lo deja quitado: partir no lo revive.
    quitado = next(c for c in _vigentes(await _castillos(control, plano)) if round(c["x"], 1) == 3.0)
    assert (await control.delete(f"/api/v1/castillos/{quitado['id']}")).status_code == 200
    despues_de_quitar = _lugares(await _castillos(control, plano))
    cantidad_quitado = await _cantidad(escenario)
    r = await control.post(f"/api/v1/red-de-muros/tramos/{m['trazo_id']}/partir", json={"distancia_m": "4.5"})
    assert r.status_code in (200, 201), r.text
    assert _lugares(await _castillos(control, plano)) == despues_de_quitar
    assert await _cantidad(escenario) == cantidad_quitado
    assert cantidad_quitado == cantidad + D("0.30")
    # Rehacer las reglas dos veces seguidas deja todo igual.
    for _ in range(2):
        r = await control.put(f"/api/v1/planos/{plano}/castillos/reglas", params={"version_plano": 1}, json={"jambas": False, "elemento_ref": "K-1"})
        assert r.status_code == 200, r.text
        assert _lugares(await _castillos(control, plano)) == despues_de_quitar
        assert await _cantidad(escenario) == cantidad_quitado


async def test_un_castillo_por_lugar_y_el_nuevo_toma_el_tipo_de_entre_nodos(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    pid = await _artefacto(control, [{"ref": "K-1", "regla": "extremos"}, {"ref": "K-2", "regla": "separacion", "sep_m": "2.5"}], "K-1 en extremos y K-2 cada 2.50")
    plano, (m,) = await _muro_en(control, escenario, [10], pid)
    d = await _castillos(control, plano)
    nodo = next(c for c in _vigentes(d) if c["nodo_id"])
    # Encima de uno que se ve: 422 con el mensaje de obra.
    r = await control.post(f"/api/v1/planos/{plano}/castillos", json={"version_plano": 1, "nodo_id": nodo["nodo_id"]})
    assert r.status_code == 422 and "Ahí ya hay un castillo" in r.text, r.text
    # A media pared sin elegir tipo: el de entre nodos (K-2), no el de los extremos.
    r = await control.post(f"/api/v1/planos/{plano}/castillos", json={"version_plano": 1, "tramo_id": m["trazo_id"], "distancia_m": "1.0"})
    assert r.status_code in (200, 201), r.text
    nuevo = next(c for c in (await _castillos(control, plano))["castillos"] if c["id"] == r.json()["castillo_id"])
    assert nuevo["elemento_ref"] == "K-2"
    # Mover uno encima de otro también.
    otro = next(c for c in _vigentes(await _castillos(control, plano)) if c["tramo_id"] and c["id"] != nuevo["id"])
    r = await control.patch(f"/api/v1/castillos/{nuevo['id']}", json={"tramo_id": m["trazo_id"], "distancia_m": str(otro["distancia_m"])})
    assert r.status_code == 422 and "Ahí ya hay un castillo" in r.text, r.text


async def test_colocar_en_un_muro_de_la_red_no_duplica_sus_castillos(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    pid = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "K-2 cada 3 m")
    _plano, (m,) = await _muro_en(control, escenario, [9], pid)
    antes = await _cantidad(escenario)
    r = await control.post(f"/api/v1/trazos/{m['trazo_id']}/muro/plantilla/colocar")
    assert r.status_code == 422 and "ya están en la planta" in r.text, r.text
    assert await _cantidad(escenario) == antes
    ficha = await control.get(f"/api/v1/trazos/{m['trazo_id']}/muro/plantilla/colocacion")
    assert ficha.status_code == 200, ficha.text
    assert ficha.json()["castillos_de_la_red"] == [{"ref": "K-2", "piezas": 4}]


async def test_volver_al_artefacto_dice_cuantos_volvieron_y_cuantos_quedan_a_mano(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    pid = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "K-2 cada 3 m")
    plano, (m,) = await _muro_en(control, escenario, [9], pid)
    r = await control.post(f"/api/v1/planos/{plano}/castillos", json={"version_plano": 1, "tramo_id": m["trazo_id"], "distancia_m": "7.5"})
    assert r.status_code in (200, 201), r.text
    r = await control.post(f"/api/v1/trazos/{m['trazo_id']}/castillos/restaurar")
    assert r.status_code == 200, r.text
    assert r.json()["mensaje"] == "Volvieron los 4 del artefacto. Queda 1 puesto a mano."


async def test_un_muro_que_pasa_de_la_separacion_avisa_sin_bloquear(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    pid = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "K-2 cada 3 m")
    plano, (m,) = await _muro_en(control, escenario, [9], pid)
    d = await _castillos(control, plano)
    assert d["separaciones"] == []
    # Cada castillo dice lo que sube (el alto del muro): de ahí salen los metros de la tabla por tipo.
    assert {Decimal(str(c["alto_m"])) for c in _vigentes(d)} == {Decimal("3")}
    tercero = next(c for c in _vigentes(d) if round(c["x"], 1) == 3.0)
    r = await control.patch(f"/api/v1/castillos/{tercero['id']}", json={"tramo_id": m["trazo_id"], "distancia_m": "2.4"})
    assert r.status_code == 200, r.text
    # Entre el castillo de 2.40 y el de 6.00 hay 3.60 m y el artefacto pide 3.00.
    avisos = (await _castillos(control, plano))["separaciones"]
    assert [(a["aviso"]) for a in avisos] == ["Hay 3.60 m entre dos castillos y el artefacto pide 3.00."]


async def _u(control: httpx.AsyncClient, escenario: Escenario, plano: str, x: int, plantilla: str) -> dict[str, Any]:
    cuerpo = {
        "version_plano": 1, "desde": {"x": x, "y": 0}, "hasta": {"x": x, "y": 4}, "grosor_m": "0.15", "muro_plantilla_id": plantilla,
        "enlaces": [{"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": "largo"}}],
    }
    r = await control.post(f"/api/v1/planos/{plano}/red-de-muros/tramos", json=cuerpo)
    assert r.status_code == 201, r.text
    return r.json()


async def test_un_muro_que_llega_a_la_mitad_de_otro_da_lo_mismo_partiendo_antes_o_sin_partir(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    grande = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "3"}], "K-2 cada 3 m")
    chico = await _artefacto(control, [{"ref": "K-1", "regla": "separacion", "sep_m": "2"}], "K-1 cada 2 m")
    resultados = []
    for partiendo in (False, True):
        antes = await _cantidad(escenario)
        plano = await _plano(control, escenario)
        muro = await _tramo(control, escenario, plano, 0, 13, grande)
        if partiendo:
            r = await control.post(f"/api/v1/red-de-muros/tramos/{muro['trazo_id']}/partir", json={"distancia_m": "5"})
            assert r.status_code in (200, 201), r.text
        await _u(control, escenario, plano, 5, chico)
        d = await _castillos(control, plano)
        resultados.append((_lugares(d), await _cantidad(escenario) - antes))
        # Cada artefacto trae solo sus castillos: el del nodo es de mayor sección (K-2) y lo carga el muro grande.
        en_el_nodo = next(c for c in _vigentes(d) if round(c["x"], 2) == 5.0 and round(c["y"], 2) == 0.0)
        assert en_el_nodo["elemento_ref"] == "K-2"
        assert str(en_el_nodo["cargo_tramo_id"]) == muro["trazo_id"]
    sin, con = resultados
    assert sin[0] == con[0]
    assert len(sin[0]) == 8
    # El recorte de medio grosor del muro que llega queda como hoy: solo existe si el nodo parte al otro muro de verdad.
    assert sin[1] - con[1] == D("0.075")


async def test_dos_muros_que_se_cruzan_sin_nodo_llevan_un_solo_castillo_en_el_cruce(escenario: Escenario, control: httpx.AsyncClient) -> None:
    await _k2(control)
    k1 = await _artefacto(control, [{"ref": "K-1", "regla": "separacion", "sep_m": "3"}], "K-1 cada 3 m")
    k2 = await _artefacto(control, [{"ref": "K-2", "regla": "separacion", "sep_m": "2"}], "K-2 cada 2 m")
    plano = await _plano(control, escenario)
    enlace = [{"medida": "longitud", "factor": "1", "actividad_id": str(escenario.actividad_id), "conversion": {"modo": "largo"}}]
    horizontal = await control.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={"version_plano": 1, "desde": {"x": 0, "y": 2}, "hasta": {"x": 6, "y": 2}, "grosor_m": "0.15", "muro_plantilla_id": k1, "enlaces": enlace},
    )
    vertical = await control.post(
        f"/api/v1/planos/{plano}/red-de-muros/tramos",
        json={"version_plano": 1, "desde": {"x": 3, "y": 0}, "hasta": {"x": 3, "y": 4}, "grosor_m": "0.15", "muro_plantilla_id": k2, "enlaces": enlace},
    )
    assert horizontal.status_code == 201 and vertical.status_code == 201, (horizontal.text, vertical.text)
    d = await _castillos(control, plano)
    en_el_cruce = [c for c in _vigentes(d) if round(c["x"], 2) == 3.0 and round(c["y"], 2) == 2.0]
    assert [c["elemento_ref"] for c in en_el_cruce] == ["K-2"]
    assert len(_vigentes(d)) == 5
    antes, cantidad = _lugares(d), await _cantidad(escenario)
    for _ in range(2):
        r = await control.put(f"/api/v1/planos/{plano}/castillos/reglas", params={"version_plano": 1}, json={"jambas": False, "elemento_ref": "K-1"})
        assert r.status_code == 200, r.text
        assert _lugares(await _castillos(control, plano)) == antes
        assert await _cantidad(escenario) == cantidad
