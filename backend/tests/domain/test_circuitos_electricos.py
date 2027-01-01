"""La eléctrica por circuitos: clases, límites, árbol, números, lo hecho a mano, el arco y el reparto del exceso."""

from __future__ import annotations

import math
import random
from dataclasses import replace
from itertools import pairwise

import pytest

from obractrl.domain.cuantificacion import circuitos_electricos as ce
from obractrl.domain.cuantificacion import instalacion_electrica as ele
from obractrl.domain.cuantificacion.circuitos_electricos import (
    Caja,
    Circuito,
    Origen,
    arco,
    clase_de,
    elegir_lado,
    planear,
    repartir_exceso,
)
from obractrl.domain.cuantificacion.instalacion_electrica import (
    Conectada,
    EntradaDeRecorrido,
    calcular_recorrido,
    repartir_por_circuito,
)
from obractrl.domain.cuantificacion.recorrido_automatico import longitud

# ── La casa de la muestra: metros ─────────────────────────────────────────────────────────────────────────
CENTROS = [(4.25, 1.3), (1.6, 5.3), (1.7, 1.9), (6.5, 1.9), (5.5, 5.4), (5.5, 9.1)]
APAGADORES = [(4.86, 2.35), (2.86, 4.2), (3.26, 2.45), (5.14, 2.45), (4.62, 10.86)]
COCINA = [(0.14, 4.68), (0.14, 5.75)]
CONTACTOS = [(3.54, 2.05), (0.14, 0.8), (0.14, 2.9), (7.86, 0.8), (7.86, 2.9), (5.5, 3.74), (3.14, 8.4), (7.86, 8.6)]
MINI_SPLIT = (7.86, 1.9)
CENTRO_DE_CARGA = Origen("E", 7.86, 9.6)
CUARTOS = (("recamara_1", 0, 0, 3.4, 3.6), ("bano", 3.4, 0, 5, 2.6), ("recamara_2", 5, 0, 8, 3.6), ("cocina", 0, 3.6, 3, 7), ("patio", 0, 7, 3, 11))


def _cuarto(p: tuple[float, float]) -> str:
    return next((n for n, a, b, c, d in CUARTOS if a <= p[0] <= c and b <= p[1] <= d), "estancia")


def _casa() -> list[Caja]:
    cajas: list[Caja] = []
    for prefijo, clase, foco, puntos in (
        ("cen", "alumbrado", True, CENTROS), ("apa", "alumbrado", False, APAGADORES), ("con", "contactos", False, CONTACTOS), ("coc", "cocina", False, COCINA),
        ("ms", "mini_split", False, [MINI_SPLIT]),
    ):
        cajas += [Caja(f"{prefijo}{n}", x, y, clase, foco, _cuarto((x, y))) for n, (x, y) in enumerate(puntos)]
    return cajas


def _puntos(cajas: list[Caja], origenes: tuple[Origen, ...] = (CENTRO_DE_CARGA,)) -> dict[str, tuple[float, float]]:
    return {c.id: (c.x, c.y) for c in [*cajas, *origenes]}


def _manguera(plan: ce.Plan, circuito: Circuito, cajas: list[Caja], origenes: tuple[Origen, ...] = (CENTRO_DE_CARGA,)) -> float:
    p = _puntos(cajas, origenes)
    return sum(longitud(arco(p[s], p[plan.cuelga[s]], 1, 1.0)) for s in circuito.salidas)


def _plan(cajas: list[Caja], guardados: tuple[Circuito, ...] = (), **kw: object) -> ce.Plan:
    kw.setdefault("escala_m_por_unidad", 1.0)
    return planear(cajas, [CENTRO_DE_CARGA], guardados, **kw)  # type: ignore[arg-type]


def _guardar(plan: ce.Plan) -> tuple[Circuito, ...]:
    """Como lo deja la base: cada circuito con su id."""
    return tuple(replace(c, id=c.id or f"id{c.numero}") for c in plan.circuitos)


# ── Clases ────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("aparato", ["centro", "arbotante", "spot_plafon", "spot_escalera"])
def test_los_focos_son_de_alumbrado(aparato: str) -> None:
    assert clase_de(aparato) == "alumbrado"
    assert ce.es_foco(aparato)


