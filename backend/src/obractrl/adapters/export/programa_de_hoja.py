"""El programa de una hoja de presupuesto y sus suministros en PDF y en Excel (0234).

Lleva costos y no precios de venta: no es la cotización. En PDF los periodos van por bloques, y en cada bloque solo sale lo que se hace en él.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from html import escape
from io import BytesIO
from itertools import accumulate
from typing import Any

from openpyxl import Workbook  # type: ignore[import-untyped, unused-ignore]

from obractrl.adapters.export.formato import (
    CATEGORIAS,
    FONDO,
    FORMATO_CANTIDAD,
    FORMATO_MXN,
    NEGRITA,
    anchos,
    cantidad,
    documento_html,
    encabezar,
    escribir,
    fecha,
    html_a_pdf,
    mxn,
)
from obractrl.application.casos_uso.hojas_de_presupuesto import (
    como_lo_lee_el_cliente,
    datos_de_la_hoja,
)
from obractrl.application.casos_uso.programa_de_presupuesto import ProgramaDeHoja
from obractrl.domain.insumos.programado import Periodo
from obractrl.domain.presupuesto.hoja import (
    ErrorDeHoja,
    RenglonCalculado,
    TipoRenglon,
)
from obractrl.domain.presupuesto.programa import toca
from obractrl.domain.presupuesto.suministros import ProgramaDeSuministros, Suministro
from obractrl.domain.shared.diccionario import CategoriaExplosion

__all__ = ["programa_a_html", "programa_a_pdf", "programa_a_xlsx"]

Catalogo = Mapping[str, Mapping[str, Any]]
"""Descripción y unidad de cada insumo, por clave."""

_TITULO = "Programa de obra y suministros"
_PROGRAMA = "Programa de obra"
_SUMINISTROS = "Programa de suministros"
_SIN_DESGLOSAR = "Conceptos sin desglosar"
_POR_BLOQUE = 6
"""Los periodos que caben a lo ancho de la hoja con cifras de decenas de millones."""
_FILAS_MAXIMAS = 2500
"""Maquetar cada una toma unos 8 ms: con más, el navegador se cansa de esperar."""

_ESTILOS = """
body { font-size: 7.5pt; }
table.lineas { margin-bottom: 6mm; }
.lineas th { vertical-align: bottom; }
.lineas td { padding: 0.7mm 1.2mm; border-bottom: 0.3pt solid #e5e7eb; }
.partida td { font-weight: bold; background: #f3f4f6; page-break-after: avoid; }
.se-hace { background: #dbe7f7; }
"""


def _datos(p: ProgramaDeHoja) -> list[tuple[str, str]]:
    arranque = p.hoja["arranque"]
    return [*datos_de_la_hoja(p.hoja), ("Duración", _semanas(p.semanas)), ("Arranque", fecha(arranque) if arranque else "Sin fecha")]


def _semanas(n: int) -> str:
    return f"{n} semana{'s' * (n != 1)}"


def _conceptos(n: int) -> str:
    return f"{n} concepto{'s' * (n != 1)}"


def _notas(p: ProgramaDeHoja) -> list[str]:
    notas = []
    if p.sin_programar:
        notas.append(f"{_conceptos(p.sin_programar)} sin semanas propias ni de su partida: se reparten en toda la obra.")
    if p.resumen.sin_precio:
        notas.append(f"{_conceptos(p.resumen.sin_precio)} sin precio: no suman.")
    return notas


def _diferencia(s: ProgramaDeSuministros) -> str | None:
    e = s.explosion
    if not e.diferencia:
        return None
    return (
        f"Los suministros suman {mxn(e.total)} y el costo directo es {mxn(e.costo_directo)}. La diferencia de {mxn(e.diferencia)} viene de precios "
        "capturados a mano, matrices internas que cambiaron después o redondeo."
    )


def _por_categoria(suministros: Iterable[Suministro]) -> list[tuple[CategoriaExplosion, list[Suministro]]]:
    grupos: dict[CategoriaExplosion, list[Suministro]] = defaultdict(list)
    for x in suministros:
        grupos[x.insumo.categoria].append(x)
    return [(c, grupos[c]) for c in CATEGORIAS if c in grupos]


def _sumar(filas: Iterable[Sequence[Decimal]], cuantos: int) -> list[Decimal]:
    suma = [Decimal(0)] * cuantos
    for fila in filas:
        suma = [a + b for a, b in zip(suma, fila, strict=True)]
    return suma


def _pie_de_suministros(s: ProgramaDeSuministros) -> list[tuple[str, Decimal | None, list[Decimal]]]:
    """Etiqueta, total y por periodo."""
    filas: list[tuple[str, Decimal | None, list[Decimal]]] = []
    if any(s.sin_desglose):
        filas += [
            ("Insumos", sum(s.de_insumos, Decimal(0)), list(s.de_insumos)),
            (_SIN_DESGLOSAR, sum(s.sin_desglose, Decimal(0)), list(s.sin_desglose)),
        ]
    total = _sumar([s.de_insumos, s.sin_desglose], len(s.de_insumos))
    return [*filas, ("Total", s.explosion.total, total), ("Acumulado", None, list(accumulate(total)))]


# --- PDF ----------------------------------------------------------------------------------------------------------


def _encabezado(p: ProgramaDeHoja, bloque: range, fijas: Sequence[tuple[str, str, bool]]) -> str:
    """`fijas`: título, ancho y si es de números."""
    columnas = "".join(f'<col style="width:{ancho}">' for _, ancho, _ in fijas) + '<col style="width:25mm">' * len(bloque)
    titulos = "".join(f'<th class="{"num" if es_num else ""}">{titulo}</th>' for titulo, _, es_num in fijas)
    return f"<colgroup>{columnas}</colgroup><thead><tr>{titulos}{''.join(_periodo(p, p.periodos[i]) for i in bloque)}</tr></thead>"


def _periodo(p: ProgramaDeHoja, x: Periodo) -> str:
    dias = "".join(f"<br>{fecha(d)}" for d in p.fechas(x) if d is not None)
    return f'<th class="num"><b>{escape(x.etiqueta)}</b>{dias}</th>'


def _celdas(valores: Sequence[Decimal], bloque: range) -> str:
    return "".join(f'<td class="num">{mxn(valores[i] or None)}</td>' for i in bloque)


def _de_un_bloque(p: ProgramaDeHoja, bloque: range) -> list[RenglonCalculado]:
    """Los conceptos que se hacen en esos periodos y las partidas donde van."""
    salen = set()
    for r in p.renglones:
        en = toca(p.programa[r.id].ventana, p.periodos)
        if p.filas[r.id]["tipo"] == TipoRenglon.CONCEPTO and en.start < bloque.stop and bloque.start < en.stop:
            lugar = r.id
            while lugar is not None and lugar not in salen:
                salen.add(lugar)
                lugar = p.filas[lugar]["parent_id"]
    return [r for r in p.renglones if r.id in salen]


def _programa(p: ProgramaDeHoja, bloque: range) -> str:
    filas = []
    for r in _de_un_bloque(p, bloque):
        f = como_lo_lee_el_cliente(p.filas[r.id])
        montos = p.montos.por_renglon.get(r.id)
        es_partida = f["tipo"] == TipoRenglon.PARTIDA
        en = range(0) if es_partida else toca(p.programa[r.id].ventana, p.periodos)
        celdas = "".join(f'<td class="num{" se-hace" * (i in en)}">{mxn(montos[i] or None) if montos else ""}</td>' for i in bloque)
        filas.append(
            f'<tr class="{f["tipo"]}"><td>{r.numero}</td><td><div class="corta">{escape(f["descripcion"])}</div></td>'
            f'<td class="num">{mxn(r.importe) or "Sin precio"}</td>{celdas}</tr>'
        )
    acumulado = list(accumulate(p.montos.total))
    filas += [
        f'<tr class="total"><td></td><td>Costo directo</td><td class="num">{mxn(p.resumen.total)}</td>{_celdas(p.montos.total, bloque)}</tr>',
        f'<tr class="suma"><td></td><td>Acumulado</td><td></td>{_celdas(acumulado, bloque)}</tr>',
    ]
    fijas = (("Nº", "12mm", False), ("Concepto", "auto", False), ("Importe", "27mm", True))
    return f'<table class="lineas">{_encabezado(p, bloque, fijas)}<tbody>{"".join(filas)}</tbody></table>'


def _suministros(p: ProgramaDeHoja, s: ProgramaDeSuministros, catalogo: Catalogo, bloque: range) -> str:
    filas = []
    for categoria, todos in _por_categoria(s.suministros):
        suyos = [x for x in todos if any(x.cantidades[i] for i in bloque)]
        if not suyos:
            continue
        filas.append(f'<tr class="grupo"><td colspan="{3 + len(bloque)}">{CATEGORIAS[categoria]}</td></tr>')
        for x in suyos:
            suyo, i = catalogo[x.insumo.clave], x.insumo
            sin_costo = i.costo is None
            celdas = "".join(
                f'<td class="num">{_cantidad(x.cantidades[k])}{"" if sin_costo else f"<br><span class=et>{mxn(x.importes[k])}</span>"}</td>'
                if x.cantidades[k] else "<td></td>"
                for k in bloque
            )
            filas.append(
                f'<tr><td>{escape(i.clave)}<br><span class="et">{escape(suyo["descripcion"] or "")}</span></td><td>{escape(suyo["unidad"] or "")}</td>'
                f'<td class="num">{_cantidad(i.cantidad)}<br><span class="et">{"Sin costo" if sin_costo else mxn(i.importe)}</span></td>{celdas}</tr>'
            )
        suma = _sumar([x.importes for x in todos], len(p.periodos))
        total = sum((x.insumo.importe for x in todos), Decimal(0))
        filas.append(f'<tr class="suma"><td colspan="2">Suma de {CATEGORIAS[categoria].lower()}</td><td class="num">{mxn(total)}</td>{_celdas(suma, bloque)}</tr>')
    for etiqueta, de, valores in _pie_de_suministros(s):
        filas.append(f'<tr class="{"total" if etiqueta == "Total" else "suma"}"><td colspan="2">{etiqueta}</td><td class="num">{mxn(de)}</td>{_celdas(valores, bloque)}</tr>')
    fijas = (("Insumo", "auto", False), ("Unidad", "14mm", False), ("Total", "27mm", True))
    return f'<table class="lineas">{_encabezado(p, bloque, fijas)}<tbody>{"".join(filas)}</tbody></table>'


def _cantidad(valor: Decimal) -> str:
    """A dos decimales, que un tercio de saco no se mide mejor; lo que no llega a uno, a cuatro."""
    return cantidad(round(valor, 2 if valor >= 1 else 4) or valor)


def _sin_desglosar(s: ProgramaDeSuministros) -> str:
    filas = "".join(
        f'<tr><td>{escape(x.clave)}</td><td><div class="corta">{escape(x.descripcion)}</div></td><td>{escape(x.motivo)}</td>'
        f'<td class="num">{mxn(x.importe)}</td></tr>'
        for x in s.explosion.sin_desglose
    )
    return (
        f'<h2>{_SIN_DESGLOSAR}</h2><table class="lineas"><colgroup><col style="width:30mm"><col><col style="width:50mm"><col style="width:26mm"></colgroup>'
        f'<thead><tr><th>Clave</th><th>Concepto</th><th>Por qué</th><th class="num">Importe</th></tr></thead><tbody>{filas}</tbody></table>'
    )


def programa_a_html(p: ProgramaDeHoja, s: ProgramaDeSuministros, catalogo: Catalogo) -> str:
    """Función pura: sin PDF y sin base."""
    bloques = [range(i, min(i + _POR_BLOQUE, len(p.periodos))) for i in range(0, len(p.periodos), _POR_BLOQUE)]
    partes = [f"<h2>{_PROGRAMA}</h2>", *(f'<p class="nota">{n}</p>' for n in _notas(p)), *(_programa(p, b) for b in bloques), f"<h2>{_SUMINISTROS}</h2>"]
    if (nota := _diferencia(s)) is not None:
        partes.append(f'<p class="nota">{nota}</p>')
    partes += [_suministros(p, s, catalogo, b) for b in bloques]
    if s.explosion.sin_desglose:
        partes.append(_sin_desglosar(s))
    return documento_html(
        titulo=_TITULO, nombre=f"{p.hoja['folio']}-programa", organizacion=p.hoja["organizacion"], datos=_datos(p), partes=partes, estilos=_ESTILOS,
        pagina="Letter landscape",
    )


def programa_a_pdf(p: ProgramaDeHoja, s: ProgramaDeSuministros, catalogo: Catalogo) -> bytes:
    html = programa_a_html(p, s, catalogo)
    if (filas := html.count("<tr")) > _FILAS_MAXIMAS:
        raise ErrorDeHoja(f"En PDF saldrían {filas:,} renglones: elige periodos más largos o descárgalo en Excel.")
    return html_a_pdf(html)


# --- Excel --------------------------------------------------------------------------------------------------------


def programa_a_xlsx(p: ProgramaDeHoja, s: ProgramaDeSuministros, catalogo: Catalogo) -> bytes:
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None  # noqa: S101 — Workbook() siempre crea una hoja
    hoja.title = "Programa"
    fila = encabezar(hoja, titulo=_TITULO, organizacion=p.hoja["organizacion"], datos=_datos(p))
    for nota in _notas(p):
        escribir(hoja, fila, 1, nota)
        fila += 1
    _programa_en(hoja, fila, p)
    _suministros_en(libro.create_sheet("Suministros"), p, s, catalogo, en_pesos=False)
    _suministros_en(libro.create_sheet("Importes"), p, s, catalogo, en_pesos=True)
    if s.explosion.sin_desglose:
        otra = libro.create_sheet(_SIN_DESGLOSAR)
        for i, titulo in enumerate(("Clave", "Concepto", "Por qué", "Cantidad", "Importe"), start=1):
            escribir(otra, 1, i, titulo, fuente=NEGRITA)
        for fila, x in enumerate(s.explosion.sin_desglose, start=2):
            escribir(otra, fila, 1, x.clave)
            escribir(otra, fila, 2, x.descripcion, en_varias_lineas=True)
            escribir(otra, fila, 3, x.motivo)
            escribir(otra, fila, 4, x.cantidad, formato=FORMATO_CANTIDAD)
            escribir(otra, fila, 5, x.importe, formato=FORMATO_MXN)
        anchos(otra, (20, 64, 34, 14, 18))
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _titulos(hoja: Any, fila: int, fijas: Sequence[tuple[str, int]], p: ProgramaDeHoja) -> int:
    """`fijas`: título y ancho. Devuelve la fila de los títulos, que puede ir debajo de la de las fechas."""
    if p.hoja["arranque"]:
        for i, x in enumerate(p.periodos, start=len(fijas) + 1):
            escribir(hoja, fila, i, p.fechas(x)[0], formato="dd/mm/yyyy")
        fila += 1
    for i, titulo in enumerate([*(t for t, _ in fijas), *(x.etiqueta for x in p.periodos)], start=1):
        escribir(hoja, fila, i, titulo, fuente=NEGRITA)
    anchos(hoja, [*(a for _, a in fijas), *[15] * len(p.periodos)])
    return fila


def _por_periodo(hoja: Any, fila: int, desde: int, valores: Sequence[Decimal], formato: str, *, total: bool = False) -> None:
    """Un periodo en el que no hay nada va vacío."""
    for i, valor in enumerate(valores, start=desde):
        if valor:
            escribir(hoja, fila, i, valor, fuente=NEGRITA if total else None, formato=formato)


def _programa_en(hoja: Any, fila: int, p: ProgramaDeHoja) -> None:
    fijas = (("Nº", 12), ("Clave", 16), ("Concepto", 56), ("Unidad", 10), ("Cantidad", 14), ("Importe", 18), ("Empieza en la semana", 21), ("Dura semanas", 14))
    fila = _titulos(hoja, fila, fijas, p)
    hoja.freeze_panes = hoja.cell(row=fila + 1, column=4)
    for r in p.renglones:
        fila += 1
        f, ventana = como_lo_lee_el_cliente(p.filas[r.id]), p.programa[r.id].ventana
        es_partida = f["tipo"] == TipoRenglon.PARTIDA
        fuente = NEGRITA if es_partida else None
        escribir(hoja, fila, 1, r.numero, fuente=fuente)
        escribir(hoja, fila, 3, f["descripcion"], fuente=fuente, en_varias_lineas=True)
        if not es_partida:
            escribir(hoja, fila, 2, f["clave"] or "")
            escribir(hoja, fila, 4, f["unidad"] or "")
            escribir(hoja, fila, 5, f["cantidad"], formato=FORMATO_CANTIDAD)
        escribir(hoja, fila, 6, "Sin precio" if r.importe is None else r.importe, fuente=fuente, formato=FORMATO_MXN)
        escribir(hoja, fila, 7, ventana.semana, fuente=fuente)
        escribir(hoja, fila, 8, ventana.semanas, fuente=fuente)
        _por_periodo(hoja, fila, 9, p.montos.por_renglon.get(r.id, ()), FORMATO_MXN, total=es_partida)
        if es_partida:
            for i in range(1, 9 + len(p.periodos)):
                hoja.cell(row=fila, column=i).fill = FONDO
    fila += 1
    escribir(hoja, fila, 3, "Costo directo", fuente=NEGRITA)
    escribir(hoja, fila, 6, p.resumen.total, fuente=NEGRITA, formato=FORMATO_MXN)
    _por_periodo(hoja, fila, 9, p.montos.total, FORMATO_MXN, total=True)
    escribir(hoja, fila + 1, 3, "Acumulado")
    _por_periodo(hoja, fila + 1, 9, list(accumulate(p.montos.total)), FORMATO_MXN)


def _suministros_en(hoja: Any, p: ProgramaDeHoja, s: ProgramaDeSuministros, catalogo: Catalogo, *, en_pesos: bool) -> None:
    fijas = (("Tipo", 16), ("Clave", 20), ("Insumo", 56), ("Unidad", 10), ("Importe" if en_pesos else "Cantidad", 18))
    fila = _titulos(hoja, 1, fijas, p)
    hoja.freeze_panes = hoja.cell(row=fila + 1, column=4)
    for categoria, suyos in _por_categoria(s.suministros):
        for x in suyos:
            fila += 1
            suyo, i = catalogo[x.insumo.clave], x.insumo
            for columna, texto in enumerate((CATEGORIAS[categoria], i.clave, suyo["descripcion"] or "", suyo["unidad"] or ""), start=1):
                escribir(hoja, fila, columna, texto, en_varias_lineas=columna == 3)
            if en_pesos:
                escribir(hoja, fila, 5, "Sin costo" if i.costo is None else i.importe, formato=FORMATO_MXN)
                _por_periodo(hoja, fila, 6, x.importes, FORMATO_MXN)
            else:
                escribir(hoja, fila, 5, i.cantidad, formato=FORMATO_CANTIDAD)
                _por_periodo(hoja, fila, 6, x.cantidades, FORMATO_CANTIDAD)
    if not en_pesos:
        return
    for etiqueta, total, valores in _pie_de_suministros(s):
        fila += 1
        es_total = etiqueta == "Total"
        escribir(hoja, fila, 3, etiqueta, fuente=NEGRITA if es_total else None)
        escribir(hoja, fila, 5, total, fuente=NEGRITA if es_total else None, formato=FORMATO_MXN)
        _por_periodo(hoja, fila, 6, valores, FORMATO_MXN, total=es_total)
    if (nota := _diferencia(s)) is not None:
        escribir(hoja, fila + 2, 1, nota)
