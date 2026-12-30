"""Dónde van nuestros precios en el Excel del cliente, con las formas en que suelen llegar."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from obractrl.domain.presupuesto.catalogo_del_cliente import leer_catalogo
from obractrl.domain.presupuesto.excel_del_cliente import (
    Cotizado,
    Dato,
    Llenado,
    Rango,
    Tabla,
    abrir_tabla,
    elegir_columnas,
    letra_de,
    llenar,
    que_pide,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja

D = Decimal
ENCABEZADOS = ("Clave", "Concepto", "Unidad", "Cantidad", "P.U.", "Importe")


def _tabla(*filas: tuple[Any, ...], combinadas: tuple[Rango, ...] = (), formulas: tuple[tuple[int, int], ...] = ()) -> Tabla:
    con_algo = [(n, f) for n, f in enumerate(filas, start=1) if f]
    return abrir_tabla(con_algo, leer_catalogo(con_algo), combinadas=combinadas, formulas=formulas)


def _c(descripcion: str, precio: str, *, cantidad: str = "1", fila: int | None = None, clave: str | None = None, ruta: tuple[str, ...] = (), unidad: str = "m2") -> Cotizado:
    return Cotizado(ruta, clave, descripcion, unidad, D(cantidad), D(precio), D(cantidad) * D(precio), fila)


def _llenar(t: Tabla, *cotizados: Cotizado, iva: str | None = None, nuestras: bool = False, **pedidas: str) -> Llenado:
    columnas = elegir_columnas(t, {Dato(k): v for k, v in pedidas.items()})
    return llenar(t, columnas, cotizados, iva_pct=None if iva is None else D(iva), con_nuestras_cantidades=nuestras)


def _en(r: Llenado) -> dict[str, Any]:
    """`{"E4": 10}`: lo que se escribe, sin las celdas que solo llevan formato."""
    return {f"{letra_de(c.columna)}{c.fila}": c.valor for c in r.celdas if c.valor is not None}


@pytest.mark.parametrize(
    ("dice", "dato"),
    [
        ("P.U.", "precio"), ("P. U.", "precio"), ("Precio unitario ($)", "precio"), ("PRECIO UNITARIO CON NÚMERO", "precio"), ("Costo", "precio"),
        ("Precio unitario con letra", "letra"), ("CON LETRA", "letra"), ("Importe con letra", None),
        ("IMPORTE", "importe"), ("Costo total", "importe"), ("Monto sin IVA", "importe"),
        ("Total con IVA", None), ("% del total", None), ("I.V.A.", None), ("Marca", None),
    ],
)
def test_que_va_debajo_de_cada_encabezado(dice: str, dato: str | None) -> None:
    assert que_pide(dice) == dato


def test_llena_precio_importe_y_sumas_con_su_cantidad() -> None:
    t = _tabla(
        ("CATÁLOGO DE CONCEPTOS",), (), ENCABEZADOS,
        ("A", "Preliminares"), ("A1", "Trazo", "m2", 10), ("A2", "Excavación", "m3", 2.5), (None, "Subtotal preliminares"),
        ("B", "Cimentación"), ("B1", "Plantilla", "m2", None), (None, "Subtotal cimentación"),
        (None, "Subtotal"), (None, "I.V.A. 16%"), (None, "TOTAL"),
    )
    r = _llenar(t, _c("Trazo", "12.345", cantidad="10", fila=5), _c("Excavación", "100", cantidad="3", fila=6), _c("Plantilla", "7", cantidad="4", fila=9))
    assert _en(r) == {
        "E5": D("12.345"), "F5": D("123.45"), "E6": D(100), "F6": D(250), "F7": D("373.45"),
        "D9": D(4), "E9": D(7), "F9": D(28), "F10": D(28),
        "F11": D("401.45"), "F12": D("64.23"), "F13": D("465.68"),
    }
    assert (r.con_precio, r.total, r.sin_cantidad, r.ya_traian, r.sin_precio, r.no_estan, r.por_completar) == (3, D("401.45"), 1, 0, (), (), ())
    assert [(x.fila, x.suya, x.cotizada) for x in r.distintas] == [(6, D("2.5"), D(3))]
    nuestras = _en(_llenar(t, _c("Excavación", "100", cantidad="3", fila=6), nuestras=True))
    assert (nuestras["D6"], nuestras["F6"]) == (3, 300)


def test_encabezado_en_dos_renglones_con_celdas_combinadas_y_precio_con_letra() -> None:
    t = _tabla(
        ("Clave", "Concepto", "Unidad", "Cantidad", "Precio unitario", None, "Importe"), (None, None, None, None, "Con número", "Con letra"),
        ("1", "Muro", "m2", 2), combinadas=((1, 4, 1, 5), (1, 6, 2, 6), (1, 0, 2, 0)),
    )
    assert t.encabezados == {4: "Precio unitario Con número", 5: "Precio unitario Con letra", 6: "Importe"}
    assert _en(_llenar(t, _c("Muro", "1234.5", fila=3))) == {"E3": D("1234.5"), "F3": "MIL DOSCIENTOS TREINTA Y CUATRO PESOS 50/100 M.N.", "G3": 2469}


def test_sin_columnas_de_precio_las_agrega_a_la_derecha() -> None:
    t = _tabla(ENCABEZADOS[:4], ("A", "Muros"), ("1", "Muro", "m2", 2), ENCABEZADOS[:4], ("2", "Firme", "m2", 3), (None, "TOTAL"))
    r = _llenar(t, _c("Muro", "10", fila=3), _c("Firme", "20", fila=5))
    assert _en(r) == {
        "E1": "Precio unitario", "F1": "Importe", "E3": 10, "F3": 20, "E4": "Precio unitario", "F4": "Importe", "E5": 20, "F5": 60, "F6": 80,
    }
    # El encabezado se ve como el último suyo, y lo demás como su cantidad: también la partida, que no lleva precio.
    formatos = {(c.fila, c.columna): (c.modelo, c.es_dinero) for c in r.celdas}
    assert (formatos[1, 4], formatos[2, 4], formatos[3, 5], formatos[6, 5]) == ((3, False), (3, False), (3, True), (3, True))
    con_letra = _en(_llenar(t, _c("Muro", "10", fila=3), letra="nueva"))
    assert (con_letra["E1"], con_letra["F1"], con_letra["G1"], con_letra["F3"]) == ("Precio unitario", "Precio con letra", "Importe", "DIEZ PESOS 00/100 M.N.")


def test_se_puede_decir_en_que_columna_va_cada_cosa() -> None:
    t = _tabla(("Concepto", "Unidad", "Cantidad", "Costo directo", "P.U. base", "P.U. propuesto", "Importe", None), ("Muro", "m2", 2, 5, 9, None, None, "nota"))
    # De los dos unitarios, el que está vacío; el otro es la referencia que mandó.
    assert set(_en(_llenar(t, _c("Muro", "10", fila=2)))) == {"F2", "G2"}
    r = _llenar(t, _c("Muro", "10", fila=2), precio="E", importe="ninguna", letra="H")
    assert (set(_en(r)), r.ya_traian) == ({"E2", "H2"}, 1)
    for pedidas, motivo in (({"precio": "A"}, "columna A"), ({"precio": "ZZ"}, "columna ZZ"), ({"precio": "ninguna"}, "Falta decir"), ({"precio": "G", "importe": "G"}, "propia columna")):
        with pytest.raises(ErrorDeHoja, match=motivo):
            _llenar(t, **pedidas)


def test_lo_que_ya_se_calcula_solo_no_se_toca() -> None:
    t = _tabla(ENCABEZADOS, ("1", "Muro", "m2", 2, 7, 0), (None, "Subtotal", None, None, None, 0), (None, "Total", None, None, None, 0), formulas=((2, 4), (2, 5), (3, 5)))
    r = _llenar(t, _c("Muro", "10", fila=2))
    # Su precio sí cambia, aunque fuera una fórmula; el total no lo era y se llena.
    assert (_en(r), r.ya_traian, r.por_completar) == ({"E2": 10, "F4": 20}, 1, ())


@pytest.mark.parametrize(
    ("pie", "iva", "esperado", "faltan"),
    [
        (("Total",), None, {"F4": 100}, []),
        (("Subtotal", "IVA", "Total"), "8", {"F4": 100, "F5": 8, "F6": 108}, []),
        # «Más IVA» y su Excel no dice la tasa: no se inventa.
        (("Subtotal", "IVA", "Total"), None, {"F4": 100}, [5, 6]),
        # Su tasa no es la que cotizamos.
        (("Subtotal", "IVA 16%", "Total"), "8", {"F4": 100}, [5, 6]),
        (("Suma", "16% de IVA", "Gran total"), None, {"F4": 100, "F5": 16, "F6": 116}, []),
        (("Total sin IVA", "Total con I. V. A."), "16", {"F4": 100, "F5": 116}, []),
        (("Subtotal", "Descuento", "Total", "Total con letra"), None, {"F4": 100}, [6, 7]),
        (("Subtotal muros", "Subtotal obra"), None, {"F4": 100, "F5": 100}, []),
        (("Subtotal instalaciones",), None, {}, [4]),
    ],
)
def test_el_pie_se_llena_solo_si_se_sabe_que_suma(pie: tuple[str, ...], iva: str | None, esperado: dict[str, int], faltan: list[int]) -> None:
    # «Descuento» no es una suma: aquí solo importa que está al pie.
    con_partida = pie[0] == "Subtotal muros"
    t = _tabla(ENCABEZADOS, ("A", "Muros") if con_partida else ("0", "Trazo", "m2", 0), ("1", "Muro", "m2", 10), *((None, x) for x in pie))
    cotizados = [_c("Muro", "10", fila=3)] + ([] if con_partida else [_c("Trazo", "3", fila=2)])
    r = _llenar(t, *cotizados, iva=iva)
    assert {k: v for k, v in _en(r).items() if k[0] == "F" and int(k[1:]) > 3} == esperado
    assert [s.fila for s in r.por_completar] == faltan


def test_cada_partida_cierra_con_su_subtotal_aunque_todos_se_llamen_igual() -> None:
    t = _tabla(ENCABEZADOS, (None, "Muros"), (None, "Muro", "m2", 1), (None, "Subtotal"), (None, "Pisos"), (None, "Firme", "m2", 1), (None, "Subtotal"), (None, "Total"))
    assert {k: v for k, v in _en(_llenar(t, _c("Muro", "10", fila=3), _c("Firme", "20", fila=6))).items() if k in ("F4", "F7", "F8")} == {"F4": 10, "F7": 20, "F8": 30}


def test_dice_lo_que_no_coincide() -> None:
    t = _tabla(ENCABEZADOS, ("1", "Muro", "m2", 2), ("2", "Banca", None, 4), ("3", "Firme", "m2", 3))
    r = _llenar(t, _c("Muro", "10", cantidad="2", fila=2), _c("Bodega", "99", fila=None), _c("Repetido", "5", fila=2))
    assert [(s.fila, s.descripcion, s.motivo) for s in r.sin_precio] == [(3, "Banca", "Falta la unidad"), (4, "Firme", "No está en la cotización")]
    assert ([c.descripcion for c in r.no_estan], r.con_precio, r.total) == (["Bodega", "Repetido"], 1, 20)


def test_en_otro_archivo_se_busca_por_lo_que_dice() -> None:
    t = _tabla(
        ENCABEZADOS, ("A", "Planta baja"), ("A1", "Muro de  BLOCK", "M²", 1), ("A2", "Firme", "m2", 1),
        ("B", "Planta alta"), ("B1", "Muro de block", "m2", 1), ("B2", "Puerta", "pza", 1), ("B3", "Puerta", "pza", 1), ("B4", "Domo", "pza", 1),
    )
    baja, alta = ("Planta baja",), ("Planta alta",)
    r = _llenar(
        t, _c("muro de block", "20", clave="B1", ruta=alta), _c("Muro de block", "10", clave="A1", ruta=baja),
        _c("Firme", "30", clave="A9", ruta=("Exteriores",)), _c("Puerta", "40", unidad="pza"), _c("Domo", "50", clave="B4", unidad="m2"),
    )
    # De dos puertas iguales y una sola cotizada no se sabe cuál es.
    assert {k: v for k, v in _en(r).items() if k[0] == "E"} == {"E3": 10, "E4": 30, "E6": 20, "E9": 50}
    assert [c.descripcion for c in r.no_estan] == ["Puerta"]


def test_el_precio_va_en_la_fila_de_su_cantidad_y_en_la_primera_de_las_combinadas() -> None:
    t = _tabla(ENCABEZADOS, ("1", "Muro de block hueco de", None, None), (None, "15 cm", "m2", 2), ("2", "Firme", "m2", 3), combinadas=((2, 4, 3, 4), (4, 5, 4, 7)))
    r = _llenar(t, _c("Muro de block hueco de 15 cm", "10"), _c("Firme", "1"))
    assert _en(r) == {"E2": 10, "F3": 20, "E4": 1, "F4": 3}
