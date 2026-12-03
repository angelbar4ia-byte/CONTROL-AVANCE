"""Puerto de las salidas y recorridos de la instalación de gas de las zonas de losa (migración 0155).

Mismo contrato que el de la hidrosanitaria (0153): lo único que cambia es la tabla que lo implementa (`instalacion_gas_zona`, `instalacion_gas_conexion`).
"""

from __future__ import annotations

from obractrl.application.puertos.instalacion_hidrosanitaria_de_zona import (
    RepositorioInstalacionesHidrosanitariasDeZona as RepositorioInstalacionesDeGasDeZona,
)

__all__ = ["RepositorioInstalacionesDeGasDeZona"]
