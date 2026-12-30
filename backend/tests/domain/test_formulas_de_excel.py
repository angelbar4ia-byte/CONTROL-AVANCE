"""Las fórmulas del Excel de un cliente que dependen de nuestros precios. Los resultados son los que da LibreOffice."""

from __future__ import annotations

from typing import Any

import pytest

from obractrl.adapters.excel import formulas
from obractrl.adapters.excel.formulas import NO_SE_SABE, Falla, recalcular

_CAT: dict[tuple[int, int], Any] = {
    # Columnas A a F: clave, concepto, unidad, cantidad, precio e importe.
    (2, 0): "1", (2, 3): 10.0, (2, 4): 12.34, (2, 5): 123.4,
    (3, 0): "2", (3, 3): 2.5, (3, 4): 20.11, (3, 5): 50.28,
    (4, 3): 1.005, (4, 4): 27.88, (4, 5): 28.02,
    (2, 7): "texto", (3, 7): "12", (4, 7): True,
}
_NOMBRES = {"IVA": "0.16", "Importes": "'Cat 1'!$F$2:$F$4", "Total": "'Cat 1'!$F$5", "Raro": "'Cat 1'!$F$2*2"}


def _calcular(formula: str, **mas: Any) -> Any:
    """Lo que da en otra hoja, si cambió todo el catálogo."""
    valores = {"Cat 1": {**_CAT, (5, 5): 0.0}, "Resumen": {(1, 0): "el que traía", (1, 1): 5.0}}
    suyas = {("Cat 1", 5, 5): "SUBTOTAL(9,F2:F4)", ("Resumen", 1, 0): formula.replace("C!", "'Cat 1'!")}
    return recalcular(valores, suyas, [("Cat 1", f, c) for f, c in _CAT], nombres=_NOMBRES, **mas).get(("Resumen", 1, 0))


@pytest.mark.parametrize(
    ("formula", "resultado"),
    [
        ("C!F5", 201.7), ("+C!F5*IVA", 32.272), ("Total*(1+IVA)", 233.972), ("SUM(Importes)", 201.7), ("SUM(C!F:F)", 403.4), ("SUM(C!2:2)", 145.74),
        ("SUM(C!$F$2:$F$4,C!E2,5)", 219.04), ("SUM(C!H2:H4,C!F2)", 123.4), ("SUBTOTAL(9,C!F2:F5)", 201.7),
        ("PRODUCT(C!D2,C!E2)", 123.4), ("PRODUCT(C!D2:E2,C!G2)", 123.4), ("SUMPRODUCT(C!D2:D4,C!E2:E4)", 201.6944),
        ("ROUND(C!D4,2)", 1.01), ("ROUND(C!F2,-2)", 100), ("ROUNDUP(C!F3/7,1)", 7.2), ("ROUNDDOWN(C!F3/7,1)", 7.1), ("TRUNC(-C!F3/7)", -7), ("INT(-C!F3/7)", -8),
        ("ABS(-C!F3)", 50.28), ("MIN(C!F2:F4)", 28.02), ("MAX(C!F2:F4,1)", 123.4),
        ('IF(C!E2="","",C!D2*C!E2)', 123.4), ('IF(C!G2="","vacía",C!E2)', "vacía"), ("IF(C!E2<0,1)", False), ("IF(C!E2>0,,1)", 0),
        ('IFERROR(C!F2/0,"sin dato")', "sin dato"), ("IFERROR(C!F2/2,0)", 61.7), ("IF(ISERROR(C!F2/0),0,1)", 0), ("C!F2/0", Falla("#DIV/0!")),
        ("C!H2*C!F2", Falla("#VALUE!")), ("C!H3*C!F2", 1480.8), ("C!H4*C!F2", 123.4), ("C!G2+C!F2", 123.4),
        ("-C!E3^2", 404.4121), ("2^-1*C!E3", 10.055), ("2^3^2*C!H4", 64), ("C!E3*50%", 10.055), ("C!F2-C!F3-C!F4", 45.1), ("(C!F2+C!F3)/2/2", 43.42),
        ('"$ "&C!F2', "$ 123.4"), ('"a"<C!H2', True), ("AND(C!E2>0,C!E3<0)", False), ("OR(C!E2<0,C!E3>1)", True),
        # Lo que no sabe, lo dice.
        ("VLOOKUP(\"2\",C!A2:F4,6,FALSE)", NO_SE_SABE), ("IFERROR(LETRA(C!E2),0)", NO_SE_SABE), ("SUM((C!F2,C!F3))", NO_SE_SABE), ("C!F2:F4*2", NO_SE_SABE),
        ("SUM({1,2})+C!F2", NO_SE_SABE), ("Raro+1", NO_SE_SABE), ("C!F2+[1]Hoja1!A1", NO_SE_SABE), ("IF(TRUE,C!F2,LETRA(1))", 123.4), ("SUM(C!F2", NO_SE_SABE),
        # No se puede saber si dependen de un precio: su resultado guardado podría estar mal.
        ('INDIRECT("B1")', NO_SE_SABE), ("SUM(Tabla1[Importe])", NO_SE_SABE), ("A1+1", NO_SE_SABE),
        # Estas no dependen de ninguno y se quedan como están.
        ("B1*2", None), ("LETRA(B1)", None), ("'Otra'!B1", None),
    ],
)
def test_da_lo_mismo_que_una_hoja_de_calculo(formula: str, resultado: Any) -> None:
    calculado = _calcular(formula)
    assert calculado == (pytest.approx(resultado) if type(resultado) in (int, float) else resultado) and type(calculado) is not int


def test_un_subtotal_no_adivina_que_pasa_con_los_renglones_ocultos() -> None:
    assert _calcular("C!F5", ocultas=[("Cat 1", 3)]) is NO_SE_SABE
    assert _calcular("SUM(C!F2:F4)", ocultas=[("Cat 1", 3)]) == pytest.approx(201.7)


def test_va_en_orden_aunque_las_formulas_esten_al_reves_y_solo_toca_lo_que_cambia() -> None:
    valores = {"H": {(1, 0): 1.0, (1, 1): 2.0, (9, 0): 7.0, (6, 0): 8.0}}
    suyas = {
        ("H", 5, 0): "A4*2", ("H", 4, 0): "A3+1", ("H", 3, 0): "A1+B1", ("H", 6, 0): "A9+1", ("H", 7, 0): "A8+A1", ("H", 8, 0): "A7",
        ("H", 10, 0): "A11*2", ("H", 11, 0): "A9*2", ("H", 12, 0): "SUM(A9:A11)",
    }
    assert recalcular(valores, suyas, [("H", 1, 0)]) == {
        ("H", 3, 0): 3, ("H", 4, 0): 4, ("H", 5, 0): 8,
        # No dependen de lo que cambió, pero venían sin resultado.
        ("H", 10, 0): 28, ("H", 11, 0): 14, ("H", 12, 0): 49,
        # Se llaman una a la otra.
        ("H", 7, 0): NO_SE_SABE, ("H", 8, 0): NO_SE_SABE,
    }


def test_un_archivo_con_demasiado_que_sumar_no_detiene_al_servidor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(formulas, "_VISITAS_MAXIMAS", 1000)
    valores = {"H": {(f, 0): 1.0 for f in range(1, 101)}}
    acumulados = {("H", f, 1): f"SUM(A$1:A{f})" for f in range(1, 101)}
    r = recalcular(valores, acumulados, [("H", f, 0) for f in range(1, 101)])
    assert len(r) == 100 and r["H", 10, 1] == 10 and r["H", 100, 1] is NO_SE_SABE
