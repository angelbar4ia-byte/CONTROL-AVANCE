"""El análisis de los precios unitarios en PDF y en Excel: una tarjeta por precio y, al final, las de sus auxiliares.

Lleva costos y sobrecosto. No es la cotización, que solo lleva precios de venta.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from html import escape
from io import BytesIO

from openpyxl import Workbook  # type: ignore[import-untyped, unused-ignore]

from obractrl.adapters.export.formato import (
    CARGOS,
    CATEGORIAS,
    FONDO,
    FORMATO_CANTIDAD,
    NEGRITA,
    anchos,
    cantidad,
    costo,
    documento_html,
    encabezar,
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

__all__ = ["analisis_a_html", "analisis_a_pdf", "analisis_a_xlsx"]

_COLUMNAS = ("Clave", "Descripción", "Unidad", "Cantidad", "Costo", "Importe")
_TITULO = "Análisis de precios unitarios"
_AUXILIARES = "Auxiliares"
_DE_LOS_AUXILIARES = "Con los costos de hoy del catálogo."
_SIN_ANALISIS = "Sin análisis"

_ESTILOS = """
.tarjeta { margin-bottom: 6mm; page-break-inside: avoid; }
.titulo { border-top: 1.2pt solid #333; padding: 1.6mm 1.2mm 1.2mm; page-break-after: avoid; }
.titulo b { font-size: 9.5pt; }
.titulo p { margin: 0.8mm 0 0; white-space: pre-line; }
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
            filas += [(f"{CARGOS[c.concepto]} {pct(c.pct)}", c.importe, False) for c in p.desglose.cargos if c.pct is not None]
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
    return CATEGORIAS[g.categoria] + ("" if g.pct is None else f" ({pct(g.pct)})")


def _tarjeta(p: PrecioAnalizado, d: AnalisisDePrecios) -> str:
    filas: list[str] = []
    for g in p.analisis.grupos:
        filas.append(f'<tr class="grupo"><td colspan="6">{CATEGORIAS[g.categoria]}</td></tr>')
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
    partes = [_tarjeta(p, d) for p in d.precios]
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
    return documento_html(titulo=_TITULO, nombre=d.nombre, organizacion=d.organizacion, datos=d.datos, partes=partes, estilos=_ESTILOS)


def analisis_a_pdf(d: AnalisisDePrecios) -> bytes:
    return html_a_pdf(analisis_a_html(d))


def analisis_a_xlsx(d: AnalisisDePrecios) -> bytes:
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None  # noqa: S101 — Workbook() siempre crea una hoja
    hoja.title = "Precios unitarios"
    _tarjetas_en(hoja, encabezar(hoja, titulo=_TITULO, organizacion=d.organizacion, datos=d.datos), d.precios, d)
    if d.auxiliares:
        otra = libro.create_sheet(_AUXILIARES)
        escribir(otra, 1, 1, _DE_LOS_AUXILIARES)
        _tarjetas_en(otra, 3, d.auxiliares, d)
    if d.sin_analisis:
        otra = libro.create_sheet(_SIN_ANALISIS)
        for i, titulo in enumerate(("Nº", "Clave", "Descripción", "Motivo"), start=1):
            escribir(otra, 1, i, titulo, fuente=NEGRITA)
        for fila, s in enumerate(d.sin_analisis, start=2):
            for i, texto in enumerate((", ".join(s.numeros), s.clave or "", s.descripcion, s.motivo), start=1):
                escribir(otra, fila, i, texto, en_varias_lineas=i == 3)
        anchos(otra, (12, 20, 70, 34))
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _tarjetas_en(hoja: object, fila: int, tarjetas: Sequence[PrecioAnalizado], d: AnalisisDePrecios) -> None:
    for p in tarjetas:
        titulo, nota = _titulo(p)
        escribir(hoja, fila, 1, titulo, fuente=NEGRITA)
        for columna in range(1, 7):
            hoja.cell(row=fila, column=columna).fill = FONDO  # type: ignore[attr-defined]
        for texto in (p.descripcion, nota):
            if texto:
                fila += 1
                escribir(hoja, fila, 2, texto, en_varias_lineas=True)
        fila += 1
        for i, columna_de in enumerate(_COLUMNAS, start=1):
            escribir(hoja, fila, i, columna_de, fuente=NEGRITA)
        for g in p.analisis.grupos:
            fila += 1
            escribir(hoja, fila, 1, CATEGORIAS[g.categoria], fuente=NEGRITA)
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
            escribir(hoja, fila, 2, etiqueta, fuente=NEGRITA if es_total else None)
            escribir(hoja, fila, 6, "Sin costo" if valor is None else valor, fuente=NEGRITA if es_total else None, formato=formato_de_costo(valor))
        fila += 2
    anchos(hoja, (18, 64, 12, 14, 16, 16))
