"""Lo hecho a mano en los castillos de un muro de la red (remates 3), con la base: restaurar y «Volver al artefacto» regresan el castillo de una punta, mover uno intermedio no agrega otro
(y cambiar el artefacto, quitarlo y restaurarlo lo siguen), las puntas que se juntan siguen el tipo del artefacto, lo hecho a mano en una unión sobrevive a borrar uno de sus muros y un
castillo que ya no existe responde 404."""

# ruff: noqa: F811  (las fixtures se importan de otras pruebas y se usan como parámetros)
from __future__ import annotations

import uuid
from typing import Any

import pytest

from tests.integracion.conftest import Escenario
from tests.integracion.test_castillos_por_nivel_endtoend import API, _muro, _prepara
from tests.integracion.test_muro_sin_artefacto_sincroniza_endtoend import _guardado
from tests.integracion.test_primer_artefacto_muro_endtoend import (  # noqa: F401
    control,
    presupuesto,
)


async def _castillos(c, hoja: str) -> list[dict[str, Any]]:
    r = await c.get(f"{API}/planos/{hoja}/castillos", params={"version_plano": 1})
    assert r.status_code == 200, r.text
    return list(r.json()["castillos"])


def _en(
    cs: list[dict[str, Any]], x: float, y: float = 0.0, *, vivos: bool = True
) -> dict[str, Any]:
    cerca = [
        k
        for k in cs
        if k["x"] is not None
        and abs(k["x"] - x) < 0.05
        and abs(k["y"] - y) < 0.05
        and (not vivos or not k["suprimido"])
    ]
    assert len(cerca) == 1, (
        f"debería haber uno en ({x}, {y}): {[(k['x'], k['y'], k['suprimido']) for k in cs]}"
    )
    return cerca[0]


def _xs(cs: list[dict[str, Any]]) -> list[float]:
    return sorted(
        round(k["x"], 2) for k in cs if not k["suprimido"] and k["x"] is not None
    )


async def _mueve(c, castillo: dict[str, Any], tramo: str, d: float) -> None:
    r = await c.patch(
        f"{API}/castillos/{castillo['id']}",
        json={"tramo_id": tramo, "distancia_m": str(d)},
    )
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("con_t", [False, True])
@pytest.mark.parametrize("volver_al_artefacto", [False, True])
async def test_restaurar_y_volver_al_artefacto_regresan_el_castillo_de_una_punta(
    control, escenario: Escenario, presupuesto, con_t: bool, volver_al_artefacto: bool
) -> None:
    c = control
    o, a = await _prepara(c, escenario, presupuesto)
    hoja = o["hoja"]["pb"]
    muro = await _muro(c, o, "pb", (0, 0), (9, 0), a["k1"], red=True, nivel=1)
    if con_t:
        await _muro(c, o, "pb", (4.5, -5), (4.5, 0), a["k1"], red=True, nivel=1)
    punta = _en(await _castillos(c, hoja), 0.0)
    await _mueve(c, punta, muro, 0.8)
    movido = _en(await _castillos(c, hoja), 0.8)
    assert movido["movido"]
    if volver_al_artefacto:
        r = await c.post(f"{API}/trazos/{muro}/castillos/restaurar")
    else:
        r = await c.post(f"{API}/castillos/{movido['id']}/restaurar")
    assert r.status_code == 200, r.text
    vuelto = _en(await _castillos(c, hoja), 0.0)
    assert vuelto["id"] == punta["id"]
    assert not vuelto["movido"]
    assert 0.8 not in _xs(await _castillos(c, hoja))


