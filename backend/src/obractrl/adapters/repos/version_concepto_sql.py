"""Adaptador SQL de `version_concepto` (migración 0096, MODELO §4, D-227).

La tabla tiene RLS por organización: las consultas no filtran por `org_id` a
mano, lo hace la política con `app.current_org_id()`.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class RepositorioVersionesConceptoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def crear(self, datos: dict[str, Any]) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into version_concepto
                        (org_id, concepto_id, version, vigente_desde, huella, pu, elemento_id, parametros, motivo)
                    values (cast(current_setting('app.org_id') as uuid),
                            cast(:concepto_id as uuid), :version,
                            coalesce(cast(:vigente_desde as date), current_date),
                            :huella, cast(:pu as numeric), cast(:elemento_id as uuid), cast(:parametros as jsonb), :motivo)
                    returning id
                    """
                ),
                {
                    "concepto_id": str(datos["concepto_id"]),
                    "version": int(datos["version"]),
                    "vigente_desde": datos.get("vigente_desde"),
                    "huella": datos.get("huella"),
                    "pu": str(datos["pu"]),
                    "elemento_id": str(datos["elemento_id"]) if datos.get("elemento_id") else None,
                    "parametros": json.dumps(datos["parametros"]) if datos.get("parametros") is not None else None,
                    "motivo": datos.get("motivo"),
                },
            )
        ).scalar_one()

    async def listar(self, concepto_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select v.id, v.concepto_id, v.version, v.vigente_desde, v.huella, v.pu,
                           v.elemento_id, e.clave as elemento_clave, v.parametros, v.motivo
                    from version_concepto v
                    left join elemento_parametrico e on e.id = v.elemento_id
                    where v.concepto_id = cast(:concepto_id as uuid)
                    order by v.version
                    """
                ),
                {"concepto_id": str(concepto_id)},
            )
        ).mappings()
        return [dict(f) for f in filas]

    async def pu_del_cpu_vigente(self, concepto_id: UUID) -> Decimal | None:
        """El PU del CPU vigente del concepto: de ahí parte la versión 1 cuando el concepto aún no tenía versiones (no se inventa precio)."""
        pu = (
            await self._sesion.execute(
                text(
                    "select precio_unitario from cpu where concepto_id = cast(:c as uuid) and vigente order by version desc limit 1"
                ),
                {"c": str(concepto_id)},
            )
        ).scalar_one_or_none()
        return Decimal(str(pu)) if pu is not None else None
