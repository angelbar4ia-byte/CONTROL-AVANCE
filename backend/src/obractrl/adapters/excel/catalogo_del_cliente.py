"""El Excel donde un cliente manda su catálogo de conceptos (0232).

No es una plantilla nuestra: puede traer varias hojas, títulos y formato hasta la última columna. Se toman las celdas tal cual; qué es
cada una lo decide `domain.presupuesto.catalogo_del_cliente`.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import islice
from typing import Any

from obractrl.adapters.excel.lector import LIMITES, ErrorDeArchivo, abrir_libro
from obractrl.domain.presupuesto.catalogo_del_cliente import columnas_de

__all__ = ["LibroDelCliente", "leer_libro_del_cliente"]

_XLS_ANTIGUO = bytes.fromhex("d0cf11e0a1b11ae1")
"""Así empieza un .xls y también un .xlsx con contraseña."""
_FILAS_DE_TITULOS = 60
_CELDAS_MAXIMAS = 5_000_000
_CON_DECIMALES = re.compile(r"#?,?#*0\.(0+)")
_DE_CONTROL = re.compile(r"_x00[01][0-9a-f]_", re.IGNORECASE)
"""Así guarda Excel los caracteres que no se ven; el más común es el retorno de carro."""


@dataclass(frozen=True, slots=True)
class LibroDelCliente:
    hojas: tuple[str, ...]
    """Las que se ven al abrirlo."""
    hoja: str
    """La que se leyó."""
    filas: list[tuple[int, Sequence[object]]]
    """Las que tienen algo, con su número en el Excel."""


def leer_libro_del_cliente(contenido: bytes, hoja: str | None = None) -> LibroDelCliente:
    """Sin `hoja`, la primera que tiene los encabezados de un catálogo."""
    if contenido.startswith(_XLS_ANTIGUO):
        raise ErrorDeArchivo("El archivo es un Excel antiguo (.xls) o tiene contraseña: ábrelo en Excel y guárdalo como .xlsx sin contraseña.")
    if contenido and not contenido.startswith(b"PK"):
        raise ErrorDeArchivo("El archivo no es un Excel (.xlsx).")
    libro = abrir_libro(contenido)
    try:
        visibles = {p.title: p for p in libro.worksheets if p.sheet_state == "visible"}
        if not visibles:
            raise ErrorDeArchivo("El archivo no tiene ninguna hoja visible.")
        if hoja is None:
            hoja = next((t for t, p in visibles.items() if any(columnas_de(celdas) for _, celdas in islice(_filas(p), _FILAS_DE_TITULOS))), next(iter(visibles)))
        if hoja not in visibles:
            raise ErrorDeArchivo(f"El archivo no tiene la hoja «{hoja}».")
        return LibroDelCliente(tuple(visibles), hoja, list(_filas(visibles[hoja])))
    except ErrorDeArchivo:
        raise
    except Exception as exc:  # openpyxl lee cada fila cuando se le pide, y levanta de todo si está dañada.
        raise ErrorDeArchivo("El archivo está dañado: ábrelo en Excel, guárdalo otra vez como .xlsx y vuelve a subirlo.") from exc
    finally:
        libro.close()


def _filas(pagina: Any) -> Iterator[tuple[int, Sequence[object]]]:
    # Hay programas que anotan mal el tamaño de la hoja y sin esto solo se leería su primera celda.
    pagina.reset_dimensions()
    vistas = 0
    for numero, celdas in enumerate(pagina.iter_rows(), start=1):
        vistas += 1 + len(celdas)
        valores = [_valor(c) for c in celdas[: LIMITES.columnas_maximas]]
        while valores and (valores[-1] is None or valores[-1] == ""):
            valores.pop()
        if vistas > _CELDAS_MAXIMAS or (valores and numero > LIMITES.filas_maximas):
            raise ErrorDeArchivo(f"La hoja «{pagina.title}» es demasiado grande: deja solo el catálogo y vuelve a subirla.")
        if valores:
            yield numero, valores


def _valor(celda: Any) -> object:
    """Un número con los decimales que se ven en la celda: el concepto «1.10» se guarda como 1.1 y no es el «1.1»."""
    valor = celda.value
    if isinstance(valor, str):
        return _DE_CONTROL.sub(" ", valor).strip()
    if isinstance(valor, int | float) and not isinstance(valor, bool) and (formato := _CON_DECIMALES.fullmatch(celda.number_format or "")):
        exacto = Decimal(str(valor))
        a_la_vista = Decimal(1).scaleb(-len(formato[1]))
        # Solo agrega ceros: una cantidad con más decimales de los que se ven no se redondea.
        return exacto.quantize(a_la_vista) if exacto.is_finite() and exacto == exacto.quantize(a_la_vista) else exacto
    return valor
