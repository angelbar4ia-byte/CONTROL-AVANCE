"""La cotización de una hoja en PDF y en Excel (0227): lo que recibe el cliente.

Solo lleva precios de venta: el costo directo, el factor y los porcentajes no salen de aquí. Cero aritmética: las cifras son las que
se guardaron al emitirla.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from html import escape
from io import BytesIO
from typing import Any

from openpyxl import Workbook  # type: ignore[import-untyped, unused-ignore]
from openpyxl.styles import Alignment, Font  # type: ignore[import-untyped, unused-ignore]

from obractrl.adapters.export.pdf import MotorDePdfNoDisponible

__all__ = ["cotizacion_a_html", "cotizacion_a_pdf", "cotizacion_a_xlsx"]

_MXN = '"$"#,##0.00'
_ESTILOS = """
@page { size: Letter; margin: 16mm 14mm 18mm;
        @bottom-right { content: "Página " counter(page) " de " counter(pages); font-size: 7.5pt; color: #666; } }
body { font-family: "Helvetica", "DejaVu Sans", sans-serif; font-size: 9pt; color: #1a1a1a; }
h1 { font-size: 17pt; margin: 0; }
.org { font-size: 11pt; font-weight: bold; }
.datos { margin: 5mm 0; width: 100%; }
.datos td { padding: 0.6mm 6mm 0.6mm 0; border: none; }
.datos .et { color: #666; width: 24mm; }
table.lineas { width: 100%; border-collapse: collapse; }
.lineas thead { display: table-header-group; }
.lineas th { text-align: left; font-size: 7.5pt; color: #444; border-bottom: 1pt solid #333; padding: 1.4mm; }
.lineas td { padding: 1.4mm; border-bottom: 0.4pt solid #ddd; vertical-align: top; }
.lineas tr { page-break-inside: avoid; }
.lineas tr.partida { page-break-after: avoid; }
.partida td { font-weight: bold; background: #f3f4f6; }
.num { text-align: right !important; white-space: nowrap; }
.clave { color: #666; font-size: 7.5pt; }
.totales { margin: 4mm 0 0 auto; border-collapse: collapse; page-break-inside: avoid; }
.totales td { padding: 1.2mm 1.4mm; }
.totales .total td { font-weight: bold; font-size: 11pt; border-top: 1pt solid #333; }
.condiciones { margin-top: 7mm; page-break-inside: avoid; }
.condiciones p { white-space: pre-line; margin: 1mm 0 0; }
"""


def _mxn(valor: Decimal | None) -> str:
    return "" if valor is None else f"${valor:,.2f}"


def _cantidad(valor: Decimal | None) -> str:
    """Hasta seis decimales, sin ceros de relleno."""
    if valor is None:
        return ""
    entero, _, decimales = f"{valor:,.6f}".partition(".")
    decimales = decimales.rstrip("0")
    return f"{entero}.{decimales}" if decimales else entero


def _pct(valor: Decimal) -> str:
    return f"{valor.normalize():f} %"


def _fecha(valor: date) -> str:
    return f"{valor:%d/%m/%Y}"


def _dia_de(c: dict[str, Any]) -> date:
    emitida = c["creada_en"]
    assert isinstance(emitida, datetime)
    return emitida.astimezone(timezone(timedelta(hours=-6))).date()


def _renglones(c: dict[str, Any], *, solo_partidas: bool) -> list[dict[str, Any]]:
    """Por partidas: las de primer nivel, y los conceptos que van sueltos en la raíz para que sume."""
    return [r for r in c["renglones"] if not solo_partidas or r["nivel"] == 0]


def _datos(c: dict[str, Any]) -> list[tuple[str, str]]:
    datos = [("Cliente", c["cliente"]), ("Proyecto", c["nombre"]), ("Fecha", _fecha(_dia_de(c)))]
    if c["vence_en"] is not None:
        datos.append(("Válida hasta", _fecha(c["vence_en"])))
    return datos


def _totales(c: dict[str, Any]) -> list[tuple[str, Decimal]]:
    if c["iva_pct"] is None:
        return [("Total más IVA", c["total"])]
    return [("Subtotal", c["subtotal"]), (f"IVA {_pct(c['iva_pct'])}", c["iva"]), ("Total", c["total"])]


def cotizacion_a_html(c: dict[str, Any], *, solo_partidas: bool = False) -> str:
    """Función pura: sin PDF y sin base."""
    datos = "".join(f'<tr><td class="et">{escape(k)}</td><td>{escape(v)}</td></tr>' for k, v in _datos(c))
    filas = []
    for r in _renglones(c, solo_partidas=solo_partidas):
        partida = r["tipo"] == "partida"
        clave = "" if partida or not r["clave"] else f'<div class="clave">{escape(r["clave"])}</div>'
        medidas = (
            ""
            if solo_partidas
            else f'<td>{escape(r["unidad"] or "")}</td><td class="num">{_cantidad(r["cantidad"])}</td><td class="num">{_mxn(r["precio_unitario"])}</td>'
        )
        filas.append(
            f'<tr class="{"partida" if partida and not solo_partidas else "concepto"}"><td>{escape(r["numero"])}</td>'
            f'<td>{escape(r["descripcion"])}{clave}</td>{medidas}<td class="num">{_mxn(r["importe"])}</td></tr>'
        )
    columnas = "" if solo_partidas else '<th>Unidad</th><th class="num">Cantidad</th><th class="num">Precio unitario</th>'
    totales = _totales(c)
    pie = "".join(
        f'<tr class="{"total" if i == len(totales) - 1 else "parcial"}"><td>{escape(k)}</td><td class="num">{_mxn(v)}</td></tr>'
        for i, (k, v) in enumerate(totales)
    )
    condiciones = f'<div class="condiciones"><strong>Condiciones</strong><p>{escape(c["condiciones"])}</p></div>' if c["condiciones"] else ""
    return (
        f'<html lang="es"><head><title>{escape(c["folio"])}</title><style>{_ESTILOS}</style></head><body>'
        f'<div class="org">{escape(c["organizacion"] or "")}</div><h1>Cotización {escape(c["folio"])}</h1>'
        f'<table class="datos">{datos}</table>'
        f'<table class="lineas"><thead><tr><th>Nº</th><th>Concepto</th>{columnas}<th class="num">Importe</th></tr></thead>'
        f'<tbody>{"".join(filas)}</tbody></table><table class="totales">{pie}</table>{condiciones}</body></html>'
    )


def cotizacion_a_pdf(c: dict[str, Any], *, solo_partidas: bool = False) -> bytes:
    try:
        from weasyprint import HTML  # noqa: PLC0415 — ver `export/pdf.py`
    except Exception as exc:  # noqa: BLE001 — cffi levanta OSError, no ImportError
        raise MotorDePdfNoDisponible(f"El servidor no puede generar PDF: faltan las bibliotecas de WeasyPrint ({type(exc).__name__}).") from exc
    return bytes(HTML(string=cotizacion_a_html(c, solo_partidas=solo_partidas)).write_pdf())


def cotizacion_a_xlsx(c: dict[str, Any], *, solo_partidas: bool = False) -> bytes:
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None  # noqa: S101 — Workbook() siempre crea una hoja
    hoja.title = c["folio"]
    negrita = Font(bold=True)

    def escribir(fila: int, columna: int, valor: Any, *, fuente: Font | None = None, formato: str | None = None) -> None:
        celda = hoja.cell(row=fila, column=columna, value=valor)
        if isinstance(valor, str):
            # Lo que alguien tecleó es texto aunque empiece con «=».
            celda.data_type = "s"
            celda.alignment = Alignment(wrap_text=columna == 2 and fila > 6, vertical="top")
        if fuente is not None:
            celda.font = fuente
        if formato is not None:
            celda.number_format = formato

    escribir(1, 1, c["organizacion"] or "", fuente=negrita)
    escribir(2, 1, f"Cotización {c['folio']}", fuente=Font(bold=True, size=14))
    fila = 3
    for k, v in _datos(c):
        escribir(fila, 1, k)
        escribir(fila, 2, v)
        fila += 1
    encabezados = ["Nº", "Concepto", "Importe"] if solo_partidas else ["Nº", "Concepto", "Clave", "Unidad", "Cantidad", "Precio unitario", "Importe"]
    ultima = len(encabezados)
    fila += 1
    for i, titulo in enumerate(encabezados, start=1):
        escribir(fila, i, titulo, fuente=negrita)
    hoja.freeze_panes = hoja.cell(row=fila + 1, column=1)
    for r in _renglones(c, solo_partidas=solo_partidas):
        fila += 1
        fuente = negrita if r["tipo"] == "partida" and not solo_partidas else None
        escribir(fila, 1, r["numero"], fuente=fuente)
        escribir(fila, 2, r["descripcion"], fuente=fuente)
        if not solo_partidas and r["tipo"] == "concepto":
            escribir(fila, 3, r["clave"] or "")
            escribir(fila, 4, r["unidad"] or "")
            escribir(fila, 5, r["cantidad"], formato="#,##0.00####")
            escribir(fila, 6, r["precio_unitario"], formato=_MXN)
        escribir(fila, ultima, r["importe"], fuente=fuente, formato=_MXN)
    fila += 1
    for k, valor in _totales(c):
        fila += 1
        escribir(fila, ultima - 1, k, fuente=negrita)
        escribir(fila, ultima, valor, fuente=negrita, formato=_MXN)
    if c["condiciones"]:
        escribir(fila + 2, 1, "Condiciones", fuente=negrita)
        escribir(fila + 3, 2, c["condiciones"])
    for letra, ancho in zip("ABCDEFG", (12, 60, 18, 16, 14, 18, 18), strict=True):
        hoja.column_dimensions[letra].width = ancho
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
