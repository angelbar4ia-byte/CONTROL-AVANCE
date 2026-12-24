"""Dónde va cada concepto de una salida de instalación (A1f, D-662).

La **tubería** (la parte ``salida``) de un contacto, un apagador, un WC o una estufa va en la losa donde se para su muro, como el acero del castillo: la de
planta baja en cimentación y la de planta alta en el entrepiso. Los aparatos de techo y los dos de muro, y todas las demás partes (ranura, cableado, placa,
mueble), se miden en su propio nivel. Lo decide el concepto, no el camino por el que se midió.

Módulo puro.
"""

from __future__ import annotations

from obractrl.domain.cuantificacion import instalacion_electrica as electrica
from obractrl.domain.cuantificacion import instalacion_gas as gas
from obractrl.domain.cuantificacion import instalacion_hidrosanitaria as hidrosanitaria

__all__ = ["CONCEPTOS_EN_LA_LOSA_DE_ARRANQUE"]

_EN_SU_NIVEL = frozenset(
    {
        # En el techo: la losa de arriba es la de su propio nivel.
        "centro", "arbotante", "spot_plafon", "mini_split", "tv_aerea", "paneles_solares",
        # En el muro.
        "spot_escalera", "centro_de_carga",
    }
)
"""Aparatos eléctricos cuya tubería no baja: los demás, y todos los de agua, drenaje y gas, la llevan en la losa donde arranca su muro."""


def _tuberias() -> frozenset[str]:
    claves = {clave for aparato, a in electrica.APARATOS.items() if aparato not in _EN_SU_NIVEL for clave, _ in a["variantes"]}
    claves |= {a["salida"] for a in hidrosanitaria.APARATOS["hidraulica"].values()}
    for servicio in (hidrosanitaria.APARATOS["sanitaria"], gas.APARATOS["gas"]):
        claves |= {clave for a in servicio.values() for clave, _ in a["variantes"]}
    return frozenset(claves)


CONCEPTOS_EN_LA_LOSA_DE_ARRANQUE = _tuberias()
