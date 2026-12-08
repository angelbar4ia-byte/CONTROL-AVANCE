"""Los vanos sobre un tramo de la red (fase 2.3): dónde caben, cómo se teclea su posición, de dónde sale su concepto por pieza y cuándo llevan jambas."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from obractrl.domain.cuantificacion.aportes import FuenteDeAporte, aporte_de_vano
from obractrl.domain.cuantificacion.vanos_en_tramo import (
    ANCHO_DE_VANO_PARA_CE2_M,
    ErrorDeVano,
    ObstaculoCastillo,
    ObstaculoVano,
    concepto_del_vano,
    distancias_ocupadas,
    lleva_jambas,
    posicion_a_la_mitad,
    posicion_desde_nodo,
    unidad_de_pieza,
    validar_vano,
    vano_ajustado_al_tramo,
)

D = Decimal
LARGO = D("10")


def _valida(centro: str, ancho: str = "0.9", **kw):  # type: ignore[no-untyped-def]
    validar_vano(largo_m=kw.pop("largo_m", LARGO), centro_m=D(centro), ancho_m=D(ancho), **kw)


# ── Dónde cabe ─────────────────────────────────────────────────────────────────────────────────────


def test_un_vano_dentro_del_tramo_y_sin_estorbos_cabe() -> None:
    _valida("5")
    _valida("0.45")  # pegado al nodo inicial, sin recorte ni castillo
    _valida("9.55")


def test_un_vano_que_se_sale_del_tramo_se_rechaza_con_los_numeros() -> None:
    with pytest.raises(ErrorDeVano, match="se sale del tramo"):
        _valida("0.2")
    with pytest.raises(ErrorDeVano, match="se sale del tramo"):
        _valida("9.8")


def test_un_vano_mas_ancho_que_el_tramo_libre_no_cabe() -> None:
    with pytest.raises(ErrorDeVano, match="no cabe en el tramo"):
        _valida("2", ancho="3", largo_m=D("2.5"))


def test_un_vano_sobre_un_nodo_se_rechaza_por_lo_que_recorta_el_muro_que_llega() -> None:
    # El otro muro llega al nodo inicial y recorta 0.30 m del tramo: el vano no puede empezar antes.
    with pytest.raises(ErrorDeVano, match="nodo inicial"):
        _valida("0.6", recorte_ini_m=D("0.30"))
    _valida("0.8", recorte_ini_m=D("0.30"))
    with pytest.raises(ErrorDeVano, match="nodo final"):
        _valida("9.4", recorte_fin_m=D("0.30"))


def test_un_vano_sobre_el_castillo_de_un_nodo_se_rechaza_aunque_no_haya_recorte() -> None:
    nodo = ObstaculoCastillo(D("0"), D("0.15"), de_nodo=True)
    with pytest.raises(ErrorDeVano, match="nodo inicial"):
        _valida("0.5", castillos=[nodo])  # empieza en 0.05 y el castillo llega a 0.075
    _valida("0.55", castillos=[nodo])
    final = ObstaculoCastillo(LARGO, D("0.15"), de_nodo=True)
    with pytest.raises(ErrorDeVano, match="nodo final"):
        _valida("9.5", castillos=[final])


def test_un_vano_sobre_un_castillo_manual_o_movido_se_rechaza_con_su_posicion() -> None:
    k = ObstaculoCastillo(D("5"), D("0.15"))
    with pytest.raises(ErrorDeVano, match=r"sobre un castillo \(a 5 m"):
        _valida("5.3", castillos=[k])  # de 4.85 a 5.75: el castillo (4.925 a 5.075) cae dentro
    _valida("6", castillos=[k])  # de 5.55 a 6.45: libre
    _valida("4.475", castillos=[k])  # de 4.025 a 4.925: toca el borde del castillo sin entrar
    with pytest.raises(ErrorDeVano):
        _valida("4.6", castillos=[k])


def test_el_castillo_que_puso_la_regla_de_separacion_y_nadie_toco_no_estorba() -> None:
    sin_tocar = ObstaculoCastillo(D("5"), D("0.15"), movible=True)
    _valida("5", castillos=[sin_tocar])


def test_dos_vanos_no_se_encima_y_el_error_nombra_al_otro() -> None:
    otro = ObstaculoVano("v1", "P-01", D("5"), D("0.9"))
    with pytest.raises(ErrorDeVano, match="se encima con P-01"):
        _valida("5.5", vanos=[otro])
    _valida("6", vanos=[otro])  # de 5.55 a 6.45 contra 4.55 a 5.45: libre
    _valida("5.9", vanos=[otro])  # los bordes que se tocan no se encima (5.45 a 6.35, el otro acaba en 5.45)


def test_un_ancho_cero_se_rechaza() -> None:
    with pytest.raises(ErrorDeVano, match="mayor que cero"):
        _valida("5", ancho="0")


# ── Posición tecleada y ajuste al acortar el tramo ──────────────────────────────────────────────────


def test_la_posicion_se_teclea_desde_el_borde_del_vano_al_nodo_y_vale_desde_cualquiera_de_los_dos() -> None:
    assert posicion_a_la_mitad(D("7")) == D("3.500")
    # «La puerta a 0.80 m de la esquina»: el borde a 0.80, el centro a 0.80 + 0.45.
    assert posicion_desde_nodo(D("0.8"), D("0.9"), desde_el_final=False, largo_m=LARGO) == D("1.250")
    # Medido desde el nodo final: el borde a 0.80 del final, el centro a 10 − 0.80 − 0.45.
    assert posicion_desde_nodo(D("0.8"), D("0.9"), desde_el_final=True, largo_m=LARGO) == D("8.750")


def test_al_acortar_el_tramo_el_vano_se_corre_hacia_adentro_o_deja_de_caber() -> None:
    assert vano_ajustado_al_tramo(D("9"), D("1"), D("6")) == D("5.500")
    assert vano_ajustado_al_tramo(D("0.2"), D("1"), D("6")) == D("0.500")
    assert vano_ajustado_al_tramo(D("3"), D("1"), D("6")) == D("3.000")
    assert vano_ajustado_al_tramo(D("1"), D("3"), D("2")) is None


def test_los_intervalos_ocupados_van_ordenados() -> None:
    a, b = ObstaculoVano("a", "P-02", D("8"), D("1")), ObstaculoVano("b", "P-01", D("2"), D("1"))
    assert distancias_ocupadas([a, b]) == [(D("1.5"), D("2.5")), (D("7.5"), D("8.5"))]


# ── Concepto por pieza y jambas ─────────────────────────────────────────────────────────────────────


def test_el_concepto_del_vano_manda_sobre_el_de_su_tipo_y_sin_ninguno_no_hay() -> None:
    propio, del_tipo = uuid4(), uuid4()
    assert concepto_del_vano(propio, del_tipo) == (propio, "vano")
    assert concepto_del_vano(None, del_tipo) == (del_tipo, "tipo")
    assert concepto_del_vano(None, None) == (None, None)


def test_las_jambas_las_decide_el_vano_luego_el_tipo_y_la_regla_de_la_hoja_las_pone_a_todos() -> None:
    assert lleva_jambas(None, False) is False
    assert lleva_jambas(None, True) is True
    assert lleva_jambas(False, True) is False  # el vano concreto quita lo que pide su tipo
    assert lleva_jambas(True, False) is True
    assert lleva_jambas(False, False, de_la_hoja=True) is True


@pytest.mark.parametrize(("unidad", "es"), [("pza", True), (" PZA ", True), ("Pieza", True), ("m2", False), ("ml", False), (None, False)])
def test_solo_la_pieza_cuenta_puertas_y_ventanas(unidad: str | None, es: bool) -> None:
    assert unidad_de_pieza(unidad) is es


def test_mas_de_dos_metros_pasa_la_cadena_a_la_ce2() -> None:
    assert D("2.00") == ANCHO_DE_VANO_PARA_CE2_M


def test_el_aporte_de_un_vano_son_sus_piezas_en_pza_y_viene_de_la_fuente_vano() -> None:
    vano, concepto = uuid4(), uuid4()
    a = aporte_de_vano(vano_id=vano, concepto_id=concepto, piezas=2, unidad="pza", clave="P-01", concepto_clave="CAR-02010")
    assert (a.fuente, a.cantidad, a.unidad, a.origen_id, a.concepto_id) == (FuenteDeAporte.VANO, D("2"), "pza", vano, concepto)
    assert a.origen_nombre == "El vano P-01" and a.concepto_clave == "CAR-02010"
