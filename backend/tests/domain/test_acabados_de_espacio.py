"""Los acabados de un tipo de espacio como partidas (0188): qué cantidad genera cada acabado. Dominio puro, sin base de datos."""

from __future__ import annotations

import math
import uuid
from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.acabados_de_espacio import (
    CaraDeMuro,
    Vano,
    cantidades_de_cara,
    es_m2,
    intervalos_por_lado,
    largo_de_cara_m,
    largo_de_intervalos,
    lineas_de_acabado,
    vanos_frente_a,
)
from obractrl.domain.cuantificacion.aportes import FuenteDeAporte, aporte_de_acabado

D = Decimal
ESPACIO = uuid.uuid4()


def _concepto(clave: str, unidad: str = "m²") -> dict[str, object]:
    return {"id": uuid.uuid4(), "clave": clave, "unidad": unidad}


def _tipo(**kw: object) -> dict[str, object]:
    return {"piso": None, "plafon": None, "muro": None, "azulejo": None, "azulejo_altura_m": None} | kw


def _lineas(tipo: dict[str, object], area: str | None = "10.97", subzonas: list[dict[str, object]] | None = None, caras: list[CaraDeMuro] | None = None) -> dict[str, object]:
    return {
        f"{ln.acabado.value}|{ln.rotulo}": ln
        for ln in lineas_de_acabado(
            espacio_id=ESPACIO, nombre="Recámara 1", tipo=tipo, area_m2=D(area) if area else None, subzonas=subzonas or [], caras=caras or []
        )
    }


def test_las_unidades_de_superficie() -> None:
    assert all(es_m2(u) for u in ("m²", "m2", " M2 ", "mt2", "mts2"))
    assert not any(es_m2(u) for u in (None, "", "ml", "pza", "m³"))


# ── La cara de un muro a paño ──


def test_la_cara_de_un_tramo_es_lo_que_el_contorno_cubre_de_su_largo() -> None:
    cuarto = [(0.075, 0.075), (3.925, 0.075), (3.925, 2.925), (0.075, 2.925)]  # a paño de un cuarto de 4 × 3 con muros de 0.15
    # Tramo de arriba, de (0,0) a (4,0): su cara hacia el cuarto está a 0.075 del eje y mide 3.85.
    assert largo_de_cara_m([cuarto], (0, 0), (4, 0), [0.075], 1.0) == D("3.850")
    # Un muro cuyo cuerpo está todo hacia el otro lado (distancia 0 hacia este) no tiene cara en este contorno.
    assert largo_de_cara_m([cuarto], (0, 0), (4, 0), [0.0], 1.0) == D("0.000")
    # Lado de 3 m: de (4,0) a (4,3), cara a 0.075.
    assert largo_de_cara_m([cuarto], (4, 0), (4, 3), [0.075], 1.0) == D("2.850")


def test_la_escala_convierte_unidades_de_plano_a_metros() -> None:
    cuarto = [(7.5, 7.5), (392.5, 7.5), (392.5, 292.5), (7.5, 292.5)]  # centímetros: 1 unidad = 0.01 m
    assert largo_de_cara_m([cuarto], (0, 0), (400, 0), [7.5], 0.01) == D("3.850")


def test_dos_tramos_seguidos_de_una_linea_recta_no_se_repiten() -> None:
    cuarto = [(0.075, 0.075), (3.925, 0.075), (3.925, 2.925), (0.075, 2.925)]
    mitad_a = largo_de_cara_m([cuarto], (0, 0), (2, 0), [0.075], 1.0)
    mitad_b = largo_de_cara_m([cuarto], (2, 0), (4, 0), [0.075], 1.0)
    assert mitad_a + mitad_b == D("3.850")


# ── La cantidad de una cara ──


def test_una_cara_sin_vanos_ni_azulejo_es_largo_por_altura() -> None:
    assert cantidades_de_cara(D("4"), D("3"), []) == (D("12.000"), D("0.000"))


def test_un_vano_resta_de_la_cara_lo_que_abre() -> None:
    puerta = Vano(D("0.9"), D("2.1"))
    ventana = Vano(D("1.2"), D("1.2"), D("0.9"))
    muro, azulejo = cantidades_de_cara(D("4"), D("3"), [puerta, ventana])
    assert (muro, azulejo) == (D("12") - D("1.89") - D("1.44"), D("0.000"))


def test_el_azulejo_sube_hasta_su_altura_y_el_muro_se_mide_desde_ahi() -> None:
    muro, azulejo = cantidades_de_cara(D("4"), D("3"), [Vano(D("0.9"), D("2.1"))], azulejo_altura_m=D("1.2"))
    assert azulejo == D("4") * D("1.2") - D("0.9") * D("1.2")
    assert muro == D("12") - D("0.9") * D("2.1") - azulejo


