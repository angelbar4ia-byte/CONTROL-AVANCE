"""La cotización de una hoja en PDF y en Excel (0227): lo que recibe el cliente.

Solo lleva precios de venta: el costo directo, el factor y los porcentajes no salen de aquí. Cero aritmética: las cifras son las que
se guardaron al emitirla.
"""

from __future__ import annotations

from decimal import Decimal
from html import escape
from io import BytesIO
from typing import Any

from openpyxl import Workbook  # type: ignore[import-untyped, unused-ignore]
from openpyxl.styles import Font  # type: ignore[import-untyped, unused-ignore]

from obractrl.adapters.export.formato import (
    FORMATO_CANTIDAD,
    FORMATO_MXN,
    cantidad,
    dia_en_mexico,
    escribir,
    fecha,
    html_a_pdf,
    mxn,
    pct,
)

__all__ = ["cotizacion_a_html", "cotizacion_a_pdf", "cotizacion_a_xlsx"]

_ESTILOS = """
@page { size: Letter; margin: 16mm 14mm 18mm;
        @bottom-right { content: "Página " counter(page) " de " counter(pages); font: 7.5pt "Helvetica", "DejaVu Sans", sans-serif; color: #666; } }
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


def _renglones(c: dict[str, Any], *, solo_partidas: bool) -> list[dict[str, Any]]:
    """Por partidas: las de primer nivel, y los conceptos que van sueltos en la raíz para que sume."""
    return [r for r in c["renglones"] if not solo_partidas or r["nivel"] == 0]


def _datos(c: dict[str, Any]) -> list[tuple[str, str]]:
    datos = [("Cliente", c["cliente"]), ("Proyecto", c["nombre"]), ("Fecha", fecha(dia_en_mexico(c["creada_en"])))]
    if c["vence_en"] is not None:
        datos.append(("Válida hasta", fecha(c["vence_en"])))
    return datos


def _totales(c: dict[str, Any]) -> list[tuple[str, Decimal]]:
    if c["iva_pct"] is None:
        return [("Total más IVA", c["total"])]
    return [("Subtotal", c["subtotal"]), (f"IVA {pct(c['iva_pct'])}", c["iva"]), ("Total", c["total"])]


def cotizacion_a_html(c: dict[str, Any], *, solo_partidas: bool = False) -> str:
    """Función pura: sin PDF y sin base."""
    datos = "".join(f'<tr><td class="et">{escape(k)}</td><td>{escape(v)}</td></tr>' for k, v in _datos(c))
    filas = []
    for r in _renglones(c, solo_partidas=solo_partidas):
        partida = r["tipo"] == "partida"
        clave = f'<div class="clave">{escape(r["clave"])}</div>' if r["clave"] else ""
        medidas = (
            ""
            if solo_partidas
            else f'<td>{escape(r["unidad"] or "")}</td><td class="num">{cantidad(r["cantidad"])}</td><td class="num">{mxn(r["precio_unitario"])}</td>'
        )
        filas.append(
            f'<tr class="{"partida" if partida and not solo_partidas else "concepto"}"><td>{escape(r["numero"])}</td>'
            f'<td>{escape(r["descripcion"])}{clave}</td>{medidas}<td class="num">{mxn(r["importe"])}</td></tr>'
        )
    columnas = "" if solo_partidas else '<th>Unidad</th><th class="num">Cantidad</th><th class="num">Precio unitario</th>'
    totales = _totales(c)
    pie = "".join(
        f'<tr class="{"total" if i == len(totales) - 1 else "parcial"}"><td>{escape(k)}</td><td class="num">{mxn(v)}</td></tr>'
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
    return html_a_pdf(cotizacion_a_html(c, solo_partidas=solo_partidas))


def cotizacion_a_xlsx(c: dict[str, Any], *, solo_partidas: bool = False) -> bytes:
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None  # noqa: S101 — Workbook() siempre crea una hoja
    hoja.title = c["folio"]
    negrita = Font(bold=True)

    escribir(hoja, 1, 1, c["organizacion"] or "", fuente=negrita)
    escribir(hoja, 2, 1, f"Cotización {c['folio']}", fuente=Font(bold=True, size=14))
    fila = 3
    for k, v in _datos(c):
        escribir(hoja, fila, 1, k)
        escribir(hoja, fila, 2, v)
        fila += 1
    encabezados = ["Nº", "Concepto", "Importe"] if solo_partidas else ["Nº", "Concepto", "Clave", "Unidad", "Cantidad", "Precio unitario", "Importe"]
    ultima = len(encabezados)
    fila += 1
    for i, titulo in enumerate(encabezados, start=1):
        escribir(hoja, fila, i, titulo, fuente=negrita)
    hoja.freeze_panes = hoja.cell(row=fila + 1, column=1)
    for r in _renglones(c, solo_partidas=solo_partidas):
        fila += 1
        fuente = negrita if r["tipo"] == "partida" and not solo_partidas else None
        escribir(hoja, fila, 1, r["numero"], fuente=fuente)
        escribir(hoja, fila, 2, r["descripcion"], fuente=fuente, en_varias_lineas=True)
        if not solo_partidas:
            escribir(hoja, fila, 3, r["clave"] or "", fuente=fuente)
        if not solo_partidas and r["tipo"] == "concepto":
            escribir(hoja, fila, 4, r["unidad"] or "")
            escribir(hoja, fila, 5, r["cantidad"], formato=FORMATO_CANTIDAD)
            escribir(hoja, fila, 6, r["precio_unitario"], formato=FORMATO_MXN)
        escribir(hoja, fila, ultima, r["importe"], fuente=fuente, formato=FORMATO_MXN)
    fila += 1
    for k, valor in _totales(c):
        fila += 1
        escribir(hoja, fila, ultima - 1, k, fuente=negrita)
        escribir(hoja, fila, ultima, valor, fuente=negrita, formato=FORMATO_MXN)
    if c["condiciones"]:
        escribir(hoja, fila + 2, 1, "Condiciones", fuente=negrita)
        escribir(hoja, fila + 3, 2, c["condiciones"], en_varias_lineas=True)
    for letra, ancho in zip("ABCDEFG", (12, 60, 18, 16, 14, 18, 18), strict=True):
        hoja.column_dimensions[letra].width = ancho
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
