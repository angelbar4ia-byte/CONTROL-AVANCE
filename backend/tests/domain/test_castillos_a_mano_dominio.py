"""Lo hecho a mano en los castillos de separación (remates 3): un empate no lo decide un identificador al azar, el movido sigue ocupando su lugar, el quitado no hace nacer otro,
restaurar lo regresa a su lugar y recalcular otra vez no cambia nada. Los identificadores se prueban en los dos órdenes."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal as D  # noqa: N817

import pytest

from obractrl.domain.cuantificacion.castillos_de_la_red import (
    CastilloGuardado,
    PlanDeTramo,
    Reconciliacion,
    punto_del_castillo,
)
from tests.domain.test_mismo_lugar_de_castillos import (
    ANCHOS,
    Muro,
    _corre,
    _guardados,
    _quedan,
    _red,
)

K1 = PlanDeTramo(True, "K-1", "K-1", D(3), "K-1", True)
K2 = PlanDeTramo(True, "K-2", "K-2", D(3), "K-2", True)


def _planes(muros: list[Muro], plan: PlanDeTramo = K1) -> dict[str, PlanDeTramo]:
    return {m[0]: plan for m in muros}


def _sin_cambios(r: Reconciliacion) -> bool:
    return not (r.crear or r.mover or r.borrar or r.reclasificar or r.renombrar)


def _vivos(red, quedan: list[CastilloGuardado]) -> list[tuple[str, float]]:
    """Los castillos puestos, por su lugar a lo largo del eje x del plano (los muros de estas pruebas van sobre y = 0)."""
    puntos = (
        punto_del_castillo(red, g.nodo_id, g.tramo_id, g.distancia_m, 1.0)
        for g in quedan
        if not g.suprimido
    )
    return sorted(("", round(p[0], 2)) for p in puntos if p)


def _en(guardados: list[CastilloGuardado], d: float) -> CastilloGuardado:
    return next(
        g
        for g in guardados
        if g.distancia_m is not None and abs(float(g.distancia_m) - d) < 0.01
    )


def _con_ids(guardados: list[CastilloGuardado], al_reves: bool) -> list[CastilloGuardado]:
    """Los mismos castillos con identificadores que ordenan al derecho o al revés."""
    n = len(guardados)
    return [
        replace(g, id=f"id{(n - 1 - k) if al_reves else k:02}")
        for k, g in enumerate(guardados)
    ]


@pytest.mark.parametrize("al_reves", [False, True])
def test_un_empate_entre_el_quitado_y_el_que_nadie_toco_no_lo_decide_el_identificador(
    al_reves: bool,
) -> None:
    # 9 m con K-1 cada 3.00, quitado el de 3.00; la separación pasa a 4.50: el lugar de 4.50 lo piden dos castillos a la misma distancia (el quitado y el de 6.00).
    muros: list[Muro] = [("t00", (0, 0), (9, 0), "K-1")]
    red = _red(muros)
    inicial = _guardados(_corre(red, _planes(muros)))
    inicial = _con_ids(sorted(inicial, key=lambda g: float(g.distancia_m or 0)), al_reves)
    quitado = _en(inicial, 3.0)
    guardados = [replace(g, suprimido=True) if g.id == quitado.id else g for g in inicial]
    nuevo = _planes(muros, PlanDeTramo(True, "K-1", "K-1", D("4.5"), "K-1", True))
    r = _corre(red, nuevo, guardados)
    vivos = [d for _, d in _vivos(red, _quedan(red, guardados, r))]
    assert any(abs(d - 4.5) < 0.01 for d in vivos), (
        f"el de 4.50 debe quedar puesto: {vivos}"
    )


@pytest.mark.parametrize("primero", ["aa", "zz"])
def test_la_corrida_de_dos_muros_en_linea_se_llama_como_el_que_se_trazo_primero(
    primero: str,
) -> None:
    otro = "zz" if primero == "aa" else "aa"
    muros: list[Muro] = [(primero, (0, 0), (6, 0), "K-1"), (otro, (6, 0), (12, 0), "K-1")]
    r = _corre(_red(muros), _planes(muros))
    claves = [c.clave for c in r.crear if c.clave.startswith("sep:")]
    assert claves, "debería haber castillos de separación"
    assert all(c.startswith(f"sep:{primero}:") for c in claves), claves


def _quince() -> tuple[object, list[Muro], list[CastilloGuardado]]:
    muros: list[Muro] = [("t00", (0, 0), (15, 0), "K-1")]
    red = _red(muros)
    inicial = sorted(
        _guardados(_corre(red, _planes(muros))), key=lambda g: float(g.distancia_m or 0)
    )
    return red, muros, inicial


def _mover(g: CastilloGuardado, d: float) -> CastilloGuardado:
    return replace(g, movido=True, nodo_id=None, tramo_id="t00", distancia_m=D(str(d)))


@pytest.mark.parametrize("al_reves", [False, True])
def test_mover_un_castillo_intermedio_mas_lejos_que_una_separacion_no_agrega_otro_y_recalcular_no_cambia_nada(
    al_reves: bool,
) -> None:
    red, muros, inicial = _quince()
    inicial = _con_ids(inicial, al_reves)
    guardados = [
        _mover(g, 7.4) if abs(float(g.distancia_m or 0) - 3) < 0.01 else g
        for g in inicial
    ]
    r = _corre(red, _planes(muros), guardados)
    assert r.crear == [], (
        f"mover no debe hacer nacer otro: {[(c.clave, c.distancia_m) for c in r.crear]}"
    )
    quedan = _quedan(red, guardados, r)
    assert [d for _, d in _vivos(red, quedan)] == [0, 6, 7.4, 9, 12, 15]
    assert _sin_cambios(_corre(red, _planes(muros), quedan))


def test_si_cambia_el_artefacto_el_movido_cambia_de_tipo_tambien() -> None:
    red, muros, inicial = _quince()
    guardados = [
        _mover(g, 7.4) if abs(float(g.distancia_m or 0) - 3) < 0.01 else g
        for g in inicial
    ]
    movido = _en(guardados, 7.4)
    r = _corre(red, _planes(muros, K2), guardados)
    assert r.tipos[movido.id] == "K-2"


@pytest.mark.parametrize("al_reves", [False, True])
def test_quitar_el_movido_deja_5_y_restaurarlo_regresa_el_mismo_a_su_lugar(
    al_reves: bool,
) -> None:
    red, muros, inicial = _quince()
    inicial = _con_ids(inicial, al_reves)
    guardados = [
        _mover(g, 7.4) if abs(float(g.distancia_m or 0) - 3) < 0.01 else g
        for g in inicial
    ]
    movido = _en(guardados, 7.4)
    # quitado: sigue «movido» (así su lugar de origen sigue siendo suyo)
    quitado = [replace(g, suprimido=True) if g.id == movido.id else g for g in guardados]
    r = _corre(red, _planes(muros), quitado)
    assert r.crear == [], "al quitarlo no reaparece uno en 3.00"
    despues = _quedan(red, quitado, r)
    assert len(_vivos(red, despues)) == 5
    assert _sin_cambios(_corre(red, _planes(muros), despues))
    # restaurado: deja de ser movido y vuelve a su lugar (él mismo, no otro)
    restaurado = [
        replace(g, suprimido=False, movido=False) if g.id == movido.id else g
        for g in despues
    ]
    r = _corre(red, _planes(muros), restaurado)
    assert r.crear == [] and r.borrar == []
    assert [(i, float(c.distancia_m or 0)) for i, c in r.mover] == [(movido.id, 3.0)]
    assert _sin_cambios(_corre(red, _planes(muros), _quedan(red, restaurado, r)))


def test_las_puntas_que_se_juntan_siguen_el_tipo_del_artefacto_por_id_y_no_por_clave() -> (
    None
):
    # Muro 1 de (0,0) a (6,0) con K-1; los muros 2 y 3 salen de (6.08,0) (a 8 cm: se juntan en un lugar) con K-3 (más ancho): la unión es K-3.
    # Al pasar los muros 2 y 3 a K-1 el castillo de la unión (que conserva la clave con que nació, y su lugar ya se llama distinto) sigue al artefacto.
    muros: list[Muro] = [
        ("t01", (0, 0), (6, 0), "K-1"),
        ("t02", (6.08, 0), (6.08, 4), "K-3"),
        ("t03", (6.08, 0), (10, 0), "K-3"),
    ]
    red = _red(muros)
    k3 = PlanDeTramo(True, "K-3", "K-3", D(4), "K-3", True)
    guardados = _guardados(_corre(red, {"t01": K1, "t02": k3, "t03": k3}))
    en_la_union = [
        g
        for g in guardados
        if g.nodo_id is not None
        and abs(float(punto_del_castillo(red, g.nodo_id, None, None, 1.0)[0]) - 6.04)
        < 0.1
    ]
    assert en_la_union
    assert {g.ancho_m for g in en_la_union} == {ANCHOS["K-3"]}
    r = _corre(red, {m[0]: K1 for m in muros}, guardados)
    quedan = _quedan(red, guardados, r)
    ids = {g.id for g in en_la_union}
    assert {g.ancho_m for g in quedan if g.id in ids} == {ANCHOS["K-1"]}, (
        "el de la unión sigue en K-3"
    )


@pytest.mark.parametrize("al_reves", [False, True])
def test_en_dos_muros_encimados_se_queda_quitado_el_que_se_quito_y_no_el_del_otro_muro(
    al_reves: bool,
) -> None:
    # Dos muros encimados en y = 0, con sus castillos en los mismos puntos: K-1 de (13,0) a (0,0) y K-2 de (18,0) a (3,0). Se quita el K-1 de x = 8 (a 5.00 m de su inicio);
    # el K-2 de ese mismo punto (a 10.00 m del suyo) se queda puesto.
    muros: list[Muro] = [("t00", (13, 0), (0, 0), "K-1"), ("t01", (18, 0), (3, 0), "K-2")]
    planes = {"t00": K1, "t01": K2}
    red = _red(muros)
    inicial = _con_ids(_guardados(_corre(red, planes)), al_reves)
    en_8 = [
        g
        for g in inicial
        if (p := punto_del_castillo(red, g.nodo_id, g.tramo_id, g.distancia_m, 1.0)) and abs(p[0] - 8) < 0.01
    ]
    assert sorted(str(g.tramo_id) for g in en_8) == ["t00", "t01"]
    quitado = next(g for g in en_8 if g.tramo_id == "t00")
    guardados = [replace(g, suprimido=True) if g.id == quitado.id else g for g in inicial]
    r = _corre(red, planes, guardados)
    assert _sin_cambios(r), f"nadie más se mueve: mover {r.mover}, crear {r.crear}, borrar {r.borrar}"
