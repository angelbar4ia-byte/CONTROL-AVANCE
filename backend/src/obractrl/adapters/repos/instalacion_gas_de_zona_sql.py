"""SQL de las salidas y recorridos de la instalación de gas de las zonas de losa (migración 0155). RLS por organización; solo Control de obra escribe.

Es el repositorio de la hidrosanitaria (0153) con las tablas de gas: el SQL se arma con el nombre de la tabla.
"""

from __future__ import annotations

from obractrl.adapters.repos.instalacion_hidrosanitaria_de_zona_sql import (
    RepositorioInstalacionesHidrosanitariasDeZonaSQL,
)

__all__ = ["RepositorioInstalacionesDeGasDeZonaSQL"]


class RepositorioInstalacionesDeGasDeZonaSQL(RepositorioInstalacionesHidrosanitariasDeZonaSQL):
    _TABLA = "instalacion_gas_zona"
    _CONEXION = "instalacion_gas_conexion"