def test_cada_aparato_tiene_su_clase() -> None:
    for tipo in [t[0] for t in ele.APARATOS["apagador"]["tipos"] if t[0] != "apagador_contacto"]:
        assert clase_de("apagador", tipo) == "alumbrado"
    assert clase_de("timbre") == clase_de("zumbador") == "alumbrado"
    assert clase_de("apagador", "apagador_contacto") == "contactos"
    assert clase_de("apagador", "apagador_contacto", en_cocina=True) == "cocina"
    assert clase_de("contacto", "duplex") == clase_de("contacto", "usb") == clase_de("contacto", "intemperie") == "contactos"
    assert clase_de("contacto", "duplex", en_cocina=True) == "cocina"
    assert clase_de("mini_split") == "mini_split"
    for aparato in ("tv", "tv_aerea", "voz_y_datos", "acometida", "paneles_solares", "centro_de_carga"):
        assert clase_de(aparato) is None


def test_fuerza_gana_a_cocina() -> None:
    assert clase_de("contacto", "fuerza", en_cocina=True) == "fuerza"


def test_en_un_mueble_decide_el_cable_que_trae_y_no_el_rotulo() -> None:
    fuerza, duplex = ele.cable_del_concepto("IEC-10041"), ele.cable_del_concepto("IEC-10040")
    assert clase_de("contacto", "De fuerza duplex", tubos=duplex) == "contactos"
    assert clase_de("contacto", "Duplex", tubos=fuerza, en_cocina=True) == "fuerza"
    assert clase_de("apagador", "Sencillo", tubos=ele.cable_del_concepto("IEC-10010")) == "alumbrado"
    assert clase_de("apagador", "Apagador y contacto", tubos=ele.cable_del_concepto("IEC-10050")) == "contactos"
    assert clase_de("apagador", "Juego", tubos=duplex, con_contacto_aparte=True) == "alumbrado"


def test_solo_acometida_y_paneles_van_por_muros() -> None:
    assert [a for a in ele.APARATOS if ce.lleva_recorrido_por_muros(a)] == ["acometida", "paneles_solares"]


def test_cada_clase_trae_su_pastilla_y_su_cable() -> None:
    assert {c: (r.polos, r.amperes, r.calibre, r.tierra, r.limite, r.va_por) for c, r in ce.REGLAS.items()} == {
        "alumbrado": (1, 15, "14", None, 25, "techo"),
        "contactos": (1, 20, "12", "14", 10, "piso"),
        "cocina": (1, 20, "12", "14", 10, "piso"),
        "fuerza": (1, 30, "10", "14", 1, "piso"),
        "mini_split": (2, 15, None, None, 1, "techo"),
    }


# ── Límites ───────────────────────────────────────────────────────────────────────────────────────────────


def _en_fila(n: int, clase: str = "contactos", foco: bool = False) -> list[Caja]:
    return [Caja(f"{clase}{i:02}", i * 1.0, 0.0, clase, foco) for i in range(n)]


@pytest.mark.parametrize(("clase", "foco", "n", "tamanos"), [
    ("alumbrado", True, 25, [25]), ("alumbrado", True, 26, [13, 13]), ("contactos", False, 10, [10]), ("contactos", False, 11, [6, 5]),
    ("contactos", False, 21, [7, 7, 7]), ("fuerza", False, 3, [1, 1, 1]), ("mini_split", False, 2, [1, 1]),
])
def test_limites_y_tramos_parejos(clase: str, foco: bool, n: int, tamanos: list[int]) -> None:
    plan = _plan(_en_fila(n, clase, foco))
    assert [len(c.salidas) for c in plan.circuitos] == tamanos
    assert {s for c in plan.circuitos for s in c.salidas} == {c.id for c in _en_fila(n, clase, foco)}


def test_los_tramos_son_seguidos_en_el_arbol() -> None:
    plan = _plan([Caja(f"c{i:02}", 7.86 + i, 9.6, "contactos") for i in range(1, 13)])
    assert [sorted(c.salidas) for c in plan.circuitos] == [[f"c{i:02}" for i in range(1, 7)], [f"c{i:02}" for i in range(7, 13)]]
    # Cada circuito vuelve a armar su árbol desde el centro de carga.
    assert plan.cuelga["c07"] == "E" and plan.cuelga["c01"] == "E"


