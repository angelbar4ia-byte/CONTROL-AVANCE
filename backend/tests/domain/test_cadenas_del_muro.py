"""Las cadenas del muro de tabique (D-659 §15, fase 1.3): la intermedia CE1 a 2.30 m y la CE2 sobre los vanos de más de 2.00 m, hasta los castillos."""

from __future__ import annotations

from decimal import Decimal

from obractrl.domain.cuantificacion.cadenas_del_muro import (
    ALTURA_DE_LA_CADENA_INTERMEDIA_M,
    ApoyoDeMuro,
    VanoDeMuro,
    tramos_sobre_vano,
    vanos_de_muro,
)
from obractrl.domain.cuantificacion.colocacion_de_plantilla import colocar_plantilla

D = Decimal


def _k(centro: str, ancho: str = "0.15") -> ApoyoDeMuro:
    return ApoyoDeMuro(D(centro), D(ancho))


def _vano(ancho: str, posicion: str | None, clave: str = "P-1", piezas: int = 1) -> VanoDeMuro:
    return VanoDeMuro(D(ancho), D(posicion) if posicion is not None else None, piezas, clave)


# --- Los tramos de CE2 --------------------------------------------------------------------------------------------------------


def test_un_vano_de_hasta_2_m_lo_cubre_la_ce1_y_no_lleva_ce2() -> None:
    r = tramos_sobre_vano(largo_m=D("10"), vanos=[_vano("2.00", "5"), _vano("0.90", "2")], apoyos=[_k("0.075"), _k("9.925")])
    assert (r.tramos, r.metros) == ((), D(0))


def test_un_vano_de_mas_de_2_m_lleva_ce2_hasta_los_castillos_que_lo_apoyan() -> None:
    # Vano de 2.40 m centrado en 5.00 (de 3.80 a 6.20) con un castillo pegado a cada lado (centros 3.725 y 6.275, de 0.15 m): la CE2 va de cara exterior a cara
    # exterior, abrazando los dos castillos completos (de 3.65 a 6.35).
    r = tramos_sobre_vano(largo_m=D("10"), vanos=[_vano("2.40", "5")], apoyos=[_k("0.075"), _k("3.725"), _k("6.275"), _k("9.925")])
    assert [(t.desde_m, t.hasta_m) for t in r.tramos] == [(D("3.650"), D("6.350"))]
    assert r.metros == D("2.700")
    assert r.avisos == []


def test_sin_castillo_junto_al_vano_la_ce2_llega_hasta_el_siguiente_castillo_detectado() -> None:
    # El castillo de la izquierda está lejos (en 1.0): la CE2 se extiende hasta él. A la derecha hay uno pegado.
    r = tramos_sobre_vano(largo_m=D("10"), vanos=[_vano("2.40", "5")], apoyos=[_k("1.0"), _k("6.275")])
    assert [(t.desde_m, t.hasta_m) for t in r.tramos] == [(D("0.925"), D("6.350"))]
    assert r.metros == D("5.425")


def test_sin_ningun_castillo_de_un_lado_llega_al_extremo_del_muro_y_avisa() -> None:
    r = tramos_sobre_vano(largo_m=D("10"), vanos=[_vano("2.40", "5", "V-1")], apoyos=[_k("6.275")])
    assert [(t.desde_m, t.hasta_m) for t in r.tramos] == [(D(0), D("6.350"))]
    assert any("izquierda" in a and "V-1" in a for a in r.avisos)
    r2 = tramos_sobre_vano(largo_m=D("10"), vanos=[_vano("2.40", "5", "V-1")], apoyos=[])
    assert (r2.tramos[0].desde_m, r2.tramos[0].hasta_m, r2.metros) == (D(0), D(10), D(10))
    assert len(r2.avisos) == 2


def test_dos_vanos_que_comparten_castillo_son_un_solo_tramo() -> None:
    # Vanos en 3 y 7 (2.20 m cada uno) con un castillo entre ellos, en 5.0: los dos tramos se tocan y se juntan.
    r = tramos_sobre_vano(largo_m=D("10"), vanos=[_vano("2.20", "3", "A"), _vano("2.20", "7", "B")], apoyos=[_k("0.075"), _k("5.0"), _k("9.925")])
    assert len(r.tramos) == 1
    assert (r.tramos[0].desde_m, r.tramos[0].hasta_m) == (D(0), D("10"))  # de la cara exterior del primer castillo a la del último, recortada al muro
    assert r.tramos[0].vanos == ("A", "B")


def test_un_vano_sin_posicion_o_con_varias_piezas_cuenta_su_ancho_y_avisa() -> None:
    r = tramos_sobre_vano(largo_m=D("10"), vanos=[_vano("2.50", None, "V-1"), _vano("2.10", "5", "V-2", piezas=2)], apoyos=[])
    assert r.tramos == ()
    assert r.metros_sin_posicion == D("2.50") + D("4.20")
    assert r.metros == D("6.70")
    assert len(r.avisos) == 2


def test_la_ce2_nunca_pasa_del_largo_del_muro() -> None:
    r = tramos_sobre_vano(largo_m=D("3"), vanos=[_vano("2.50", None), _vano("2.50", None, "V-2")], apoyos=[])
    assert r.metros == D("3")


