"""Qué mide cada capa de acabado en un muro (A1e): las caras a paño, a qué dan, sus bandas de altura, lo que se les quita y su partida.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from obractrl.domain.cuantificacion.capas_de_acabado import LADOS_DE_MURO
from obractrl.domain.cuantificacion.muro_ubicacion import caras_de_ubicacion

__all__ = ["caras_por_ubicacion"]


def caras_por_ubicacion(ubicacion: str, partes: Sequence[Mapping[str, Any]] = ()) -> dict[str, str]:
    """La cara (``interior`` o ``fachada``) de cada lado de un muro cuando no hay losas dibujadas que lo digan: la que fija la ubicación del
    artefacto. Las partes con caras propias mandan sobre la ubicación. Un pretil lleva la cara A hacia la azotea (lista interior) y la B hacia
    fuera; una barda, las dos de fachada; sin nada que lo diga (personalizada sin caras), las dos interiores."""
    base: tuple[str, str]
    if ubicacion == "pretil":
        base = ("interior", "exterior")
    else:
        base = caras_de_ubicacion(ubicacion) or ("interior", "interior")
    salida: dict[str, str] = {}
    for lado, por_defecto in zip(LADOS_DE_MURO, base, strict=True):
        propia = next((p.get(f"cara_{lado}") for p in partes if p.get("rol") in (None, "cuerpo") and p.get(f"cara_{lado}")), None)
        valor = propia if propia and ubicacion != "pretil" else por_defecto
        salida[lado] = "fachada" if valor == "exterior" else "interior"
    return salida