def test_los_apagadores_no_cuentan_para_el_limite() -> None:
    cajas = _en_fila(25, "alumbrado", True) + [Caja(f"a{i}", i * 1.0, 1.0, "alumbrado") for i in range(5)]
    assert [len(c.salidas) for c in _plan(cajas).circuitos] == [30]


def test_sin_focos_los_apagadores_entran_al_arbol() -> None:
    plan = _plan([Caja("t", 1, 1, "alumbrado"), Caja("a", 2, 1, "alumbrado")])
    assert [sorted(c.salidas) for c in plan.circuitos] == [["a", "t"]]
    assert sorted(plan.cuelga.values()) == ["E", "a"]


def test_la_cocina_va_aparte() -> None:
    plan = _plan(_en_fila(2) + _en_fila(2, "cocina"))
    assert [c.clase for c in plan.circuitos] == ["contactos", "cocina"]


# ── El árbol ──────────────────────────────────────────────────────────────────────────────────────────────


def test_el_apagador_cuelga_del_foco_de_su_cuarto() -> None:
    cajas = [Caja("lejos", 1, 0, "alumbrado", True, "sala"), Caja("otro", 5, 0, "alumbrado", True, "bano"), Caja("apa", 2, 0, "alumbrado", False, "bano")]
    assert _plan(cajas).cuelga["apa"] == "otro"


def test_sin_foco_en_su_cuarto_cuelga_del_mas_cercano() -> None:
    cajas = [Caja("a", 1, 0, "alumbrado", True, "sala"), Caja("b", 5, 0, "alumbrado", True, "bano"), Caja("apa", 2, 0, "alumbrado", False, "patio")]
    assert _plan(cajas).cuelga["apa"] == "a"


def test_los_empates_se_deciden_por_x_y_luego_y() -> None:
    cajas = [Caja("arriba", 7.86, 11.6, "contactos"), Caja("abajo", 7.86, 7.6, "contactos"), Caja("medio", 7.86, 9.6 + 0, "contactos")]
    plan = _plan(cajas[:2])
    assert plan.cuelga == {"arriba": "E", "abajo": "E"}
    assert plan.circuitos[0].salidas == ("abajo", "arriba")


def test_el_orden_de_captura_no_cambia_nada() -> None:
    base = _plan(_casa())
    barajadas = _casa()
    for semilla in range(8):
        random.Random(semilla).shuffle(barajadas)
        plan = _plan(barajadas)
        assert plan.cuelga == base.cuelga
        assert plan.circuitos == base.circuitos


def test_salida_encima_de_su_caja_no_alarga() -> None:
    plan = _plan([Caja("a", 1, 1, "contactos"), Caja("b", 1, 1, "contactos")])
    assert plan.cuelga["b"] == "a"
    assert arco((1, 1), (1, 1), 1, 1.0) == []


def test_varios_centros_de_carga_y_cada_circuito_sale_de_uno() -> None:
    origenes = (Origen("A", 0, 0), Origen("B", 20, 0))
    cajas = [Caja("c1", 1, 0, "contactos"), Caja("c2", 2, 0, "contactos"), Caja("c3", 19, 0, "contactos"), Caja("f", 18, 0, "fuerza")]
    plan = planear(cajas, origenes, escala_m_por_unidad=1.0)
    assert [(c.clase, sorted(c.salidas)) for c in plan.circuitos] == [("contactos", ["c1", "c2"]), ("contactos", ["c3"]), ("fuerza", ["f"])]
    assert plan.cuelga == {"c1": "A", "c2": "c1", "c3": "B", "f": "B"}


def test_sin_centro_de_carga_no_hay_circuitos_automaticos() -> None:
    plan = planear(_casa(), [], escala_m_por_unidad=1.0)
    assert not plan.circuitos and not plan.cuelga


# ── Los números de la casa de la muestra ──────────────────────────────────────────────────────────────────


def test_la_casa_de_la_muestra() -> None:
    cajas = _casa()
    plan = _plan(cajas)
    assert [(c.numero, c.clase, len(c.salidas)) for c in plan.circuitos] == [(1, "alumbrado", 11), (2, "contactos", 8), (3, "cocina", 2), (4, "mini_split", 1)]
    metros = [_manguera(plan, c, cajas) for c in plan.circuitos]
    assert metros == pytest.approx([26.77, 24.37, 9.95, 7.90], abs=0.02)
    assert sum(1 for padre in plan.cuelga.values() if padre == "E") == 4