def test_un_azulejo_mas_alto_que_el_muro_solo_cubre_el_muro() -> None:
    muro, azulejo = cantidades_de_cara(D("4"), D("2.4"), [], azulejo_altura_m=D("9"))
    assert (muro, azulejo) == (D("0.000"), D("9.600"))


def test_un_vano_que_sale_del_muro_no_resta_mas_de_lo_que_hay() -> None:
    muro, _ = cantidades_de_cara(D("1"), D("1"), [Vano(D("5"), D("5"))])
    assert muro == D("0.000")


# ── Las líneas de un espacio ──


def test_sin_concepto_no_hay_lineas_el_acabado_solo_describe() -> None:
    assert _lineas(_tipo(azulejo_altura_m=D("1.2"))) == {}


def test_piso_y_plafon_son_el_area_del_espacio() -> None:
    piso, plafon = _concepto("PIS"), _concepto("PLA")
    ls = _lineas(_tipo(piso=piso, plafon=plafon))
    assert (ls["piso|Piso"].cantidad, ls["piso|Piso"].estado) == (D("10.970"), "cuenta")
    assert (ls["plafon|Plafón"].cantidad, ls["plafon|Plafón"].concepto_id) == (D("10.970"), plafon["id"])


def test_el_piso_descuenta_todas_las_subzonas_y_cada_una_cuenta_con_su_concepto() -> None:
    charola = {"id": uuid.uuid4(), "nombre": "Charola", "area_m2": D("1.5"), "concepto": _concepto("CHA")}
    sin = {"id": uuid.uuid4(), "nombre": "Banco", "area_m2": D("0.5"), "concepto": None}
    ls = _lineas(_tipo(piso=_concepto("PIS")), subzonas=[charola, sin])
    assert ls["piso|Piso"].cantidad == D("8.970")  # 10.97 − 1.5 − 0.5
    assert (ls["piso|Piso · Charola"].cantidad, ls["piso|Piso · Charola"].estado) == (D("1.500"), "cuenta")
    banco = ls["piso|Piso · Banco"]
    assert banco.estado == "sin_concepto" and banco.cantidad == 0 and "no tiene concepto" in str(banco.aviso)


def test_un_concepto_que_no_es_de_m2_no_cuenta_y_dice_por_que() -> None:
    ls = _lineas(_tipo(piso=_concepto("BAR", "ml")))
    assert ls["piso|Piso"].estado == "unidad_invalida" and ls["piso|Piso"].cantidad == 0 and "no en m²" in str(ls["piso|Piso"].aviso)


def test_un_espacio_sin_m2_no_mide_piso_ni_plafon() -> None:
    ls = _lineas(_tipo(piso=_concepto("PIS"), plafon=_concepto("PLA")), area=None)
    assert {ln.estado for ln in ls.values()} == {"sin_medida"} and all("no tiene m²" in str(ln.aviso) for ln in ls.values())


def test_el_muro_suma_sus_caras_y_el_azulejo_recorta_al_muro() -> None:
    caras = [CaraDeMuro(uuid.uuid4(), D("3.85"), D("3")), CaraDeMuro(uuid.uuid4(), D("2.85"), D("3"), (Vano(D("0.9"), D("2.1")),))]
    ls = _lineas(_tipo(muro=_concepto("MUR"), azulejo=_concepto("AZU"), azulejo_altura_m=D("1.2")), caras=caras)
    azulejo = (D("3.85") + D("2.85")) * D("1.2") - D("0.9") * D("1.2")
    muro = (D("3.85") + D("2.85")) * D("3") - D("0.9") * D("2.1") - azulejo
    assert ls["azulejo|Azulejo"].cantidad == azulejo and ls["muro|Muro (cara interior)"].cantidad == muro


def test_sin_concepto_de_azulejo_el_muro_cubre_toda_la_altura() -> None:
    caras = [CaraDeMuro(uuid.uuid4(), D("4"), D("3"))]
    ls = _lineas(_tipo(muro=_concepto("MUR"), azulejo_altura_m=D("1.2")), caras=caras)
    assert ls["muro|Muro (cara interior)"].cantidad == D("12.000") and "azulejo|Azulejo" not in ls


def test_una_cara_que_no_se_puede_medir_deja_sin_cantidad_a_todo_el_muro_y_avisa() -> None:
    caras = [CaraDeMuro(uuid.uuid4(), D("4"), D("3")), CaraDeMuro(uuid.uuid4(), None, None, error="el plano de uno de sus muros no tiene escala calibrada")]
    ls = _lineas(_tipo(muro=_concepto("MUR")), caras=caras)
    muro = ls["muro|Muro (cara interior)"]
    assert muro.estado == "sin_medida" and muro.cantidad == 0 and "escala calibrada" in str(muro.aviso)


