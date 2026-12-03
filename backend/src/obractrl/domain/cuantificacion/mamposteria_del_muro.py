"""Qué concepto paga la mampostería de un muro con plantilla, y cómo mide (primer artefacto muro, F2).

Decisión del usuario: la mampostería la decide el **artefacto** (la plantilla de muro) por **material y nivel**, y quien traza puede cambiarla. La plantilla
crea el enlace del muro con la actividad de ese concepto en medida **Eje** (largo del eje × altura, una sola cara: el muro, no sus dos caras, que
duplicaba los m²) y los castillos del confinado restan.

Orden de decisión del concepto (el primero que aplica):

1. el **enlace de ranura de la obra** `mamposteria:{material}` si el Paramétrico lo trae para el nivel y la etapa del muro (lo que Costos y Control de obra
   enlazaron a mano manda sobre el defecto);
2. el **defecto del artefacto**: el concepto del material (`MATERIALES_DE_MURO`: tabique rojo EST-02010, sillar amarillo BAP-01010, cantera rosa EJ-840) y, en el
   tabique rojo, **EST-02011 desde el 3.er nivel** (la regla del elemento, `muro_tabique.NIVEL_DEL_TERCER_NIVEL`: M-106/M-107);
3. el block hueco **no tiene concepto** (por capturar): no se inventa uno, el muro avisa.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from dataclasses import dataclass

from obractrl.domain.cuantificacion.muro_tabique import NIVEL_DEL_TERCER_NIVEL
from obractrl.domain.cuantificacion.muro_ubicacion import MATERIALES_DE_MURO

__all__ = [
    "CONCEPTO_DE_TABIQUE_DEL_TERCER_NIVEL",
    "CONVERSION_DE_LA_MAMPOSTERIA",
    "DecisionDeMamposteria",
    "concepto_por_defecto",
]

CONCEPTO_DE_TABIQUE_DEL_TERCER_NIVEL = "EST-02011"
CONVERSION_DE_LA_MAMPOSTERIA: dict[str, str] = {"modo": "area", "mide": "eje", "cara": "int", "lado": "der"}
"""Cómo mide el enlace que crea la plantilla: área por el **eje** (1 cara). La altura la pone el servidor (zona de losa, artefacto o herramienta)."""


@dataclass(frozen=True, slots=True)
class DecisionDeMamposteria:
    clave: str | None
    """El concepto, o `None` si el material no tiene (block hueco)."""
    origen: str
    """`defecto` (material y nivel del artefacto), `ranura` (el Paramétrico de la obra lo enlazó) o `sin_concepto`."""
    aviso: str | None = None


def concepto_por_defecto(material: str | None, numero_de_nivel: int | None) -> DecisionDeMamposteria:
    """El concepto de la mampostería que el artefacto propone para un material y un nivel (1 = planta baja)."""
    if material is None:
        return DecisionDeMamposteria(None, "sin_concepto", "La plantilla del muro no tiene material: no se puede elegir la mampostería.")
    info = MATERIALES_DE_MURO.get(material)
    if info is None or info["concepto"] is None:
        return DecisionDeMamposteria(
            None, "sin_concepto",
            f"El material «{material}» no tiene concepto en el catálogo (por capturar): la mampostería no se enlaza sola.",
        )
    clave = str(info["concepto"])
    if material == "tabique_rojo" and numero_de_nivel is not None and numero_de_nivel >= NIVEL_DEL_TERCER_NIVEL:
        return DecisionDeMamposteria(CONCEPTO_DE_TABIQUE_DEL_TERCER_NIVEL, "defecto")
    if material == "tabique_rojo" and numero_de_nivel is None:
        return DecisionDeMamposteria(
            clave, "defecto",
            f"El muro no tiene nivel: se propone {clave} (nivel 1 y 2). Fija el nivel del muro para que el artefacto elija {CONCEPTO_DE_TABIQUE_DEL_TERCER_NIVEL} desde el 3.er nivel.",
        )
    return DecisionDeMamposteria(clave, "defecto")
