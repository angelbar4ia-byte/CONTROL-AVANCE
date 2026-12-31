"""Qué servicio lleva un trazo que es recorrido de una instalación (REC-HID, REC-SAN, REC-DUC, REC-CAB, REC-GAS): con él el plano lo dibuja de su color.
Solo para dibujar; no entra en ninguna cuenta."""

from __future__ import annotations

__all__ = ["servicio_del_recorrido"]

_DEL_ELEMENTO = {"REC-SAN": "drenaje", "REC-DUC": "electrica", "REC-CAB": "electrica", "REC-GAS": "gas"}


def servicio_del_recorrido(elemento_clave: str, servicio_de_agua: str | None) -> str | None:
    """Una tubería hidráulica sin agua dicha es de agua fría (la que se cuenta así). Una salida (SAL-…) no es un recorrido: ``None``."""
    if elemento_clave == "REC-HID":
        return "agua_caliente" if servicio_de_agua == "caliente" else "agua"
    return _DEL_ELEMENTO.get(elemento_clave)
