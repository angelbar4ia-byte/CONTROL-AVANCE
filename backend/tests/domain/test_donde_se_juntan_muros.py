"""D-661 · 1 bis: donde se juntan los muros. El tipo del nodo no depende del orden de trazo y un muro que llega a la mitad de otro (sin «Partir tramo») da lo mismo que partiendo antes."""

from __future__ import annotations

from decimal import Decimal as D  # noqa: N817

from obractrl.domain.cuantificacion.castillos_de_la_red import (
    CastilloGuardado,
    PlanDeTramo,
    ReglasDeCastillos,
    apoyos_de_tramo,
    punto_del_castillo,
    reconciliar,
    tramo_de_cargo,
)
from obractrl.domain.cuantificacion.red_de_muros import Nodo, RedDeMuros, Tramo

ANCHOS = {"K-1": D("0.15"), "K-2": D("0.30")}
RANGOS = {"K-1": (D("0.0225"), D(64)), "K-2": (D("0.09"), D(64))}
K1_SEP3 = PlanDeTramo(True, "K-1", "K-1", D("3.00"), "K-1", True)
K2_SEP3 = PlanDeTramo(True, "K-2", "K-2", D("3.00"), "K-2", True)
K1_SEP2 = PlanDeTramo(True, "K-1", "K-1", D("2.00"), "K-1", True)
K2_SEP2 = PlanDeTramo(True, "K-2", "K-2", D("2.00"), "K-2", True)
TABIQUE = PlanDeTramo(False, None, None, None, None, True)

Lugar = tuple[str, float, float]


def _red(nodos: dict[str, tuple[float, float]], tramos: list[tuple[str, str, str]]) -> RedDeMuros:
    red = RedDeMuros(nodos={k: Nodo(k, x, y) for k, (x, y) in nodos.items()})
    for orden, (tid, a, b) in enumerate(tramos, 1):
        red = red.con_tramo(Tramo(tid, a, b, D("0.15"), orden), 1.0)
    return red


def _lugares(red: RedDeMuros, planes: dict[str, PlanDeTramo], rangos: dict[str, tuple[D, D]] | None = None) -> list[Lugar]:
    r = reconciliar(red, ReglasDeCastillos(), [], escala=1.0, ancho_m=D("0.15"), planes=planes, anchos=ANCHOS, rangos=rangos or RANGOS)
    salida: list[Lugar] = []
    for c in r.crear:
        p = punto_del_castillo(red, c.nodo_id, c.tramo_id, c.distancia_m, 1.0)
        assert p is not None
        salida.append((c.elemento_ref or "?", round(p[0], 3), round(p[1], 3)))
    return sorted(salida)


def _de(lugares: list[Lugar], tipo: str) -> list[tuple[float, float]]:
    return [(x, y) for t, x, y in lugares if t == tipo]


def test_en_una_esquina_de_k1_con_k2_queda_k2_en_los_dos_ordenes() -> None:
    for primero_k1 in (True, False):
        nodos = {"a": (0.0, 0.0), "b": (6.0, 0.0), "c": (0.0, 4.0)}
        tramos = [("k1", "a", "b"), ("k2", "a", "c")] if primero_k1 else [("k2", "a", "c"), ("k1", "a", "b")]
        lugares = _lugares(_red(nodos, tramos), {"k1": K1_SEP3, "k2": K2_SEP2})
        assert _de(lugares, "K-1") == [(3.0, 0.0), (6.0, 0.0)]
        assert _de(lugares, "K-2") == [(0.0, 0.0), (0.0, 2.0), (0.0, 4.0)]


def test_a_igual_seccion_gana_el_de_mas_varilla_y_a_igual_varilla_la_clave_que_va_despues() -> None:
    nodos = {"a": (0.0, 0.0), "b": (6.0, 0.0), "c": (0.0, 4.0)}
    red = _red(nodos, [("t1", "a", "b"), ("t2", "a", "c")])
    planes = {"t1": PlanDeTramo(True, "K-1", None, None, None, True), "t2": PlanDeTramo(True, "K-2", None, None, None, True)}
    iguales = {"K-1": (D("0.0225"), D(64)), "K-2": (D("0.0225"), D(96))}
    assert [t for t, x, y in _lugares(red, planes, iguales) if (x, y) == (0.0, 0.0)] == ["K-2"]
    empatados = {"K-1": (D("0.0225"), D(64)), "K-2": (D("0.0225"), D(64))}
    assert [t for t, x, y in _lugares(red, planes, empatados) if (x, y) == (0.0, 0.0)] == ["K-2"]


