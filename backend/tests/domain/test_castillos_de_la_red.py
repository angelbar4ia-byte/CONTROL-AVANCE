"""Los castillos de la red de muros (fase 2.2): reglas de colocación, resultado determinista, lo manual que sobrevive, a qué tramo se carga cada castillo y cómo se parte un tramo."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.cadenas_del_muro import (
    VanoDeMuro,
    apoyos_de_castillos,
    tramos_sobre_vano,
)
from obractrl.domain.cuantificacion.castillos_de_la_red import (
    ORIGEN_MANUAL,
    ORIGEN_REGLA,
    CastilloGuardado,
    ErrorDeCastillo,
    ReglaDeCastillo,
    ReglasDeCastillos,
    VanoParaJamba,
    apoyos_de_tramo,
    partir_logicos,
    punto_de_corte,
    reconciliar,
    repartir_al_partir,
    tramo_de_cargo,
)
from obractrl.domain.cuantificacion.red_de_muros import Nodo, RedDeMuros, Tramo

D = Decimal
ANCHO = D("0.15")


def _red(nodos: dict[str, tuple[float, float]], tramos: list[tuple[str, str, str, str]]) -> RedDeMuros:
    """`tramos`: (id, nodo_ini, nodo_fin, grosor_m). El orden de trazo es el de la lista."""
    red = RedDeMuros(nodos={k: Nodo(k, x, y) for k, (x, y) in nodos.items()})
    for i, (id_, a, b, g) in enumerate(tramos, start=1):
        red = red.con_tramo(Tramo(id_, a, b, D(g), i), 1.0)
    return red


def _l() -> RedDeMuros:
    """Una L: a (0,0) → e (10,0) → c (10,8)."""
    return _red({"a": (0, 0), "e": (10, 0), "c": (10, 8)}, [("t1", "a", "e", "0.15"), ("t2", "e", "c", "0.15")])


def _calcular(red: RedDeMuros, reglas: ReglasDeCastillos | None = None, guardados: list[CastilloGuardado] | None = None, vanos: list[VanoParaJamba] | None = None):  # type: ignore[no-untyped-def]
    return reconciliar(red, reglas or ReglasDeCastillos(), guardados or [], escala=1.0, ancho_m=ANCHO, vanos=vanos or [])


def _claves(r) -> list[str]:  # type: ignore[no-untyped-def]
    return [c.clave for c in r.crear]


# ── Reglas de nodo ───────────────────────────────────────────────────────────────────────────────────


def test_una_l_lleva_un_castillo_en_cada_extremo_libre_y_uno_en_la_esquina() -> None:
    r = _calcular(_l())
    assert _claves(r) == ["nodo:a", "nodo:c", "nodo:e"]
    assert {c.clave: c.regla for c in r.crear} == {"nodo:a": ReglaDeCastillo.EXTREMO, "nodo:c": ReglaDeCastillo.EXTREMO, "nodo:e": ReglaDeCastillo.ESQUINA}
    assert all(c.nodo_id is not None and c.tramo_id is None and c.distancia_m is None for c in r.crear)


def test_un_nodo_de_paso_no_lleva_castillo_el_mismo_muro_sigue() -> None:
    red = _red({"a": (0, 0), "b": (5, 0), "c": (10, 0)}, [("t1", "a", "b", "0.15"), ("t2", "b", "c", "0.15")])
    assert _claves(_calcular(red)) == ["nodo:a", "nodo:c"]


def test_la_te_y_el_cruce_llevan_castillo_y_cada_regla_se_apaga_por_separado() -> None:
    te = _red({"o": (-5, 0), "n": (0, 0), "p": (5, 0), "r": (0, 4)}, [("rama", "n", "r", "0.12"), ("izq", "o", "n", "0.15"), ("der", "n", "p", "0.15")])
    assert next(c for c in _calcular(te).crear if c.clave == "nodo:n").regla is ReglaDeCastillo.TE
    assert "nodo:n" not in _claves(_calcular(te, ReglasDeCastillos(tes=False)))
    cruce = _red(
        {"c": (0, 0), "n": (0, 5), "s": (0, -5), "e": (5, 0), "o": (-5, 0)},
        [("e", "c", "e", "0.15"), ("o", "o", "c", "0.15"), ("n", "c", "n", "0.30"), ("s", "s", "c", "0.30")],
    )
    assert next(c for c in _calcular(cruce).crear if c.clave == "nodo:c").regla is ReglaDeCastillo.CRUCE
    sin_extremos = _calcular(cruce, ReglasDeCastillos(extremos=False))
    assert _claves(sin_extremos) == ["nodo:c"]
    assert _claves(_calcular(cruce, ReglasDeCastillos(cruces=False, extremos=False))) == []


def test_un_nodo_en_y_sigue_la_regla_de_los_cruces() -> None:
    y = _red({"c": (0, 0), "a": (5, 0), "b": (-2.5, 4.33), "d": (-2.5, -4.33)}, [("t1", "c", "a", "0.15"), ("t2", "c", "b", "0.15"), ("t3", "c", "d", "0.20")])
    assert next(c for c in _calcular(y).crear if c.clave == "nodo:c").regla is ReglaDeCastillo.UNION
    assert "nodo:c" not in _claves(_calcular(y, ReglasDeCastillos(cruces=False)))


# ── Separación máxima ────────────────────────────────────────────────────────────────────────────────


def test_la_separacion_maxima_reparte_a_partes_iguales_los_que_faltan_entre_dos_castillos() -> None:
    # t1 mide 10 m con castillos en sus dos extremos (a y la esquina e): a 3.00 m máximo faltan 3 (huecos de 2.50 m).
    r = _calcular(_l(), ReglasDeCastillos(separacion_max_m=D("3.00")))
    sep_t1 = [c for c in r.crear if c.clave.startswith("sep:t1:")]
    assert [(c.clave, c.distancia_m) for c in sep_t1] == [("sep:t1:1", D("2.500")), ("sep:t1:2", D("5.000")), ("sep:t1:3", D("7.500"))]
    # t2 mide 8 m: 8 / 3 → 3 huecos → 2 castillos.
    assert [c.distancia_m for c in r.crear if c.clave.startswith("sep:t2:")] == [D("2.667"), D("5.333")]
    assert all(c.tramo_id is not None and c.nodo_id is None and c.regla is ReglaDeCastillo.SEPARACION for c in sep_t1)


def test_un_hueco_de_exactamente_la_separacion_no_lleva_otro_castillo() -> None:
    red = _red({"a": (0, 0), "b": (3, 0)}, [("t1", "a", "b", "0.15")])
    assert [c.clave for c in _calcular(red, ReglasDeCastillos(separacion_max_m=D("3.00"))).crear if c.clave.startswith("sep:")] == []


def test_la_separacion_cuenta_los_castillos_manuales_como_anclajes() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    manual = CastilloGuardado("m1", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("5.000"))
    r = _calcular(red, ReglasDeCastillos(separacion_max_m=D("3.00")), [manual])
    # 0 · 5 (manual) · 10: cada hueco de 5 m lleva 1 castillo.
    assert [c.distancia_m for c in r.crear if c.clave.startswith("sep:")] == [D("2.500"), D("7.500")]


def test_sin_regla_de_separacion_no_hay_castillos_a_media_pared() -> None:
    assert [c for c in _calcular(_l()).crear if c.clave.startswith("sep:")] == []


def test_la_separacion_maxima_tiene_un_minimo() -> None:
    with pytest.raises(ErrorDeCastillo, match="al menos"):
        ReglasDeCastillos(separacion_max_m=D("0.10")).validar()
    with pytest.raises(ErrorDeCastillo, match="clave"):
        ReglasDeCastillos(elemento_ref=" ").validar()


# ── Jambas (el punto de enganche de la fase 2.3) ─────────────────────────────────────────────────────


def test_las_jambas_estan_apagadas_por_defecto_y_al_activarlas_dan_un_castillo_a_cada_lado_del_vano() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    vano = VanoParaJamba("v1", "t1", D("5"), D("0.90"))
    assert not [c for c in _calcular(red, vanos=[vano]).crear if c.clave.startswith("jamba:")]
    r = _calcular(red, ReglasDeCastillos(jambas=True), vanos=[vano])
    jambas = {c.clave: (c.distancia_m, c.vano_id, c.lado) for c in r.crear if c.clave.startswith("jamba:")}
    assert jambas == {"jamba:v1:-1": (D("4.475"), "v1", -1), "jamba:v1:1": (D("5.525"), "v1", 1)}


def test_una_jamba_que_se_sale_del_tramo_o_se_encima_con_el_castillo_del_extremo_no_se_pone() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    pegado_al_inicio = VanoParaJamba("v1", "t1", D("0.40"), D("0.60"))  # su jamba izquierda caería en −0.025: fuera
    claves = [c.clave for c in _calcular(red, ReglasDeCastillos(jambas=True), vanos=[pegado_al_inicio]).crear]
    assert "jamba:v1:-1" not in claves and "jamba:v1:1" in claves
    cerca = VanoParaJamba("v2", "t1", D("0.35"), D("0.30"))  # jamba izquierda en 0.125: encima del castillo del extremo (en 0, de 0.15 de ancho)
    claves = [c.clave for c in _calcular(red, ReglasDeCastillos(jambas=True), vanos=[cerca]).crear]
    assert "jamba:v2:-1" not in claves and "nodo:a" in claves


# ── Lo manual sobrevive al recalcular ────────────────────────────────────────────────────────────────


def _guardados_de(r) -> list[CastilloGuardado]:  # type: ignore[no-untyped-def]
    return [
        CastilloGuardado(f"g-{c.clave}", ANCHO, ORIGEN_REGLA, c.clave, nodo_id=c.nodo_id, tramo_id=c.tramo_id, distancia_m=c.distancia_m)
        for c in r.crear
    ]


def test_recalcular_dos_veces_sin_cambios_no_hace_nada_es_idempotente() -> None:
    reglas = ReglasDeCastillos(separacion_max_m=D("3.00"))
    primera = _calcular(_l(), reglas)
    segunda = _calcular(_l(), reglas, _guardados_de(primera))
    assert (segunda.crear, segunda.mover, segunda.borrar, segunda.recortar) == ([], [], [], [])


def test_el_resultado_es_el_mismo_siempre_aunque_los_guardados_vengan_en_otro_orden() -> None:
    reglas = ReglasDeCastillos(separacion_max_m=D("2.50"))
    a = _calcular(_l(), reglas)
    b = _calcular(_l(), reglas)
    assert a.crear == b.crear
    guardados = _guardados_de(a)
    assert _calcular(_l(), reglas, guardados[::-1]) == _calcular(_l(), reglas, guardados)


def test_un_castillo_de_regla_quitado_no_vuelve_y_uno_movido_se_queda_donde_lo_dejaron() -> None:
    reglas = ReglasDeCastillos(separacion_max_m=D("3.00"))
    guardados = _guardados_de(_calcular(_l(), reglas))
    cambiados: list[CastilloGuardado] = []
    for g in guardados:
        if g.clave == "nodo:e":  # la esquina se quita
            cambiados.append(CastilloGuardado(g.id, g.ancho_m, g.origen, g.clave, suprimido=True, nodo_id=g.nodo_id))
        elif g.clave == "sep:t1:2":  # uno de la separación se mueve a 4.000
            cambiados.append(CastilloGuardado(g.id, g.ancho_m, g.origen, g.clave, movido=True, tramo_id="t1", distancia_m=D("4.000")))
        else:
            cambiados.append(g)
    r = _calcular(_l(), reglas, cambiados)
    assert (r.crear, r.mover, r.borrar) == ([], [], [])


def test_un_castillo_manual_nunca_lo_toca_una_regla_aunque_se_apague_todo() -> None:
    manual = CastilloGuardado("m1", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("4.000"))
    apagadas = ReglasDeCastillos(extremos=False, esquinas=False, tes=False, cruces=False)
    r = _calcular(_l(), apagadas, [manual])
    assert (r.crear, r.mover, r.borrar, r.recortar) == ([], [], [], [])


def test_al_apagar_una_regla_se_borran_los_castillos_que_nadie_tocaba_pero_no_los_movidos() -> None:
    guardados = _guardados_de(_calcular(_l()))
    movido = CastilloGuardado("g-nodo:a", ANCHO, ORIGEN_REGLA, "nodo:a", movido=True, tramo_id="t1", distancia_m=D("1.000"))
    guardados = [movido if g.clave == "nodo:a" else g for g in guardados]
    r = _calcular(_l(), ReglasDeCastillos(extremos=False, esquinas=False), guardados)
    assert sorted(r.borrar) == ["g-nodo:c", "g-nodo:e"]  # el movido se queda


def test_al_cambiar_la_red_el_castillo_sin_tocar_se_mueve_y_el_que_ya_no_aplica_se_borra() -> None:
    antes = _guardados_de(_calcular(_l()))
    # Se parte t2 en dos con un nodo de paso en (10, 4): sigue habiendo castillos en a, e y c (paso no lleva); y se agrega una rama en e: e pasa a ser una T.
    red = _red(
        {"a": (0, 0), "e": (10, 0), "c": (10, 8), "r": (10, -5)},
        [("t1", "a", "e", "0.15"), ("t2", "e", "c", "0.15"), ("t3", "e", "r", "0.15")],
    )
    r = _calcular(red, guardados=antes)
    assert _claves(r) == ["nodo:r"]
    assert r.mover == [] and r.borrar == []
    # Cambia el nodo de la esquina: ya no existe el nodo "e" → su castillo (sin tocar) se borra.
    sin_e = _red({"a": (0, 0), "c": (10, 8)}, [("t1", "a", "c", "0.15")])
    r2 = _calcular(sin_e, guardados=antes)
    assert "g-nodo:e" in r2.borrar


def test_un_castillo_sobre_un_tramo_que_se_acorto_queda_en_su_extremo() -> None:
    red = _red({"a": (0, 0), "b": (5, 0)}, [("t1", "a", "b", "0.15")])
    manual = CastilloGuardado("m1", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("8.000"))
    assert _calcular(red, guardados=[manual]).recortar == [("m1", D("5.000"))]


# ── A qué tramo se carga cada castillo (sin restar dos veces) ───────────────────────────────────────


def test_un_castillo_de_extremo_se_carga_al_unico_tramo_que_llega() -> None:
    assert tramo_de_cargo(_l(), nodo_id="a") == "t1"
    assert tramo_de_cargo(_l(), nodo_id="c") == "t2"


def test_un_castillo_de_esquina_se_carga_al_tramo_de_la_linea_que_pasa_no_al_que_llega() -> None:
    # Pasa el más grueso: t2 llega... aquí t2 es el grueso, así que pasa y el castillo se le carga; t1 (que llega y recorta medio grosor) no lo vuelve a restar.
    red = _red({"a": (0, 0), "e": (10, 0), "c": (10, 8)}, [("t1", "a", "e", "0.15"), ("t2", "e", "c", "0.30")])
    assert tramo_de_cargo(red, nodo_id="e") == "t2"
    # Con el mismo grosor pasa el trazado primero.
    assert tramo_de_cargo(_l(), nodo_id="e") == "t1"


def test_en_una_te_el_castillo_se_carga_al_tramo_del_muro_que_sigue_de_largo_y_en_un_paso_al_primero() -> None:
    te = _red({"o": (-5, 0), "n": (0, 0), "p": (5, 0), "r": (0, 4)}, [("rama", "n", "r", "0.12"), ("izq", "o", "n", "0.15"), ("der", "n", "p", "0.15")])
    assert tramo_de_cargo(te, nodo_id="n") == "izq"  # pasa la pareja izq-der (la rama es más delgada); entre los dos, el trazado primero
    paso = _red({"a": (0, 0), "b": (5, 0), "c": (10, 0)}, [("t1", "a", "b", "0.15"), ("t2", "b", "c", "0.15")])
    assert tramo_de_cargo(paso, nodo_id="b") == "t1"


def test_un_castillo_sobre_un_tramo_se_carga_a_ese_tramo_y_uno_de_un_nodo_o_tramo_que_no_existe_no_se_carga_a_ninguno() -> None:
    assert tramo_de_cargo(_l(), tramo_id="t2") == "t2"
    assert tramo_de_cargo(_l(), tramo_id="fantasma") is None
    assert tramo_de_cargo(_l(), nodo_id="fantasma") is None


def test_una_esquina_cargada_al_que_pasa_resta_una_sola_vez_el_ancho_entre_los_dos_muros() -> None:
    """Medido a ejes: el que pasa mide 10; el que llega recorta medio grosor (0.075) de su extremo → 7.925. El castillo (0.15) se resta de UNO solo."""
    red = _l()
    recortes = red.recortes()
    largo_t1 = 10 - float(sum(recortes["t1"]))
    largo_t2 = 8 - float(sum(recortes["t2"]))
    cargo = tramo_de_cargo(red, nodo_id="e")
    restan = {"t1": 0.0, "t2": 0.0}
    assert cargo is not None
    restan[cargo] += float(ANCHO)
    assert (largo_t1 - restan["t1"]) + (largo_t2 - restan["t2"]) == pytest.approx(10 + 8 - 0.075 - 0.15)


# ── Apoyos de la cadena CE2 ──────────────────────────────────────────────────────────────────────────


def test_los_apoyos_de_la_ce2_de_un_tramo_son_sus_castillos_y_los_de_sus_dos_nodos() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    castillos = [
        CastilloGuardado("g1", ANCHO, ORIGEN_REGLA, "nodo:a", nodo_id="a"),
        CastilloGuardado("g2", ANCHO, ORIGEN_REGLA, "nodo:b", nodo_id="b"),
        CastilloGuardado("g3", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("3.725")),
        CastilloGuardado("g4", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("6.275")),
        CastilloGuardado("g5", ANCHO, ORIGEN_MANUAL, tramo_id="otro", distancia_m=D("1.000")),
        CastilloGuardado("g6", ANCHO, ORIGEN_REGLA, "x", suprimido=True, tramo_id="t1", distancia_m=D("8.000")),
    ]
    apoyos = apoyos_de_tramo(red, "t1", castillos, 1.0)
    assert apoyos == [(D(0), ANCHO), (D("3.725"), ANCHO), (D("6.275"), ANCHO), (D("10.000"), ANCHO)]


def test_la_ce2_de_un_vano_ancho_llega_a_las_caras_exteriores_de_los_castillos_reales_de_la_tabla() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    castillos = [
        CastilloGuardado("g1", ANCHO, ORIGEN_REGLA, "nodo:a", nodo_id="a"),
        CastilloGuardado("g2", ANCHO, ORIGEN_REGLA, "nodo:b", nodo_id="b"),
        CastilloGuardado("g3", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("3.725")),
        CastilloGuardado("g4", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("6.275")),
    ]
    apoyos = apoyos_de_castillos(apoyos_de_tramo(red, "t1", castillos, 1.0))
    r = tramos_sobre_vano(largo_m=D("10"), vanos=[VanoDeMuro(D("2.40"), D("5"), 1, "P-1")], apoyos=apoyos)
    assert [(t.desde_m, t.hasta_m) for t in r.tramos] == [(D("3.650"), D("6.350"))]
    assert r.avisos == []
    # Sin el castillo de la derecha, la cadena sigue hasta el castillo del extremo (cara exterior = el extremo del muro).
    sin_derecho = apoyos_de_castillos(apoyos_de_tramo(red, "t1", [c for c in castillos if c.id != "g4"], 1.0))
    r2 = tramos_sobre_vano(largo_m=D("10"), vanos=[VanoDeMuro(D("2.40"), D("5"), 1, "P-1")], apoyos=sin_derecho)
    assert [(t.desde_m, t.hasta_m) for t in r2.tramos] == [(D("3.650"), D("10.000"))]


# ── Partir un tramo ──────────────────────────────────────────────────────────────────────────────────


def test_el_punto_de_corte_cae_sobre_el_eje_y_cada_mitad_mide_el_minimo() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    p = punto_de_corte(red, "t1", D("4"), 1.0, minimo_m=0.05)
    assert (p.x, p.y, p.largo_m, p.distancia_m) == (4.0, 0.0, 10.0, D("4.000"))
    for d in ("0.01", "9.99", "-1", "10"):
        with pytest.raises(ErrorDeCastillo):
            punto_de_corte(red, "t1", D(d), 1.0, minimo_m=0.05)
    with pytest.raises(ErrorDeCastillo):
        punto_de_corte(red, "fantasma", D("4"), 1.0, minimo_m=0.05)


def test_el_punto_de_corte_respeta_la_escala_del_plano() -> None:
    red = _red({"a": (0, 0), "b": (0, 50)}, [("t1", "a", "b", "0.15")])
    # 50 unidades × 0.2 m/unidad = 10 m: a 5 m cae en la unidad 25.
    red2 = RedDeMuros(nodos=red.nodos, tramos=red.tramos)
    p = punto_de_corte(red2, "t1", D("5"), 0.2, minimo_m=0.05)
    assert (p.x, p.y) == (0.0, 25.0)


def test_al_partir_los_castillos_se_reparten_por_distancia_y_los_quitados_siguen_quitados() -> None:
    cs = [
        CastilloGuardado("a", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("2.000")),
        CastilloGuardado("b", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("6.500")),
        CastilloGuardado("c", ANCHO, ORIGEN_REGLA, "sep:t1:1", suprimido=True, tramo_id="t1", distancia_m=D("5.000")),
        CastilloGuardado("d", ANCHO, ORIGEN_MANUAL, tramo_id="t1", distancia_m=D("4.000")),
    ]
    quedan, pasan = repartir_al_partir(cs, D("4.000"))
    assert quedan == [("a", D("2.000"))]
    assert pasan == [("b", D("2.500")), ("c", D("1.000")), ("d", D("0.000"))]  # el quitado pasa con su lugar: sigue quitado


def test_los_tramos_logicos_de_un_enlace_se_cortan_en_el_corte() -> None:
    logicos = [{"desde_m": 0, "hasta_m": 6, "alt": 3.0}, {"desde_m": 6, "hasta_m": 10, "alt": 2.6}]
    antes, despues = partir_logicos(logicos, D("4"))
    assert antes == [{"desde_m": 0, "hasta_m": 4, "alt": 3.0}]
    assert despues == [{"desde_m": 0, "hasta_m": 2, "alt": 3.0}, {"desde_m": 2, "hasta_m": 6, "alt": 2.6}]


def test_un_tramo_logico_inclinado_interpola_su_altura_en_el_corte() -> None:
    antes, despues = partir_logicos([{"desde_m": 0, "hasta_m": 10, "alt": 3.0, "alt_fin": 4.0}], D("5"))
    assert antes == [{"desde_m": 0, "hasta_m": 5, "alt": 3.0, "alt_fin": 3.5}]
    assert despues == [{"desde_m": 0, "hasta_m": 5, "alt": 3.5, "alt_fin": 4.0}]


def test_partir_en_el_limite_de_dos_tramos_logicos_no_deja_tramos_vacios() -> None:
    antes, despues = partir_logicos([{"desde_m": 0, "hasta_m": 4, "alt": 3.0}, {"desde_m": 4, "hasta_m": 10, "alt": 2.6}], D("4"))
    assert [t["alt"] for t in antes] == [3.0] and [t["alt"] for t in despues] == [2.6]


# ── Jambas por vano o por tipo y castillos que respetan los vanos (fase 2.3) ───────────────────────


def test_un_vano_que_pide_sus_jambas_las_pone_aunque_la_regla_de_la_hoja_este_apagada() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    pide = VanoParaJamba("v1", "t1", D("3"), D("0.90"), con_jambas=True)
    no_pide = VanoParaJamba("v2", "t1", D("7"), D("0.90"))
    claves = [c.clave for c in _calcular(red, vanos=[pide, no_pide]).crear if c.clave.startswith("jamba:")]
    assert claves == ["jamba:v1:-1", "jamba:v1:1"]


def test_la_regla_de_la_hoja_pone_las_jambas_de_todos_los_vanos() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    vanos = [VanoParaJamba("v1", "t1", D("3"), D("0.90")), VanoParaJamba("v2", "t1", D("7"), D("0.90"))]
    claves = [c.clave for c in _calcular(red, ReglasDeCastillos(jambas=True), vanos=vanos).crear if c.clave.startswith("jamba:")]
    assert len(claves) == 4


def test_una_jamba_que_caeria_dentro_de_otro_vano_no_se_pone() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    # Dos vanos casi juntos (0.10 m entre ellos): la jamba de uno caería dentro del otro.
    a = VanoParaJamba("v1", "t1", D("3"), D("1.00"), con_jambas=True)
    b = VanoParaJamba("v2", "t1", D("4.10"), D("1.00"))
    claves = [c.clave for c in _calcular(red, vanos=[a, b]).crear if c.clave.startswith("jamba:")]
    assert claves == ["jamba:v1:-1"]


def test_un_castillo_de_separacion_no_cae_dentro_de_un_vano_se_corre_a_su_jamba() -> None:
    """D-661: un vano no quita castillos. El que caería dentro se corre a la jamba libre más cercana (a medio ancho de castillo del borde)."""
    red = _red({"a": (0, 0), "b": (10, 0)}, [("t1", "a", "b", "0.15")])
    reglas = ReglasDeCastillos(separacion_max_m=D("3.00"))
    sin_vano = {c.clave: c.distancia_m for c in _calcular(red, reglas).crear if c.clave.startswith("sep:")}
    assert sorted(sin_vano.values()) == [D("2.500"), D("5.000"), D("7.500")]
    # Una puerta de 1.00 m centrada en 5 (4.50 a 5.50): el de 5.00 se corre a la jamba, a 4.425 (a igual distancia, la de antes).
    puerta = VanoParaJamba("v1", "t1", D("5"), D("1.00"))
    con_vano = [c.distancia_m for c in _calcular(red, reglas, vanos=[puerta]).crear if c.clave.startswith("sep:")]
    assert sorted(con_vano) == [D("2.500"), D("4.425"), D("7.500")]