def test_la_casa_de_la_muestra_solo_la_cocina_se_pasa() -> None:
    cajas = _casa()
    plan = _plan(cajas)
    ducto = {"cen": 5.0, "apa": 4.0, "con": 4.0, "coc": 4.0, "ms": 12.5}
    de_mas = []
    for c in plan.circuitos:
        medido = _manguera(plan, c, cajas)
        traen = sum(ducto[s.rstrip("0123456789")] for s in c.salidas)
        de_mas.append(max(0.0, medido - traen))
    assert de_mas == pytest.approx([0, 0, 1.95, 0], abs=0.02)
    contactos, cocina, alumbrado = (_manguera(plan, plan.circuitos[i], cajas) for i in (1, 2, 0))
    assert 2 * (contactos + cocina) == pytest.approx(68.64, abs=0.04)
    assert 2 * alumbrado == pytest.approx(53.54, abs=0.04)
    assert contactos + cocina == pytest.approx(34.32, abs=0.02)


# ── Los números ───────────────────────────────────────────────────────────────────────────────────────────


def test_el_numero_no_salta_al_agregar() -> None:
    cajas = _casa()
    antes = _guardar(_plan(cajas))
    # Aparece un circuito de fuerza: toma el número libre y los demás conservan el suyo.
    plan = _plan([*cajas, Caja("fza", 1, 10, "fuerza")], antes)
    assert {c.clase: c.numero for c in plan.circuitos} == {"alumbrado": 1, "contactos": 2, "cocina": 3, "mini_split": 4, "fuerza": 5}
    assert {c.id for c in plan.circuitos if c.id} == {c.id for c in antes}


def test_al_partirse_un_circuito_el_parecido_conserva_el_numero() -> None:
    antes = _guardar(_plan(_en_fila(10)))
    plan = _plan(_en_fila(11), antes)
    assert sorted(c.numero for c in plan.circuitos) == [1, 2]
    assert plan.circuitos[0].id == "id1"


def test_los_numeros_de_otras_hojas_no_se_repiten() -> None:
    plan = _plan(_casa(), ocupados=(1, 2, 4))
    assert [c.numero for c in plan.circuitos] == [3, 5, 6, 7]


def test_el_que_se_queda_sin_salidas_sobra() -> None:
    antes = _guardar(_plan(_casa()))
    plan = _plan([c for c in _casa() if c.clase != "cocina"], antes)
    assert plan.sobran == ("id3",)


# ── Lo hecho a mano ───────────────────────────────────────────────────────────────────────────────────────


def _a_mano(guardados: tuple[Circuito, ...], *clases: str) -> tuple[Circuito, ...]:
    return tuple(replace(c, a_mano=c.a_mano or c.clase in clases) for c in guardados)


def test_a_mano_conserva_salidas_y_valores() -> None:
    antes = _a_mano(_guardar(_plan(_en_fila(12))), "contactos")
    cambiado = (replace(antes[0], amperes=30, calibre="10", salidas=(*antes[0].salidas, antes[1].salidas[0])), replace(antes[1], salidas=antes[1].salidas[1:]))
    plan = _plan(_en_fila(12), cambiado)
    assert [(c.numero, c.amperes, c.calibre, set(c.salidas)) for c in plan.circuitos] == [(c.numero, c.amperes, c.calibre, set(c.salidas)) for c in cambiado]


def test_a_mano_la_salida_nueva_entra_al_que_tiene_lugar() -> None:
    cajas = _en_fila(12)
    antes = _a_mano(_guardar(_plan(cajas)), "contactos")
    plan = _plan([*cajas, Caja("nueva", -1, 0, "contactos")], antes)
    assert len(plan.circuitos) == 2
    assert plan.de_la_salida("nueva") is not None and len(plan.circuitos) == 2