def test_sin_muros_que_den_al_espacio_el_muro_avisa() -> None:
    muro = _lineas(_tipo(muro=_concepto("MUR")))["muro|Muro (cara interior)"]
    assert muro.estado == "sin_medida" and "ningún muro de la red" in str(muro.aviso)


def test_con_azulejo_y_sin_su_altura_el_azulejo_no_cuenta() -> None:
    caras = [CaraDeMuro(uuid.uuid4(), D("4"), D("3"))]
    ls = _lineas(_tipo(muro=_concepto("MUR"), azulejo=_concepto("AZU")), caras=caras)
    assert ls["azulejo|Azulejo"].estado == "sin_medida" and ls["muro|Muro (cara interior)"].cantidad == D("12.000")


# ── El aporte ──


def test_el_aporte_de_un_acabado_son_sus_m2_al_concepto_en_la_partida_del_espacio() -> None:
    concepto, partida = uuid.uuid4(), uuid.uuid4()
    a = aporte_de_acabado(
        origen_id=ESPACIO, espacio_id=ESPACIO, concepto_id=concepto, concepto_clave="ACA-PISO", cantidad=D("10.97"), partida_id=partida, nombre="Piso de Recámara 1"
    )
    assert (a.fuente, a.cantidad, a.unidad, a.partida_id, a.concepto_id) == (FuenteDeAporte.ACABADO, D("10.97"), "m²", partida, concepto)


@pytest.mark.parametrize("desde,hasta", [((0, 0), (0, 0))])
def test_un_tramo_sin_largo_no_tiene_cara(desde: tuple[float, float], hasta: tuple[float, float]) -> None:
    assert largo_de_cara_m([[(0, 1), (1, 1), (1, 2)]], desde, hasta, [0.1], 1.0) == D("0.000")


# ── Las caras salen del contorno del cuarto, no de a qué cuarto quedó ligado el muro ──

G = 0.15
Muro = tuple[tuple[float, float], tuple[float, float], list[Vano]]