def test_en_linea_k1_y_k2_dejan_k2_en_el_nodo_en_los_dos_ordenes() -> None:
    for primero_k1 in (True, False):
        nodos = {"a": (0.0, 0.0), "b": (6.0, 0.0), "c": (12.0, 0.0)}
        tramos = [("k1", "a", "b"), ("k2", "b", "c")] if primero_k1 else [("k2", "b", "c"), ("k1", "a", "b")]
        lugares = _lugares(_red(nodos, tramos), {"k1": K1_SEP3, "k2": K2_SEP3})
        assert _de(lugares, "K-1") == [(0.0, 0.0), (3.0, 0.0)]
        assert _de(lugares, "K-2") == [(6.0, 0.0), (9.0, 0.0), (12.0, 0.0)]


def test_el_nodo_carga_a_un_muro_que_pide_su_tipo() -> None:
    red = _red({"a": (0.0, 0.0), "b": (6.0, 0.0), "c": (0.0, 4.0)}, [("k1", "a", "b"), ("k2", "a", "c")])
    planes = {"k1": K1_SEP3, "k2": K2_SEP2}
    assert tramo_de_cargo(red, nodo_id="a") == "k1"
    assert tramo_de_cargo(red, nodo_id="a", ref="K-2", planes=planes) == "k2"
    assert tramo_de_cargo(red, nodo_id="a", ref="K-1", planes=planes) == "k1"


def _t(con_nodo: bool, k1_pasa: bool = True) -> tuple[RedDeMuros, dict[str, PlanDeTramo]]:
    nodos = {"a": (0.0, 0.0), "b": (6.0, 0.0), "c": (3.0, 0.0), "d": (3.0, 4.0)}
    tramos = [("pasa", "a", "c"), ("pasa2", "c", "b"), ("llega", "c", "d")] if con_nodo else [("pasa", "a", "b"), ("llega", "c", "d")]
    planes = {"pasa": K1_SEP3, "pasa2": K1_SEP3, "llega": K2_SEP2}
    return _red(nodos, tramos), planes


def test_t_con_nodo_y_sin_nodo_dan_los_mismos_castillos() -> None:
    con = _lugares(*_t(True))
    sin = _lugares(*_t(False))
    assert con == sin
    assert _de(sin, "K-1") == [(0.0, 0.0), (6.0, 0.0)]
    assert _de(sin, "K-2") == [(3.0, 0.0), (3.0, 2.0), (3.0, 4.0)]


def _trece(llega: float, partido: bool) -> tuple[RedDeMuros, dict[str, PlanDeTramo]]:
    nodos = {"a": (0.0, 0.0), "b": (13.0, 0.0), "n": (llega, 0.0), "u": (llega, 4.0)}
    if partido:
        tramos = [("m1", "a", "n"), ("m2", "n", "b"), ("u", "n", "u")]
        planes = {"m1": K2_SEP3, "m2": K2_SEP3, "u": K1_SEP2}
    else:
        tramos = [("m1", "a", "b"), ("u", "n", "u")]
        planes = {"m1": K2_SEP3, "u": K1_SEP2}
    return _red(nodos, tramos), planes


def test_un_muro_que_llega_a_la_mitad_sin_partir_da_lo_mismo_que_partiendo_antes() -> None:
    for llega, esperados in (
        (5.0, [0.0, 2.5, 5.0, 7.667, 10.333, 13.0]),
        (5.2, [0.0, 2.6, 5.2, 7.8, 10.4, 13.0]),
        (4.0, [0.0, 2.0, 4.0, 7.0, 10.0, 13.0]),
    ):
        sin = _lugares(*_trece(llega, False))
        con = _lugares(*_trece(llega, True))
        assert sin == con
        assert [x for x, _ in _de(sin, "K-2")] == esperados
        assert _de(sin, "K-1") == [(llega, 2.0), (llega, 4.0)]


