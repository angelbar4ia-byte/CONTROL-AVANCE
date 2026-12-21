"""La ingeniería para compras de una solicitud de cambio, a `.csv` (S4, puente a S6).

Dos archivos: la lista de insumos de lo adicional y las requisiciones por proveedor.
Son el puente hacia el ERP externo (S6): ObraCtrl **entrega** datos, no escribe en él.
Las cabeceras van en mayúsculas y sin acentos, como las canónicas de carga (§10.6), y el
archivo lleva BOM para que Excel respete los acentos del texto.

**Cero aritmética aquí.** Las cifras vienen de `domain.obras.ingenieria_de_solicitud`;
este módulo solo las acomoda en columnas.

Un texto que empieza con `=`, `+`, `-`, `@` o tabulador se escribe con un apóstrofo
delante: una hoja de cálculo lo tomaría por una fórmula (inyección de CSV).
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from io import StringIO
from typing import Any

from obractrl.domain.obras.ingenieria_de_solicitud import folio_legible

__all__ = [
    "CONTENT_TYPE_CSV",
    "insumos_a_csv",
    "nombre_de_archivo",
    "requisiciones_a_csv",
]

CONTENT_TYPE_CSV = "text/csv; charset=utf-8"

SIN_PROVEEDOR = "SIN PROVEEDOR"

_CABECERA_INSUMOS = (
    "OBRA",
    "SOLICITUD",
    "ORDEN_CAMBIO",
    "LINEA",
    "CLAVE_INSUMO",
    "DESCRIPCION",
    "TIPO",
    "UNIDAD",
    "PROVEEDOR",
    "CANTIDAD_ADICIONAL_LINEA",
    "CANTIDAD_POR_UNIDAD",
    "CANTIDAD",
    "COSTO_UNITARIO",
    "IMPORTE",
)

_CABECERA_REQUISICIONES = (
    "OBRA",
    "SOLICITUD",
    "ORDEN_CAMBIO",
    "FOLIO",
    "ESTATUS",
    "PROVEEDOR",
    "CLAVE_INSUMO",
    "DESCRIPCION",
    "UNIDAD",
    "CANTIDAD",
    "COSTO_UNITARIO",
    "IMPORTE",
)


def _texto(valor: object) -> str:
    cadena = "" if valor is None else str(valor)
    if cadena[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + cadena
    return cadena


def _numero(valor: object) -> str:
    return "" if valor is None else format(Decimal(str(valor)), "f")


def _escribir(cabecera: Sequence[str], filas: Iterable[Sequence[str]]) -> str:
    salida = StringIO()
    # `lineterminator` explícito: el valor por defecto del módulo es `\r\n` y es lo que
    # Excel espera; así no depende de la plataforma.
    escritor = csv.writer(salida, lineterminator="\r\n")
    escritor.writerow(cabecera)
    escritor.writerows(filas)
    return "\ufeff" + salida.getvalue()


def insumos_a_csv(
    *,
    obra: str,
    solicitud_id: str,
    orden_cambio: str | None,
    insumos: Iterable[Mapping[str, Any]],
) -> str:
    """La lista de insumos de lo adicional, un renglón por insumo y línea."""
    return _escribir(
        _CABECERA_INSUMOS,
        (
            (
                _texto(obra),
                solicitud_id,
                _texto(orden_cambio),
                str(int(i.get("orden") or 0) + 1),
                _texto(i["insumo_clave"]),
                _texto(i["descripcion"]),
                _texto(i["tipo"]),
                _texto(i.get("unidad")),
                _texto(i.get("proveedor") or ""),
                _numero(i["cantidad_adicional"]),
                _numero(i["cantidad_por_unidad"]),
                _numero(i["cantidad"]),
                _numero(i["costo_unitario"]),
                _numero(i["importe"]),
            )
            for i in insumos
        ),
    )


def requisiciones_a_csv(
    *,
    obra: str,
    solicitud_id: str,
    orden_cambio: str | None,
    requisiciones: Iterable[Mapping[str, Any]],
) -> str:
    """Las requisiciones por proveedor, un renglón por insumo. Las anuladas no salen:
    no piden nada."""
    filas: list[tuple[str, ...]] = []
    for req in requisiciones:
        if str(req["estatus"]) == "anulada":
            continue
        for r in req["renglones"]:
            filas.append(
                (
                    _texto(obra),
                    solicitud_id,
                    _texto(req.get("orden_cambio") or orden_cambio),
                    folio_legible(int(req["folio"])),
                    str(req["estatus"]),
                    _texto(req["proveedor"] or SIN_PROVEEDOR),
                    _texto(r["insumo_clave"]),
                    _texto(r["descripcion"]),
                    _texto(r.get("unidad")),
                    _numero(r["cantidad"]),
                    _numero(r["costo_unitario"]),
                    _numero(r["importe"]),
                )
            )
    return _escribir(_CABECERA_REQUISICIONES, filas)


def nombre_de_archivo(obra: str, tipo: str, solicitud_id: str) -> str:
    """`ingenieria-insumos-OBRA01-1a2b3c4d.csv`: solo caracteres seguros para una cabecera."""
    seguro = "".join(c if c.isalnum() else "-" for c in obra).strip("-") or "obra"
    return f"ingenieria-{tipo}-{seguro}-{solicitud_id[:8]}.csv"
