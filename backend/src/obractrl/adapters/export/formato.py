"""Lo que comparten los archivos de un presupuesto: cómo se escriben las cifras, el PDF y las celdas de Excel."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from html import escape
from typing import Any

from openpyxl.cell.cell import (  # type: ignore[import-untyped, unused-ignore]
    ILLEGAL_CHARACTERS_RE,
)
from openpyxl.styles import (  # type: ignore[import-untyped, unused-ignore]
    Alignment,
    Font,
    PatternFill,
)
from openpyxl.utils import (  # type: ignore[import-untyped, unused-ignore]
    get_column_letter,
)

from obractrl.adapters.export.pdf import MotorDePdfNoDisponible
from obractrl.domain.presupuesto.sobrecosto import ConceptoDeSobrecosto
from obractrl.domain.shared.diccionario import CategoriaExplosion

__all__ = [
    "CARGOS", "CATEGORIAS", "FONDO", "FORMATO_CANTIDAD", "FORMATO_MXN", "NEGRITA", "anchos", "cantidad", "costo", "dia_en_mexico", "documento_html",
    "encabezar", "escribir", "fecha", "formato_de_costo", "html_a_pdf", "mxn", "pct",
]

FORMATO_MXN = '"$"#,##0.00'
FORMATO_CANTIDAD = "#,##0.00####"
NEGRITA = Font(bold=True)
FONDO = PatternFill("solid", fgColor="F3F4F6")

CATEGORIAS = {
    CategoriaExplosion.MATERIAL: "Materiales",
    CategoriaExplosion.MANO_OBRA: "Mano de obra",
    CategoriaExplosion.DESTAJO: "Destajo",
    CategoriaExplosion.TRABAJO: "Trabajos",
    CategoriaExplosion.SUBCONTRATO: "Subcontrato",
    CategoriaExplosion.EQUIPO: "Equipo",
    CategoriaExplosion.FLETE: "Fletes",
    CategoriaExplosion.AUXILIAR: "Auxiliares",
    CategoriaExplosion.MATRIZ: "Matrices",
}
CARGOS = {
    ConceptoDeSobrecosto.INDIRECTOS: "Indirectos",
    ConceptoDeSobrecosto.FINANCIAMIENTO: "Financiamiento",
    ConceptoDeSobrecosto.UTILIDAD: "Utilidad",
    ConceptoDeSobrecosto.CARGOS: "Cargos adicionales",
}

_ESTILOS = """
@page { size: %s; margin: 15mm 14mm 17mm;
        @bottom-right { content: "Página " counter(page) " de " counter(pages); font: 7.5pt "Helvetica", "DejaVu Sans", sans-serif; color: #666; } }
body { font-family: "Helvetica", "DejaVu Sans", sans-serif; font-size: 8.5pt; color: #1a1a1a; }
h1 { font-size: 16pt; margin: 0; }
h2 { font-size: 12pt; margin: 8mm 0 1mm; page-break-after: avoid; }
.org { font-size: 11pt; font-weight: bold; }
.datos { margin: 4mm 0 5mm; }
.datos td { padding: 0.5mm 6mm 0.5mm 0; }
.et, .nota { color: #555; }
.nota { margin: 0 0 3mm; page-break-after: avoid; }
.corta { line-clamp: 2; }
table.lineas { width: 100%%; border-collapse: collapse; table-layout: fixed; }
.lineas th { text-align: left; font-size: 7pt; color: #555; font-weight: normal; border-bottom: 0.6pt solid #999; padding: 0.8mm 1.2mm; }
.lineas td { padding: 0.9mm 1.2mm; vertical-align: top; overflow-wrap: anywhere; }
.lineas tr { page-break-inside: avoid; }
.grupo td { font-weight: bold; padding-top: 1.8mm; page-break-after: avoid; }
.suma td { border-top: 0.4pt solid #ccc; color: #444; }
.total td { font-weight: bold; border-top: 0.8pt solid #333; }
.num { text-align: right !important; white-space: nowrap; }
"""


def mxn(valor: Decimal | None) -> str:
    return _moneda(valor, 2)


def costo(valor: Decimal | None) -> str:
    return _moneda(valor, 4 if _pasa_de_centavos(valor) else 2)


def formato_de_costo(valor: Decimal | None) -> str:
    return '"$"#,##0.0000' if _pasa_de_centavos(valor) else FORMATO_MXN


def _pasa_de_centavos(valor: Decimal | None) -> bool:
    """A dos decimales, el litro de agua a $0.0952 se leería como otro costo."""
    return valor is not None and valor != round(valor, 2)


def _moneda(valor: Decimal | None, decimales: int) -> str:
    return "" if valor is None else f"{'−' if valor < 0 else ''}${abs(valor):,.{decimales}f}"


def cantidad(valor: Decimal | None) -> str:
    """Hasta seis decimales, sin ceros de relleno."""
    if valor is None:
        return ""
    entero, _, decimales = f"{valor:,.6f}".partition(".")
    decimales = decimales.rstrip("0")
    return f"{entero}.{decimales}" if decimales else entero


def pct(valor: Decimal) -> str:
    return f"{valor.normalize():f} %"


def fecha(valor: date) -> str:
    return f"{valor:%d/%m/%Y}"


def dia_en_mexico(momento: datetime) -> date:
    return momento.astimezone(timezone(timedelta(hours=-6))).date()


def documento_html(
    *, titulo: str, nombre: str, organizacion: str | None, datos: Iterable[tuple[str, str]], partes: Iterable[str], estilos: str = "", pagina: str = "Letter"
) -> str:
    """`nombre` es el que muestra el lector de PDF. `partes` ya viene en HTML."""
    filas = "".join(f'<tr><td class="et">{escape(k)}</td><td>{escape(v)}</td></tr>' for k, v in datos)
    return "".join(
        (
            f'<html lang="es"><head><title>{escape(nombre)}</title><style>{_ESTILOS % pagina}{estilos}</style></head><body>',
            f'<div class="org">{escape(organizacion or "")}</div><h1>{escape(titulo)}</h1><table class="datos">{filas}</table>',
            *partes,
            "</body></html>",
        )
    )


def html_a_pdf(html: str) -> bytes:
    try:
        from weasyprint import HTML  # noqa: PLC0415 — ver `export/pdf.py`
    except Exception as exc:  # noqa: BLE001 — cffi levanta OSError, no ImportError
        raise MotorDePdfNoDisponible(f"El servidor no puede generar PDF: faltan las bibliotecas de WeasyPrint ({type(exc).__name__}).") from exc
    return bytes(HTML(string=html).write_pdf())


def escribir(hoja: Any, fila: int, columna: int, valor: Any, *, fuente: Font | None = None, formato: str | None = None, en_varias_lineas: bool = False) -> None:
    """Una celda de Excel. Lo que alguien tecleó es texto aunque empiece con «=»."""
    texto = isinstance(valor, str)
    celda = hoja.cell(row=fila, column=columna, value=ILLEGAL_CHARACTERS_RE.sub(" ", valor) if texto else valor)
    if texto:
        celda.data_type = "s"
        celda.alignment = Alignment(wrap_text=en_varias_lineas, vertical="top")
    if fuente is not None:
        celda.font = fuente
    if formato is not None:
        celda.number_format = formato


def encabezar(hoja: Any, *, titulo: str, organizacion: str | None, datos: Iterable[tuple[str, str]]) -> int:
    """De quién es y qué es. Devuelve la primera fila libre, después de una en blanco."""
    escribir(hoja, 1, 1, organizacion or "", fuente=NEGRITA)
    escribir(hoja, 2, 1, titulo, fuente=Font(bold=True, size=14))
    fila = 3
    for k, v in datos:
        escribir(hoja, fila, 1, k)
        escribir(hoja, fila, 2, v)
        fila += 1
    return fila + 1


def anchos(hoja: Any, de: Sequence[int]) -> None:
    for i, ancho in enumerate(de, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = ancho
