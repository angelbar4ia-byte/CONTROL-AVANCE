"""Las salidas y los recorridos de la instalación de gas de una zona de losa: puntos y líneas del plano.

Es la misma mecánica que la hidrosanitaria (0153): `GestionarInstalacionesHidrosanitarias` ya hace todo con un módulo de dominio y un repositorio, así que aquí solo se cambian ambos.

- **Salida** (`SAL-GAS`): un punto del plano por aparato; toma del catálogo vigente su salida (IGAS-01xxx / IGAS-03010), su ranura en muro (IGAS-02xxx) y su equipo (EQU-xxxxx), cada uno
  en la partida del árbol del espacio donde esté (la etapa y el nivel los pone la partida). Su cálculo no depende de la escala.
- **Recorrido** (`REC-GAS`): una línea del plano con diámetro; su largo sale de la línea con la escala **al calcular**. Solo cuenta el **exceso** sobre el tubo que ya trae cada salida
  conectada. Una salida se conecta a un solo recorrido (lo exige también la base). Se paga con un concepto nuevo propuesto por ml (EJ-880).

Solo Control de obra escribe (la API y RLS). **Sin doble conteo**: un punto o una línea mide una sola instalación y cada una cae en **un** espacio. El cálculo vive en el dominio
(`instalacion_gas`). No toca el catálogo ni usa las claves en revisión.
"""

from __future__ import annotations

from typing import Any

from obractrl.application.casos_uso.instalacion_hidrosanitaria_de_zona import (
    GestionarInstalacionesHidrosanitarias,
    GestionarPropuestasDeInstalacion,
    InstalacionNoEncontrada,
)
from obractrl.domain.cuantificacion import instalacion_gas

__all__ = ["GestionarInstalacionesDeGas", "GestionarPropuestasDeInstalacionDeGas", "InstalacionDeGasNoEncontrada"]


class InstalacionDeGasNoEncontrada(InstalacionNoEncontrada):
    """La salida o el recorrido de gas no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


class GestionarPropuestasDeInstalacionDeGas(GestionarPropuestasDeInstalacion):
    """Las propuestas del concepto nuevo por ml del recorrido de gas (EJ-880): el mismo ciclo y la misma tabla que la losa (`propuesta_de_estructura`, 0131)."""

    _d: Any = instalacion_gas
    _NOMBRE = "instalación de gas"
    _RECORRIDOS = "REC-GAS"


class GestionarInstalacionesDeGas(GestionarInstalacionesHidrosanitarias):
    _d: Any = instalacion_gas
    _NOMBRE = "instalación de gas"
    _CLAVES = "SAL-GAS, REC-GAS"

    async def _ajustar_diametro(self, salida: dict[str, Any], recorrido: dict[str, Any]) -> None:
        """El gas es de un solo material: el diámetro no se toca."""
