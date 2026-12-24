"""Lo que comparten los archivos de un presupuesto: cómo se escriben las cifras, el PDF y las celdas de Excel."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from openpyxl.cell.cell import (  # type: ignore[import-untyped, unused-ignore]
    ILLEGAL_CHARACTERS_RE,
)
from openpyxl.styles import Alignment, Font  # type: ignore[import-untyped, unused-ignore]

from obractrl.adapters.export.pdf import MotorDePdfNoDisponible

__all__ = ["FORMATO_CANTIDAD", "FORMATO_MXN", "cantidad", "costo", "dia_en_mexico", "escribir", "fecha", "formato_de_costo", "html_a_pdf", "mxn", "pct"]

FORMATO_MXN = '"$"#,##0.00'
FORMATO_CANTIDAD = "#,##0.00####"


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
