"""El Excel de un cliente, tal como llega: hojas ocultas, formato de más y tamaños mal anotados."""

from __future__ import annotations

import io
import re
import zipfile
from decimal import Decimal

import openpyxl
import pytest

from obractrl.adapters.excel.catalogo_del_cliente import leer_libro_del_cliente
from obractrl.adapters.excel.lector import ErrorDeArchivo

D = Decimal


def _guardar(libro: openpyxl.Workbook) -> bytes:
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _catalogo() -> bytes:
    libro = openpyxl.Workbook()
    libro.active.title = "Portada"
    libro.active["A1"] = "Proyecto"
    oculta = libro.create_sheet("Oculta")
    oculta.sheet_state = "hidden"
    oculta.append(["Clave", "Concepto", "Unidad", "Cantidad"])
    hoja = libro.create_sheet("Catálogo")
    hoja.append(["Clave", "Descripción", "Unidad", "Cantidad"])
    for clave, cantidad in ((1.1, 12.345678), (1.2, 1250)):
        hoja.append([clave, " Limpieza_x000D_\nde terreno ", "m2", cantidad])
        hoja.cell(hoja.max_row, 1).number_format = "0.00"
        hoja.cell(hoja.max_row, 4).number_format = "#,##0.00"
    # Formato suelto en la última fila que admite Excel.
    hoja.cell(row=1_048_576, column=3).font = openpyxl.styles.Font(bold=True)
    return _guardar(libro)


def test_lee_la_hoja_del_catalogo_con_los_numeros_como_se_ven() -> None:
    libro = leer_libro_del_cliente(_catalogo())
    assert (libro.hojas, libro.hoja) == (("Portada", "Catálogo"), "Catálogo")
    assert libro.filas == [
        (1, ["Clave", "Descripción", "Unidad", "Cantidad"]),
        (2, [D("1.10"), "Limpieza \nde terreno", "m2", D("12.345678")]),
        (3, [D("1.20"), "Limpieza \nde terreno", "m2", D("1250.00")]),
    ]
    assert str(libro.filas[1][1][0]) == "1.10"
    assert leer_libro_del_cliente(_catalogo(), "Portada").filas == [(1, ["Proyecto"])]


def test_no_se_queda_corto_si_el_programa_anoto_mal_el_tamano() -> None:
    salida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_catalogo())) as original, zipfile.ZipFile(salida, "w") as copia:
        for nombre in original.namelist():
            copia.writestr(nombre, re.sub(rb'<dimension ref="[^"]*"', b'<dimension ref="A1"', original.read(nombre)))
    assert len(leer_libro_del_cliente(salida.getvalue()).filas) == 3


@pytest.mark.parametrize(
    ("contenido", "hoja", "motivo"),
    [
        (b"", None, "vac"), (b"clave,concepto", None, "no es un Excel"), (bytes.fromhex("d0cf11e0a1b11ae1"), None, "guárdalo como .xlsx"),
        (b"PK\x03\x04roto", None, ""), (_catalogo(), "Oculta", "no tiene la hoja «Oculta»"),
    ],
)
def test_dice_por_que_no_se_puede_leer(contenido: bytes, hoja: str | None, motivo: str) -> None:
    with pytest.raises(ErrorDeArchivo, match=motivo):
        leer_libro_del_cliente(contenido, hoja)