def test_los_castillos_son_apoyos_y_no_aberturas() -> None:
    aberturas, apoyos = vanos_de_muro(
        [
            {"tipo": "puerta", "ancho_m": D("2.4"), "posicion_m": D("5"), "piezas": 1, "clave": "P-1"},
            {"tipo": "castillo", "ancho_m": D("0.15"), "posicion_m": D("3.7"), "piezas": 1, "clave": "K-01"},
            {"tipo": "castillo", "ancho_m": D("0.15"), "posicion_m": None, "piezas": 1, "clave": "K-02"},
        ]
    )
    assert [(v.clave, v.ancho_m) for v in aberturas] == [("P-1", D("2.4"))] and apoyos == [ApoyoDeMuro(D("3.7"), D("0.15"))]


# --- Lo que cuenta cada cadena del muro ----------------------------------------------------------------------------------------


def _plantilla(*, con_ce2: bool = True) -> list[dict[str, object]]:
    elementos: list[dict[str, object]] = [
        {"uid": "K-1", "ref": "K-1", "clase": "castillo", "modo": "estimado", "regla": "separacion", "sep_m": "2.5", "z_m": "0"},
        {"uid": "CE-1", "ref": "CE-1", "clase": "cadena", "posicion": "intermedia", "z_m": "0"},
    ]
    if con_ce2:
        elementos.append({"uid": "CE-2", "ref": "CE-2", "clase": "cadena", "posicion": "sobre_vano", "z_m": "0"})
    return elementos


def _metros(c, ref: str) -> D:
    return next(i.metros for i in c.instancias if i.ref == ref)


def test_entre_la_ce1_y_la_ce2_suman_el_largo_del_muro_y_la_intermedia_va_a_230() -> None:
    # Muro de 10 m con 5 castillos estimados (centros en 0.075, 2.538, 5.000, 7.463 y 9.925) y un vano de 2.40 m centrado en 3.75 (de 2.55 a 4.95).
    c = colocar_plantilla(
        _plantilla(), largo_m=D("10"), altura_m=D("2.6"), anchos_m={"K-1": D("0.15")},
        vanos=[_vano("2.40", "3.75")], apoyos=[],
    )
    assert _metros(c, "CE-1") + _metros(c, "CE-2") == D("10")
    assert _metros(c, "CE-2") == D("5.075") - D("2.463")  # de cara exterior a cara exterior: del castillo de 2.538 (a su izquierda) al de 5.000 (a su derecha)
    assert {i.ref: i.z_m for i in c.instancias if i.clase == "cadena"} == {"CE-1": ALTURA_DE_LA_CADENA_INTERMEDIA_M, "CE-2": ALTURA_DE_LA_CADENA_INTERMEDIA_M}
    ce2 = next(i for i in c.instancias if i.ref == "CE-2")
    assert ce2.tramos_m == ((D("2.463"), D("5.075")),)


def test_sin_vanos_de_mas_de_2_m_la_ce1_cuenta_todo_y_la_ce2_cero() -> None:
    c = colocar_plantilla(_plantilla(), largo_m=D("10"), altura_m=D("2.6"), anchos_m={"K-1": D("0.15")}, vanos=[_vano("0.9", "3")], apoyos=[])
    assert (_metros(c, "CE-1"), _metros(c, "CE-2")) == (D(10), D(0))


def test_la_altura_de_la_cadena_es_editable() -> None:
    elementos = _plantilla()
    elementos[1]["z_m"] = "2.10"
    c = colocar_plantilla(elementos, largo_m=D("10"), altura_m=D("2.6"), anchos_m={"K-1": D("0.15")}, vanos=[], apoyos=[])
    assert next(i.z_m for i in c.instancias if i.ref == "CE-1") == D("2.10")
    # La CE2 sigue a la altura de la intermedia.
    assert next(i.z_m for i in c.instancias if i.ref == "CE-2") == D("2.10")


def test_una_plantilla_sin_ce2_avisa_cuando_hay_un_vano_de_mas_de_2_m_y_la_ce1_cuenta_todo() -> None:
    c = colocar_plantilla(_plantilla(con_ce2=False), largo_m=D("10"), altura_m=D("2.6"), anchos_m={"K-1": D("0.15")}, vanos=[_vano("2.5", "5")], apoyos=[])
    assert _metros(c, "CE-1") == D(10)
    assert any("cadena sobre vano" in a for a in c.avisos)


def test_un_muro_mas_bajo_que_la_cadena_avisa() -> None:
    c = colocar_plantilla(_plantilla(), largo_m=D("10"), altura_m=D("2.0"), anchos_m={"K-1": D("0.15")}, vanos=[], apoyos=[])
    assert any("queda por encima del muro" in a for a in c.avisos)


def test_sin_vanos_dados_las_cadenas_cuentan_el_largo_como_siempre() -> None:
    c = colocar_plantilla(_plantilla(), largo_m=D("10"), altura_m=D("2.6"), anchos_m={"K-1": D("0.15")})
    assert (_metros(c, "CE-1"), _metros(c, "CE-2")) == (D(10), D(10))


def test_las_cadenas_de_la_barda_cuentan_el_largo_completo() -> None:
    barda = [
        {"uid": "CD-1", "ref": "CD-1", "clase": "cadena", "posicion": "desplante", "z_m": "0"},
        {"uid": "CEA-1", "ref": "CEA-1", "clase": "cadena", "posicion": "cerramiento", "z_m": "0"},
    ]
    c = colocar_plantilla(barda, largo_m=D("12"), altura_m=D("2.6"), anchos_m={}, vanos=[_vano("3.0", "6")], apoyos=[])
    assert (_metros(c, "CD-1"), _metros(c, "CEA-1")) == (D(12), D(12))
