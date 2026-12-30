"""Los indirectos y el financiamiento de una hoja de presupuesto en PDF y en Excel (0234): con qué se calcularon y cómo queda el precio."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from html import escape
from io import BytesIO
from typing import Any, Literal

from openpyxl import Workbook  # type: ignore[import-untyped, unused-ignore]

from obractrl.adapters.export.formato import (
    CARGOS,
    FORMATO_CANTIDAD,
    FORMATO_MXN,
    NEGRITA,
    anchos,
    cantidad,
    documento_html,
    encabezar,
    escribir,
    html_a_pdf,
    mxn,
    pct,
)
from obractrl.application.casos_uso.hojas_de_presupuesto import datos_de_la_hoja

__all__ = ["indirectos_a_html", "indirectos_a_pdf", "indirectos_a_xlsx"]

_TITULO = "Indirectos y financiamiento"
_CADA = {"semana": "Semana", "catorcena": "Catorcena", "mes": "Mes", "obra": "Obra", "anio": "Año"}

De = Literal["texto", "mxn", "pct", "cantidad"]
_A_TEXTO: Mapping[De, Callable[[Any], str]] = {"texto": str, "mxn": mxn, "pct": pct, "cantidad": cantidad}
_EN_EXCEL: Mapping[De, str] = {"texto": "General", "mxn": FORMATO_MXN, "pct": '0.00##" %"', "cantidad": FORMATO_CANTIDAD}


@dataclass(frozen=True, slots=True)
class _Tabla:
    titulo: str
    columnas: tuple[tuple[str, De], ...]
    filas: Sequence[Sequence[Any]]
    """Un texto se escribe tal cual aunque la columna sea de números: así se dice lo que falta."""
    total: Sequence[Any] = ()
    notas: Sequence[str] = ()


def _tablas(c: dict[str, Any]) -> list[_Tabla]:
    i = c["indirectos"]
    tablas = [
        _Tabla(
            "Gastos de la obra", (("Gasto", "texto"), ("Importe", "mxn"), ("Cada", "texto"), ("Veces", "cantidad"), ("Total", "mxn")),
            [
                (g["descripcion"], g["importe"], _CADA[g["cada"]], g["veces_en_la_obra"], "Falta la duración" if g["total"] is None else g["total"])
                for g in c["campo"]
            ],
            total=("Total", None, None, None, i["campo"]) if c["campo"] else (),
            notas=() if c["campo"] else ("Sin gastos capturados.",),
        ),
        _Tabla(
            "Oficina central", (("Gasto", "texto"), ("Importe", "mxn"), ("Cada", "texto"), ("Al año", "mxn")),
            [(g["descripcion"], g["importe"], _CADA[g["cada"]], g["al_anio"]) for g in c["central"]],
            total=("Total", None, None, i["central_al_anio"]) if c["central"] else (),
            notas=(f"Costo directo que la empresa construye al año: {mxn(c['costo_directo_anual']) or 'sin capturar'}.",) if c["central"] else ("Sin gastos capturados.",),
        ),
        _Tabla(
            "Indirectos", (("De", "texto"), ("Importe", "mxn"), ("Sobre el costo directo", "pct")),
            [
                ("La obra", *_parte(c["campo"], i["campo"], i["campo_pct"])),
                ("La oficina central", *_parte(c["central"], i["central"], i["central_pct"])),
            ],
            total=("Indirectos", *_parte(True, i["importe"], i["pct"])),
            notas=(f"Costo directo: {mxn(c['costo_directo'])}.", *_sin_precio(c), *_faltan(i["falta"])),
        ),
        _financiamiento(c),
    ]
    if (venta := _venta(c)) is not None:
        tablas.append(venta)
    return tablas


def _parte(capturado: object, *valores: Decimal | None) -> tuple[Decimal | str, ...]:
    if not capturado:
        return ("Sin capturar",) * len(valores)
    return tuple("Falta algo" if v is None else v for v in valores)


def _faltan(falta: Sequence[str]) -> list[str]:
    return [f"Falta: {' '.join(falta)}"] if falta else []


def _sin_precio(c: dict[str, Any]) -> list[str]:
    n = c["sin_precio"]
    return [f"{n} concepto{'s' * (n != 1)} sin precio: no suma{'n' * (n != 1)}, y el porcentaje sale más alto."] if n else []


def _financiamiento(c: dict[str, Any]) -> _Tabla:
    columnas: tuple[tuple[str, De], ...] = (
        ("Periodo", "texto"), ("Costo directo", "mxn"), ("Indirectos", "mxn"), ("Estimado", "mxn"), ("Cobrado", "mxn"), ("Saldo", "mxn"), ("Interés", "mxn"),
    )
    f, pago = c["financiamiento"], c["condiciones"]
    if f is None:
        return _Tabla("Financiamiento", (), (), notas=_faltan(c["falta_para_financiar"]))
    dias = pago["dias_de_cobro"]
    pone = f"Lo más que la empresa llega a poner son {mxn(f['pone'])}, en {f['pone_en']}." if f["pone_en"] else "La empresa nunca pone de su bolsa."
    return _Tabla(
        "Financiamiento", columnas, [tuple(p[k] for k in ("etiqueta", "costo", "indirectos", "estimado", "cobrado", "saldo", "interes")) for p in f["flujo"]],
        total=("Total", *(sum((p[k] for p in f["flujo"]), Decimal(0)) for k in ("costo", "indirectos", "estimado", "cobrado")), None, f["interes"]),
        notas=(
            f"Anticipo: {pct(pago['anticipo_pct'] or Decimal(0))}. Estimaciones por {_CADA[pago['estimaciones_cada']].lower()}, que se cobran "
            f"{f'a los {dias} días' if dias else 'el mismo día'}. Tasa anual: {pct(pago['tasa_anual_pct'])}.",
            f"{pone} El interés entre el costo directo más indirectos da {pct(f['pct'])}.",
        ),
    )


def _venta(c: dict[str, Any]) -> _Tabla | None:
    titulo = "Precio de venta"
    if c["no_cabe"]:
        return _Tabla(titulo, (), (), notas=(c["no_cabe"],))
    p = c["propuesta"]
    if p is None:
        return None
    filas: list[tuple[Any, ...]] = [("Costo directo", None, c["costo_directo"])]
    filas += [(CARGOS[x["concepto"]], x["pct"], x["importe"]) for x in p["cargos"] if x["pct"] is not None]
    if p["redondeo"]:
        filas.append(("Redondeo de los precios unitarios", None, p["redondeo"]))
    return _Tabla(
        titulo, (("De", "texto"), ("Porcentaje", "pct"), ("Importe", "mxn")), filas, total=("Precio de venta", None, p["total_venta"]),
        notas=("El presupuesto ya lleva estos porcentajes." if c["ya_se_usa"] else "Así quedaría con lo calculado: el presupuesto todavía lleva otros porcentajes.",),
    )


def _nombre(hoja: dict[str, Any]) -> str:
    return f"{hoja['folio']}-indirectos"


def indirectos_a_html(hoja: dict[str, Any], c: dict[str, Any]) -> str:
    """Función pura: sin PDF y sin base."""
    return documento_html(
        titulo=_TITULO, nombre=_nombre(hoja), organizacion=hoja["organizacion"], datos=datos_de_la_hoja(hoja), partes=[_a_html(t) for t in _tablas(c)]
    )


def _a_html(t: _Tabla) -> str:
    def _fila(valores: Sequence[Any], clase: str = "") -> str:
        celdas = "".join(
            f'<td class="{"" if de == "texto" else "num"}">{"" if v is None else escape(v if isinstance(v, str) else _A_TEXTO[de](v))}</td>'
            for v, (_, de) in zip(valores, t.columnas, strict=True)
        )
        return f'<tr class="{clase}">{celdas}</tr>'

    notas = "".join(f'<p class="nota">{escape(n)}</p>' for n in t.notas)
    if not t.filas:
        return f"<h2>{t.titulo}</h2>{notas}"
    titulos = "".join(f'<th class="{"" if de == "texto" else "num"}">{titulo}</th>' for titulo, de in t.columnas)
    filas = "".join(_fila(f) for f in t.filas) + (_fila(t.total, "total") if t.total else "")
    return f'<h2>{t.titulo}</h2>{notas}<table class="lineas"><thead><tr>{titulos}</tr></thead><tbody>{filas}</tbody></table>'


def indirectos_a_pdf(hoja: dict[str, Any], c: dict[str, Any]) -> bytes:
    return html_a_pdf(indirectos_a_html(hoja, c))


def indirectos_a_xlsx(hoja: dict[str, Any], c: dict[str, Any]) -> bytes:
    libro = Workbook()
    pagina = libro.active
    assert pagina is not None  # noqa: S101 — Workbook() siempre crea una hoja
    pagina.title = "Indirectos"
    fila = encabezar(pagina, titulo=_TITULO, organizacion=hoja["organizacion"], datos=datos_de_la_hoja(hoja))
    for t in _tablas(c):
        escribir(pagina, fila, 1, t.titulo, fuente=NEGRITA)
        for nota in t.notas:
            fila += 1
            escribir(pagina, fila, 1, nota)
        if t.filas:
            fila += 1
            for i, (titulo, _) in enumerate(t.columnas, start=1):
                escribir(pagina, fila, i, titulo, fuente=NEGRITA)
        for valores in [*t.filas, *([t.total] if t.total else [])]:
            fila += 1
            for i, (v, (_, de)) in enumerate(zip(valores, t.columnas, strict=True), start=1):
                if v is not None:
                    escribir(pagina, fila, i, v, fuente=NEGRITA if valores is t.total else None, formato=_EN_EXCEL[de])
        fila += 2
    anchos(pagina, (40, 18, 22, 18, 18, 18, 18))
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
