"""Ventanas, domos y canceles (fase 2.6): tipos y medidas de partida, alto del cancel de acceso, cancel de baño solo en un baño, geometría del domo, juego inicial de conceptos a
proponer y los aportes de una pieza (su pieza al concepto y sus m² a la matriz de subcontrato)."""

from __future__ import annotations

import math
from decimal import Decimal
from uuid import uuid4

import pytest

from obractrl.domain.cuantificacion.aportes import (
    FuenteDeAporte,
    aportes_de_pieza,
    repartir_aportes,
)
from obractrl.domain.cuantificacion.cadenas_del_muro import (
    ALTURA_DE_LA_CADENA_INTERMEDIA_M,
)
from obractrl.domain.cuantificacion.carpinteria import (
    TIPOS_DE_PIEZA,
    ErrorDeCarpinteria,
    alto_de_cancel_de_acceso,
    area_de_pieza_m2,
    cadena_intermedia_z_m,
    es_unidad_de_m2,
    esquinas_del_domo,
    juego_inicial,
    longitud_de_linea_m,
    propuesta_de_pieza,
    propuesta_de_subcontrato,
    validar_cancel_de_bano,
    validar_domo,
    validar_uso_de_losa,
    versiones_de_partida,
    wkt_del_rectangulo,
)
from obractrl.domain.cuantificacion.conceptos_nuevos import (
    normalizar_clave_provisional,
    validar_propuesta,
)

D = Decimal


# ── Tipos y medidas de partida ───────────────────────────────────────────────────────────────────────


def test_los_cinco_tipos_y_cuales_son_vanos_de_muro() -> None:
    assert set(TIPOS_DE_PIEZA) == {"ventana", "ventanal", "cancel_acceso", "cancel_bano", "domo"}
    assert {t for t, p in TIPOS_DE_PIEZA.items() if p.es_vano} == {"ventana", "ventanal", "cancel_acceso"}
    assert {t for t, p in TIPOS_DE_PIEZA.items() if p.con_antepecho} == {"ventana", "ventanal"}


def test_los_tipos_de_partida_traen_claves_unicas_con_su_prefijo_y_medidas_validas() -> None:
    claves = [v.clave for v in versiones_de_partida()]
    assert len(claves) == len(set(claves))
    for v in versiones_de_partida():
        assert v.clave.startswith(TIPOS_DE_PIEZA[v.tipo].prefijo + "-")
        assert D(v.ancho_m) > 0 and D(v.alto_m) > 0
        assert (D(v.antepecho_m) > 0) == TIPOS_DE_PIEZA[v.tipo].con_antepecho
    # El cancel de acceso sale de piso a cadena: el alto de partida es el de la cadena intermedia.
    assert {D(v.alto_m) for v in versiones_de_partida() if v.tipo == "cancel_acceso"} == {ALTURA_DE_LA_CADENA_INTERMEDIA_M}


# ── Alto del cancel de acceso ────────────────────────────────────────────────────────────────────────


def test_el_alto_por_defecto_del_cancel_de_acceso_es_la_cadena_intermedia_y_sigue_su_altura_editable() -> None:
    assert alto_de_cancel_de_acceso() == D("2.30")
    assert alto_de_cancel_de_acceso(D("2.5")) == D("2.500")
    assert alto_de_cancel_de_acceso(D("0")) == D("2.30")


def test_la_cadena_intermedia_se_lee_de_la_plantilla_del_muro() -> None:
    elementos = [
        {"clase": "castillo", "z_m": "0"},
        {"clase": "cadena", "posicion": "sobre_vano", "z_m": "2.1"},
        {"clase": "cadena", "posicion": "intermedia", "z_m": "2.45"},
    ]
    assert cadena_intermedia_z_m(elementos) == D("2.45")
    assert cadena_intermedia_z_m([{"clase": "cadena", "posicion": "intermedia", "z_m": "0"}]) is None
    assert cadena_intermedia_z_m(None) is None
    assert cadena_intermedia_z_m([]) is None


# ── Cancel de baño ───────────────────────────────────────────────────────────────────────────────────


def test_un_cancel_de_bano_solo_va_en_un_espacio_de_tipo_bano() -> None:
    validar_cancel_de_bano(tipo_de_espacio="bano", ancho_m=D("0.8"), alto_m=D("1.9"))
    for tipo in ("recamara", "cocina", "otro", None):
        with pytest.raises(ErrorDeCarpinteria, match="tipo baño"):
            validar_cancel_de_bano(tipo_de_espacio=tipo, ancho_m=D("0.8"), alto_m=D("1.9"))


def test_el_ancho_del_cancel_de_bano_es_el_de_su_linea_y_debe_tener_largo_y_ser_razonable() -> None:
    with pytest.raises(ErrorDeCarpinteria, match="línea con largo"):
        validar_cancel_de_bano(tipo_de_espacio="bano", ancho_m=D(0), alto_m=D("1.9"))
    with pytest.raises(ErrorDeCarpinteria, match="de regadera"):
        validar_cancel_de_bano(tipo_de_espacio="bano", ancho_m=D("3.01"), alto_m=D("1.9"))
    with pytest.raises(ErrorDeCarpinteria, match="alto"):
        validar_cancel_de_bano(tipo_de_espacio="bano", ancho_m=D("0.8"), alto_m=D(0))
    assert longitud_de_linea_m((0, 0), (3, 4), D("0.2")) == D("1.000")  # 5 unidades de plano a 0.2 m cada una


