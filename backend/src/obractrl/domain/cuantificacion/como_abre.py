"""Cómo abre una puerta o una ventana. Es un dato del tipo de vano que solo cambia cómo se dibuja en el plano: no entra en ninguna cuenta.
Sin elegir queda vacío: no se supone ninguna forma."""

from __future__ import annotations

__all__ = ["FORMAS_DE_ABRIR", "FORMAS_POR_TIPO", "ComoAbreNoValido", "comprobar_como_abre"]

FORMAS_DE_ABRIR: dict[str, str] = {
    "una_hoja": "una hoja",
    "dos_hojas": "dos hojas",
    "corrediza": "corrediza",
    "fija": "fija",
    "proyeccion": "de proyección",
}

_DE_CANCEL = ("corrediza", "fija", "una_hoja", "dos_hojas")

FORMAS_POR_TIPO: dict[str, tuple[str, ...]] = {
    "puerta": ("una_hoja", "dos_hojas", "corrediza"),
    "ventana": ("corrediza", "fija", "proyeccion", "una_hoja", "dos_hojas"),
    "ventanal": _DE_CANCEL,
    "cancel": _DE_CANCEL,
}

_NOMBRES = {"puerta": "Una puerta", "ventana": "Una ventana", "ventanal": "Un ventanal", "cancel": "Un cancel"}


class ComoAbreNoValido(ValueError):
    """Ese tipo de vano no abre así."""


def comprobar_como_abre(tipo_de_vano: str, como_abre: str | None) -> None:
    """Vacío siempre vale: es quitarlo."""
    if como_abre is None:
        return
    formas = FORMAS_POR_TIPO.get(tipo_de_vano)
    if formas is None:
        raise ComoAbreNoValido("En este tipo de vano no se elige cómo abre: solo en puertas, ventanas, ventanales y canceles.")
    if como_abre not in formas:
        nombres = [FORMAS_DE_ABRIR[f] for f in formas]
        opciones = ", ".join(nombres[:-1]) + " o " + nombres[-1]
        raise ComoAbreNoValido(f"{_NOMBRES[tipo_de_vano]} no puede ser {FORMAS_DE_ABRIR.get(como_abre, como_abre)}: elige {opciones}.")
