"""El costo de un artefacto (dominio puro): nunca $0.00, nada se inventa, se redondea solo al final."""

from __future__ import annotations

import uuid
from decimal import Decimal

from obractrl.domain.cuantificacion.colocacion_de_plantilla import (
    m2_de_castillos_estimados,
)
from obractrl.domain.cuantificacion.costo_de_artefacto import (
    PartidaConPrecio,
    RenglonACostear,
    costear,
    elegir_precio,
)


def _r(clave: str | None, cantidad: str, precio: str | None, **kw: object) -> RenglonACostear:
    return RenglonACostear(clave, str(kw.pop("nombre", clave)), "", "m2", Decimal(cantidad), Decimal(precio) if precio else None, "catalogo" if precio else None, **kw)  # type: ignore[arg-type]


def test_el_total_redondea_solo_al_final_y_el_costo_por_m2_sale_del_total_exacto() -> None:
    c = costear([_r("A", "1.005", "1"), _r("B", "1.005", "1")], Decimal(3))
    assert [x.importe for x in c.renglones] == [Decimal("1.01"), Decimal("1.01")]
    assert (c.total, c.costo_m2, c.completo) == (Decimal("2.01"), Decimal("0.67"), True)


def test_un_precio_en_cero_o_ausente_es_sin_precio_y_deja_el_total_incompleto() -> None:
    c = costear([_r("A", "2", "10"), _r("B", "1", "0"), _r("C", "1", None), _r(None, "1", None, nombre="CE-1")], Decimal(2))
    assert (c.total, c.costo_m2, c.completo, c.sin_precio) == (Decimal("20.00"), Decimal("10.00"), False, ("B", "C", "CE-1"))
    assert [(x.precio, x.importe, x.origen) for x in c.renglones[1:]] == [(None, None, None)] * 3


def test_una_unidad_no_admitida_no_se_multiplica() -> None:
    c = costear([_r("A", "0", "10", unidad_admitida=False)], Decimal(2))
    assert (c.renglones[0].importe, c.completo, c.no_admitidos, c.total, c.costo_m2) == (None, False, ("A",), None, None)


def test_sin_m2_no_hay_costo_por_m2_y_sin_renglones_no_esta_completo() -> None:
    assert costear([_r("A", "1", "5")], Decimal(0)).costo_m2 is None
    vacio = costear([], Decimal(3))
    assert (vacio.total, vacio.completo) == (None, False)


def _p(precio: str, nivel: int | None, nodo: uuid.UUID | None = None) -> PartidaConPrecio:
    return PartidaConPrecio(Decimal(precio), nivel, nodo)


def test_manda_la_partida_del_nivel_luego_la_general_y_luego_el_catalogo() -> None:
    assert elegir_precio([_p("10", 1), _p("12", 2)], Decimal(9), clave="A", nivel=2) == (Decimal(12), "obra", None)
    assert elegir_precio([_p("10", None), _p("12", 2)], Decimal(9), clave="A", nivel=1) == (Decimal(10), "obra", None)
    assert elegir_precio([_p("12", 2)], Decimal(9), clave="A", nivel=1) == (Decimal(9), "catalogo", None)
    assert elegir_precio([_p("0", 1)], Decimal(9), clave="A", nivel=1) == (Decimal(9), "catalogo", None)
    assert elegir_precio([], Decimal(0), clave="A", nivel=1) == (None, None, None)


def test_partidas_con_precios_distintos_usan_el_del_catalogo_y_lo_avisan() -> None:
    precio, origen, aviso = elegir_precio([_p("10", 1), _p("11", 1), _p("0", 1)], Decimal(9), clave="A", nivel=1)
    assert (precio, origen) == (Decimal(9), "catalogo")
    assert aviso is not None and "precios distintos" in aviso
    precio, origen, aviso = elegir_precio([_p("10", 1), _p("11", 2)], None, clave="A", nivel=None)
    assert (precio, origen) == (None, None) and aviso is not None


def test_sin_nivel_la_partida_donde_cae_desempata() -> None:
    nodo = uuid.uuid4()
    assert elegir_precio([_p("10", 1), _p("11", 2, nodo)], Decimal(9), clave="A", nivel=None, nodo_id=nodo) == (Decimal(11), "obra", None)


def test_los_m2_de_castillos_estimados_solo_restan_en_el_confinado() -> None:
    elementos = [{"ref": "K-1", "clase": "castillo", "modo": "estimado", "regla": "separacion", "sep_m": "3", "uid": "K-1"}]
    pide = {"anchos_m": {"K-1": Decimal("0.15")}, "largo_m": Decimal(6), "altura_m": Decimal(3), "separacion_m": None, "area_m2": Decimal(18)}
    assert m2_de_castillos_estimados(elementos, tipo_de_muro="confinado", **pide) == Decimal("1.350000")  # type: ignore[arg-type]
    assert m2_de_castillos_estimados(elementos, tipo_de_muro="con_cadena", **pide) == 0  # type: ignore[arg-type]