# ── Domo ─────────────────────────────────────────────────────────────────────────────────────────────


def test_el_domo_va_sobre_una_losa_de_entrepiso_o_de_azotea_y_no_sobre_un_vacio_ni_la_cimentacion() -> None:
    validar_uso_de_losa("azotea")
    validar_uso_de_losa("entrepiso")
    with pytest.raises(ErrorDeCarpinteria, match="vacío"):
        validar_uso_de_losa("azotea", sin_losa=True)
    with pytest.raises(ErrorDeCarpinteria, match="entrepiso o de la azotea"):
        validar_uso_de_losa("cimentacion")


def test_el_domo_pide_escala_y_medidas_validas() -> None:
    validar_domo(ancho_m=D("0.9"), largo_m=D("0.9"), escala_m_por_unidad=D(1))
    with pytest.raises(ErrorDeCarpinteria, match="escala"):
        validar_domo(ancho_m=D("0.9"), largo_m=D("0.9"), escala_m_por_unidad=None)
    with pytest.raises(ErrorDeCarpinteria, match="mayores que cero"):
        validar_domo(ancho_m=D(0), largo_m=D("0.9"), escala_m_por_unidad=D(1))
    with pytest.raises(ErrorDeCarpinteria, match="a lo más"):
        validar_domo(ancho_m=D("0.9"), largo_m=D("7"), escala_m_por_unidad=D(1))


def test_las_esquinas_del_domo_son_un_rectangulo_de_ancho_por_largo_en_metros_centrado_y_girado() -> None:
    e = esquinas_del_domo((10, 20), D("2"), D("1"), D(1))
    assert e == [(9.0, 19.5), (11.0, 19.5), (11.0, 20.5), (9.0, 20.5)]
    # Con escala de 0.5 m por unidad de plano, el mismo domo ocupa el doble de unidades.
    e2 = esquinas_del_domo((0, 0), D("2"), D("1"), D("0.5"))
    assert e2[0] == (-2.0, -1.0) and e2[2] == (2.0, 1.0)
    # Girado 90°: el ancho queda a lo largo del eje y.
    g = esquinas_del_domo((0, 0), D("2"), D("1"), D(1), D(90))
    assert all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(g[0], (0.5, -1.0), strict=True))
    wkt = wkt_del_rectangulo(e)
    assert wkt.startswith("POLYGON((") and wkt.count(",") == 4  # cinco puntos: el primero se repite al cerrar


# ── Áreas y unidades ─────────────────────────────────────────────────────────────────────────────────


def test_los_m2_de_la_pieza_son_ancho_por_alto_por_piezas() -> None:
    assert area_de_pieza_m2(D("1.2"), D("1.2")) == D("1.440000")
    assert area_de_pieza_m2(D("1.5"), D("1.2"), 3) == D("5.400000")
    assert area_de_pieza_m2(D("0.333"), D("0.333"), 1) == D("0.110889")


@pytest.mark.parametrize("u,esperado", [("m²", True), ("m2", True), ("M2", True), (" m² ", True), ("pza", False), ("ml", False), (None, False)])
def test_solo_una_unidad_de_superficie_cuenta_en_la_matriz_de_subcontrato(u: str | None, esperado: bool) -> None:
    assert es_unidad_de_m2(u) is esperado


# ── Juego inicial de conceptos a proponer ────────────────────────────────────────────────────────────


def _v(tipo: str, clave: str, ancho: str, alto: str, antepecho: str = "0", **extra: object) -> dict[str, object]:
    return {"tipo": tipo, "clave": clave, "ancho_m": D(ancho), "alto_m": D(alto), "antepecho_m": D(antepecho), "concepto_id": None, "propuesta_clave": None,
            "concepto_subcontrato_id": None, "propuesta_subcontrato_clave": None, **extra}


def test_la_propuesta_de_pieza_lleva_clave_provisional_medidas_y_unidad_pza_y_es_valida_para_el_flujo_unico() -> None:
    p = propuesta_de_pieza(_v("ventana", "V-01", "1.2", "1.2", "0.9"))
    assert p["clave_provisional"] == "NUEVO-V-01" and p["unidad"] == "pza" and p["prefijo"] == "CAN"
    assert "1.20 × 1.20 m" in p["descripcion"] and "antepecho 0.90" in p["descripcion"]
    d = propuesta_de_pieza(_v("domo", "D-02", "1.2", "1.2"))
    assert d["clave_provisional"] == "NUEVO-D-02" and "antepecho" not in d["descripcion"] and d["elemento_clave"] == "DOMO D-02"
    assert propuesta_de_pieza(_v("cancel_bano", "CB-01", "0.8", "1.9"))["elemento_clave"] == "CANCEL BANO CB-01"
    for propuesta in (p, d, propuesta_de_subcontrato("ventana")):
        normalizar_clave_provisional(propuesta["clave_provisional"])
        validar_propuesta(
            {"clase": "concepto_nuevo", "concepto_clave": propuesta["clave_provisional"], "elemento_clave": propuesta["elemento_clave"],
             "detalle": {"descripcion": propuesta["descripcion"], "unidad": propuesta["unidad"]}}
        )