def test_un_tabique_que_llega_a_la_mitad_deja_la_separacion_del_muro_partida_en_el_nodo() -> None:
    nodos = {"a": (0.0, 0.0), "b": (9.0, 0.0), "n": (4.5, 0.0), "u": (4.5, 3.0)}
    red = _red(nodos, [("m", "a", "b"), ("t", "n", "u")])
    planes = {"m": PlanDeTramo(True, "K-2", "K-2", D("2.50"), "K-2", True), "t": TABIQUE}
    lugares = _lugares(red, planes)
    assert [x for x, _ in _de(lugares, "K-2")] == [0.0, 2.25, 4.5, 6.75, 9.0]
    assert _de(lugares, "K-1") == []


def test_el_nodo_a_menos_de_un_castillo_de_la_punta_es_la_misma_esquina() -> None:
    red = _red({"a": (0.0, 0.0), "b": (6.0, 0.0), "n": (0.10, 0.0), "u": (0.10, 4.0)}, [("m", "a", "b"), ("u", "n", "u")])
    lugares = _lugares(red, {"m": K1_SEP3, "u": K1_SEP2})
    cerca = [(x, y) for _, x, y in lugares if x <= 0.15 and y == 0.0]
    assert cerca == [(0.0, 0.0)]


def test_el_castillo_del_nodo_apoya_al_muro_que_pasa() -> None:
    red, planes = _t(False)
    r = reconciliar(red, ReglasDeCastillos(), [], escala=1.0, ancho_m=D("0.15"), planes=planes, anchos=ANCHOS, rangos=RANGOS)
    guardados = [
        CastilloGuardado(f"c{i}", ANCHOS[c.elemento_ref or "K-1"], "regla", c.clave, nodo_id=c.nodo_id, tramo_id=c.tramo_id, distancia_m=c.distancia_m) for i, c in enumerate(r.crear)
    ]
    centros = [d for d, _ in apoyos_de_tramo(red, "pasa", guardados, 1.0)]
    assert D("3.000") in centros


def test_recalcular_dos_veces_no_cambia_nada() -> None:
    red, planes = _trece(5.0, False)
    r = reconciliar(red, ReglasDeCastillos(), [], escala=1.0, ancho_m=D("0.15"), planes=planes, anchos=ANCHOS, rangos=RANGOS)
    guardados = [
        CastilloGuardado(f"c{i}", ANCHOS[c.elemento_ref or "K-1"], "regla", c.clave, nodo_id=c.nodo_id, tramo_id=c.tramo_id, distancia_m=c.distancia_m, regla=c.regla.value)
        for i, c in enumerate(r.crear)
    ]
    otra = reconciliar(red, ReglasDeCastillos(), guardados, escala=1.0, ancho_m=D("0.15"), planes=planes, anchos=ANCHOS, rangos=RANGOS)
    assert (otra.crear, otra.mover, otra.borrar) == ([], [], [])


# ── c · muros que se cruzan sin nodo · d · esquina casi cerrada · e · una sola red en memoria ──────────


def _cruce(largo_a: float, largo_b: float, a_lo_largo_a: float, a_lo_largo_b: float, con_nodo: bool) -> tuple[RedDeMuros, dict[str, PlanDeTramo]]:
    """Un muro horizontal K-1 (y=2) y uno vertical K-2 de 4 m (x=a_lo_largo_a) que lo cruza a `a_lo_largo_b` de su inicio."""
    y = a_lo_largo_b
    if not con_nodo:
        nodos = {"a": (0.0, y), "b": (largo_a, y), "n": (a_lo_largo_a, 0.0), "u": (a_lo_largo_a, largo_b)}
        return _red(nodos, [("m", "a", "b"), ("v", "n", "u")]), {"m": K1_SEP3, "v": K2_SEP2}
    nodos = {"a": (0.0, y), "b": (largo_a, y), "x": (a_lo_largo_a, y), "n": (a_lo_largo_a, 0.0), "u": (a_lo_largo_a, largo_b)}
    tramos = [("m", "a", "x"), ("m2", "x", "b"), ("v", "n", "x"), ("v2", "x", "u")]
    return _red(nodos, tramos), {"m": K1_SEP3, "m2": K1_SEP3, "v": K2_SEP2, "v2": K2_SEP2}


