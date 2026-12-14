"""Los acabados de un tipo de espacio como partidas (0188): qué cantidad genera cada acabado. Dominio puro, sin base de datos."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.acabados_de_espacio import (
    CaraDeMuro,
    Vano,
    cantidades_de_cara,
    es_m2,
    largo_de_cara_m,
    lineas_de_acabado,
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