def _rectangulo(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    """El contorno a paño de un cuarto cuyos ejes van de (x0, y0) a (x1, y1), con muros de 15 cm al centro."""
    h = G / 2
    return [(x0 + h, y0 + h), (x1 - h, y0 + h), (x1 - h, y1 - h), (x0 + h, y1 - h)]


def _azulejo(cuarto: list[tuple[float, float]], muros: list[Muro], alto: str, *, alineacion: str = "centro") -> Decimal:
    """Los m² de azulejo de un cuarto: cada lado de cada muro, por separado, con muros de 3 m de alto."""
    total = D(0)
    for a, b, vanos in muros:
        for intervalos in intervalos_por_lado([cuarto], a, b, grosor_m=G, alineacion=alineacion, escala=1.0).values():
            recortados = vanos_frente_a(vanos, intervalos, math.dist(a, b))
            total += cantidades_de_cara(largo_de_intervalos(intervalos), D("3"), recortados, azulejo_altura_m=D(alto))[1]
    return total


def _vano(ancho: str, alto: str, posicion: str | None = None, antepecho: str = "0") -> Vano:
    return Vano(D(ancho), D(alto), D(antepecho), 1, D(posicion) if posicion else None)


BANO = _rectangulo(0, 0, 1.6, 2.6)  # a paño 1.45 × 2.45
COCINA = _rectangulo(5, 0, 8, 3.4)  # a paño 2.85 × 3.25
RESTO: list[Muro] = [
    ((0, 0), (0, 2.6), []),
    ((0, 2.6), (1.6, 2.6), [_vano("0.7", "2.1")]),
    ((1.6, 0), (1.6, 2.6), []),
    ((5, 0), (5, 3.4), [_vano("1.2", "1.2", antepecho="1.1")]),
    ((5, 3.4), (8, 3.4), [_vano("0.8", "2.1")]),
    ((8, 0), (8, 3.4), [_vano("1.6", "2.4")]),
]


def test_el_azulejo_no_depende_de_que_el_muro_se_trace_de_una_pieza_o_partido() -> None:
    ventana = _vano("0.6", "0.9", "0.8", antepecho="1.5")
    de_una_pieza: list[Muro] = [((0, 0), (8, 0), [ventana]), *RESTO]
    partido: list[Muro] = [((0, 0), (1.6, 0), [ventana]), ((1.6, 0), (5, 0), []), ((5, 0), (8, 0), []), *RESTO]
    for muros in (de_una_pieza, partido):
        assert _azulejo(BANO, muros, "2.1") == D("14.550")
        assert _azulejo(COCINA, muros, "1.2") == D("11.640")


@pytest.mark.parametrize("a,b", [((0, 0), (9, 0)), ((9, 0), (0, 0))])
def test_un_muro_que_pasa_por_tres_cuartos_da_a_cada_uno_lo_suyo_en_los_dos_sentidos(a: tuple[float, float], b: tuple[float, float]) -> None:
    for x0, x1, largo in ((0, 2, "1.850"), (2, 5, "2.850"), (5, 9, "3.850")):
        lados = intervalos_por_lado([_rectangulo(x0, 0, x1, 3)], a, b, grosor_m=G, alineacion="centro", escala=1.0)
        assert sorted(largo_de_intervalos(i) for i in lados.values()) == [D("0.000"), D(largo)]


def test_un_vano_en_la_orilla_entre_dos_cuartos_resta_a_cada_uno_su_parte() -> None:
    muro: list[Muro] = [((0, 0), (4, 0), [_vano("0.9", "2.1", "2.2")])]  # de 1.75 a 2.65: 0.175 en el primero y 0.575 en el segundo
    assert _azulejo(_rectangulo(0, 0, 2, 3), muro, "1") == D("1.850") - D("0.175")
    assert _azulejo(_rectangulo(2, 0, 4, 3), muro, "1") == D("1.850") - D("0.575")


def test_un_muro_suelto_adentro_cuenta_sus_dos_caras_y_la_puerta_resta_en_cada_una() -> None:
    h = G / 2
    # El contorno del cuarto trae como hueco el cuerpo de un muro suelto de 2 m, de (1, 1.5) a (3, 1.5).
    suelto = [(1, 1.5 - h), (3, 1.5 - h), (3, 1.5 + h), (1, 1.5 + h)]
    lados = intervalos_por_lado([_rectangulo(0, 0, 4, 3), suelto], (1, 1.5), (3, 1.5), grosor_m=G, alineacion="centro", escala=1.0)
    for intervalos in lados.values():
        assert largo_de_intervalos(intervalos) == D("2.000")
        assert vanos_frente_a([_vano("0.9", "2.1")], intervalos, 2.0)[0].ancho_m == D("0.900")


@pytest.mark.parametrize("alineacion,a_la_izquierda,a_la_derecha", [("izquierda", 0.15, 0.0), ("centro", 0.075, 0.075), ("derecha", 0.0, 0.15)])
def test_la_alineacion_dice_donde_corre_cada_cara(alineacion: str, a_la_izquierda: float, a_la_derecha: float) -> None:
    # De oeste a este con la Y hacia abajo, la izquierda es arriba (y negativa).
    arriba = [(0, -2), (4, -2), (4, -a_la_izquierda), (0, -a_la_izquierda)]
    abajo = [(0, a_la_derecha), (4, a_la_derecha), (4, 2), (0, 2)]
    for cuarto, lado in ((arriba, "izq"), (abajo, "der")):
        lados = intervalos_por_lado([cuarto], (0, 0), (4, 0), grosor_m=G, alineacion=alineacion, escala=1.0)
        assert largo_de_intervalos(lados[lado]) == D("4.000")


@pytest.mark.parametrize("alineacion,arriba_m,abajo_m", [("izquierda", 0.03, 0.0), ("centro", 0.015, 0.015), ("derecha", 0.0, 0.03)])
@pytest.mark.parametrize("a,b", [((0, 0), (4, 0)), ((4, 0), (0, 0))])
def test_en_un_muro_de_3_cm_cada_cuarto_da_a_un_solo_lado(
    a: tuple[float, float], b: tuple[float, float], alineacion: str, arriba_m: float, abajo_m: float
) -> None:
    # `arriba_m` y `abajo_m` son lo que el cuerpo se extiende del eje con el muro trazado hacia el este; al revés se cambian.
    if a > b:
        arriba_m, abajo_m = abajo_m, arriba_m
    arriba = [(0, -2), (4, -2), (4, -arriba_m), (0, -arriba_m)]
    abajo = [(0, abajo_m), (4, abajo_m), (4, 2), (0, 2)]
    for cuarto in (arriba, abajo):
        lados = intervalos_por_lado([cuarto], a, b, grosor_m=0.03, alineacion=alineacion, escala=1.0)
        assert sorted(largo_de_intervalos(i) for i in lados.values()) == [D("0.000"), D("4.000")]


def test_un_muro_suelto_de_3_cm_cuenta_cada_cara_una_vez() -> None:
    suelto = [(1, 1.485), (3, 1.485), (3, 1.515), (1, 1.515)]
    lados = intervalos_por_lado([_rectangulo(0, 0, 4, 3), suelto], (1, 1.5), (3, 1.5), grosor_m=0.03, alineacion="centro", escala=1.0)
    assert [largo_de_intervalos(i) for i in lados.values()] == [D("2.000"), D("2.000")]
