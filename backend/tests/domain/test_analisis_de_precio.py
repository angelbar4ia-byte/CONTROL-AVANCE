from __future__ import annotations

from decimal import Decimal

from obractrl.domain.catalogos.apu import Componente
from obractrl.domain.catalogos.version_global import RenglonDeMatriz
from obractrl.domain.presupuesto.analisis import (
    Analisis,
    analizar,
    analizar_auxiliares,
    cambio_de_costo,
    con_costo,
)
from obractrl.domain.shared.diccionario import CategoriaExplosion, TipoHijoExplosion

D = Decimal
C = CategoriaExplosion


def _r(clave: str, categoria: str, cantidad: str, costo: str | None, *, auxiliar: bool = False) -> RenglonDeMatriz:
    tipo = TipoHijoExplosion.CONCEPTO if auxiliar else TipoHijoExplosion.INSUMO
    return RenglonDeMatriz(tipo, clave, categoria, D(cantidad), None if costo is None else D(costo))


def _insumo(clave: str, categoria: C, cantidad: str) -> Componente:
    return Componente(categoria=categoria, cantidad=D(cantidad), clave_insumo=clave)


def test_se_agrupa_por_categoria_en_el_orden_de_la_tarjeta() -> None:
    a = analizar(
        [
            _r("MORTERO", "auxiliar", "0.0236", "2345.1037", auxiliar=True), _r("ALBANIL", "mano_obra", "0.105", "815"),
            _r("BLOCK", "material", "12.9", "18.4"), _r("AGUA", "material", "3.333", "0.0952"),
        ],
        D("378.60"),
    )
    assert [(g.categoria, [x.renglon.clave for x in g.lineas], g.importe) for g in a.grupos] == [
        (C.MATERIAL, ["BLOCK", "AGUA"], D("237.68")), (C.MANO_OBRA, ["ALBANIL"], D("85.58")), (C.AUXILIAR, ["MORTERO"], D("55.34")),
    ]
    assert (a.costo, a.redondeo, a.diferencia) == (D("378.60"), 0, 0)
    assert [g.pct for g in a.grupos] == [D("62.78"), D("22.60"), D("14.62")]


def test_los_centavos_que_se_pierden_al_redondear_se_dicen() -> None:
    # Tres veces 1.005 son 3.015 → $3.02, pero en el papel se lee 1.01 + 1.01 + 1.01.
    a = analizar([_r(k, "material", "1", "1.005") for k in "ABC"], D("3.02"))
    assert (a.grupos[0].importe, a.redondeo, a.diferencia) == (D("3.03"), D("-0.01"), 0)


def test_un_precio_que_no_sale_de_su_matriz_lo_dice() -> None:
    a = analizar([_r("BLOCK", "material", "10", "18")], D("200"))
    assert (a.redondeo, a.diferencia) == (0, 20)
    # Tampoco se inventa el costo que falta.
    b = analizar([_r("BLOCK", "material", "10", "18"), _r("CAL", "material", "2", None), _r("PEON", "mano_obra", "1", None)], D("200"))
    assert [([x.importe for x in g.lineas], g.importe, g.pct) for g in b.grupos] == [([180, None], 180, 90), ([None], None, None)]
    assert b.diferencia == 20


def test_una_deduccion_resta() -> None:
    a = analizar([_r("MADERA", "material", "2", "50"), _r("RECUPERADA", "material", "-0.5", "50")], D("75"))
    assert [x.importe for x in a.grupos[0].lineas] == [100, -25]
    assert (a.redondeo, a.diferencia) == (0, 0)


def test_los_auxiliares_se_analizan_una_vez_y_los_de_adentro_tambien() -> None:
    composiciones = {
        "CASTILLO": [Componente(categoria=C.AUXILIAR, cantidad=D("0.0225"), clave_concepto="CONCRETO"), _insumo("VARILLA", C.MATERIAL, "2.4")],
        "CONCRETO": [_insumo("CEMENTO", C.MATERIAL, "0.35"), _insumo("PEON", C.MANO_OBRA, "0.5")],
        "VACIO": [],
        "SERPIENTE": [Componente(categoria=C.MATRIZ, cantidad=D(1), clave_concepto="SERPIENTE")],
    }
    costos = {"VARILLA": D("27.8"), "CEMENTO": D("4150"), "PEON": D("545")}
    muro = [_r("CASTILLO", "matriz", "0.4", None, auxiliar=True), _r("CONCRETO", "auxiliar", "0.1", "1700", auxiliar=True)]
    hechos = analizar_auxiliares([muro, [_r(c, "auxiliar", "1", None, auxiliar=True) for c in ("VACIO", "OTRO", "SERPIENTE", "CONCRETO")]], composiciones, costos)
    assert {k: v for k, v in hechos.items() if isinstance(v, str)} == {
        "VACIO": "Auxiliar sin matriz", "OTRO": "Auxiliar sin matriz", "SERPIENTE": "Su matriz se contiene a sí misma",
    }
    concreto, castillo = hechos["CONCRETO"], hechos["CASTILLO"]
    assert isinstance(concreto, Analisis) and isinstance(castillo, Analisis)
    assert concreto.costo == 1725
    # A cuatro decimales, que es como entra en los precios: 38.8125 + 66.72.
    assert ([g.importe for g in castillo.grupos], castillo.costo, castillo.redondeo) == ([D("66.72"), D("38.8125")], D("105.5325"), 0)
    # El que se guardó sin costo toma el de su análisis; el que se guardó con uno lo conserva: con ese se armó el precio.
    assert [r.costo for r in con_costo(muro, hechos)] == [D("105.5325"), 1700]
    assert con_costo([_r("VACIO", "auxiliar", "1", None, auxiliar=True)], hechos)[0].costo is None


def test_el_redondeo_de_quien_capturo_no_es_un_cambio_de_costo() -> None:
    assert not cambio_de_costo(D("2345.10"), D("2345.1037"))
    assert not cambio_de_costo(D("0.10"), D("0.0952"))
    assert cambio_de_costo(D("0.11"), D("0.0952"))
    assert cambio_de_costo(D("1700"), D("1725"))