def test_a_mano_sin_lugar_abre_uno_nuevo_que_no_es_a_mano() -> None:
    cajas = _en_fila(10)
    antes = _a_mano(_guardar(_plan(cajas)), "contactos")
    plan = _plan([*cajas, Caja("nueva", 20, 0, "contactos")], antes)
    assert [(c.numero, c.a_mano, len(c.salidas)) for c in plan.circuitos] == [(1, True, 10), (2, False, 1)]
    # El nuevo sigue el modo a mano de su clase: recibe a la siguiente en vez de volver a repartirse.
    otra = _plan([*cajas, Caja("nueva", 20, 0, "contactos"), Caja("mas", 21, 0, "contactos")], _guardar(plan))
    assert [len(c.salidas) for c in otra.circuitos] == [10, 2]


def test_a_mano_la_borrada_solo_sale_y_el_vacio_se_queda() -> None:
    antes = _a_mano(_guardar(_plan(_en_fila(1))), "contactos")
    plan = _plan([], antes)
    assert [(c.a_mano, c.salidas) for c in plan.circuitos] == [(True, ())]
    assert not plan.sobran


def test_volver_a_armar_olvida_lo_hecho_a_mano() -> None:
    antes = _a_mano(_guardar(_plan(_en_fila(12))), "contactos")
    cambiado = (replace(antes[0], amperes=30, numero=9), antes[1])
    plan = _plan(_en_fila(12), cambiado, de_nuevo=True)
    assert [(c.numero, c.amperes, c.a_mano, c.id) for c in plan.circuitos] == [(1, 20, False, None), (2, 20, False, None)]
    assert set(plan.sobran) == {c.id for c in cambiado}


def test_el_mini_split_no_se_queda_en_un_circuito_ajeno() -> None:
    antes = _a_mano(_guardar(_plan(_en_fila(2))), "contactos")
    ahora = [Caja("contactos00", 0, 0, "mini_split"), _en_fila(2)[1]]
    plan = _plan(ahora, antes)
    assert [(c.clase, c.salidas) for c in plan.circuitos] == [("contactos", ("contactos01",)), ("mini_split", ("contactos00",))]


def test_sin_centro_de_carga_lo_hecho_a_mano_se_queda() -> None:
    antes = _a_mano(_guardar(_plan(_casa())), "contactos")
    plan = planear(_casa(), [], antes, escala_m_por_unidad=1.0)
    assert [(c.clase, len(c.salidas)) for c in plan.circuitos] == [("contactos", 8)]
    assert not plan.cuelga


# ── El arco ───────────────────────────────────────────────────────────────────────────────────────────────


def test_el_arco_mide_como_la_formula_y_trae_13_puntos() -> None:
    a, b, c = (0.0, 0.0), (3.0, 4.0), 5.0
    r = (c * c / 4 + (0.1 * c) ** 2) / (2 * 0.1 * c)
    largo = 2 * r * math.asin(c / (2 * r))
    assert ce.largo_del_arco(a, b, 1.0) == pytest.approx(largo)
    assert largo / c == pytest.approx(1.0265, abs=0.001)
    for lado in (1, -1):
        linea = arco(a, b, lado, 1.0)
        assert len(linea) == 13 and linea[0] == a and linea[-1] == b
        assert longitud(linea) == pytest.approx(largo, rel=5e-4)
        # La flecha es el 10 % de la cuerda.
        assert max(abs(4 * x - 3 * y) / 5 for x, y in linea) == pytest.approx(0.5)
    assert arco(a, b, 1, 1.0)[6] != arco(a, b, -1, 1.0)[6]


def test_de_cerca_va_derecho() -> None:
    assert arco((0, 0), (0.59, 0), 1, 1.0) == [(0, 0), (0.59, 0)]
    assert len(arco((0, 0), (0.60, 0), 1, 1.0)) == 13
    # La escala manda; sin escala no hay metros y siempre es arco.
    assert len(arco((0, 0), (59, 0), 1, 0.01)) == 2
    assert len(arco((0, 0), (0.1, 0), 1, None)) == 13
    assert all(math.dist(p, q) > 0 for p, q in pairwise(arco((0, 0), (0.1, 0), 1, None)))


def test_el_lado_que_no_se_sale_de_la_losa() -> None:
    losa = [(0, 0), (10, 0), (10, 10), (0, 10)]
    for a, b in (((1, 0), (9, 0)), ((9, 0), (1, 0))):
        linea = elegir_lado(a, b, escala_m_por_unidad=1.0, losas=[losa])
        assert ce.puntos_fuera(linea, [losa], 1.0) == 0 and linea[6][1] > 0