async def test_mover_uno_intermedio_mas_lejos_no_agrega_otro_cambia_con_el_artefacto_y_quitar_y_restaurar_lo_siguen(
    control, escenario: Escenario, presupuesto
) -> None:
    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    hoja = o["hoja"]["pb"]
    muro = await _muro(c, o, "pb", (0, 0), (15, 0), a["k1"], red=True, nivel=1)
    cs = await _castillos(c, hoja)
    assert _xs(cs) == [0, 3, 6, 9, 12, 15]
    tercero = _en(cs, 3.0)
    antes = await _guardado(e)
    await _mueve(c, tercero, muro, 7.4)
    assert await _guardado(e) == antes, "los metros del concreto son los mismos al mover"
    cs = await _castillos(c, hoja)
    assert _xs(cs) == [0, 6, 7.4, 9, 12, 15], "mover no debe hacer nacer otro en 3.00"
    # el concreto de los castillos (ml) es el mismo antes y después de mover: la altura no cambia, solo el lugar
    assert len([k for k in cs if not k["suprimido"]]) == 6
    # cambiar el artefacto a K-2: el movido cambia de tipo también
    r = await c.put(f"{API}/trazos/{muro}/muro/plantilla", json={"plantilla_id": a["k2"]})
    assert r.status_code == 200, r.text
    cs = await _castillos(c, hoja)
    assert _en(cs, 7.4)["elemento_ref"] == "K-2"
    # quitarlo: quedan 5 y no reaparece uno en 3.00
    r = await c.delete(f"{API}/castillos/{tercero['id']}")
    assert r.status_code == 200, r.text
    cs = await _castillos(c, hoja)
    assert _xs(cs) == [0, 6, 9, 12, 15]
    # restaurarlo: vuelve él mismo (el mismo id) a 3.00
    r = await c.post(f"{API}/castillos/{tercero['id']}/restaurar")
    assert r.status_code == 200, r.text
    cs = await _castillos(c, hoja)
    assert _xs(cs) == [0, 3, 6, 9, 12, 15]
    assert _en(cs, 3.0)["id"] == tercero["id"]


async def test_las_puntas_que_se_juntan_siguen_el_tipo_del_artefacto(
    control, escenario: Escenario, presupuesto
) -> None:
    c = control
    o, a = await _prepara(c, escenario, presupuesto)
    hoja = o["hoja"]["pb"]
    await _muro(c, o, "pb", (0, 0), (6, 0), a["k1"], red=True, nivel=1)
    m2 = await _muro(c, o, "pb", (6.08, 0), (6.08, 4), a["k2"], red=True, nivel=1)
    m3 = await _muro(c, o, "pb", (6.08, 0), (10, 0), a["k2"], red=True, nivel=1)
    cs = await _castillos(c, hoja)
    union = [
        k
        for k in cs
        if k["x"] is not None
        and 5.9 < k["x"] < 6.2
        and abs(k["y"]) < 0.05
        and not k["suprimido"]
    ]
    assert len(union) == 1
    antes = union[0]["elemento_ref"]
    for m in (m2, m3):
        r = await c.put(
            f"{API}/trazos/{m}/muro/plantilla", json={"plantilla_id": a["k1"]}
        )
        assert r.status_code == 200, r.text
    union_despues = [
        k
        for k in await _castillos(c, hoja)
        if k["x"] is not None
        and 5.9 < k["x"] < 6.2
        and abs(k["y"]) < 0.05
        and not k["suprimido"]
    ]
    assert len(union_despues) == 1
    assert union_despues[0]["elemento_ref"] == "K-1", (
        f"la unión tenía {antes} y sigue sin seguir al artefacto"
    )


