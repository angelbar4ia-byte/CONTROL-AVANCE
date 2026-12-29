"""El análisis de los precios unitarios en PDF y en Excel: una tarjeta por precio y, al final, las de sus auxiliares.

Lleva costos y sobrecosto. No es la cotización, que solo lleva precios de venta.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from html import escape
from io import BytesIO

from openpyxl import Workbook  # type: ignore[import-untyped, unused-ignore]
from openpyxl.styles import (  # type: ignore[import-untyped, unused-ignore]
    Font,
    PatternFill,
)

from obractrl.adapters.export.formato import (
    FORMATO_CANTIDAD,
    cantidad,
    costo,
    escribir,
    formato_de_costo,
    html_a_pdf,
    pct,
)
from obractrl.application.casos_uso.analisis_de_precios import (
    AnalisisDePrecios,
    PrecioAnalizado,
)
from obractrl.domain.presupuesto.analisis import GrupoDeAnalisis, LineaDeAnalisis
from obractrl.domain.presupuesto.sobrecosto import ConceptoDeSobrecosto
from obractrl.domain.shared.diccionario import CategoriaExplosion

__all__ = ["analisis_a_html", "analisis_a_pdf", "analisis_a_xlsx"]

_CATEGORIAS = {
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
_CARGOS = {
    ConceptoDeSobrecosto.INDIRECTOS: "Indirectos",
    ConceptoDeSobrecosto.FINANCIAMIENTO: "Financiamiento",
    ConceptoDeSobrecosto.UTILIDAD: "Utilidad",
    ConceptoDeSobrecosto.CARGOS: "Cargos adicionales",
}
_COLUMNAS = ("Clave", "Descripción", "Unidad", "Cantidad", "Costo", "Importe")
_AUXILIARES = "Auxiliares"
_DE_LOS_AUXILIARES = "Con los costos de hoy del catálogo."
_SIN_ANALISIS = "Sin análisis"

_ESTILOS = """
@page { size: Letter; margin: 15mm 14mm 17mm;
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
.tarjeta { margin-bottom: 6mm; page-break-inside: avoid; }
.titulo { border-top: 1.2pt solid #333; padding: 1.6mm 1.2mm 1.2mm; page-break-after: avoid; }
.titulo b { font-size: 9.5pt; }
.titulo p { margin: 0.8mm 0 0; white-space: pre-line; }
table.lineas { width: 100%; border-collapse: collapse; table-layout: fixed; }
.lineas th { text-align: left; font-size: 7pt; color: #555; font-weight: normal; border-bottom: 0.6pt solid #999; padding: 0.8mm 1.2mm; }
.lineas td { padding: 0.9mm 1.2mm; vertical-align: top; overflow-wrap: anywhere; }
.lineas tr { page-break-inside: avoid; }
.grupo td { font-weight: bold; padding-top: 1.8mm; page-break-after: avoid; }
.suma td { border-top: 0.4pt solid #ccc; color: #444; }
.total td { font-weight: bold; border-top: 0.8pt solid #333; }
.num { text-align: right !important; white-space: nowrap; }
"""
_ANCHOS = "".join(f'<col style="width:{ancho}">' for ancho in ("27mm", "auto", "16mm", "20mm", "23mm", "25mm"))
_ENCABEZADO = "".join(f"<th{' class=num' * (i > 2)}>{titulo}</th>" for i, titulo in enumerate(_COLUMNAS))


def _cierre(p: PrecioAnalizado) -> list[tuple[str, Decimal | None, bool]]:
    """De la suma de los grupos al precio: etiqueta, importe y si es un total. Sin importe: un auxiliar en el que nada tiene costo."""
    a = p.analisis
    filas: list[tuple[str, Decimal | None, bool]] = [("Redondeo", a.redondeo, False), ("Diferencia con su precio", a.diferencia, False)]
    filas = [f for f in filas if f[1]]
    filas.append(("Costo directo", a.costo or None, True))
    if p.desglose is not None and p.venta is not None:
        if p.desglose.cargos:
            filas += [(f"{_CARGOS[c.concepto]} {pct(c.pct)}", c.importe, False) for c in p.desglose.cargos if c.pct is not None]
        else:
            filas.append((f"Sobrecosto {pct(p.desglose.sobrecosto_pct)}", p.venta - a.costo, False))
        filas.append(("Precio de venta", p.venta, True))
    return filas


def _titulo(p: PrecioAnalizado) -> tuple[str, str]:
    """Con qué se identifica y, si hace falta, una nota."""
    numeros = f"Nº {', '.join(p.numeros)}" if p.numeros else None
    nota = f"En nuestro catálogo: {p.concepto}" if p.concepto else ""
    if p.otros_costos:
        nota = f"En estos precios entró con {' y '.join(costo(c) for c in p.otros_costos)}"
    return " · ".join(x for x in (numeros, p.clave, p.unidad) if x), nota


def _del_catalogo(x: LineaDeAnalisis, d: AnalisisDePrecios) -> tuple[str, str]:
    suyo = d.catalogo.get((str(x.renglon.tipo_hijo), x.renglon.clave), {})
    return suyo.get("descripcion") or "", suyo.get("unidad") or ""


def _subtotal(g: GrupoDeAnalisis) -> str:
    return _CATEGORIAS[g.categoria] + ("" if g.pct is None else f" ({pct(g.pct)})")


def _tarjeta(p: PrecioAnalizado, d: AnalisisDePrecios) -> str:
    filas: list[str] = []
    for g in p.analisis.grupos:
        filas.append(f'<tr class="grupo"><td colspan="6">{_CATEGORIAS[g.categoria]}</td></tr>')
        for x in g.lineas:
            descripcion, unidad = _del_catalogo(x, d)
            filas.append(
                f'<tr><td>{escape(x.renglon.clave)}</td><td>{escape(descripcion)}</td><td>{escape(unidad)}</td>'
                f'<td class="num">{cantidad(x.renglon.cantidad)}</td><td class="num">{costo(x.renglon.costo) or "Sin costo"}</td>'
                f'<td class="num">{costo(x.importe)}</td></tr>'
            )
        if g.importe is not None:
            filas.append(f'<tr class="suma"><td colspan="5" class="num">{_subtotal(g)}</td><td class="num">{costo(g.importe)}</td></tr>')
    for etiqueta, valor, es_total in _cierre(p):
        filas.append(f'<tr class="{"total" if es_total else "cargo"}"><td colspan="5" class="num">{etiqueta}</td><td class="num">{costo(valor) or "Sin costo"}</td></tr>')
    titulo, nota = _titulo(p)
    if nota:
        nota = f'<p class="et">{escape(nota)}</p>'
    return (
        f'<div class="tarjeta"><div class="titulo"><b>{escape(titulo)}</b><p>{escape(p.descripcion)}</p>{nota}</div>'
        f'<table class="lineas"><colgroup>{_ANCHOS}</colgroup><thead><tr>{_ENCABEZADO}</tr></thead><tbody>{"".join(filas)}</tbody></table></div>'
    )


def analisis_a_html(d: AnalisisDePrecios) -> str:
    """Función pura: sin PDF y sin base."""
    datos = "".join(f'<tr><td class="et">{escape(k)}</td><td>{escape(v)}</td></tr>' for k, v in d.datos)
    partes = [
        f'<html lang="es"><head><title>{escape(d.nombre)}</title><style>{_ESTILOS}</style></head><body>',
        f'<div class="org">{escape(d.organizacion or "")}</div><h1>Análisis de precios unitarios</h1><table class="datos">{datos}</table>',
        *(_tarjeta(p, d) for p in d.precios),
    ]
    if d.auxiliares:
        partes += [f'<h2>{_AUXILIARES}</h2><p class="nota">{_DE_LOS_AUXILIARES}</p>', *(_tarjeta(p, d) for p in d.auxiliares)]
    if d.sin_analisis:
        filas = "".join(
            f'<tr><td>{escape(", ".join(s.numeros))}</td><td>{escape(s.clave or "")}</td>'
            f'<td><div class="corta">{escape(s.descripcion)}</div></td><td>{escape(s.motivo)}</td></tr>'
            for s in d.sin_analisis
        )
        partes.append(
            f'<h2>{_SIN_ANALISIS}</h2><table class="lineas"><colgroup><col style="width:20mm"><col style="width:27mm"><col><col style="width:32mm"></colgroup>'
            f"<thead><tr><th>Nº</th><th>Clave</th><th>Descripción</th><th>Motivo</th></tr></thead><tbody>{filas}</tbody></table>"
        )
    return "".join([*partes, "</body></html>"])


def analisis_a_pdf(d: AnalisisDePrecios) -> bytes:
    return html_a_pdf(analisis_a_html(d))


_NEGRITA = Font(bold=True)
_FONDO = PatternFill("solid", fgColor="F3F4F6")


def analisis_a_xlsx(d: AnalisisDePrecios) -> bytes:
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None  # noqa: S101 — Workbook() siempre crea una hoja
    hoja.title = "Precios unitarios"
    escribir(hoja, 1, 1, d.organizacion or "", fuente=_NEGRITA)
    escribir(hoja, 2, 1, "Análisis de precios unitarios", fuente=Font(bold=True, size=14))
    for fila, (k, v) in enumerate(d.datos, start=3):
        escribir(hoja, fila, 1, k)
        escribir(hoja, fila, 2, v)
    _tarjetas_en(hoja, 4 + len(d.datos), d.precios, d)
    if d.auxiliares:
        otra = libro.create_sheet(_AUXILIARES)
        escribir(otra, 1, 1, _DE_LOS_AUXILIARES)
        _tarjetas_en(otra, 3, d.auxiliares, d)
    if d.sin_analisis:
        otra = libro.create_sheet(_SIN_ANALISIS)
        for i, titulo in enumerate(("Nº", "Clave", "Descripción", "Motivo"), start=1):
            escribir(otra, 1, i, titulo, fuente=_NEGRITA)
        for fila, s in enumerate(d.sin_analisis, start=2):
            for i, texto in enumerate((", ".join(s.numeros), s.clave or "", s.descripcion, s.motivo), start=1):
                escribir(otra, fila, i, texto, en_varias_lineas=i == 3)
        _anchos(otra, (12, 20, 70, 34))
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _anchos(hoja: object, anchos: Sequence[int]) -> None:
    for letra, ancho in zip("ABCDEF", anchos, strict=False):
        hoja.column_dimensions[letra].width = ancho  # type: ignore[attr-defined]


def _tarjetas_en(hoja: object, fila: int, tarjetas: Sequence[PrecioAnalizado], d: AnalisisDePrecios) -> None:
    for p in tarjetas:
        titulo, nota = _titulo(p)
        escribir(hoja, fila, 1, titulo, fuente=_NEGRITA)
        for columna in range(1, 7):
            hoja.cell(row=fila, column=columna).fill = _FONDO  # type: ignore[attr-defined]
        for texto in (p.descripcion, nota):
            if texto:
                fila += 1
                escribir(hoja, fila, 2, texto, en_varias_lineas=True)
        fila += 1
        for i, columna_de in enumerate(_COLUMNAS, start=1):
            escribir(hoja, fila, i, columna_de, fuente=_NEGRITA)
        for g in p.analisis.grupos:
            fila += 1
            escribir(hoja, fila, 1, _CATEGORIAS[g.categoria], fuente=_NEGRITA)
            for x in g.lineas:
                fila += 1
                descripcion, unidad = _del_catalogo(x, d)
                escribir(hoja, fila, 1, x.renglon.clave)
                escribir(hoja, fila, 2, descripcion, en_varias_lineas=True)
                escribir(hoja, fila, 3, unidad)
                escribir(hoja, fila, 4, x.renglon.cantidad, formato=FORMATO_CANTIDAD)
                escribir(hoja, fila, 5, "Sin costo" if x.renglon.costo is None else x.renglon.costo, formato=formato_de_costo(x.renglon.costo))
                escribir(hoja, fila, 6, x.importe, formato=formato_de_costo(x.importe))
            if g.importe is not None:
                fila += 1
                escribir(hoja, fila, 2, _subtotal(g))
                escribir(hoja, fila, 6, g.importe, formato=formato_de_costo(g.importe))
        for etiqueta, valor, es_total in _cierre(p):
            fila += 1
            escribir(hoja, fila, 2, etiqueta, fuente=_NEGRITA if es_total else None)
            escribir(hoja, fila, 6, "Sin costo" if valor is None else valor, fuente=_NEGRITA if es_total else None, formato=formato_de_costo(valor))
        fila += 2
    _anchos(hoja, (18, 64, 12, 14, 16, 16))