def test_el_lado_que_no_pasa_junto_a_otra_salida_ni_cruza() -> None:
    a, b = (0.0, 0.0), (10.0, 0.0)
    primero = arco(a, b, 1, 1.0)
    assert elegir_lado(a, b, escala_m_por_unidad=1.0) == primero
    assert elegir_lado(a, b, escala_m_por_unidad=1.0, salidas=[primero[6]]) == arco(a, b, -1, 1.0)
    y = primero[6][1]
    assert elegir_lado(a, b, escala_m_por_unidad=1.0, puestos=[[(5.0, y / 2), (5.0, y * 2)]]) == arco(a, b, -1, 1.0)


# ── El exceso ─────────────────────────────────────────────────────────────────────────────────────────────


def test_lo_que_a_una_le_sobra_lo_aprovechan_las_demas() -> None:
    assert repartir_exceso([(10, 4), (1, 4)]) == pytest.approx([3, 0])
    assert repartir_exceso([(10, 4), (8, 4), (1, 4)]) == pytest.approx([4.2, 2.8, 0])
    assert repartir_exceso([(1, 4), (2, 4)]) == [0, 0]
    assert repartir_exceso([]) == []


def test_propiedad_del_reparto() -> None:
    azar = random.Random(7)
    for _ in range(500):
        renglones = [(azar.uniform(0, 30), azar.uniform(0, 20)) for _ in range(azar.randint(1, 12))]
        partes = repartir_exceso(renglones)
        assert sum(partes) == pytest.approx(max(0.0, sum(m for m, _ in renglones) - sum(t for _, t in renglones)))
        for parte, (medido, trae) in zip(partes, renglones, strict=True):
            assert 0 <= parte <= max(0.0, medido - trae) + 1e-9


# ── El exceso por circuito y la tierra, en el cálculo del recorrido ───────────────────────────────────────


def _cable(salida: str, largo: float, trae: float = 0.0, **campos: object) -> EntradaDeRecorrido:
    tubo = ({"material": "cable", "diametro": "12", "metros": trae},) if trae else ()
    return EntradaDeRecorrido(
        elemento_clave="REC-CAB", largo_m=largo, calibre="12", conectadas=(Conectada(salida_id=salida, aparato="contacto", tubo=tubo),), **campos  # type: ignore[arg-type]
    )


def test_la_tierra_es_un_segundo_concepto_de_un_conductor() -> None:
    r = calcular_recorrido(_cable("a", 5.0, trae=4.0, tierra="14"))
    assert [(c["concepto"]["clave"], c["cantidad"]) for c in r["conceptos"]] == [("EJ-896", 6.0), ("EJ-895", 5.0)]
    assert (r["medido_m"], r["resta_m"], r["exceso_m"]) == (15.0, 4.0, 11.0)


def test_la_tierra_del_mismo_calibre_se_suma_en_un_solo_concepto() -> None:
    r = calcular_recorrido(_cable("a", 5.0, tierra="12"))
    assert [(c["concepto"]["clave"], c["cantidad"]) for c in r["conceptos"]] == [("EJ-896", 15.0)]


def test_lo_que_a_una_salida_le_sobra_lo_aprovecha_su_circuito_y_la_cuenta_cuadra() -> None:
    entradas = [_cable("a", 2.0, trae=10.0, circuito="C2"), _cable("b", 8.0, trae=2.0, circuito="C2"), _cable("c", 8.0, trae=2.0, circuito="C3")]
    a, b, c = (calcular_recorrido(i) for i in repartir_por_circuito(entradas))
    # En C2: medido 4 + 16, traen 12: el circuito paga 8 (y no los 14 que pagaría b por su cuenta).
    assert a["exceso_m"] + b["exceso_m"] == pytest.approx(8.0)
    assert c["exceso_m"] == pytest.approx(14.0)
    assert b["restas"][-1]["aparato"] == "Le sobra al circuito C2" and b["restas"][-1]["tubo_m"] == pytest.approx(6.0)
    assert b["medido_m"] - b["resta_m"] == pytest.approx(b["exceso_m"])
    assert not a["advertencias"]