@pytest.mark.parametrize("que", ["quitado", "tipo_a_mano", "movido"])
async def test_lo_hecho_a_mano_en_una_union_sobrevive_a_borrar_el_primer_muro(
    control, escenario: Escenario, presupuesto, que: str
) -> None:
    c = control
    o, a = await _prepara(c, escenario, presupuesto)
    hoja = o["hoja"]["pb"]
    m1 = await _muro(c, o, "pb", (0, 0), (6, 0), a["k1"], red=True, nivel=1)
    m2 = await _muro(
        c, o, "pb", (6.08, 0), (6.08, 4), a["k1"], red=True, nivel=1
    )  # su punta se junta (a 8 cm) con la del muro 1: un solo lugar
    await _muro(c, o, "pb", (6.08, 0), (10, 0), a["k1"], red=True, nivel=1)

    def en_la_union(
        cs: list[dict[str, Any]], *, vivos: bool = True
    ) -> list[dict[str, Any]]:
        return [
            k
            for k in cs
            if k["x"] is not None
            and 5.9 < k["x"] < 6.2
            and abs(k["y"]) < 0.05
            and (not vivos or not k["suprimido"])
        ]

    union = en_la_union(await _castillos(c, hoja))
    assert len(union) == 1
    u = union[0]
    if que == "quitado":
        assert (await c.delete(f"{API}/castillos/{u['id']}")).status_code == 200
    elif que == "tipo_a_mano":
        r = await c.patch(f"{API}/castillos/{u['id']}", json={"elemento_ref": "K-2"})
        assert r.status_code == 200, r.text
    else:
        await _mueve(c, u, m2, 1.5)
    assert (await c.delete(f"{API}/trazos/{m1}")).status_code in (200, 204)
    cs = await _castillos(c, hoja)
    if que == "quitado":
        assert not en_la_union(cs), "el quitado reapareció"
    elif que == "tipo_a_mano":
        assert [k["elemento_ref"] for k in en_la_union(cs)] == ["K-2"], (
            "se olvidó el tipo cambiado a mano"
        )
    else:
        assert not en_la_union(cs), "nació otro en el lugar del movido"
        assert any(
            k["movido"] and not k["suprimido"] and abs(k["y"] - 1.5) < 0.1 for k in cs
        ), "el movido ya no está"


async def test_un_castillo_que_ya_no_existe_responde_404_en_mover_quitar_y_restaurar(
    control, escenario: Escenario, presupuesto
) -> None:
    c = control
    o, a = await _prepara(c, escenario, presupuesto)
    muro = await _muro(c, o, "pb", (0, 0), (9, 0), a["k1"], red=True, nivel=1)
    fantasma = str(uuid.uuid4())
    assert (
        await c.patch(
            f"{API}/castillos/{fantasma}", json={"tramo_id": muro, "distancia_m": "1"}
        )
    ).status_code == 404
    assert (await c.delete(f"{API}/castillos/{fantasma}")).status_code == 404
    assert (await c.post(f"{API}/castillos/{fantasma}/restaurar")).status_code == 404


async def test_un_castillo_quitado_dice_el_muro_que_lo_cargaria_en_una_punta_y_en_una_esquina_sin_cambiar_lo_descontado(
    control, escenario: Escenario, presupuesto
) -> None:
    from tests.integracion.test_rastro_de_artefactos_endtoend import _sincronizar

    c, e = control, escenario
    o, a = await _prepara(c, e, presupuesto)
    hoja = o["hoja"]["pb"]
    m1 = await _muro(c, o, "pb", (0, 0), (9, 0), a["k1"], red=True, nivel=1)
    m2 = await _muro(c, o, "pb", (9, 0), (9, 5), a["k1"], red=True, nivel=1)
    cs = await _castillos(c, hoja)
    punta, esquina = _en(cs, 0.0), _en(cs, 9.0, 0.0)
    assert punta["cargo_tramo_id"] == m1
    # quitar uno de una punta y el de la esquina de dos muros: en la base no los carga nadie, pero la hoja dice quién los cargaría
    for k in (punta, esquina):
        assert (await c.delete(f"{API}/castillos/{k['id']}")).status_code == 200
    descontado = await _guardado(e)
    cs = await _castillos(c, hoja)
    quitado_punta = _en(cs, 0.0, vivos=False)
    quitado_esquina = _en(cs, 9.0, 0.0, vivos=False)
    assert quitado_punta["suprimido"] and quitado_punta["cargo_tramo_id"] == m1, (
        "el de la punta quitado debe decir su muro"
    )
    assert quitado_esquina["suprimido"] and quitado_esquina["cargo_tramo_id"] in (
        m1,
        m2,
    ), "el de la esquina quitado debe decir un muro"
    await _sincronizar(c, e)
    assert await _guardado(e) == descontado, "lo descontado no cambia"
