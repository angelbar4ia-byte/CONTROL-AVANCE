"""Cuánto cuesta un artefacto (plantilla de muro): importe de cada concepto, total y costo por m² de muro. Funciones puras, sin base de datos.

Reglas: un precio que no existe **o que está en 0** es «sin precio» (nunca $0.00) y deja el total incompleto; no se inventan precios; un renglón cuya unidad no
admite el concepto no se multiplica; sin m² de muro no hay costo por m²; se redondea solo al final, a 2 decimales (el importe de cada renglón se redondea para
mostrarlo, pero el total suma los importes sin redondear). Un concepto que en la obra «no cuenta» por falta de partida sí entra al costo: cuesta lo mismo.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

__all__ = [
    "CostoDelArtefacto",
    "OrigenDelPrecio",
    "PartidaConPrecio",
    "RenglonACostear",
    "RenglonCosteado",
    "costear",
    "elegir_precio",
]

OrigenDelPrecio = Literal["obra", "catalogo"]
_CENTAVOS = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class PartidaConPrecio:
    """Una partida (actividad) de la obra que mide el concepto, con su precio unitario."""

    precio: Decimal | None
    numero_de_nivel: int | None
    """El nivel de la partida; `None` = partida general (sin nivel)."""
    nodo_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class RenglonACostear:
    clave: str | None
    """La clave del concepto; `None` = esa parte no tiene concepto (se dice con `nombre`)."""
    nombre: str
    descripcion: str
    unidad: str
    cantidad: Decimal
    precio: Decimal | None
    origen: OrigenDelPrecio | None
    unidad_admitida: bool = True


@dataclass(frozen=True, slots=True)
class RenglonCosteado:
    clave: str | None
    precio: Decimal | None
    origen: OrigenDelPrecio | None
    importe: Decimal | None


@dataclass(frozen=True, slots=True)
class CostoDelArtefacto:
    renglones: tuple[RenglonCosteado, ...]
    total: Decimal | None
    """La suma de lo que sí tiene precio; `None` si nada lo tiene."""
    costo_m2: Decimal | None
    completo: bool
    sin_precio: tuple[str, ...]
    no_admitidos: tuple[str, ...]
    """Los conceptos cuya unidad no admite lo que mide esa parte: no se multiplican."""


def _util(precio: Decimal | None) -> Decimal | None:
    return precio if precio is not None and precio > 0 else None


def elegir_precio(
    partidas: Sequence[PartidaConPrecio], precio_de_catalogo: Decimal | None, *, clave: str, nivel: int | None, nodo_id: UUID | None = None
) -> tuple[Decimal | None, OrigenDelPrecio | None, str | None]:
    """(precio, origen, aviso) de un concepto. 1: el de la partida de la obra donde cae (las de su nivel o, si no hay, las generales; sin nivel, todas las
    que midan el concepto, y si traen precios distintos manda la partida `nodo_id` donde cae). Si las candidatas traen precios distintos no se elige una: vale el del catálogo y se avisa. 2: sin precio en
    la obra, el CPU vigente del catálogo. 3: sin precio."""
    if nivel is None:
        propias = [p for p in partidas if nodo_id is not None and p.nodo_id == nodo_id]
        candidatas = propias or list(partidas)
    else:
        candidatas = [p for p in partidas if p.numero_de_nivel == nivel]
        if not candidatas:
            candidatas = [p for p in partidas if p.numero_de_nivel is None]
    precios = sorted({p.precio for p in candidatas if _util(p.precio) is not None})  # type: ignore[type-var]
    catalogo = _util(precio_de_catalogo)
    if len(precios) == 1:
        return precios[0], "obra", None
    aviso = None
    if len(precios) > 1:
        uso = "se usa el del catálogo" if catalogo is not None else "y el catálogo no lo tiene: queda sin precio"
        aviso = f"{clave}: sus partidas en la obra tienen precios distintos; {uso}."
    return catalogo, "catalogo" if catalogo is not None else None, aviso


def costear(renglones: Sequence[RenglonACostear], m2_de_muro: Decimal) -> CostoDelArtefacto:
    salida: list[RenglonCosteado] = []
    sin_precio: list[str] = []
    no_admitidos: list[str] = []
    total = Decimal(0)
    con_importe = 0
    for r in renglones:
        precio = _util(r.precio)
        importe: Decimal | None = None
        if not r.unidad_admitida:
            no_admitidos.append(r.clave or r.nombre)
        elif r.clave is None or precio is None:
            sin_precio.append(r.clave or r.nombre)
        else:
            exacto = r.cantidad * precio
            total += exacto
            con_importe += 1
            importe = exacto.quantize(_CENTAVOS, ROUND_HALF_UP)
        salida.append(RenglonCosteado(r.clave, precio, r.origen if precio is not None else None, importe))
    hay = con_importe > 0
    return CostoDelArtefacto(
        renglones=tuple(salida),
        total=total.quantize(_CENTAVOS, ROUND_HALF_UP) if hay else None,
        costo_m2=(total / m2_de_muro).quantize(_CENTAVOS, ROUND_HALF_UP) if hay and m2_de_muro > 0 else None,
        completo=bool(salida) and not sin_precio and not no_admitidos,
        sin_precio=tuple(dict.fromkeys(sin_precio)),
        no_admitidos=tuple(dict.fromkeys(no_admitidos)),
    )
