"""El catálogo de conceptos como lo mandan los clientes: cada uno con su formato."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from obractrl.domain.presupuesto.catalogo_del_cliente import (
    RENGLONES_MAXIMOS,
    CatalogoDelCliente,
    CatalogoIlegible,
    columnas_de,
    leer_catalogo,
)
from obractrl.domain.presupuesto.hoja import PROFUNDIDAD_MAXIMA

D = Decimal


def _leer(*filas: tuple[Any, ...]) -> CatalogoDelCliente:
    """Numeradas desde 1; una fila vacía cuenta pero no se manda, igual que hace el lector."""
    return leer_catalogo([(i, f) for i, f in enumerate(filas, start=1) if any(c is not None for c in f)])


def _arbol(c: CatalogoDelCliente) -> list[tuple[str | None, str, str | None, Decimal | None]]:
    """`(clave, «  » por nivel + descripción, unidad, cantidad)`."""
    return [(r.clave, "  " * r.nivel + r.descripcion, r.unidad, r.cantidad) for r in c.renglones]


def _fuera(c: CatalogoDelCliente) -> list[tuple[int, str, bool]]:
    return [(f.fila, f.motivo, f.es_error) for f in c.fuera]


def test_el_catalogo_de_un_concurso_con_titulos_subtotales_y_firmas() -> None:
    c = _leer(
        ("CONSTRUCTORA DEL NORTE, S.A. DE C.V.",),
        (None, "CATÁLOGO DE CONCEPTOS", None, "Fecha:", "12/01/2026"),
        (),
        ("CLAVE", "DESCRIPCIÓN DEL CONCEPTO", "UNIDAD", "CANTIDAD", "P.U. CON NÚMERO", "P.U. CON LETRA", "IMPORTE"),
        ("A", "PRELIMINARES", None, None, None, None, None),
        ("A.1", "Limpieza  del\nterreno", "M2", "1,250.50", None, None, 0),
        ("A.2", "Trazo y nivelación", "M2", 1250.5, None, None, 0),
        (None, "SUBTOTAL PRELIMINARES", None, None, None, None, 0),
        ("CLAVE", "DESCRIPCIÓN DEL CONCEPTO", "UNIDAD", "CANTIDAD", "P.U. CON NÚMERO", "P.U. CON LETRA", "IMPORTE"),
        ("B", "CIMENTACIÓN", None, None, None, None, None),
        ("B.1", "Zapata aislada", "PZA", 12, None, None, 0),
        (None, None, None, None, "TOTAL", None, 0),
        (None, None, None, None, "I.V.A. 16 %", None, 0),
        ("NOTA: LOS PRECIOS NO INCLUYEN I.V.A.",),
        ("ATENTAMENTE",),
        ("ING. ROSA RÍOS",),
    )
    assert _arbol(c) == [
        ("A", "PRELIMINARES", None, None), ("A.1", "  Limpieza del terreno", "M2", D("1250.5")), ("A.2", "  Trazo y nivelación", "M2", D("1250.5")),
        ("B", "CIMENTACIÓN", None, None), ("B.1", "  Zapata aislada", "PZA", D(12)),
    ]
    assert (c.encabezados, c.trae_precios) == (4, False)
    assert [r.fila for r in c.renglones] == [5, 6, 7, 10, 11]
    assert _fuera(c) == [
        (8, "Es una suma", False), (12, "Es una suma", False), (13, "Es una suma", False), (14, "Es una nota", False),
        (15, "Está después del último concepto", False), (16, "Está después del último concepto", False),
    ]


def test_las_partidas_se_acomodan_por_su_clave() -> None:
    c = _leer(
        ("Código", "Concepto", "Unidad", "Cantidad"),
        ("01", "EDIFICIO A", None, None), ("0101", "CIMENTACIÓN", None, None), ("010101", "Zapata", "pza", 1),
        ("0102", "ESTRUCTURA", None, None), ("010201", "Columna", "m3", 2),
        (None, "Colados especiales", None, None), ("010202", "Muro de concreto", "m3", 3),
        ("02", "EDIFICIO B", None, None), ("020001", "Limpieza", "m2", 4),
        ("10", "OBRA EXTERIOR", None, None), ("100101", "Banqueta", "m2", 5),
    )
    assert [t for _, t, _, _ in _arbol(c)] == [
        "EDIFICIO A", "  CIMENTACIÓN", "    Zapata", "  ESTRUCTURA", "    Columna", "    Colados especiales", "      Muro de concreto",
        "EDIFICIO B", "  Limpieza", "OBRA EXTERIOR", "  Banqueta",
    ]


@pytest.mark.parametrize(
    ("claves", "niveles"),
    [
        (("1", "1.1", "1.10", "2", "10"), (0, 1, 1, 0, 0)), (("I", "II", "III"), (0, 0, 0)), (("A)", "A.1)", "B)"), (0, 1, 0)),
        (("PRE", "PRE-01", "CIM"), (0, 1, 0)), (("1.-", "1.1.-", "1.1.1.-", "2.-"), (0, 1, 2, 0)), (("CIM-01", "CIM-0101", "CIM-02"), (0, 1, 0)),
        (("1.0", "1.1", "1.2", "2.0", "10.0"), (0, 1, 1, 0, 0)), (("1.00", "1.01", "2.00"), (0, 1, 0)),
    ],
)
def test_como_se_numeran_las_partidas(claves: tuple[str, ...], niveles: tuple[int, ...]) -> None:
    filas = [f for i, k in enumerate(claves) for f in ((k, f"Partida {i}", None, None), (None, "Algo", "m2", 1))]
    c = _leer(("Clave", "Descripción", "Unidad", "Cantidad"), *filas)
    assert tuple(r.nivel for r in c.renglones if r.tipo.value == "partida") == niveles


def test_un_concepto_puede_ir_despues_de_las_subpartidas() -> None:
    encabezados = ("Clave", "Descripción", "Unidad", "Cantidad")
    por_clave = _leer(encabezados, ("1", "ALBAÑILERÍA", None, None), ("1.1", "Muros", None, None), ("1.1.1", "Muro", "m2", 1), ("1.2", "Limpieza", "m2", 1))
    assert [t for _, t, _, _ in _arbol(por_clave)] == ["ALBAÑILERÍA", "  Muros", "    Muro", "  Limpieza"]
    # Con su propia numeración no hay cómo saberlo: se quedan en la última.
    propia = _leer(encabezados, ("1", "ALBAÑILERÍA", None, None), ("1.1", "Muros", None, None), (1, "Muro", "m2", 1), (2, "Limpieza", "m2", 1))
    assert [t for _, t, _, _ in _arbol(propia)] == ["ALBAÑILERÍA", "  Muros", "    Muro", "    Limpieza"]


def test_una_descripcion_partida_en_varias_filas_es_de_un_solo_concepto() -> None:
    c = _leer(
        ("Clave", "Descripción", "Unidad", "Cantidad"),
        ("1", "CIMENTACIÓN", None, None),
        ("1.1", "EXCAVACIÓN A MANO, INCLUYE AFINE DE", "m3", 12), (None, "TALUDES Y FONDO, ACARREO A 20 M Y TODO LO", None, None), (None, "NECESARIO.", None, None),
        ("1.2", "Plantilla de concreto", "m2", 30), (None, "f'c = 100 kg/cm2", None, None), (None, "Incl. curado", None, None),
        # La unidad puede quedar en la última.
        ("1.3", "Zapata corrida de concreto, armada con", None, None), (None, "varilla del número 3", "m3", 4),
    )
    assert _arbol(c) == [
        ("1", "CIMENTACIÓN", None, None),
        ("1.1", "  EXCAVACIÓN A MANO, INCLUYE AFINE DE TALUDES Y FONDO, ACARREO A 20 M Y TODO LO NECESARIO.", "m3", D(12)),
        ("1.2", "  Plantilla de concreto f'c = 100 kg/cm2 Incl. curado", "m2", D(30)),
        ("1.3", "  Zapata corrida de concreto, armada con varilla del número 3", "m3", D(4)),
    ]
    assert c.fuera == ()


def test_lo_que_no_sigue_la_frase_es_una_partida() -> None:
    c = _leer(
        ("Descripción", "Unidad", "Cantidad"),
        ("a) Preliminares", None, None), ("Trazo", "m2", 1), ("b) Cimentación", None, None), ("Zapata", "m3", 1), ("iv.- Exteriores", None, None), ("Banca", "pza", 1),
        # Con una fila en blanco en medio ya es otra cosa.
        (None,), ("con acabados", None, None), ("Pintura", "m2", 1),
    )
    assert [t for _, t, _, _ in _arbol(c)] == ["a) Preliminares", "  Trazo", "b) Cimentación", "  Zapata", "iv.- Exteriores", "  Banca", "con acabados", "  Pintura"]
    # El principio que comparten varios conceptos.
    tubos = _leer(
        ("Clave", "Descripción", "Unidad", "Cantidad"),
        ("1.1", "Tubería de PVC de", None, None), (None, "100 mm", "m", 5), (None, "150 mm", "m", 3), ("1.2", "Registro", "pza", 2),
    )
    assert [t for _, t, _, _ in _arbol(tubos)][:3] == ["Tubería de PVC de", "  100 mm", "  150 mm"]


def test_sin_claves_dos_partidas_seguidas_van_una_dentro_de_otra() -> None:
    c = _leer(
        ("DESCRIPCIÓN", "U.M.", "VOL."),
        ("PLANTA BAJA", None, None), ("Albañilería", None, None), ("Muro", "m2", 10), ("Acabados", None, None), ("Aplanado", "m2", 20),
        ("PLANTA ALTA", None, None), ("Albañilería", None, None), ("Muro", "m2", 8),
    )
    assert [t for _, t, _, _ in _arbol(c)] == [
        "PLANTA BAJA", "  Albañilería", "    Muro", "  Acabados", "    Aplanado", "PLANTA ALTA", "  Albañilería", "    Muro",
    ]


def test_la_partida_puede_venir_en_una_columna_o_en_celdas_combinadas() -> None:
    repetida = _leer(
        ("Partida", "Clave", "Descripción", "Unidad", "Cantidad"),
        ("Muros", "M1", "Muro de block", "m2", 5), ("Muros", "M2", "Castillo", "ml", 6), (None, "M3", "Cadena", "ml", 7), ("Losas", "L1", "Losa", "m2", 8),
    )
    assert _arbol(repetida) == [
        (None, "Muros", None, None), ("M1", "  Muro de block", "m2", D(5)), ("M2", "  Castillo", "ml", D(6)), ("M3", "  Cadena", "ml", D(7)),
        (None, "Losas", None, None), ("L1", "  Losa", "m2", D(8)),
    ]
    numero = _leer(("Partida", "Descripción", "Unidad", "Cantidad"), (1, "Muro", "m2", 5), (2, "Losa", "m2", 8))
    assert _arbol(numero) == [("1", "Muro", "m2", D(5)), ("2", "Losa", "m2", D(8))]
    combinada = _leer(("Clave", "Descripción", "Unidad", "Cantidad"), ("PRELIMINARES", None, None, None), ("1", "Limpieza", "m2", 5))
    assert _arbol(combinada) == [(None, "PRELIMINARES", None, None), ("1", "  Limpieza", "m2", D(5))]


def test_lo_que_no_se_entiende_se_dice_con_su_fila() -> None:
    c = _leer(
        ("No.", "Concepto", "Unidad", "Cantidad", "Importe"),
        (1, "Sin cantidad escrita", "pza", None, None), (2, "Con guion", "pza", "-", None), (3, "Con texto", "pza", "por definir", None),
        (4, "Sin unidad", None, 3, None), (5, None, "m2", 3, None), (6, "Negativa", "m2", -3, None), (7, "Columnas corridas", "x" * 41, 3, 99),
        (None, None, None, None, 1500),
    )
    assert _arbol(c) == [("1", "Sin cantidad escrita", "pza", None), ("2", "Con guion", "pza", None)]
    assert [(f.fila, f.motivo.split(":")[0], f.es_error) for f in c.fuera] == [
        (4, "Cantidad", True), (5, "Falta la unidad", True), (6, "Falta la descripción", True), (7, "La cantidad es negativa.", True),
        (8, "La unidad no parece una unidad", True), (9, "No trae descripción", False),
    ]
    assert c.trae_precios


def test_los_encabezados_se_escriben_de_muchas_maneras() -> None:
    iguales = {"clave": 0, "descripcion": 1, "unidad": 2, "cantidad": 3}
    for encabezados in (
        ("No. DE CONCEPTO", "DESCRIPCIÓN DE LOS TRABAJOS", "UNIDAD DE MEDIDA", "CANTIDAD DE OBRA"), ("CONCEPTO", "DESCRIPCION", "UNID.", "CANT."),
        ("N°", "CONCEPTOS DE OBRA", "U.", "VOLUMEN"), ("#", "Actividad", "Und", "Cantidad total"),
    ):
        assert columnas_de(encabezados) == iguales, encabezados
    assert columnas_de(("Clave", "Concepto", "Unidad", "Precio por unidad", "P. U.")) is None
    assert columnas_de(("1.1", "Volumen de concepto por unidad", "UNIDAD", 5)) is None


def test_un_archivo_sin_encabezados_o_enorme_no_se_adivina() -> None:
    with pytest.raises(CatalogoIlegible, match=r"Descripción.*Unidad y Cantidad"):
        _leer(("1.1", "Limpieza", "m2", 5))
    with pytest.raises(CatalogoIlegible, match="súbelo por partes"):
        _leer(("Clave", "Concepto", "Unidad", "Cantidad"), *((i, "Algo", "m2", 1) for i in range(RENGLONES_MAXIMOS + 1)))


def test_mas_hondo_que_el_tope_se_queda_en_el_ultimo_nivel() -> None:
    claves = [".".join("1" * n) for n in range(1, PROFUNDIDAD_MAXIMA + 3)]
    c = _leer(("Clave", "Concepto", "Unidad", "Cantidad"), *((k, f"Partida {k}", None, None) for k in claves), ("x", "Algo", "m2", 1))
    assert max(r.nivel for r in c.renglones) == PROFUNDIDAD_MAXIMA


def test_una_partida_vacia_no_entra() -> None:
    c = _leer(("Clave", "Concepto", "Unidad", "Cantidad"), ("1", "Herrería", None, None), ("2", "Pintura", None, None), ("2.1", "Vinílica", "m2", 1))
    assert _arbol(c) == [("2", "Pintura", None, None), ("2.1", "  Vinílica", "m2", D(1))]
    assert _fuera(c) == [(2, "No trae conceptos", False)]
