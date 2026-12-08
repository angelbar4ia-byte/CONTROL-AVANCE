"""La salida de una instalación como **artefacto** de varios elementos (fase 3.3 del reordenamiento del Cuantificador; modelo D-659 §2).

Hasta la Ola 2 la salida eléctrica, la hidráulica, la sanitaria y la de gas eran «un elemento que toma 3 o 4 conceptos». Un elemento toma uno o dos conceptos (y ES su concepto), así que la salida es un
**artefacto**: el ensamble de sus partes, y cada parte es un **elemento de un concepto**:

| Artefacto | Elementos (cada uno, un concepto) |
|---|---|
| Salida eléctrica (SAL-ELE) | salida con ducto · ranura y conexión · cableado · mecanismo (placa, tapa o luminaria) |
| Salida hidráulica (SAL-HID) y sanitaria (SAL-SAN) | salida · ranura y conexión · mueble |
| Salida de gas (SAL-GAS) | salida · ranura y conexión · equipo |

El cálculo no cambia (lo que cuenta cada concepto, su partida y su cantidad salen igual que antes: «no hay que reescribir cálculo, solo darle identidad de elemento a cada parte», mapa B §5b). Lo
que cambia es cómo se ve y cómo se declara: el artefacto lista sus partes con la clave de elemento de cada una (`SAL-ELE.ranura`…), la ficha del aparato dice cuáles trae y la clasificación
(`clasificacion.py`) ya no necesita la excepción «pendiente 3.3». Las claves de parte son solo de presentación: lo persistido sigue siendo la fila de la instalación con sus banderas
(`con_ranura`, `con_cableado`, `con_mecanismo`, `con_mueble`) y no se tocan los `check` de `elemento_clave`.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

__all__ = [
    "ARTEFACTOS",
    "Artefacto",
    "ParteDeArtefacto",
    "armar_artefacto",
    "artefacto_de",
    "claves_de_artefacto",
]


@dataclass(frozen=True)
class ParteDeArtefacto:
    """Un elemento del artefacto: una parte de la salida que toma un solo concepto."""

    parte: str
    nombre: str
    elemento_clave: str
    """`SAL-ELE.ranura`: la clave del artefacto y la parte (de presentación; no se persiste)."""


@dataclass(frozen=True)
class Artefacto:
    clave: str
    nombre: str
    partes: tuple[ParteDeArtefacto, ...]


def _partes(clave: str, partes: Sequence[tuple[str, str]]) -> tuple[ParteDeArtefacto, ...]:
    return tuple(ParteDeArtefacto(p, n, f"{clave}.{p}") for p, n in partes)


ARTEFACTOS: dict[str, Artefacto] = {
    "SAL-ELE": Artefacto(
        "SAL-ELE", "Salida eléctrica", _partes("SAL-ELE", (("salida", "Salida con ducto"), ("ranura", "Ranura y conexión"), ("cableado", "Cableado"), ("mecanismo", "Placa, tapa o luminaria")))
    ),
    "SAL-HID": Artefacto("SAL-HID", "Salida hidráulica", _partes("SAL-HID", (("salida", "Salida"), ("ranura", "Ranura y conexión"), ("mueble", "Mueble")))),
    "SAL-SAN": Artefacto("SAL-SAN", "Salida sanitaria", _partes("SAL-SAN", (("salida", "Salida"), ("ranura", "Ranura y conexión"), ("mueble", "Mueble")))),
    "SAL-GAS": Artefacto("SAL-GAS", "Salida de gas", _partes("SAL-GAS", (("salida", "Salida"), ("ranura", "Ranura y conexión"), ("mueble", "Equipo")))),
}
"""Los artefactos de salida, por la clave de la salida que ya existe en la biblioteca."""


def artefacto_de(elemento_clave: str) -> Artefacto | None:
    return ARTEFACTOS.get(elemento_clave)


def claves_de_artefacto() -> tuple[str, ...]:
    return tuple(ARTEFACTOS)


def armar_artefacto(elemento_clave: str, conceptos: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """El artefacto de una salida ya calculada: sus partes en orden, cada una con su clave de elemento y el concepto que toma (o `None` si esa parte no va: sin ranura, sin cableado…).

    `conceptos` es la lista `conceptos` del cálculo de la salida (cada uno trae su `parte`). Una parte con concepto es un elemento de UN concepto; el artefacto nunca trae dos conceptos en la
    misma parte. Devuelve `None` si la clave no es de una salida con artefacto."""
    a = ARTEFACTOS.get(elemento_clave)
    if a is None:
        return None
    por_parte: dict[str, Mapping[str, Any]] = {}
    for c in conceptos:
        if c.get("parte") in {p.parte for p in a.partes}:
            por_parte.setdefault(str(c["parte"]), c)
    return {
        "clave": a.clave,
        "nombre": a.nombre,
        "partes": [
            {
                "parte": p.parte,
                "nombre": p.nombre,
                "elemento_clave": p.elemento_clave,
                "incluida": p.parte in por_parte,
                "concepto": por_parte[p.parte]["concepto"] if p.parte in por_parte else None,
                "cantidad": float(por_parte[p.parte]["cantidad"]) if p.parte in por_parte else None,
                "unidad": por_parte[p.parte]["unidad"] if p.parte in por_parte else None,
            }
            for p in a.partes
        ],
    }