def test_la_matriz_de_subcontrato_es_por_m2_y_una_por_tipo_de_pieza() -> None:
    s = {t: propuesta_de_subcontrato(t) for t in TIPOS_DE_PIEZA}
    assert all(p["unidad"] == "m²" and p["prefijo"] == "CAN" for p in s.values())
    assert len({p["clave_provisional"] for p in s.values()}) == 5


def test_el_juego_inicial_propone_una_pieza_por_tipo_y_medida_y_una_matriz_por_tipo_de_pieza_y_es_idempotente() -> None:
    versiones = [
        _v("puerta", "P-01", "0.9", "2.1"),  # no se propone: las puertas ya traen concepto en el catálogo
        _v("ventana", "V-01", "1.2", "1.2", "0.9"),
        _v("ventana", "V-02", "1.5", "1.2", "1"),
        _v("ventanal", "VT-01", "2.4", "1.5", "0.9"),
        _v("domo", "D-01", "0.9", "0.9"),
    ]
    piezas, subcontratos = juego_inicial(versiones)
    assert [p["clave_provisional"] for p in piezas] == ["NUEVO-D-01", "NUEVO-V-01", "NUEVO-V-02", "NUEVO-VT-01"]
    assert sorted(s["clave_provisional"] for s in subcontratos) == ["NUEVO-SUB-DOMO", "NUEVO-SUB-VENTANA", "NUEVO-SUB-VENTANAL"]
    # Lo que ya trae concepto o propuesta no se repite; una matriz ya propuesta por un tipo cubre a los demás de su tipo de pieza.
    versiones[1] = _v("ventana", "V-01", "1.2", "1.2", "0.9", propuesta_clave="NUEVO-V-01", propuesta_subcontrato_clave="NUEVO-SUB-VENTANA")
    versiones[2] = _v("ventana", "V-02", "1.5", "1.2", "1", concepto_id=uuid4())
    piezas, subcontratos = juego_inicial(versiones)
    assert [p["clave_provisional"] for p in piezas] == ["NUEVO-D-01", "NUEVO-VT-01"]
    # V-02 tiene concepto pero no matriz: la matriz de ventanas se propone por él (el tipo de pieza aún no la tiene).
    assert sorted(s["clave_provisional"] for s in subcontratos) == ["NUEVO-SUB-DOMO", "NUEVO-SUB-VENTANA", "NUEVO-SUB-VENTANAL"]


# ── Aportes: la pieza al concepto y los m² a la matriz de subcontrato ────────────────────────────────


def test_una_pieza_aporta_sus_piezas_al_concepto_y_sus_m2_a_la_matriz_de_subcontrato_desde_el_mismo_origen() -> None:
    origen, concepto, matriz, partida, espacio, nivel = (uuid4() for _ in range(6))
    a = aportes_de_pieza(
        fuente=FuenteDeAporte.VANO, origen_id=origen, nombre="El vano V-01", concepto_id=concepto, concepto_clave="CAN-00001", piezas=2, subcontrato_id=matriz,
        subcontrato_clave="CAN-00002", m2=area_de_pieza_m2(D("1.2"), D("1.2"), 2), partida_id=partida, partida_de_subcontrato_id=partida, espacio_id=espacio, nivel_id=nivel,
    )
    assert [(x.concepto_id, x.cantidad, x.unidad) for x in a] == [(concepto, D(2), "pza"), (matriz, D("2.880000"), "m²")]
    assert {x.origen_id for x in a} == {origen} and {x.partida_id for x in a} == {partida}
    # Las dos van por el reparto de siempre: a la partida de su espacio, cada una en su concepto y su unidad.
    r = repartir_aportes(a, {partida})
    assert r.por_partida[partida] == {concepto: (D(2), "pza"), matriz: (D("2.880000"), "m²")}


def test_una_pieza_sin_concepto_o_sin_matriz_aporta_solo_el_lado_que_tiene() -> None:
    origen, matriz = uuid4(), uuid4()
    solo_m2 = aportes_de_pieza(
        fuente=FuenteDeAporte.DOMO, origen_id=origen, nombre="El domo D-01", concepto_id=None, concepto_clave=None, piezas=1, subcontrato_id=matriz, subcontrato_clave=None, m2=D("0.81")
    )
    assert [(x.concepto_id, x.unidad) for x in solo_m2] == [(matriz, "m²")]
    assert aportes_de_pieza(
        fuente=FuenteDeAporte.DOMO, origen_id=origen, nombre="El domo D-01", concepto_id=None, concepto_clave=None, piezas=1, subcontrato_id=None, subcontrato_clave=None, m2=D("0.81")
    ) == []
