"""Cada salida cuenta una sola vez (D1): qué enlaces de un trazo dejan de contar cuando ese trazo pasa a medir una salida o un recorrido, y cómo se nombra cada uno.

La salida ya paga lo suyo en las partidas de su espacio; si el punto conserva el enlace con el que se guardó, la misma pieza cuenta dos veces (o deja su partida «medida a
mano» y las demás salidas no suman)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from obractrl.domain.cuantificacion import (
    instalacion_electrica,
    instalacion_gas,
    instalacion_hidrosanitaria,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["EnlaceDePrototipo", "nombre_de_la_instalacion", "que_deja_de_contar"]

_RECORRIDOS = {
    "REC-DUC": "Recorrido de ducto", "REC-CAB": "Recorrido de cableado", "REC-HID": "Recorrido hidráulico", "REC-SAN": "Recorrido sanitario", "REC-GAS": "Recorrido de gas",
}


class EnlaceDePrototipo(ErrorDeCuantificacion):
    """El trazo alimenta un nodo del prototipo: eso lo comparten todas sus obras y no se quita solo."""


def que_deja_de_contar(enlaces: Sequence[Mapping[str, Any]], *, es_de_muro_o_elemento: bool) -> list[Mapping[str, Any]]:
    """De los enlaces vigentes del trazo, los que dejan de contar: todos los que van a actividades. Un trazo que además es muro o elemento (castillo, trabe,
    zapata, cadena) conserva los suyos: esa cuenta es de su muro o su elemento, no de la instalación que pasa por él."""
    if es_de_muro_o_elemento:
        return []
    if any(e["tipo_nodo"] == "prototipo_nodo" for e in enlaces):
        raise EnlaceDePrototipo(
            "Este trazo también cuenta en un nodo del prototipo, que comparten todas sus obras: quita primero ese enlace o marca la salida en otro punto."
        )
    return list(enlaces)


def _en_la_frase(nombre: str) -> str:
    """«Contacto» → «contacto», «WC» y «TV» se quedan."""
    return nombre if nombre[1:2].isupper() else nombre[:1].lower() + nombre[1:]


def nombre_de_la_instalacion(elemento_clave: str, aparato: str | None) -> str:
    """Cómo se le dice en la obra: «Salida de contacto», «Salida de gas de estufa», «Recorrido de ducto»."""
    if elemento_clave in _RECORRIDOS:
        return _RECORRIDOS[elemento_clave]
    if elemento_clave == "SAL-ELE":
        nombre = str(instalacion_electrica.APARATOS.get(aparato or "", {}).get("nombre") or "")
        if nombre.startswith("Salida"):
            return nombre
        return f"Salida de {_en_la_frase(nombre)}" if nombre else "Salida eléctrica"
    if elemento_clave == "SAL-GAS":
        base, ficha = "Salida de gas", instalacion_gas.APARATOS["gas"].get(aparato or "")
    else:
        servicio = "hidraulica" if elemento_clave == "SAL-HID" else "sanitaria"
        base = f"Salida {'hidráulica' if servicio == 'hidraulica' else 'sanitaria'}"
        ficha = instalacion_hidrosanitaria.APARATOS[servicio].get(aparato or "")
    return f"{base} de {_en_la_frase(str(ficha['nombre']))}" if ficha else base