def test_dos_muros_que_se_cruzan_sin_nodo_dejan_un_solo_castillo_en_el_cruce() -> None:
    for largo, donde, esperados_k1 in ((6.0, 3.0, [0.0, 6.0]), (9.0, 4.0, [0.0, 2.0, 6.5, 9.0])):
        sin = _lugares(*_cruce(largo, 4.0, donde, 2.0, False))
        con = _lugares(*_cruce(largo, 4.0, donde, 2.0, True))
        assert sin == con
        assert [x for x, _ in _de(sin, "K-1")] == esperados_k1
        assert _de(sin, "K-2") == [(donde, 0.0), (donde, 2.0), (donde, 4.0)]


def test_el_castillo_del_cruce_sin_nodo_cuelga_de_un_muro_y_recalcular_no_lo_duplica() -> None:
    red, planes = _cruce(6.0, 4.0, 3.0, 2.0, False)
    r = reconciliar(red, ReglasDeCastillos(), [], escala=1.0, ancho_m=D("0.15"), planes=planes, anchos=ANCHOS, rangos=RANGOS)
    en_el_cruce = [c for c in r.crear if c.clave.startswith("nodo:x:")]
    assert len(en_el_cruce) == 1 and en_el_cruce[0].nodo_id is None and en_el_cruce[0].tramo_id in ("m", "v")
    guardados = [
        CastilloGuardado(f"c{i}", ANCHOS[c.elemento_ref or "K-1"], "regla", c.clave, nodo_id=c.nodo_id, tramo_id=c.tramo_id, distancia_m=c.distancia_m, regla=c.regla.value)
        for i, c in enumerate(r.crear)
    ]
    otra = reconciliar(red, ReglasDeCastillos(), guardados, escala=1.0, ancho_m=D("0.15"), planes=planes, anchos=ANCHOS, rangos=RANGOS)
    assert (otra.crear, otra.mover, otra.borrar) == ([], [], [])
    # Apoya a los dos muros que se cruzan.
    for tramo in ("m", "v"):
        assert apoyos_de_tramo(red, tramo, guardados, 1.0), tramo


def test_un_muro_pegado_a_la_punta_de_un_tabique_conserva_el_castillo_de_la_esquina() -> None:
    red = _red({"a": (0.0, 0.0), "b": (6.0, 0.0), "n": (0.10, 0.0), "u": (0.10, 4.0)}, [("m", "a", "b"), ("u", "n", "u")])
    lugares = _lugares(red, {"m": TABIQUE, "u": K1_SEP3})
    assert [round(y, 1) for _, y in _de(lugares, "K-1")] == [0.0, 2.0, 4.0]
    assert len([1 for _, x, y in lugares if x < 0.2 and y < 0.2]) == 1


def test_la_red_en_memoria_se_construye_una_vez_aunque_haya_muchos_castillos() -> None:
    from obractrl.domain.cuantificacion.castillos_de_la_red import red_en_memoria

    nodos: dict[str, tuple[float, float]] = {}
    tramos: list[tuple[str, str, str]] = []
    planes: dict[str, PlanDeTramo] = {}
    for c in range(4):
        x0 = c * 20.0
        nodos.update({f"{c}a": (x0, 0.0), f"{c}b": (x0 + 13, 0.0)})
        tramos.append((f"{c}m", f"{c}a", f"{c}b"))
        planes[f"{c}m"] = K2_SEP3
        for i, x in enumerate((2.5, 5.0, 7.5, 10.0)):
            nodos.update({f"{c}p{i}": (x0 + x, 0.0), f"{c}q{i}": (x0 + x, 4.0)})
            tramos.append((f"{c}i{i}", f"{c}p{i}", f"{c}q{i}"))
            planes[f"{c}i{i}"] = K1_SEP2
    red = _red(nodos, tramos)
    memoria = red_en_memoria(red, 1.0, planes, ANCHOS, D("0.15"))
    r = reconciliar(red, ReglasDeCastillos(), [], escala=1.0, ancho_m=D("0.15"), planes=planes, anchos=ANCHOS, rangos=RANGOS, memoria=memoria)
    cargos = {tramo_de_cargo(red, nodo_id=c.nodo_id, tramo_id=c.tramo_id, ref=c.elemento_ref, planes=planes, memoria=memoria) for c in r.crear}
    assert cargos <= set(red.tramos)
